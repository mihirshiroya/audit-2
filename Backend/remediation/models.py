"""Corrective actions and the evidence owners submit to close them (PRD §FR7)."""

from uuid import uuid4

from django.conf import settings
from django.db import models
from django.utils import timezone

from organizations.models import Organization


class CorrectiveAction(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        IN_PROGRESS = "in_progress", "In progress"
        SUBMITTED = "submitted", "Evidence submitted"
        CLOSED = "closed", "Closed"

    class Priority(models.TextChoices):
        HIGH = "high", "High"
        MEDIUM = "medium", "Medium"
        LOW = "low", "Low"

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="corrective_actions")
    number = models.PositiveIntegerField()
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    finding = models.ForeignKey(
        "detection.Finding", on_delete=models.PROTECT, null=True, blank=True, related_name="corrective_actions"
    )
    case = models.ForeignKey(
        "cases.Case", on_delete=models.PROTECT, null=True, blank=True, related_name="corrective_actions"
    )
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    priority = models.CharField(max_length=8, choices=Priority.choices, default=Priority.MEDIUM)
    due_date = models.DateField()
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.OPEN)
    closure_note = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    created_at = models.DateTimeField(default=timezone.now, editable=False)
    updated_at = models.DateTimeField(auto_now=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    class Meta:
        ordering = ["due_date", "-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "number"], name="remediation_action_number_unique")
        ]
        indexes = [
            models.Index(fields=["organization", "status", "due_date"], name="remediation_status_due_idx"),
            models.Index(fields=["organization", "owner"], name="remediation_owner_idx"),
        ]

    def __str__(self):
        return f"{self.reference} {self.title}"

    @property
    def reference(self):
        return f"CA-{self.number:04d}"

    def is_overdue(self, today=None) -> bool:
        return self.status != self.Status.CLOSED and self.due_date < (today or timezone.localdate())


class RemediationEvidence(models.Model):
    """One submission or review step. Append-only, so the closure trail stays intact."""

    class Kind(models.TextChoices):
        SUBMISSION = "submission", "Evidence submitted"
        RETURNED = "returned", "Returned for more evidence"
        CLOSED = "closed", "Accepted and closed"
        STARTED = "started", "Work started"

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    action = models.ForeignKey(CorrectiveAction, on_delete=models.PROTECT, related_name="evidence")
    kind = models.CharField(max_length=16, choices=Kind.choices, default=Kind.SUBMISSION)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    author_name = models.CharField(max_length=300)
    note = models.TextField(blank=True)
    original_name = models.CharField(max_length=200, blank=True)
    stored_path = models.CharField(max_length=300, blank=True)
    content_type = models.CharField(max_length=120, blank=True)
    size_bytes = models.PositiveIntegerField(default=0)
    sha256 = models.CharField(max_length=64, blank=True)
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ["action", "created_at"]

    def __str__(self):
        return f"{self.action.reference}: {self.kind}"
