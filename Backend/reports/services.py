"""Render an engagement report to PDF and store it as a new immutable version."""

import hashlib
import time
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.db.models import Max
from django.template.loader import render_to_string
from django.utils import timezone

from audits.events import record_event
from audits.models import AuditEngagement
from datasets.services import LOCAL_TZ
from detection.models import AuditRun

from .builder import build_context
from .models import GeneratedReport
from .office import render_docx, render_xlsx


class ReportError(Exception):
    pass


def latest_completed_run(engagement):
    return (
        AuditRun.objects.filter(engagement=engagement, status=AuditRun.Status.COMPLETED)
        .select_related("dataset_version__dataset")
        .order_by("-number")
        .first()
    )


def report_path(report: GeneratedReport) -> Path:
    return Path(settings.PRIVATE_UPLOAD_ROOT) / report.stored_path


def render_pdf(html: str) -> tuple[bytes, int]:
    # Imported lazily so the rest of the API starts even where Pango is missing.
    from weasyprint import HTML

    document = HTML(string=html, base_url=None).render()
    return document.write_pdf(), len(document.pages)


def generate_report(*, engagement: AuditEngagement, actor, format=GeneratedReport.Format.PDF) -> GeneratedReport:
    run = latest_completed_run(engagement)
    if run is None:
        raise ReportError("Run detection on this engagement before generating a report.")
    started = time.monotonic()

    with transaction.atomic():
        # Serialize version numbering per engagement.
        engagement = (
            AuditEngagement.objects.select_for_update()
            .select_related("organization", "department")
            .get(pk=engagement.pk)
        )
        version = (GeneratedReport.objects.filter(engagement=engagement).aggregate(m=Max("version"))["m"] or 0) + 1
        context = build_context(engagement, run)
        title = f"{engagement.name} — {'finding register' if format == GeneratedReport.Format.XLSX else 'audit report'}"
        context.update(
            title=title,
            version=version,
            generated_at=timezone.now(),
            prepared_by=f"{actor.first_name} {actor.last_name}".strip() or actor.email,
        )
        pages = 0
        if format == GeneratedReport.Format.DOCX:
            content = render_docx(context)
        elif format == GeneratedReport.Format.XLSX:
            content = render_xlsx(context)
        elif format == GeneratedReport.Format.PDF:
            with timezone.override(LOCAL_TZ):
                html = render_to_string("reports/audit_report.html", context)
            content, pages = render_pdf(html)
        else:
            raise ReportError("Unsupported report format.")

        report = GeneratedReport(
            organization=engagement.organization,
            engagement=engagement,
            run=run,
            version=version,
            title=title[:300],
            format=format,
            stored_path="",
            sha256=hashlib.sha256(content).hexdigest(),
            size_bytes=len(content),
            page_count=pages,
            generation_ms=0,
            summary={
                "findings": context["findings_total"],
                "approvedExceptions": context["approved_exception_count"],
                "falsePositives": len(context["false_positives"]),
                "pending": context["pending_count"],
                "potentialExposure": context["potential_exposure"],
                "approvedExposure": context["approved_exposure"],
                "runNumber": run.number,
                "datasetVersion": str(run.dataset_version),
            },
            created_by=actor,
        )
        relative = Path(str(engagement.organization_id)) / "reports" / f"{report.pk}.{format}"
        target = Path(settings.PRIVATE_UPLOAD_ROOT) / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        report.stored_path = str(relative)
        report.generation_ms = round((time.monotonic() - started) * 1000)
        report.save()

        record_event(
            organization=engagement.organization,
            actor=actor,
            action="report.generated",
            entity_type="report",
            entity_id=report.pk,
            entity_label=f"{title} v{version}",
            before={},
            after={"version": version, "format": format, "sha256": report.sha256, "pages": pages},
            metadata={"engagementId": str(engagement.pk), "runId": str(run.pk), **report.summary},
        )
    return report
