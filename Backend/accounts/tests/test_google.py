from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from django.test import override_settings
from rest_framework.test import APITestCase

from accounts.models import User


@override_settings(
    GOOGLE_CLIENT_ID="audit-copilot.apps.googleusercontent.com",
    GOOGLE_CLIENT_SECRET="test-only-secret",
)
class GoogleOAuthTests(APITestCase):
    def setUp(self):
        self.claims = {
            "sub": "246810",
            "email": "auditor.example@gmail.com",
            "email_verified": True,
            "given_name": "Asha",
            "family_name": "Rao",
        }

    @override_settings(GOOGLE_CLIENT_ID="", GOOGLE_CLIENT_SECRET="")
    def test_unconfigured_provider_returns_to_popup_with_error(self):
        response = self.client.get("/api/auth/google", {"flow": "test-popup"})
        self.assertEqual(response.status_code, 302)
        query = parse_qs(urlsplit(response["Location"]).query)
        self.assertEqual(query["flow"], ["test-popup"])
        self.assertIn("error", query)

    @patch("accounts.google_views._exchange_code")
    def test_callback_checks_state_before_exchange(self, exchange):
        self.client.get("/api/auth/google", {"flow": "test-popup"})
        response = self.client.get("/api/auth/google/callback", {"state": "wrong", "code": "unused"})
        self.assertEqual(response.status_code, 302)
        query = parse_qs(urlsplit(response["Location"]).query)
        self.assertEqual(query["flow"], ["test-popup"])
        self.assertIn("error", query)
        exchange.assert_not_called()

    @patch("accounts.google_views._exchange_code")
    def test_verified_popup_creates_session_for_google_subject(self, exchange):
        exchange.return_value = self.claims
        start = self.client.get("/api/auth/google", {"flow": "test-popup"})
        state = parse_qs(urlsplit(start["Location"]).query)["state"][0]
        response = self.client.get("/api/auth/google/callback", {"state": state, "code": "fixture"})

        self.assertEqual(response.status_code, 302)
        self.assertNotIn("error", parse_qs(urlsplit(response["Location"]).query))
        self.assertIn("accessToken", response.cookies)
        self.assertIn("refreshToken", response.cookies)
        user = User.objects.get(google_id=self.claims["sub"])
        self.assertEqual(user.provider, User.Provider.GOOGLE)
        self.assertFalse(user.has_usable_password())

    @patch("accounts.google_views.id_token.verify_oauth2_token")
    def test_verified_credential_uses_server_claims(self, verify):
        verify.return_value = self.claims
        response = self.client.post(
            "/api/auth/google/register-login",
            {
                "googleToken": "fixture",
                "googleId": "client-value",
                "email": "client@example.com",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["data"]["user"]["email"], self.claims["email"])
        self.assertEqual(verify.call_args.args[2], "audit-copilot.apps.googleusercontent.com")
        self.assertFalse(User.objects.filter(google_id="client-value").exists())

    @patch("accounts.google_views.id_token.verify_oauth2_token")
    def test_unverified_existing_account_requires_explicit_link(self, verify):
        verify.return_value = self.claims
        user = User.objects.create_user(email=self.claims["email"], password="TestPassword!5")
        response = self.client.post("/api/auth/google/register-login", {"googleToken": "fixture"}, format="json")

        self.assertEqual(response.status_code, 400)
        user.refresh_from_db()
        self.assertIsNone(user.google_id)

    @patch("accounts.google_views.id_token.verify_oauth2_token")
    def test_imported_google_link_requires_matching_verified_email(self, verify):
        user = User.objects.create_user(
            email="auditorexample@gmail.com",
            google_id=self.claims["sub"],
            legacy_google_link=True,
        )
        verify.return_value = {**self.claims, "email": "other@example.com"}
        data = {"googleToken": "fixture"}

        denied = self.client.post("/api/auth/google/register-login", data, format="json")
        self.assertEqual(denied.status_code, 400)
        user.refresh_from_db()
        self.assertTrue(user.legacy_google_link)

        verify.return_value = self.claims
        confirmed = self.client.post("/api/auth/google/register-login", data, format="json")
        self.assertEqual(confirmed.status_code, 200)
        user.refresh_from_db()
        self.assertFalse(user.legacy_google_link)

    def test_link_requires_google_credential_and_unlink_preserves_access(self):
        user = User.objects.create_user(email=self.claims["email"], password="TestPassword!5")
        login = self.client.post(
            "/api/auth/login",
            {
                "email": user.email,
                "password": "TestPassword!5",
            },
            format="json",
        )
        self.assertEqual(login.status_code, 200)
        response = self.client.post(
            "/api/auth/google/link",
            {
                "googleId": self.claims["sub"],
                "googleEmail": self.claims["email"],
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        user.refresh_from_db()
        self.assertIsNone(user.google_id)

        with patch("accounts.google_views.id_token.verify_oauth2_token", return_value=self.claims):
            response = self.client.post("/api/auth/google/link", {"googleToken": "fixture"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(self.client.get("/api/auth/google/status").data["data"]["isLinked"])

        response = self.client.delete("/api/auth/google/unlink")
        self.assertEqual(response.status_code, 200)
        user.refresh_from_db()
        self.assertIsNone(user.google_id)
        self.assertTrue(user.has_usable_password())
