"""Investigation cases (PRD §FR6): assignment, comments, an append-only activity feed and evidence files."""

from uuid import uuid4

from django.conf import settings
from django.db import models
from django.utils import timezone

from organizations.models import Organization


class Case(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        UNDER_REVIEW = "under_review", "Under review"
        EVIDENCE_REQUESTED = "evidence_requested", "Evidence requested"
        CONFIRMED_EXCEPTION = "confirmed_exception", "Confirmed exception"
        FALSE_POSITIVE = "false_positive", "False positive"
        ESCALATED = "escalated", "Escalated"
        CLOSED = "closed", "Closed"

    class Priority(models.TextChoices):
        HIGH = "high", "High"
        MEDIUM = "medium", "Medium"
        LOW = "low", "Low"

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="cases")
    number = models.PositiveIntegerField()
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.OPEN)
    priority = models.CharField(max_length=8, choices=Priority.choices, default=Priority.MEDIUM)
    findings = models.ManyToManyField("detection.Finding", blank=True, related_name="cases")
    assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    created_at = models.DateTimeField(default=timezone.now, editable=False)
    updated_at = models.DateTimeField(auto_now=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["organization", "number"], name="cases_case_number_unique")]
        indexes = [
            models.Index(fields=["organization", "status", "-created_at"], name="cases_case_status_idx"),
            models.Index(fields=["organization", "assignee"], name="cases_case_assignee_idx"),
        ]

    def __str__(self):
        return f"CASE-{self.number:04d} {self.title}"

    @property
    def reference(self):
        return f"CASE-{self.number:04d}"


class CaseComment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    case = models.ForeignKey(Case, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    author_name = models.CharField(max_length=300)
    body = models.TextField()
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ["case", "created_at"]

    def __str__(self):
        return f"{self.case.reference} comment by {self.author_name}"


class ImmutableActivityError(Exception):
    pass


class CaseActivityQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ImmutableActivityError("Case activity is append-only.")

    def delete(self):
        raise ImmutableActivityError("Case activity is append-only.")


class CaseActivity(models.Model):
    class Kind(models.TextChoices):
        CREATED = "created", "Created"
        STATUS = "status", "Status changed"
        ASSIGNED = "assigned", "Assigned"
        UPDATED = "updated", "Updated"
        COMMENT = "comment", "Commented"
        ATTACHMENT = "attachment", "Attached evidence"
        FINDING = "finding", "Linked finding"

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    case = models.ForeignKey(Case, on_delete=models.PROTECT, related_name="activity")
    kind = models.CharField(max_length=16, choices=Kind.choices)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    actor_name = models.CharField(max_length=300)
    message = models.CharField(max_length=500)
    data = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    objects = CaseActivityQuerySet.as_manager()

    class Meta:
        ordering = ["case", "created_at"]
        indexes = [models.Index(fields=["case", "created_at"], name="cases_activity_idx")]

    def __str__(self):
        return f"{self.case.reference}: {self.kind}"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ImmutableActivityError("Case activity is append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableActivityError("Case activity is append-only.")


class CaseAttachment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    case = models.ForeignKey(Case, on_delete=models.PROTECT, related_name="attachments")
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    original_name = models.CharField(max_length=200)
    stored_path = models.CharField(max_length=300)
    content_type = models.CharField(max_length=120)
    size_bytes = models.PositiveIntegerField()
    sha256 = models.CharField(max_length=64)
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ["case", "created_at"]

    def __str__(self):
        return self.original_name
