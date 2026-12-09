"""Risk and control matrix (PRD §FR5). Design adequacy and operating effectiveness are recorded separately."""

from uuid import uuid4

from django.conf import settings
from django.db import models
from django.utils import timezone

from organizations.models import Organization


class Rating(models.TextChoices):
    HIGH = "high", "High"
    MEDIUM = "medium", "Medium"
    LOW = "low", "Low"


class Risk(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="risks")
    code = models.CharField(max_length=20)
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    process = models.CharField(max_length=80, default="Procure to pay")
    likelihood = models.CharField(max_length=8, choices=Rating.choices, default=Rating.MEDIUM)
    impact = models.CharField(max_length=8, choices=Rating.choices, default=Rating.MEDIUM)

    class Meta:
        ordering = ["code"]
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="controls_risk_code_unique")]

    def __str__(self):
        return f"{self.code} {self.title}"

    @property
    def rating(self) -> str:
        order = {"low": 0, "medium": 1, "high": 2}
        score = order[self.likelihood] + order[self.impact]
        return "high" if score >= 3 else "medium" if score >= 2 else "low"


class Control(models.Model):
    class Type(models.TextChoices):
        PREVENTIVE = "preventive", "Preventive"
        DETECTIVE = "detective", "Detective"

    class Nature(models.TextChoices):
        MANUAL = "manual", "Manual"
        AUTOMATED = "automated", "Automated"
        IT_DEPENDENT = "it_dependent", "IT-dependent manual"

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="controls")
    code = models.CharField(max_length=20)
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    control_type = models.CharField(max_length=12, choices=Type.choices, default=Type.PREVENTIVE)
    nature = models.CharField(max_length=16, choices=Nature.choices, default=Nature.MANUAL)
    frequency = models.CharField(max_length=40, default="Per transaction")
    owner_title = models.CharField(max_length=120, blank=True)
    policy_clause = models.CharField(max_length=20, blank=True)
    risks = models.ManyToManyField(Risk, through="RiskControlMapping", related_name="controls")

    class Meta:
        ordering = ["code"]
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="controls_control_code_unique")]

    def __str__(self):
        return f"{self.code} {self.title}"


class RiskControlMapping(models.Model):
    risk = models.ForeignKey(Risk, on_delete=models.CASCADE)
    control = models.ForeignKey(Control, on_delete=models.CASCADE)
    is_key = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["risk", "control"], name="controls_mapping_unique")]

    def __str__(self):
        return f"{self.risk.code} to {self.control.code}"


class ImmutableTestError(Exception):
    pass


class ControlTestQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ImmutableTestError("Control tests are append-only; record a new test instead.")

    def delete(self):
        raise ImmutableTestError("Control tests are append-only; record a new test instead.")


class ControlTest(models.Model):
    class Design(models.TextChoices):
        EFFECTIVE = "effective", "Adequate"
        INEFFECTIVE = "ineffective", "Inadequate"
        NOT_TESTED = "not_tested", "Not tested"
        INSUFFICIENT_EVIDENCE = "insufficient_evidence", "Insufficient evidence"

    class Operating(models.TextChoices):
        EFFECTIVE = "effective", "Effective"
        INEFFECTIVE = "ineffective", "Ineffective"
        NOT_TESTED = "not_tested", "Not tested"
        INSUFFICIENT_EVIDENCE = "insufficient_evidence", "Insufficient evidence"

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    control = models.ForeignKey(Control, on_delete=models.PROTECT, related_name="tests")
    engagement = models.ForeignKey(
        "audits.AuditEngagement", on_delete=models.PROTECT, null=True, blank=True, related_name="control_tests"
    )
    design_result = models.CharField(max_length=24, choices=Design.choices)
    operating_result = models.CharField(max_length=24, choices=Operating.choices)
    tested_on = models.DateField()
    sample_size = models.PositiveIntegerField(default=0)
    exceptions = models.PositiveIntegerField(default=0)
    procedure = models.TextField()
    conclusion = models.TextField(blank=True)
    tested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    tested_by_name = models.CharField(max_length=300)
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    objects = ControlTestQuerySet.as_manager()

    class Meta:
        ordering = ["control", "-tested_on", "-created_at"]
        indexes = [models.Index(fields=["control", "-tested_on"], name="controls_test_latest_idx")]

    def __str__(self):
        return f"{self.control.code} test on {self.tested_on}"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ImmutableTestError("Control tests are append-only; record a new test instead.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableTestError("Control tests are append-only; record a new test instead.")
