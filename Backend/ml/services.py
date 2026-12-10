import logging

import numpy as np
from django.db import transaction

from audits.events import record_event
from detection.models import Finding

from .features import build_features
from .models import ModelConfiguration, RiskModel, TransactionScore
from .scoring import (
    active_model,
    band_for,
    configuration_for,
    drift_flags,
    explanation,
    group_flag_rates,
    load_bundle,
    population_stability,
    rule_vector,
    score_matrix,
)

logger = logging.getLogger(__name__)
WEIGHT_KEYS = ("xgb", "isolation", "rule")


class ConfigurationError(Exception):
    pass


def score_run(run, context, rule_scores: dict, review: set) -> dict | None:
    """Score every transaction in the run, re-rank its findings and return the run summary's `ml` block.

    Returns None when no model is trained or the organization switched ML off; the run is then rules-only.
    """
    config = configuration_for(run.organization)
    model = active_model()
    if model is None or not config.enabled:
        return None
    frame = build_features(context)
    if not frame.transactions:
        return {"modelVersion": model.label, "scored": 0}
    weights = config.effective_weights(model)
    scores = score_matrix(
        load_bundle(model), model.isolation_range, weights, frame.matrix, rule_vector(frame.transactions, rule_scores)
    )
    by_txn = {}
    rows = []
    for index, txn in enumerate(frame.transactions):
        value = int(round(float(scores.blended[index])))
        if txn.pk in review:
            # A mandatory-review rule hit is never ranked below what the rule alone would give it.
            value = max(value, int(round(100 * scores.rule[index])))
        by_txn[txn.pk] = value
        rows.append(
            TransactionScore(
                run=run,
                transaction=txn,
                risk_model=model,
                xgb_probability=round(float(scores.xgb[index]), 6),
                isolation_score=round(float(scores.isolation[index]), 6),
                rule_score=round(float(scores.rule[index]), 4),
                risk_score=value,
                band=band_for(value, config),
                explanation=explanation(scores.contributions[index], frame.matrix[index]),
            )
        )
    with transaction.atomic():
        TransactionScore.objects.filter(run=run).delete()
        TransactionScore.objects.bulk_create(rows, batch_size=2000)
        findings = list(Finding.objects.filter(last_run=run).only("id", "primary_transaction_id", "risk_score"))
        for finding in findings:
            if finding.primary_transaction_id in by_txn:
                # Keep the rule's score as a floor so ML can raise priority but never bury a rule finding.
                finding.risk_score = max(finding.risk_score, by_txn[finding.primary_transaction_id])
        Finding.objects.bulk_update(findings, ["risk_score"], batch_size=1000)

    final = np.array([by_txn[txn.pk] for txn in frame.transactions], dtype=float)
    psi = population_stability(model.reference, frame.matrix)
    return {
        "modelVersion": model.label,
        "configurationVersion": config.version,
        "weights": weights,
        "threshold": model.threshold,
        "scored": len(rows),
        "bands": {band: sum(1 for row in rows if row.band == band) for band in ("high", "medium", "low")},
        "aboveThreshold": int(np.sum(final >= model.threshold)),
        "aboveThresholdWithoutRuleHit": int(
            sum(
                1
                for txn, value in zip(frame.transactions, final, strict=True)
                if value >= model.threshold and txn.pk not in rule_scores
            )
        ),
        "psi": psi,
        "drift": drift_flags(psi),
        "fairness": group_flag_rates(frame.transactions, final >= model.threshold),
    }


def score_for_finding(finding) -> dict | None:
    if not finding.primary_transaction_id:
        return None
    score = (
        TransactionScore.objects.filter(run_id=finding.last_run_id, transaction_id=finding.primary_transaction_id)
        .select_related("risk_model")
        .first()
    )
    if score is None:
        return None
    return {
        "modelVersion": score.risk_model.label,
        "riskScore": score.risk_score,
        "band": score.band,
        "xgbProbability": score.xgb_probability,
        "isolationScore": score.isolation_score,
        "ruleScore": score.rule_score,
        "threshold": score.risk_model.threshold,
        "explanation": score.explanation,
    }


def model_payload(model: RiskModel | None) -> dict | None:
    if model is None:
        return None
    return {
        "id": str(model.pk),
        "version": model.label,
        "createdAt": model.created_at.isoformat(),
        "weights": model.weights,
        "threshold": model.threshold,
        "metrics": model.metrics,
        "training": model.training,
    }


def configuration_payload(config: ModelConfiguration) -> dict:
    model = active_model()
    return {
        "enabled": config.enabled,
        "useTunedWeights": config.use_tuned_weights,
        "weights": config.weights or None,
        "effectiveWeights": config.effective_weights(model),
        "bands": {"high": config.high_band, "medium": config.medium_band},
        "version": config.version,
        "updatedAt": config.updated_at.isoformat() if config.updated_at else None,
        "model": model_payload(model),
    }


def _snapshot(config: ModelConfiguration) -> dict:
    return {
        "enabled": config.enabled,
        "useTunedWeights": config.use_tuned_weights,
        "weights": config.weights,
        "bands": {"high": config.high_band, "medium": config.medium_band},
    }


@transaction.atomic
def update_configuration(*, organization, actor, data: dict) -> ModelConfiguration:
    config = configuration_for(organization)
    config = ModelConfiguration.objects.select_for_update().get(pk=config.pk)
    before = _snapshot(config)
    if "enabled" in data:
        config.enabled = data["enabled"]
    if "useTunedWeights" in data:
        config.use_tuned_weights = data["useTunedWeights"]
    if "weights" in data:
        weights = data["weights"]
        if weights is not None:
            if set(weights) != set(WEIGHT_KEYS):
                raise ConfigurationError("Weights need exactly xgb, isolation and rule.")
            if any(not 0 <= float(weights[key]) <= 1 for key in WEIGHT_KEYS):
                raise ConfigurationError("Each weight must be between 0 and 1.")
            if abs(sum(float(weights[key]) for key in WEIGHT_KEYS) - 1) > 0.001:
                raise ConfigurationError("Weights must add up to 1.")
            weights = {key: round(float(weights[key]), 3) for key in WEIGHT_KEYS}
        config.weights = weights or {}
    if "bands" in data:
        high, medium = int(data["bands"]["high"]), int(data["bands"]["medium"])
        if not 0 < medium < high <= 100:
            raise ConfigurationError("Bands need 0 < medium < high <= 100.")
        config.high_band, config.medium_band = high, medium
    if not config.use_tuned_weights and not config.weights:
        raise ConfigurationError("Set custom weights before turning off the tuned weights.")
    after = _snapshot(config)
    if after == before:
        return config
    config.version += 1
    config.updated_by = actor
    config.save()
    changed = {key for key in after if after[key] != before[key]}
    record_event(
        organization=organization,
        actor=actor,
        action="ml.configuration.updated",
        entity_type="model_configuration",
        entity_id=str(config.pk),
        entity_label="ML risk scoring",
        before={key: before[key] for key in changed},
        after={key: after[key] for key in changed},
        metadata={"version": config.version},
    )
    return config
