"""Scheduled monitoring checks (PRD §FR8) and the in-app notifications they raise."""

from uuid import uuid4

from django.conf import settings
from django.db import models
from django.utils import timezone

from organizations.models import Organization


class CheckRun(models.Model):
    """One execution of a scheduled check for one organization and period.

    The unique (organization, check, period) key is the idempotency key: Beat retries, a second Beat process or a
    manual trigger in the same period find the completed row and do nothing.
    """

    class Status(models.TextChoices):
        RUNNING = "running", "Running"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    check_code = models.CharField(max_length=40)
    period = models.CharField(max_length=16)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.RUNNING)
    attempts = models.PositiveSmallIntegerField(default=1)
    result = models.JSONField(default=dict, blank=True)
    error = models.CharField(max_length=300, blank=True)
    started_at = models.DateTimeField(default=timezone.now)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-started_at"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "check_code", "period"], name="monitoring_check_once"),
        ]

    def __str__(self):
        return f"{self.check_code} {self.period} ({self.status})"

    @property
    def idempotency_key(self):
        return f"{self.check_code}:{self.organization_id}:{self.period}"


class Notification(models.Model):
    class Level(models.TextChoices):
        INFO = "info", "Info"
        WARNING = "warning", "Warning"
        CRITICAL = "critical", "Critical"

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    kind = models.CharField(max_length=40)
    level = models.CharField(max_length=10, choices=Level.choices, default=Level.INFO)
    title = models.CharField(max_length=200)
    body = models.TextField(blank=True)
    link = models.CharField(max_length=300, blank=True)
    check_run = models.ForeignKey(CheckRun, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    # Stops the same event from notifying the same person twice (e.g. one overdue action per day).
    dedupe_key = models.CharField(max_length=200)
    created_at = models.DateTimeField(default=timezone.now, editable=False)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["recipient", "dedupe_key"], name="monitoring_notification_once"),
        ]
        indexes = [models.Index(fields=["recipient", "read_at", "-created_at"], name="monitoring_inbox_idx")]

    def __str__(self):
        return f"{self.kind} for {self.recipient_id}"
