"""Blended transaction risk (PRD §10): XGBoost probability, Isolation Forest anomaly score and the rule score.

Scores are a prioritisation aid. Findings still come only from rules, so ML can raise or order work but never hides
a finding, and a mandatory-review rule keeps at least its rule score.
"""

import io
import math
from collections import defaultdict
from dataclasses import dataclass

import joblib
import numpy as np
import xgboost as xgb

from detection.engine import risk_score

from .features import FEATURE_LABELS, FEATURE_NAMES
from .models import ModelConfiguration, RiskModel

PSI_BINS = 10
PSI_MODERATE = 0.1
PSI_SIGNIFICANT = 0.25
PSI_EPSILON = 1e-4
GROUP_MIN_TRANSACTIONS = 20
GROUP_DISPARITY_RATIO = 2.0
TOP_FEATURES = 3

_bundles: dict = {}


@dataclass
class Scores:
    xgb: np.ndarray
    isolation: np.ndarray
    rule: np.ndarray
    blended: np.ndarray
    contributions: np.ndarray  # (n, features + 1); the last column is the baseline


def dump_bundle(bundle: dict) -> bytes:
    buffer = io.BytesIO()
    joblib.dump(bundle, buffer, compress=3)
    return buffer.getvalue()


def load_bundle(model: RiskModel) -> dict:
    """Artifacts are produced by `train_risk_model` inside this application and never uploaded, so unpickling is
    safe here. Bundles are immutable per model id, so they are cached for the process lifetime."""
    if model.pk not in _bundles:
        _bundles[model.pk] = joblib.load(io.BytesIO(bytes(model.artifact)))  # noqa: S301
    return _bundles[model.pk]


def active_model() -> RiskModel | None:
    return RiskModel.objects.order_by("-version").first()


def configuration_for(organization) -> ModelConfiguration:
    config, _ = ModelConfiguration.objects.get_or_create(organization=organization)
    return config


def isolation_scores(isolation, matrix: np.ndarray, value_range: list[float]) -> np.ndarray:
    """Isolation Forest anomaly score scaled to 0-1 by the training range (higher is more unusual)."""
    raw = -isolation.score_samples(matrix)
    low, high = value_range
    return np.clip((raw - low) / (high - low), 0, 1) if high > low else np.zeros(len(raw))


def blend(weights: dict, xgb_probability, isolation, rule) -> np.ndarray:
    total = sum(max(float(weights.get(key, 0)), 0) for key in ("xgb", "isolation", "rule")) or 1.0
    mix = (
        float(weights.get("xgb", 0)) * xgb_probability
        + float(weights.get("isolation", 0)) * isolation
        + float(weights.get("rule", 0)) * rule
    )
    return np.clip(100 * mix / total, 0, 100)


def score_matrix(bundle: dict, model_range, weights: dict, matrix: np.ndarray, rule: np.ndarray) -> Scores:
    booster = bundle["xgb"].get_booster()
    dmatrix = xgb.DMatrix(matrix)
    probability = booster.predict(dmatrix)
    contributions = booster.predict(dmatrix, pred_contribs=True)
    isolation = isolation_scores(bundle["isolation"], matrix, model_range)
    return Scores(probability, isolation, rule, blend(weights, probability, isolation, rule), contributions)


def explanation(contributions: np.ndarray, values: np.ndarray) -> dict:
    """Exact TreeSHAP contributions for the XGBoost component, in log-odds, top features by magnitude."""
    order = np.argsort(-np.abs(contributions[:-1]))[:TOP_FEATURES]
    return {
        "baseline": round(float(contributions[-1]), 4),
        "outputScale": "log-odds",
        "top": [
            {
                "feature": FEATURE_NAMES[index],
                "label": FEATURE_LABELS[FEATURE_NAMES[index]],
                "value": round(float(values[index]), 4),
                "contribution": round(float(contributions[index]), 4),
            }
            for index in order
            if abs(contributions[index]) > 1e-6
        ],
    }


def band_for(score: float, config: ModelConfiguration) -> str:
    if score >= config.high_band:
        return "high"
    if score >= config.medium_band:
        return "medium"
    return "low"


# Drift and fairness ------------------------------------------------------------------------------------------------
def reference_bins(matrix: np.ndarray) -> dict:
    """Decile edges and proportions per feature, from the training split."""
    reference = {}
    for index, name in enumerate(FEATURE_NAMES):
        column = matrix[:, index]
        edges = np.unique(np.quantile(column, np.linspace(0, 1, PSI_BINS + 1))[1:-1]).tolist()
        reference[name] = {"edges": edges, "expected": _proportions(column, edges)}
    return reference


def _proportions(column: np.ndarray, edges: list[float]) -> list[float]:
    counts = np.bincount(np.searchsorted(edges, column, side="right"), minlength=len(edges) + 1)
    return (counts / max(len(column), 1)).tolist()


def population_stability(reference: dict, matrix: np.ndarray) -> dict:
    """PSI per feature against training. Above 0.1 is moderate drift, above 0.25 significant."""
    result = {}
    for index, name in enumerate(FEATURE_NAMES):
        if name not in reference:
            continue
        expected = np.maximum(np.array(reference[name]["expected"]), PSI_EPSILON)
        actual = np.maximum(np.array(_proportions(matrix[:, index], reference[name]["edges"])), PSI_EPSILON)
        result[name] = round(float(np.sum((actual - expected) * np.log(actual / expected))), 4)
    return result


def drift_flags(psi: dict) -> list[dict]:
    flags = []
    for name, value in sorted(psi.items(), key=lambda item: -item[1]):
        if value >= PSI_MODERATE:
            level = "significant" if value >= PSI_SIGNIFICANT else "moderate"
            flags.append({"feature": name, "label": FEATURE_LABELS[name], "psi": value, "level": level})
    return flags


def group_flag_rates(transactions, flagged: np.ndarray) -> dict:
    """Share of each department's transactions at or above the review threshold, and departments flagged at more
    than twice the overall rate (min. 20 transactions) for a human to check the model is not singling them out."""
    totals, hits = defaultdict(int), defaultdict(int)
    for txn, is_flagged in zip(transactions, flagged, strict=True):
        key = txn.department.code if txn.department_id else "UNASSIGNED"
        totals[key] += 1
        hits[key] += int(is_flagged)
    overall = float(flagged.mean()) if len(flagged) else 0.0
    rates = {key: round(hits[key] / totals[key], 4) for key in sorted(totals)}
    disparities = [
        {"group": key, "rate": rates[key], "transactions": totals[key]}
        for key in rates
        if totals[key] >= GROUP_MIN_TRANSACTIONS and overall > 0 and rates[key] > GROUP_DISPARITY_RATIO * overall
    ]
    return {"overallRate": round(overall, 4), "byDepartment": rates, "disparities": disparities}


# Rules -> per-transaction rule score -------------------------------------------------------------------------------
def rule_hit_transactions(hit) -> set:
    flagged = {item.transaction for item in hit.evidence if item.role == "flagged" and item.transaction is not None}
    if hit.primary is not None:
        flagged.add(hit.primary)
    return flagged


def add_rule_hits(scores: dict, review: set, rule, hits) -> None:
    """Keep the strongest rule score (0-1) per transaction and remember mandatory-review transactions."""
    for hit in hits:
        value = risk_score(rule.severity, hit.amount, rule.requires_human_review) / 100
        for txn in rule_hit_transactions(hit):
            scores[txn.pk] = max(scores.get(txn.pk, 0.0), value)
            if rule.requires_human_review:
                review.add(txn.pk)


def rule_vector(transactions, scores: dict) -> np.ndarray:
    return np.array([scores.get(txn.pk, 0.0) for txn in transactions], dtype=float)


def finite(value: float) -> float | None:
    return None if value is None or math.isnan(value) else value
