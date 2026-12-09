from uuid import uuid4

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.utils import timezone

from organizations.models import Department, Organization


class AuditEngagement(models.Model):
    class Status(models.TextChoices):
        PLANNING = "planning", "Planning"
        DATA_COLLECTION = "data_collection", "Data collection"
        ANALYSIS = "analysis", "Analysis"
        INVESTIGATION = "investigation", "Investigation"
        MANAGEMENT_REVIEW = "management_review", "Management review"
        REMEDIATION = "remediation", "Remediation"
        REPORTING = "reporting", "Reporting"

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="engagements")
    name = models.CharField(max_length=200)
    department = models.ForeignKey(Department, on_delete=models.PROTECT, related_name="engagements")
    process = models.CharField(max_length=120)
    period_start = models.DateField()
    period_end = models.DateField()
    objectives = models.TextField(blank=True)
    auditors = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="audit_engagements")
    # Version labels until Phase 7 adds PolicyVersion; then this becomes a relation.
    policy_versions = models.JSONField(default=list, blank=True)
    status = models.CharField(max_length=32, choices=Status.choices, default=Status.PLANNING)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    created_at = models.DateTimeField(default=timezone.now, editable=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["organization", "status"], name="audits_eng_org_status_idx"),
            models.Index(fields=["organization", "-created_at"], name="audits_eng_org_created_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(period_end__gte=F("period_start")), name="audits_engagement_period_order"
            ),
        ]

    def __str__(self):
        return self.name


class ImmutableAuditEventError(Exception):
    pass


class AuditEventQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ImmutableAuditEventError("Audit events are append-only.")

    def delete(self):
        raise ImmutableAuditEventError("Audit events are append-only.")


class AuditEvent(models.Model):
    """Append-only record of a state change. A database trigger also rejects UPDATE and DELETE."""

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="audit_events")
    # The actor is a snapshot, so the record survives the account being deleted.
    actor_id = models.CharField(max_length=64, blank=True)
    actor_email = models.EmailField(blank=True)
    actor_name = models.CharField(max_length=300, blank=True)
    action = models.CharField(max_length=64)
    entity_type = models.CharField(max_length=64)
    entity_id = models.CharField(max_length=64)
    entity_label = models.CharField(max_length=200, blank=True)
    before = models.JSONField(null=True, blank=True)
    after = models.JSONField(null=True, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    objects = AuditEventQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["organization", "entity_type", "entity_id", "created_at"], name="audits_event_entity_idx"
            ),
            models.Index(fields=["organization", "-created_at"], name="audits_event_org_time_idx"),
        ]

    def __str__(self):
        return f"{self.action} {self.entity_type}:{self.entity_id}"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ImmutableAuditEventError("Audit events are append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableAuditEventError("Audit events are append-only.")
