from datetime import datetime
from io import StringIO
from unittest.mock import patch

import bcrypt
from django.core.cache import cache
from django.core.management import call_command
from django.core.management.base import CommandError
from rest_framework.test import APITestCase

from accounts.models import User


class LegacyImportTests(APITestCase):
    def setUp(self):
        cache.clear()
        password = b"Legacy-account-password-123"
        hashed = bcrypt.hashpw(password, bcrypt.gensalt(rounds=4)).decode()
        self.rows = [
            self.legacy_user("legacy-admin-id", "Admin@demo.test", password=hashed, role="ADMIN"),
            self.legacy_user(
                "legacy-google-id",
                "google@demo.test",
                provider="GOOGLE",
                googleId="subject-1",
                isActive=False,
            ),
        ]

    @staticmethod
    def legacy_user(user_id, email, **changes):
        timestamp = datetime(2025, 9, 28, 12)
        return {
            "id": user_id,
            "email": email,
            "password": None,
            "firstName": "Demo",
            "lastName": "Account",
            "isEmailVerified": True,
            "isActive": True,
            "role": "USER",
            "provider": "LOCAL",
            "googleId": None,
            "avatar": None,
            "lastLoginAt": None,
            "emailVerifiedAt": timestamp,
            "createdAt": timestamp,
            "updatedAt": timestamp,
            **changes,
        }

    def run_import(self, *, apply):
        output = StringIO()
        with (
            patch.dict("os.environ", {"LEGACY_DATABASE_URL": "postgresql://snapshot.invalid/legacy"}),
            patch(
                "accounts.management.commands.import_legacy_users.read_legacy_users",
                return_value=self.rows,
            ),
        ):
            call_command("import_legacy_users", apply=apply, stdout=output)
        return output.getvalue()

    def test_dry_run_import_and_legacy_password_upgrade(self):
        self.assertIn("Would import 2 users", self.run_import(apply=False))
        self.assertFalse(User.objects.exists())
        self.assertIn("Imported 2 users", self.run_import(apply=True))
        self.assertIn("Skipped 2 existing IDs", self.run_import(apply=True))
        admin = User.objects.get(pk="legacy-admin-id")
        self.assertEqual(admin.role, User.Role.ADMIN)
        self.assertFalse(admin.is_superuser)
        self.assertTrue(admin.password.startswith("bcrypt$$2"))

        response = self.client.post(
            "/api/auth/login",
            {
                "email": "ADMIN@demo.test",
                "password": "Legacy-account-password-123",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["data"]["user"]["id"], admin.pk)
        admin.refresh_from_db()
        self.assertTrue(admin.password.startswith("pbkdf2_sha256$"))

        google = User.objects.get(pk="legacy-google-id")
        self.assertFalse(google.has_usable_password())
        self.assertFalse(google.is_active)
        self.assertTrue(google.legacy_google_link)
        self.assertEqual(google.google_id, "subject-1")

    def test_conflicting_account_rolls_back_import(self):
        User.objects.create_user("google@demo.test", first_name="Existing", last_name="User")
        with self.assertRaisesMessage(CommandError, "conflicts with an existing Django account"):
            self.run_import(apply=True)
        self.assertFalse(User.objects.filter(pk="legacy-admin-id").exists())
