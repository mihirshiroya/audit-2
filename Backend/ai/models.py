"""Gemini policy-assessment drafts and the redacted log of every model call (PRD §11, §13)."""

from uuid import uuid4

from django.conf import settings
from django.db import models
from django.utils import timezone

from organizations.models import Organization


class AIStatus(models.TextChoices):
    OK = "ok", "OK"
    DISABLED = "disabled", "Disabled"
    UNAVAILABLE = "unavailable", "Unavailable"
    QUOTA_EXCEEDED = "quota_exceeded", "Quota exceeded"


class Verdict(models.TextChoices):
    VIOLATED = "violated", "Violated"
    NOT_VIOLATED = "not_violated", "Not violated"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence", "Insufficient evidence"


class PolicyAssessment(models.Model):
    """A draft only. It never changes the finding's status; a human reviews it in Phase 8."""

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    finding = models.ForeignKey("detection.Finding", on_delete=models.CASCADE, related_name="assessments")
    run = models.ForeignKey("detection.AuditRun", on_delete=models.PROTECT, related_name="+")
    ai_status = models.CharField(max_length=16, choices=AIStatus.choices)
    verdict = models.CharField(max_length=24, choices=Verdict.choices, blank=True)
    clause = models.ForeignKey(
        "policies.PolicyClause", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    policy_version = models.ForeignKey(
        "policies.PolicyVersion", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    clause_code = models.CharField(max_length=32, blank=True)
    quote = models.TextField(blank=True)
    quote_verified = models.BooleanField(default=False)
    confidence = models.FloatField(null=True, blank=True)
    reasoning = models.TextField(blank=True)
    # [{"code": "quote_mismatch", "message": "..."}] — why a reviewer should look harder at this draft.
    review_reasons = models.JSONField(default=list, blank=True)
    retrieved = models.JSONField(default=list, blank=True)
    model = models.CharField(max_length=80, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    latency_ms = models.PositiveIntegerField(default=0)
    message = models.CharField(max_length=300, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["organization", "finding", "-created_at"], name="ai_assessment_finding_idx")]

    def __str__(self):
        return f"{self.ai_status}/{self.verdict or '-'} for {self.finding_id}"


class LLMLog(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    run = models.ForeignKey("detection.AuditRun", on_delete=models.PROTECT, related_name="llm_logs")
    assessment = models.ForeignKey(PolicyAssessment, on_delete=models.CASCADE, related_name="logs")
    attempt = models.PositiveSmallIntegerField()
    model = models.CharField(max_length=80)
    status = models.CharField(max_length=24)
    prompt_redacted = models.TextField()
    response_redacted = models.TextField(blank=True)
    error = models.CharField(max_length=500, blank=True)
    latency_ms = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ["created_at"]
        indexes = [models.Index(fields=["organization", "run"], name="ai_llmlog_run_idx")]

    def __str__(self):
        return f"{self.model} attempt {self.attempt}: {self.status}"


class PolicyEvaluation(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    corpus_sha256 = models.CharField(max_length=64)
    metrics = models.JSONField()
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ["-created_at", "-pk"]

    def __str__(self):
        return f"{self.metrics.get('model', 'Policy evaluation')} on {self.created_at:%Y-%m-%d}"
