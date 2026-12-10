import json

from django.core.management.base import BaseCommand

from monitoring.checks import CHECKS
from monitoring.tasks import run_scheduled_check


class Command(BaseCommand):
    help = "Run a scheduled monitoring check now (same idempotency key as Celery Beat: one run per period)."

    def add_arguments(self, parser):
        parser.add_argument("check", choices=sorted([*CHECKS, "all"]))
        parser.add_argument("--organization", help="Organization ID (default: every organization)")

    def handle(self, *args, check, organization=None, **options):
        codes = sorted(CHECKS) if check == "all" else [check]
        for code in codes:
            outcome = run_scheduled_check(code, organization)
            self.stdout.write(f"{code}: {json.dumps(outcome)}")
