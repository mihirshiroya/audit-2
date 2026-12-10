"""Versioned, immutable report files (PRD §FR7, §15 report tampering)."""

from uuid import uuid4

from django.conf import settings
from django.db import models
from django.utils import timezone

from organizations.models import Organization


class GeneratedReport(models.Model):
    class Format(models.TextChoices):
        PDF = "pdf", "PDF"
        DOCX = "docx", "Word document"
        XLSX = "xlsx", "Excel finding register"

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="reports")
    engagement = models.ForeignKey("audits.AuditEngagement", on_delete=models.PROTECT, related_name="reports")
    run = models.ForeignKey("detection.AuditRun", on_delete=models.PROTECT, related_name="reports")
    version = models.PositiveIntegerField()
    title = models.CharField(max_length=300)
    format = models.CharField(max_length=8, choices=Format.choices, default=Format.PDF)
    stored_path = models.CharField(max_length=500)
    sha256 = models.CharField(max_length=64)
    size_bytes = models.PositiveIntegerField()
    page_count = models.PositiveIntegerField()
    generation_ms = models.PositiveIntegerField()
    # Headline figures, so the list can show them without opening the file.
    summary = models.JSONField(default=dict)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["engagement", "version"], name="reports_engagement_version_unique"),
        ]
        indexes = [models.Index(fields=["organization", "-created_at"], name="reports_org_time_idx")]

    def __str__(self):
        return f"{self.title} v{self.version}"


class ReportJob(models.Model):
    """A report request queued on Celery. Poll GET /reports/jobs/{id}; `report` is set once it completes."""

    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        RUNNING = "running", "Running"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    engagement = models.ForeignKey("audits.AuditEngagement", on_delete=models.PROTECT, related_name="+")
    format = models.CharField(max_length=8, choices=GeneratedReport.Format.choices)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.QUEUED)
    report = models.ForeignKey(GeneratedReport, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    error = models.CharField(max_length=300, blank=True)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    created_at = models.DateTimeField(default=timezone.now, editable=False)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.format} report job {self.status}"
