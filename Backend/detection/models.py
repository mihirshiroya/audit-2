"""Detection rules, audit runs and the findings they produce (PRD §FR3, §8 Detection/Findings)."""

from uuid import uuid4

from django.conf import settings
from django.db import models
from django.utils import timezone

from organizations.models import Department, Organization

AMOUNT = {"max_digits": 15, "decimal_places": 2}


class Severity(models.TextChoices):
    HIGH = "high", "High"
    MEDIUM = "medium", "Medium"
    LOW = "low", "Low"


class DetectionRule(models.Model):
    """One immutable version of a rule. Editing the YAML creates a new version on the next sync."""

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    code = models.CharField(max_length=16)
    version = models.PositiveIntegerField()
    name = models.CharField(max_length=200)
    category = models.CharField(max_length=40)
    description = models.TextField(blank=True)
    severity = models.CharField(max_length=8, choices=Severity.choices)
    enabled = models.BooleanField(default=True)
    thresholds = models.JSONField(default=dict, blank=True)
    conditions = models.JSONField(default=list, blank=True)
    policy_clause = models.CharField(max_length=20, blank=True)
    control_id = models.CharField(max_length=20, blank=True)
    requires_human_review = models.BooleanField(default=True)
    source_sha256 = models.CharField(max_length=64)
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ["code", "-version"]
        constraints = [
            models.UniqueConstraint(fields=["code", "version"], name="detection_rule_code_version_unique"),
        ]

    def __str__(self):
        return f"{self.code} v{self.version}"


class AuditRun(models.Model):
    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        RUNNING = "running", "Running"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="audit_runs")
    engagement = models.ForeignKey("audits.AuditEngagement", on_delete=models.PROTECT, related_name="runs")
    dataset_version = models.ForeignKey("datasets.DatasetVersion", on_delete=models.PROTECT, related_name="runs")
    number = models.PositiveIntegerField()
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.QUEUED)
    progress = models.PositiveSmallIntegerField(default=0)
    # Exact versions used, so a run can be reproduced: {"R-001": 1, ...}, plus the model/scoring version.
    rule_versions = models.JSONField(default=dict, blank=True)
    model_version = models.CharField(max_length=40, default="rules-v1")
    summary = models.JSONField(default=dict, blank=True)
    error = models.TextField(blank=True)
    started_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    created_at = models.DateTimeField(default=timezone.now, editable=False)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["engagement", "number"], name="detection_run_number_unique"),
        ]
        indexes = [models.Index(fields=["organization", "engagement", "-created_at"], name="detection_run_eng_idx")]

    def __str__(self):
        return f"Run {self.number} of {self.engagement_id}"


class RuleExecution(models.Model):
    class Status(models.TextChoices):
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"
        SKIPPED = "skipped", "Skipped"

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    run = models.ForeignKey(AuditRun, on_delete=models.CASCADE, related_name="executions")
    rule = models.ForeignKey(DetectionRule, on_delete=models.PROTECT, related_name="executions")
    status = models.CharField(max_length=16, choices=Status.choices)
    hits = models.PositiveIntegerField(default=0)
    new_findings = models.PositiveIntegerField(default=0)
    duration_ms = models.PositiveIntegerField(default=0)
    error = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ["run", "rule__code"]
        constraints = [models.UniqueConstraint(fields=["run", "rule"], name="detection_execution_unique")]

    def __str__(self):
        return f"{self.rule} in {self.run_id}"


class Finding(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        UNDER_REVIEW = "under_review", "Under review"
        SUBMITTED = "submitted", "Awaiting approval"
        EVIDENCE_REQUESTED = "evidence_requested", "Evidence requested"
        CONFIRMED_EXCEPTION = "confirmed_exception", "Confirmed exception"
        FALSE_POSITIVE = "false_positive", "False positive"
        ESCALATED = "escalated", "Escalated"
        CLOSED = "closed", "Closed"

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="findings")
    engagement = models.ForeignKey("audits.AuditEngagement", on_delete=models.PROTECT, related_name="findings")
    dataset_version = models.ForeignKey("datasets.DatasetVersion", on_delete=models.PROTECT, related_name="+")
    rule = models.ForeignKey(DetectionRule, on_delete=models.PROTECT, related_name="findings")
    rule_code = models.CharField(max_length=16)
    first_run = models.ForeignKey(AuditRun, on_delete=models.PROTECT, related_name="+")
    last_run = models.ForeignKey(AuditRun, on_delete=models.PROTECT, related_name="+")
    # sha256 of rule code + dataset version + sorted entity keys. Re-running a rule updates, never duplicates.
    fingerprint = models.CharField(max_length=64)
    title = models.CharField(max_length=300)
    summary = models.TextField()
    severity = models.CharField(max_length=8, choices=Severity.choices)
    risk_score = models.PositiveSmallIntegerField()
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.OPEN)
    requires_human_review = models.BooleanField(default=True)
    department = models.ForeignKey(Department, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    vendor = models.ForeignKey("ledger.Vendor", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    primary_transaction = models.ForeignKey(
        "ledger.Transaction", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    amount = models.DecimalField(**AMOUNT, default=0)
    exposure = models.DecimalField(**AMOUNT, default=0)
    occurred_on = models.DateField(null=True, blank=True)
    thresholds = models.JSONField(default=dict, blank=True)
    review_note = models.TextField(blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now, editable=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-risk_score", "-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["engagement", "fingerprint"], name="detection_finding_fingerprint_unique"),
        ]
        indexes = [
            models.Index(fields=["organization", "engagement", "-risk_score"], name="detection_finding_eng_idx"),
            models.Index(fields=["organization", "dataset_version", "status"], name="detection_finding_ver_idx"),
            models.Index(fields=["organization", "rule_code"], name="detection_finding_rule_idx"),
        ]

    def __str__(self):
        return f"{self.rule_code}: {self.title}"


class FindingEvidence(models.Model):
    class Role(models.TextChoices):
        FLAGGED = "flagged", "Flagged"
        RELATED = "related", "Related"
        REFERENCE = "reference", "Reference"

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    finding = models.ForeignKey(Finding, on_delete=models.CASCADE, related_name="evidence")
    role = models.CharField(max_length=16, choices=Role.choices)
    entity_type = models.CharField(max_length=32)
    entity_code = models.CharField(max_length=64)
    transaction = models.ForeignKey(
        "ledger.Transaction", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    label = models.CharField(max_length=200)
    # Masked snapshot of the fields the rule compared, taken when the finding was last detected.
    data = models.JSONField(default=dict, blank=True)
    amount = models.DecimalField(**AMOUNT, null=True, blank=True)
    exposure = models.DecimalField(**AMOUNT, default=0)
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["finding", "position"]
        indexes = [models.Index(fields=["transaction"], name="detection_evidence_txn_idx")]

    def __str__(self):
        return f"{self.entity_type}:{self.entity_code}"


class ImmutableDecisionError(Exception):
    pass


class FindingDecisionQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ImmutableDecisionError("Review decisions are append-only.")

    def delete(self):
        raise ImmutableDecisionError("Review decisions are append-only.")


class FindingDecision(models.Model):
    """One step of the approval workflow, with the evidence and policy version the actor saw (append-only)."""

    class Action(models.TextChoices):
        SUBMITTED = "submitted", "Submitted for approval"
        APPROVED = "approved", "Approved"
        RETURNED = "returned", "Returned for rework"

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    finding = models.ForeignKey(Finding, on_delete=models.PROTECT, related_name="decisions")
    action = models.CharField(max_length=16, choices=Action.choices)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    # Snapshots, so the history stays readable if the account is renamed, re-roled or removed.
    actor_name = models.CharField(max_length=300)
    actor_role = models.CharField(max_length=32)
    from_status = models.CharField(max_length=24)
    to_status = models.CharField(max_length=24)
    outcome = models.CharField(max_length=24, blank=True)
    comment = models.TextField(blank=True)
    evidence_snapshot = models.JSONField(default=dict)
    policy_version = models.ForeignKey(
        "policies.PolicyVersion", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    clause_code = models.CharField(max_length=32, blank=True)
    assessment = models.ForeignKey(
        "ai.PolicyAssessment", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    objects = FindingDecisionQuerySet.as_manager()

    class Meta:
        ordering = ["finding", "created_at"]
        indexes = [models.Index(fields=["organization", "finding", "created_at"], name="detection_decision_idx")]

    def __str__(self):
        return f"{self.action} {self.finding_id} by {self.actor_name}"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ImmutableDecisionError("Review decisions are append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableDecisionError("Review decisions are append-only.")
