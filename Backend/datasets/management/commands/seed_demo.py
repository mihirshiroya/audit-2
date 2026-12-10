"""One command for a ready-to-demo workspace: accounts, organization, policy, the 500-row fixture and one run."""

from datetime import date
from pathlib import Path

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError

from accounts.models import User
from audits.models import AuditEngagement
from audits.services import create_engagement
from controls.services import seed_controls
from datasets.models import Dataset, DatasetVersion
from datasets.services import create_upload, validate_version
from detection.models import AuditRun, Finding
from detection.services import create_run, execute_run
from ml.models import RiskModel
from ml.training import train
from organizations.models import Department, Organization

FIXTURE = Path(settings.BASE_DIR).parent / "data" / "fixtures" / "p2p-500"
ORGANIZATION = "apex-manufacturing"
DATASET_NAME = "Demo P2P ledger (500-row fixture)"
ENGAGEMENT_NAME = "FY2025-26 Procure-to-pay review (demo)"


class Command(BaseCommand):
    help = "Seed demo users, Apex Manufacturing, the P2P policy and the 500-row dataset, then run detection once."

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("The demo workspace is only available in local development.")
        call_command("seed_demo_users", stdout=self.stdout)
        call_command("seed_organization", stdout=self.stdout)
        call_command("seed_policies", stdout=self.stdout)

        organization = Organization.objects.get(slug=ORGANIZATION)
        seed_controls(organization)
        auditor = User.objects.get(email__iexact="auditor@audit-copilot.test")

        if not RiskModel.objects.exists():
            model = train()
            self.stdout.write(f"Trained {model.label} for ML risk scoring.")
        version = self._dataset(organization, auditor)
        engagement = AuditEngagement.objects.filter(organization=organization, name=ENGAGEMENT_NAME).first()
        if engagement is None:
            engagement = create_engagement(
                organization=organization,
                actor=auditor,
                data={
                    "name": ENGAGEMENT_NAME,
                    "department": Department.objects.get(organization=organization, code="PROC"),
                    "process": "Procure to pay",
                    "period_start": date(2025, 4, 1),
                    "period_end": date(2026, 3, 31),
                    "objectives": "Demo engagement over the synthetic 500-row ledger.",
                    "auditors": [auditor],
                },
            )
            self.stdout.write(f"Created engagement {ENGAGEMENT_NAME}.")

        run = AuditRun.objects.filter(engagement=engagement, status=AuditRun.Status.COMPLETED).first()
        if run is None:
            run = execute_run(create_run(engagement=engagement, dataset_version=version, actor=auditor))
            if run.status != AuditRun.Status.COMPLETED:
                raise CommandError(f"Detection run {run.number} ended as {run.status}: {run.error}")
        self.stdout.write(
            self.style.SUCCESS(
                f"Demo ready: run {run.number} on {version} raised "
                f"{Finding.objects.filter(last_run=run).count()} findings."
            )
        )

    def _dataset(self, organization, actor) -> DatasetVersion:
        loaded = DatasetVersion.objects.filter(
            dataset__organization=organization, dataset__name=DATASET_NAME, status=DatasetVersion.Status.LOADED
        ).first()
        if loaded:
            self.stdout.write(f"{DATASET_NAME} is already loaded.")
            return loaded
        files = [
            SimpleUploadedFile(path.name, path.read_bytes(), content_type="text/csv")
            for path in sorted(FIXTURE.glob("*.csv"))
        ]
        dataset = Dataset.objects.filter(organization=organization, name=DATASET_NAME).first()
        version = create_upload(
            organization=organization,
            actor=actor,
            name=DATASET_NAME,
            source_system=Dataset.SourceSystem.GENERIC,
            files=files,
            dataset=dataset,
        )
        validate_version(version=version, actor=actor)
        version.refresh_from_db()
        if version.status != DatasetVersion.Status.LOADED:
            raise CommandError(f"The fixture did not load: {version.status}")
        self.stdout.write(f"Loaded {DATASET_NAME}.")
        return version
