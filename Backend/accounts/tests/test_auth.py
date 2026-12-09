from urllib.parse import parse_qs, urlsplit

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.test import SimpleTestCase, override_settings
from rest_framework.test import APIClient, APITestCase

from accounts.email_addresses import normalize_legacy_email

User = get_user_model()
AUTH_ROOT = "/api/auth/"
EMAIL = "auditor@example.com"
ORIGINAL_PASSWORD = "OriginalPass123!"
NEW_PASSWORD = "ChangedPass123!"


class LegacyEmailNormalizationTests(SimpleTestCase):
    def test_provider_alias_rules_match_existing_account_addresses(self):
        addresses = (
            ("Audit.Owner+demo@Googlemail.com", "auditowner@gmail.com"),
            ("Audit..Owner+demo@gmail.com", "audit..owner@gmail.com"),
            ("Audit.Owner+demo@Hotmail.co.uk", "audit.owner@hotmail.co.uk"),
            ("Audit.Owner+demo@outlook.com.br", "audit.owner@outlook.com.br"),
            ("Audit.Owner+demo@live.fr", "audit.owner@live.fr"),
            ("Audit-Owner-demo@Yahoo.in", "audit-owner@yahoo.in"),
            ("Audit.Owner+demo@me.com", "audit.owner@me.com"),
            ("Audit.Owner+demo@ya.ru", "audit.owner+demo@yandex.ru"),
            ("Audit.Owner+demo@example.com", "audit.owner+demo@example.com"),
        )
        for address, expected in addresses:
            with self.subTest(address=address):
                self.assertEqual(normalize_legacy_email(address), expected)


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class AuthTests(APITestCase):
    def setUp(self):
        cache.clear()

    def test_registration_does_not_duplicate_an_existing_provider_alias(self):
        request = {
            "email": "Audit.Owner+demo@Googlemail.com",
            "firstName": "Asha",
            "lastName": "Patel",
            "password": ORIGINAL_PASSWORD,
        }
        registered = self.client.post(AUTH_ROOT + "register", request, format="json")
        self.assertEqual(registered.status_code, 201)
        self.assertEqual(registered.data["data"]["user"]["email"], "auditowner@gmail.com")

        duplicate = self.client.post(
            AUTH_ROOT + "register",
            {
                **request,
                "email": "auditowner@gmail.com",
            },
            format="json",
        )
        self.assertEqual(duplicate.status_code, 400)
        self.assertEqual(User.objects.count(), 1)

    def register(self):
        return self.client.post(
            AUTH_ROOT + "register",
            {
                "email": EMAIL.upper(),
                "firstName": "Asha",
                "lastName": "Patel",
                "password": ORIGINAL_PASSWORD,
                "role": "ADMIN",
            },
            format="json",
        )

    def create_account(self):
        return get_user_model().objects.create_user(
            email=EMAIL, password=ORIGINAL_PASSWORD, first_name="Asha", last_name="Patel"
        )

    def login(self, client=None, password=ORIGINAL_PASSWORD):
        client = self.client if client is None else client
        return client.post(AUTH_ROOT + "login", {"email": EMAIL, "password": password}, format="json")

    def email_token(self, page, recipient=EMAIL):
        message = mail.outbox[-1]
        self.assertEqual(message.to, [recipient])
        link = next(line for line in message.body.splitlines() if f"/{page}?" in line)
        url = urlsplit(link)
        self.assertEqual(url.path, "/" + page)
        return parse_qs(url.query)["token"][0]

    def test_registration_creates_session_and_keeps_existing_user_payload(self):
        response = self.register()
        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.data["success"])
        data = response.data["data"]
        user = get_user_model().objects.get(email=EMAIL)
        self.assertEqual(data["user"]["id"], user.pk)
        self.assertEqual(data["user"]["firstName"], "Asha")
        self.assertEqual(data["user"]["lastName"], "Patel")
        self.assertEqual(data["user"]["email"], EMAIL)
        self.assertEqual(data["user"]["role"], "USER")
        self.assertEqual(data["user"]["provider"], "LOCAL")
        self.assertFalse(data["user"]["isEmailVerified"])
        self.assertTrue(data["user"]["isActive"])
        self.assertNotIn("password", data["user"])
        self.assertNotIn("emailVerificationToken", data["user"])
        for name in ("accessToken", "refreshToken"):
            self.assertTrue(response.cookies[name]["httponly"])
            self.assertEqual(response.cookies[name].value, data["tokens"][name])

        profile = self.client.get(AUTH_ROOT + "profile")
        self.assertEqual(profile.status_code, 200)
        self.assertEqual(profile.data["data"]["activeDevices"], 1)
        self.assertEqual(len(mail.outbox), 1)
        self.assertNotEqual(user.email_verification_token, self.email_token("verify-email"))
        self.assertEqual(self.register().status_code, 400)

    def test_legacy_email_alias_preserves_account_and_sends_recovery_to_stored_address(self):
        user = get_user_model().objects.create_user(
            id="legacy-cuid",
            email="auditowner@gmail.com",
            password=ORIGINAL_PASSWORD,
            first_name="Asha",
            last_name="Patel",
        )
        alias = "Audit.Owner+demo@Googlemail.com"
        response = self.client.post(AUTH_ROOT + "login", {"email": alias, "password": ORIGINAL_PASSWORD}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["data"]["user"]["id"], user.pk)
        response = self.client.post(AUTH_ROOT + "forgot-password", {"email": alias}, format="json")
        self.assertEqual(response.status_code, 200)
        self.email_token("reset-password", recipient=user.email)

    def test_exact_email_account_takes_precedence_over_legacy_alias_match(self):
        get_user_model().objects.create_user(
            email="auditowner@gmail.com",
            password=ORIGINAL_PASSWORD,
            first_name="Asha",
            last_name="Patel",
        )
        exact = get_user_model().objects.create_user(
            email="audit.owner@gmail.com",
            password=NEW_PASSWORD,
            first_name="Anita",
            last_name="Patel",
        )
        response = self.client.post(
            AUTH_ROOT + "login", {"email": exact.email, "password": ORIGINAL_PASSWORD}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        response = self.client.post(
            AUTH_ROOT + "login", {"email": exact.email, "password": NEW_PASSWORD}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["data"]["user"]["id"], exact.pk)
        response = self.client.post(AUTH_ROOT + "forgot-password", {"email": exact.email}, format="json")
        self.assertEqual(response.status_code, 200)
        self.email_token("reset-password", recipient=exact.email)

    def test_email_confirmation_is_retryable_and_profile_email_change_reissues_it(self):
        self.assertEqual(self.register().status_code, 201)
        original_token = self.email_token("verify-email")
        anonymous = APIClient()
        for _ in range(2):
            response = anonymous.post(AUTH_ROOT + "verify-email", {"token": original_token}, format="json")
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.data["data"]["user"]["isEmailVerified"])
            self.assertNotIn("accessToken", response.cookies)

        new_email = "changed@example.com"
        response = self.client.put(AUTH_ROOT + "profile", {"email": new_email, "firstName": "Anita"}, format="json")
        self.assertEqual(response.status_code, 200)
        user = response.data["data"]["user"]
        self.assertEqual(user["firstName"], "Anita")
        self.assertEqual(user["email"], new_email)
        self.assertIsNone(user["emailVerifiedAt"])
        self.assertFalse(user["isEmailVerified"])
        changed_email_token = self.email_token("verify-email", recipient=new_email)

        response = self.client.post(AUTH_ROOT + "resend-verification", {}, format="json")
        self.assertEqual(response.status_code, 200)
        resent_token = self.email_token("verify-email", recipient=new_email)
        for outdated_token in (original_token, changed_email_token):
            response = anonymous.post(AUTH_ROOT + "verify-email", {"token": outdated_token}, format="json")
            self.assertEqual(response.status_code, 400)
        response = anonymous.post(AUTH_ROOT + "verify-email", {"token": resent_token}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["data"]["user"]["isEmailVerified"])

    def test_csrf_rejects_unsafe_requests_without_header_and_accepts_valid_token(self):
        self.create_account()
        browser = APIClient(enforce_csrf_checks=True)
        rejected = self.login(browser)
        self.assertEqual(rejected.status_code, 403)
        self.assertFalse(rejected.json()["success"])

        csrf = browser.get(AUTH_ROOT + "csrf")
        self.assertEqual(csrf.status_code, 200)
        header = {"HTTP_X_CSRFTOKEN": csrf.json()["data"]["csrfToken"]}
        response = browser.post(
            AUTH_ROOT + "login",
            {"email": EMAIL, "password": ORIGINAL_PASSWORD},
            format="json",
            **header,
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(browser.post(AUTH_ROOT + "refresh-token", {}).status_code, 403)
        self.assertEqual(browser.post(AUTH_ROOT + "refresh-token", {}, **header).status_code, 200)

    def test_refresh_rotates_token_and_logout_revokes_access(self):
        self.create_account()
        login = self.login()
        self.assertEqual(login.status_code, 200)
        old_tokens = login.data["data"]["tokens"]
        rotated = self.client.post(AUTH_ROOT + "refresh-token", {}, format="json")
        self.assertEqual(rotated.status_code, 200)
        new_tokens = rotated.data["data"]["tokens"]
        self.assertNotEqual(old_tokens["refreshToken"], new_tokens["refreshToken"])

        other = APIClient()
        replay = other.post(AUTH_ROOT + "refresh-token", {"refreshToken": old_tokens["refreshToken"]}, format="json")
        self.assertEqual(replay.status_code, 401)
        other.credentials(HTTP_AUTHORIZATION=f"Bearer {new_tokens['accessToken']}")
        self.assertEqual(other.get(AUTH_ROOT + "profile").status_code, 200)

        logout = self.client.post(AUTH_ROOT + "logout", {}, format="json")
        self.assertEqual(logout.status_code, 200)
        self.assertEqual(logout.cookies["accessToken"].value, "")
        self.assertEqual(other.get(AUTH_ROOT + "profile").status_code, 401)

    def test_logout_all_revokes_both_sessions(self):
        self.create_account()
        other = APIClient()
        self.assertEqual(self.login().status_code, 200)
        self.assertEqual(self.login(other).status_code, 200)
        response = self.client.post(AUTH_ROOT + "logout-all", {}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(other.get(AUTH_ROOT + "profile").status_code, 401)
        self.assertEqual(other.post(AUTH_ROOT + "refresh-token", {}).status_code, 401)

    def test_password_reset_is_single_use_and_revokes_prior_sessions(self):
        user = self.create_account()
        self.assertEqual(self.login().status_code, 200)
        response = self.client.post(AUTH_ROOT + "forgot-password", {"email": EMAIL}, format="json")
        self.assertEqual(response.status_code, 200)
        token = self.email_token("reset-password")
        user.refresh_from_db()
        self.assertNotEqual(user.password_reset_token, token)

        payload = {"token": token, "password": NEW_PASSWORD}
        response = APIClient().post(AUTH_ROOT + "reset-password", payload, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(APIClient().post(AUTH_ROOT + "reset-password", payload).status_code, 400)
        self.assertEqual(self.client.get(AUTH_ROOT + "profile").status_code, 401)
        self.assertEqual(self.login(password=ORIGINAL_PASSWORD).status_code, 400)
        self.assertEqual(self.login(password=NEW_PASSWORD).status_code, 200)

    def test_change_password_preserves_current_session_and_revokes_other_sessions(self):
        self.create_account()
        other = APIClient()
        self.assertEqual(self.login().status_code, 200)
        self.assertEqual(self.login(other).status_code, 200)
        response = self.client.post(
            AUTH_ROOT + "change-password",
            {"currentPassword": ORIGINAL_PASSWORD, "newPassword": NEW_PASSWORD},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        profile = self.client.get(AUTH_ROOT + "profile")
        self.assertEqual(profile.status_code, 200)
        self.assertEqual(profile.data["data"]["activeDevices"], 1)
        self.assertEqual(other.get(AUTH_ROOT + "profile").status_code, 401)
        self.assertEqual(self.login(other, password=NEW_PASSWORD).status_code, 200)
