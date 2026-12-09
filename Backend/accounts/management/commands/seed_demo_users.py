import os

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import User


class Command(BaseCommand):
    help = "Create four verified local audit demonstration accounts."

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Demo accounts are only available in local development.")
        password = os.getenv("DEMO_PASSWORD", "")
        if len(password) < 12:
            raise CommandError("Set DEMO_PASSWORD to at least 12 characters before seeding.")

        accounts = (
            ("admin", User.Role.ADMIN),
            ("auditor", User.Role.AUDITOR),
            ("risk-manager", User.Role.RISK_MANAGER),
            ("business-owner", User.Role.BUSINESS_OWNER),
        )
        created = 0
        for name, role in accounts:
            email = f"{name}@audit-copilot.test"
            existing = User.objects.filter(email__iexact=email).first()
            if existing:
                if existing.role != role or not (existing.is_active and existing.is_email_verified):
                    raise CommandError(f"Demo address {email} is already in use by a different account.")
                continue
            User.objects.create_user(
                email,
                password,
                first_name=role.label,
                last_name="Demo",
                role=role,
                is_email_verified=True,
                email_verified_at=timezone.now(),
            )
            created += 1
        self.stdout.write(self.style.SUCCESS(f"Created {created} of 4 local demo accounts."))
