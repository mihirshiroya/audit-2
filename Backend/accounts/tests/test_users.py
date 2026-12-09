from datetime import timedelta

from django.core import mail
from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from accounts.models import RefreshSession, User


@override_settings(
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
)
class UserApiTests(APITestCase):
    password = "TestPassword1!"

    @classmethod
    def setUpTestData(cls):
        now = timezone.now()
        cls.admin = User.objects.create_user(
            "admin@example.test",
            cls.password,
            first_name="Ravi",
            last_name="Singh",
            role=User.Role.ADMIN,
            is_email_verified=True,
            created_at=now,
        )
        cls.auditor = User.objects.create_user(
            "auditor@example.test",
            cls.password,
            id="legacy-auditor-id",
            first_name="Asha",
            last_name="Patel",
            role=User.Role.AUDITOR,
            is_email_verified=True,
            email_verified_at=now,
            created_at=now - timedelta(days=1),
        )
        cls.owner = User.objects.create_user(
            "owner@example.test",
            cls.password,
            first_name="Nisha",
            last_name="Patel",
            role=User.Role.BUSINESS_OWNER,
            provider=User.Provider.GOOGLE,
            created_at=now - timedelta(days=8),
        )

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def login(self, user, client=None):
        client = self.client if client is None else client
        response = client.post("/api/auth/login", {"email": user.email, "password": self.password}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        return client

    def test_admin_listing_preserves_pagination_and_each_filter(self):
        self.login(self.admin)
        response = self.client.get("/api/users", {"page": 2, "limit": 1})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["data"]["pagination"],
            {"currentPage": 2, "totalPages": 3, "totalCount": 3, "limit": 1},
        )
        self.assertEqual(response.data["data"]["users"][0]["id"], self.auditor.pk)

        for query, expected in [
            ({"search": "pAtEl"}, [self.auditor.pk, self.owner.pk]),
            ({"role": "AUDITOR"}, [self.auditor.pk]),
            ({"provider": "GOOGLE"}, [self.owner.pk]),
            ({"verified": "false"}, [self.owner.pk]),
            ({"verified": "true"}, [self.admin.pk, self.auditor.pk]),
            ({"page": 4, "limit": 1}, []),
        ]:
            with self.subTest(query=query):
                response = self.client.get("/api/users", query)
                self.assertEqual(response.status_code, 200)
                self.assertEqual([user["id"] for user in response.data["data"]["users"]], expected)
        self.assertEqual(self.client.get("/api/users", {"limit": 0}).status_code, 400)

    def test_admin_listing_applies_validated_ordering_before_pagination(self):
        self.login(self.admin)
        request = {"ordering": "name", "page": 2, "limit": 1}
        response = self.client.get("/api/users", request)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["data"]["users"][0]["id"], self.owner.pk)
        self.assertEqual(self.client.get("/api/users", {"ordering": "password"}).status_code, 400)

    def test_stats_uses_role_provider_and_recent_account_counts(self):
        User.objects.filter(pk=self.owner.pk).update(is_active=False)
        self.login(self.admin)
        response = self.client.get("/api/users/stats")
        self.assertEqual(response.status_code, 200)
        stats = response.data["data"]
        self.assertEqual(stats["totalUsers"], 3)
        self.assertEqual(stats["activeUsers"], 2)
        self.assertEqual(stats["verifiedUsers"], 2)
        self.assertEqual(stats["recentUsers"], 2)
        self.assertIn(
            {
                "role": "BUSINESS_OWNER",
                "provider": "GOOGLE",
                "isEmailVerified": False,
                "isActive": False,
                "_count": 1,
            },
            stats["breakdown"],
        )

    def test_non_admin_is_scoped_to_their_account_and_cannot_elevate(self):
        self.assertEqual(self.client.get("/api/users").status_code, 401)
        User.objects.filter(pk=self.auditor.pk).update(is_staff=True)
        self.login(self.auditor)
        own_url = f"/api/users/{self.auditor.pk}"
        other_url = f"/api/users/{self.owner.pk}"
        self.assertEqual(self.client.get(own_url).status_code, 200)
        self.assertEqual(self.client.get(other_url).status_code, 403)
        response = self.client.put(other_url, {"firstName": "Changed"}, format="json")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.client.delete(other_url).status_code, 403)
        self.assertEqual(self.client.get("/api/users").status_code, 403)
        self.assertEqual(self.client.get("/api/users/stats").status_code, 403)
        self.assertEqual(self.client.patch(f"{own_url}/role", {"role": "ADMIN"}).status_code, 403)
        self.assertEqual(self.client.patch(f"{other_url}/deactivate").status_code, 403)

        response = self.client.put(own_url, {"firstName": "Aditi", "role": "ADMIN", "isActive": False}, format="json")
        self.assertEqual(response.status_code, 200)
        self.auditor.refresh_from_db()
        self.assertEqual(self.auditor.first_name, "Aditi")
        self.assertEqual(self.auditor.role, User.Role.AUDITOR)
        self.assertTrue(self.auditor.is_active)

    def test_admin_can_change_another_role_and_cannot_remove_own_access(self):
        self.login(self.admin)
        own_url = f"/api/users/{self.admin.pk}"
        auditor_url = f"/api/users/{self.auditor.pk}"
        response = self.client.patch(f"{auditor_url}/role", {"role": "RISK_MANAGER"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["data"]["user"]["role"], "RISK_MANAGER")

        for suffix, payload in [
            ("/role", {"role": "AUDITOR"}),
            ("/deactivate", {}),
        ]:
            with self.subTest(suffix=suffix):
                self.assertEqual(self.client.patch(f"{own_url}{suffix}", payload).status_code, 400)
        self.assertEqual(self.client.delete(own_url).status_code, 400)
        self.assertEqual(self.client.put(own_url, {"role": "AUDITOR"}, format="json").status_code, 400)
        self.assertEqual(self.client.put(own_url, {"isActive": False}, format="json").status_code, 400)
        self.admin.refresh_from_db()
        self.assertEqual(self.admin.role, User.Role.ADMIN)
        self.assertTrue(self.admin.is_active)
        self.assertEqual(self.client.delete(f"/api/users/{self.owner.pk}").status_code, 200)
        self.assertFalse(User.objects.filter(pk=self.owner.pk).exists())

    def test_deactivation_revokes_sessions_after_reactivation(self):
        self.login(self.admin)
        auditor_client = self.login(self.auditor, APIClient())
        auditor_session = RefreshSession.objects.get(user=self.auditor)
        auditor_url = f"/api/users/{self.auditor.pk}"
        response = self.client.patch(f"{auditor_url}/deactivate")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data["data"]["user"]["isActive"])
        auditor_session.refresh_from_db()
        self.assertIsNotNone(auditor_session.revoked_at)

        response = self.client.patch(f"{auditor_url}/activate")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["data"]["user"]["isActive"])
        self.assertEqual(auditor_client.get(auditor_url).status_code, 401)
        self.assertEqual(auditor_client.post("/api/auth/refresh-token", {}, format="json").status_code, 401)
        self.login(self.auditor, auditor_client)
        self.assertEqual(auditor_client.get(auditor_url).status_code, 200)

    def test_email_change_rejects_duplicates_and_replaces_old_verification_state(self):
        self.login(self.admin)
        auditor_url = f"/api/users/{self.auditor.pk}"
        duplicate = self.client.put(auditor_url, {"email": self.owner.email.upper()}, format="json")
        self.assertEqual(duplicate.status_code, 400)
        self.assertEqual(duplicate.data["message"], "Email already in use")
        User.objects.filter(pk=self.auditor.pk).update(
            password_reset_token="r" * 64,
            password_reset_expires=timezone.now() + timedelta(minutes=10),
        )
        with self.captureOnCommitCallbacks(execute=True):
            changed = self.client.put(auditor_url, {"email": "NewAuditor@example.test"}, format="json")
        self.assertEqual(changed.status_code, 200)
        self.auditor.refresh_from_db()
        self.assertEqual(self.auditor.email, "newauditor@example.test")
        self.assertFalse(self.auditor.is_email_verified)
        self.assertIsNone(self.auditor.email_verified_at)
        self.assertIsNone(self.auditor.password_reset_token)
        self.assertIsNone(self.auditor.password_reset_expires)
        self.assertTrue(self.auditor.email_verification_token)
        self.assertEqual(mail.outbox[-1].to, [self.auditor.email])

    def test_session_list_and_revocation_are_current_and_scoped(self):
        self.login(self.auditor)
        current = RefreshSession.objects.get(user=self.auditor)
        other_browser = self.login(self.auditor, APIClient())
        other = RefreshSession.objects.exclude(pk=current.pk).get(user=self.auditor)
        self.login(self.admin, APIClient())
        foreign = RefreshSession.objects.get(user=self.admin)
        RefreshSession.objects.create(
            user=self.auditor, token_hash="e" * 64, expires_at=timezone.now() - timedelta(days=1)
        )
        response = self.client.post("/api/auth/refresh-token", {}, format="json")
        self.assertEqual(response.status_code, 200)

        sessions_url = "/api/users/me/sessions"
        response = self.client.get(sessions_url)
        self.assertEqual(response.status_code, 200)
        sessions = response.data["data"]["sessions"]
        self.assertCountEqual([session["id"] for session in sessions], [str(current.pk), str(other.pk)])
        self.assertTrue(all(not session["isExpired"] for session in sessions))
        detail = self.client.get(f"/api/users/{self.auditor.pk}")
        self.assertEqual(detail.data["data"]["activeDevices"], 2)

        self.assertEqual(self.client.delete(f"{sessions_url}/{foreign.pk}").status_code, 404)
        self.assertEqual(self.client.delete(f"{sessions_url}/{other.pk}").status_code, 200)
        self.assertEqual(other_browser.get(sessions_url).status_code, 401)
        self.assertEqual(self.client.get(sessions_url).status_code, 200)

        response = self.client.delete(f"{sessions_url}/{current.pk}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.cookies["accessToken"]["max-age"], 0)
        self.assertEqual(response.cookies["refreshToken"]["max-age"], 0)
        self.assertEqual(self.client.get(sessions_url).status_code, 401)
