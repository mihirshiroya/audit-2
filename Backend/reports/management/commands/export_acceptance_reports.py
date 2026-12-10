"""Phase 12 acceptance: review at least N findings through the real workflow, then export PDF, DOCX and XLSX."""

import shutil
import time
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from accounts.models import User
from audits.models import AuditEngagement
from datasets.management.commands.seed_demo import ENGAGEMENT_NAME, ORGANIZATION
from detection.models import Finding
from detection.review import decide
from reports.models import GeneratedReport
from reports.services import generate_report, report_path

OPEN = [Finding.Status.OPEN, Finding.Status.UNDER_REVIEW]


class Command(BaseCommand):
    help = "Approve the top-risk demo findings as Auditor + Risk Manager and export the report in every format."

    def add_arguments(self, parser):
        parser.add_argument("--findings", type=int, default=12, help="Review at least this many findings.")
        parser.add_argument("--out", type=Path, help="Copy the generated files into this directory.")

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("export_acceptance_reports only runs with development settings (DJANGO_DEBUG=true).")
        engagement = AuditEngagement.objects.filter(organization__slug=ORGANIZATION, name=ENGAGEMENT_NAME).first()
        if engagement is None:
            raise CommandError("Run `manage.py seed_demo` first.")
        auditor = User.objects.filter(email="auditor@audit-copilot.test").first()
        approver = User.objects.filter(email="risk-manager@audit-copilot.test").first()
        if auditor is None or approver is None:
            raise CommandError("The demo Auditor and Risk Manager accounts are missing. Run `manage.py seed_demo`.")

        reviewed = Finding.objects.filter(
            engagement=engagement, status__in=[Finding.Status.CONFIRMED_EXCEPTION, Finding.Status.ESCALATED]
        ).count()
        for finding in Finding.objects.filter(engagement=engagement, status__in=OPEN).order_by("-risk_score")[
            : max(options["findings"] - reviewed, 0)
        ]:
            comment = f"{finding.rule_code}: evidence reviewed against the mapped policy clause; exception confirmed."
            decide(finding=finding, actor=auditor, action="submit", outcome="confirmed_exception", comment=comment)
            decide(finding=finding, actor=approver, action="approve", comment="Agreed with the Auditor's conclusion.")
            reviewed += 1
        if reviewed < options["findings"]:
            raise CommandError(f"Only {reviewed} findings could be reviewed; the engagement has too few findings.")
        self.stdout.write(f"{reviewed} findings are confirmed exceptions with evidence and citations.")

        out = options.get("out")
        if out:
            out.mkdir(parents=True, exist_ok=True)
        for fmt in GeneratedReport.Format.values:
            started = time.monotonic()
            report = generate_report(engagement=engagement, actor=approver, format=fmt)
            seconds = time.monotonic() - started
            line = f"{fmt.upper():4} v{report.version}  {report.size_bytes / 1024:.0f} KB  {seconds:.2f} s"
            if out:
                target = out / f"acceptance-report.{fmt}"
                shutil.copyfile(report_path(report), target)
                line += f"  → {target}"
            self.stdout.write(line)
