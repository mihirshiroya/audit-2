from uuid import uuid4

from django.conf import settings
from django.db import models
from django.utils import timezone

from organizations.models import Organization

DEFAULT_WEIGHTS = {"xgb": 0.4, "isolation": 0.3, "rule": 0.3}
DEFAULT_BANDS = {"high": 80, "medium": 50}


class RiskModel(models.Model):
    """A trained, immutable model bundle (logistic baseline, Isolation Forest, XGBoost) and its evaluation.

    Trained on synthetic data only, so it is platform-wide rather than per organization. The artifact is written by
    this application (never uploaded), which is why loading it with joblib is acceptable.
    """

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    version = models.PositiveIntegerField(unique=True)
    feature_names = models.JSONField()
    weights = models.JSONField(help_text="Blend weights tuned on the validation split.")
    threshold = models.FloatField(help_text="Blended score (0-100) that minimises review + missed-anomaly cost.")
    isolation_range = models.JSONField(help_text="Training min/max of the raw Isolation Forest anomaly score.")
    reference = models.JSONField(help_text="Training feature bins and proportions for PSI drift checks.")
    metrics = models.JSONField()
    training = models.JSONField(help_text="Data, split and seed details for reproduction and the model risk card.")
    artifact = models.BinaryField()
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ["-version"]

    def __str__(self):
        return f"risk-model-v{self.version}"

    @property
    def label(self) -> str:
        return f"ml-v{self.version}"


class ModelConfiguration(models.Model):
    """Per-organization switch and blend for ML scoring. Changing it never retrains; it changes how scores mix."""

    organization = models.OneToOneField(Organization, on_delete=models.CASCADE, related_name="model_configuration")
    enabled = models.BooleanField(default=True)
    use_tuned_weights = models.BooleanField(default=True)
    weights = models.JSONField(default=dict, blank=True)
    high_band = models.PositiveSmallIntegerField(default=DEFAULT_BANDS["high"])
    medium_band = models.PositiveSmallIntegerField(default=DEFAULT_BANDS["medium"])
    version = models.PositiveIntegerField(default=1)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Model configuration for {self.organization_id}"

    def effective_weights(self, model: RiskModel | None) -> dict:
        if self.use_tuned_weights and model is not None:
            return model.weights
        return self.weights or DEFAULT_WEIGHTS


class TransactionScore(models.Model):
    class Band(models.TextChoices):
        HIGH = "high", "High"
        MEDIUM = "medium", "Medium"
        LOW = "low", "Low"

    id = models.BigAutoField(primary_key=True)
    run = models.ForeignKey("detection.AuditRun", on_delete=models.CASCADE, related_name="scores")
    transaction = models.ForeignKey("ledger.Transaction", on_delete=models.CASCADE, related_name="+")
    risk_model = models.ForeignKey(RiskModel, on_delete=models.PROTECT, related_name="+")
    xgb_probability = models.FloatField()
    isolation_score = models.FloatField()
    rule_score = models.FloatField()
    risk_score = models.PositiveSmallIntegerField()
    band = models.CharField(max_length=8, choices=Band.choices)
    # {"baseline": log-odds, "outputScale": "log-odds", "top": [{"feature", "label", "value", "contribution"}]}
    explanation = models.JSONField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["run", "transaction"], name="ml_score_run_txn_unique")]
        indexes = [models.Index(fields=["run", "-risk_score"], name="ml_score_run_risk_idx")]

    def __str__(self):
        return f"{self.transaction_id} = {self.risk_score}"
