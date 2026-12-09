import hashlib
from datetime import date
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from accounts.models import User
from organizations.models import Organization
from policies.models import PolicyVersion
from policies.services import create_policy_version

SEED = Path(__file__).resolve().parents[2] / "seed" / "procure-to-pay-policy-v1.txt"
TITLE = "Procure-to-Pay Policy"
EXPECTED_CLAUSES = {"3.1", "3.4", "4.2", "4.5", "5.1", "6.2", "7.1"}


class Command(BaseCommand):
    help = "Load the fictional Procure-to-Pay policy (clauses 3.1, 3.4, 4.2, 4.5, 5.1, 6.2 and 7.1)."

    def add_arguments(self, parser):
        parser.add_argument("--organization", default="apex-manufacturing", help="Organization slug.")

    def handle(self, *args, **options):
        organization = Organization.objects.filter(slug=options["organization"]).first()
        if organization is None:
            raise CommandError(f"Organization {options['organization']!r} not found. Run seed_organization first.")
        raw = SEED.read_bytes()
        existing = PolicyVersion.objects.filter(
            policy__organization=organization, policy__title=TITLE, sha256=hashlib.sha256(raw).hexdigest()
        ).first()
        if existing:
            self.stdout.write(f"{TITLE} v{existing.label} is already loaded ({existing.clauses.count()} clauses).")
            return
        actor = User.objects.filter(role=User.Role.ADMIN, membership__organization=organization).first()
        version = create_policy_version(
            organization=organization,
            actor=actor,
            title=TITLE,
            label="1.0",
            effective_from=date(2025, 4, 1),
            source_name=SEED.name,
            source_type="txt",
            raw=raw,
        )
        loaded = set(version.clauses.values_list("clause_id", flat=True))
        missing = EXPECTED_CLAUSES - loaded
        if missing:
            raise CommandError(f"Seed policy is missing clauses: {', '.join(sorted(missing))}")
        self.stdout.write(self.style.SUCCESS(f"Loaded {TITLE} v1.0 with clauses {', '.join(sorted(loaded))}."))
