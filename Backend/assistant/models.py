"""Assistant conversations and the step-by-step trace of each agent run (PRD §11)."""

from uuid import uuid4

from django.conf import settings
from django.db import models
from django.utils import timezone

from ai.models import AIStatus
from organizations.models import Organization


class AgentRun(models.Model):
    class Status(models.TextChoices):
        RUNNING = "running", "Running"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    workflow = models.CharField(max_length=40, default="assistant_chat")
    question = models.TextField()
    finding = models.ForeignKey("detection.Finding", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.RUNNING)
    ai_status = models.CharField(max_length=16, choices=AIStatus.choices, default=AIStatus.DISABLED)
    model = models.CharField(max_length=80, blank=True)
    answer = models.TextField(blank=True)
    # [{"id": "S1", "kind": "data"|"policy", "label": ..., ...}] — only sources the answer actually cites.
    citations = models.JSONField(default=list, blank=True)
    # [{"code": "quote_mismatch", "message": ...}] — why a person should check this answer before relying on it.
    review_reasons = models.JSONField(default=list, blank=True)
    error = models.CharField(max_length=300, blank=True)
    latency_ms = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(default=timezone.now, editable=False)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["organization", "user", "-created_at"], name="assistant_run_user_idx")]

    def __str__(self):
        return f"{self.workflow} {self.status} ({self.pk})"


class AgentStep(models.Model):
    class Status(models.TextChoices):
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"
        SKIPPED = "skipped", "Skipped"

    run = models.ForeignKey(AgentRun, on_delete=models.CASCADE, related_name="steps")
    position = models.PositiveSmallIntegerField()
    node = models.CharField(max_length=40)
    tool = models.CharField(max_length=60, blank=True)
    arguments = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices)
    # A short, masked summary of what the step produced (row counts, source IDs), never full tool payloads.
    output = models.JSONField(default=dict, blank=True)
    error = models.CharField(max_length=300, blank=True)
    duration_ms = models.PositiveIntegerField(default=0)
    started_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["run", "position"]
        constraints = [models.UniqueConstraint(fields=["run", "position"], name="assistant_step_position_unique")]

    def __str__(self):
        return f"{self.node}{f':{self.tool}' if self.tool else ''} {self.status}"
