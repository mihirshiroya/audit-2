"""Train the risk model bundle on generated, labelled data (PRD §10).

The generator writes a P2P ledger plus ground-truth labels. The ledger is loaded through the normal ingestion path
into a throwaway organization inside one database transaction, features and rule scores are computed exactly as a
real run would, and everything is rolled back; only the trained RiskModel is kept.

Splits are chronological (60/20/20 by posting order) and grouped: every transaction that shares an invoice or
purchase order lands in the split of the group's first posting, so related anomalies never straddle train and test.
"""

import tempfile
import time
from datetime import date
from pathlib import Path

import numpy as np
import sklearn
import xgboost as xgb
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from django.db.models import Max
from django.test import override_settings
from sklearn.ensemble import IsolationForest
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, precision_recall_curve, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from accounts.models import User
from datasets.models import Dataset, DatasetVersion
from datasets.services import MAX_FILE_BYTES, MAX_TOTAL_BYTES, create_upload, validate_version
from detection.engine import RULES, Context
from detection.evaluation import read_labels
from detection.management.commands.benchmark_detection import DEPARTMENTS, load_generator
from detection.registry import sync_rules
from organizations.models import Department, Organization

from .features import FEATURE_NAMES, build_features
from .models import RiskModel
from .scoring import add_rule_hits, blend, dump_bundle, isolation_scores, reference_bins, rule_vector

SPLITS = ("train", "validation", "test")
SPLIT_CUTS = (0.6, 0.8)
WEIGHT_STEP = 0.1
REVIEW_COST = 1
MISSED_ANOMALY_COST = 20
PR_CURVE_POINTS = 50
LIMITATIONS = [
    "Trained only on synthetic procure-to-pay data from the bundled generator; real ledgers will differ.",
    "Labels mark the anomaly patterns the generator plants, so novel fraud schemes are not represented.",
    "Scores prioritise review. They are not probabilities of fraud and never replace an auditor's judgement.",
    "Findings still come only from rules; ML cannot hide a finding and mandatory-review rules keep their score.",
]


class TrainingError(Exception):
    pass


class _Rollback(Exception):
    pass


def _dataset(rows: int, seed: int, scratch: Path) -> dict:
    """Generate, load and featurise a ledger, returning plain arrays (the database work is rolled back)."""
    load_generator().generate(rows, seed, scratch / "data")
    labels = read_labels(scratch / "data" / "ground_truth" / "labels.csv")
    anomalies = labels.get("anomaly", set())
    sizes = [path.stat().st_size for path in (scratch / "data").glob("*.csv")]
    result: dict = {}
    with override_settings(
        PRIVATE_UPLOAD_ROOT=scratch / "private",
        DATASET_MAX_CSV_BYTES=max(MAX_FILE_BYTES, *sizes),
        DATASET_MAX_TOTAL_BYTES=max(MAX_TOTAL_BYTES, sum(sizes)),
    ):
        try:
            with transaction.atomic():
                stamp = f"{int(time.time() * 1000)}-{seed}"
                organization = Organization.objects.create(name=f"ML training {stamp}", slug=f"ml-training-{stamp}")
                for code in DEPARTMENTS:
                    Department.objects.create(organization=organization, code=code, name=code)
                actor = User.objects.create_user(f"ml-{stamp}@training.test", None, role=User.Role.AUDITOR)
                files = [
                    SimpleUploadedFile(path.name, path.read_bytes(), content_type="text/csv")
                    for path in sorted((scratch / "data").glob("*.csv"))
                ]
                version = create_upload(
                    organization=organization,
                    actor=actor,
                    name="Training ledger",
                    source_system=Dataset.SourceSystem.GENERIC,
                    files=files,
                )
                validate_version(version=version, actor=actor)
                version.refresh_from_db()
                if version.status != DatasetVersion.Status.LOADED:
                    raise TrainingError(f"The generated ledger did not load: {version.status}")

                context = Context.for_version(version)
                frame = build_features(context)
                rule_scores, review = {}, set()
                for code, rule in sync_rules(organization=organization).items():
                    implementation = RULES.get(code)
                    if rule.enabled and implementation is not None:
                        add_rule_hits(rule_scores, review, rule, implementation(context, rule.thresholds))
                result = {
                    "matrix": frame.matrix,
                    "rule": rule_vector(frame.transactions, rule_scores),
                    "labels": np.array([int(code in anomalies) for code in frame.codes]),
                    "groups": frame.groups,
                    "dates": [txn.posting_date for txn in frame.transactions],
                }
                raise _Rollback
        except _Rollback:
            pass
    return result


def split_indices(groups: list[str]) -> dict[str, np.ndarray]:
    total = len(groups)
    first: dict[str, int] = {}
    for index, group in enumerate(groups):
        first.setdefault(group, index)
    assignment = []
    for group in groups:
        position = first[group] / total
        assignment.append(0 if position < SPLIT_CUTS[0] else 1 if position < SPLIT_CUTS[1] else 2)
    assignment = np.array(assignment)
    return {name: np.flatnonzero(assignment == index) for index, name in enumerate(SPLITS)}


def metrics_at(labels: np.ndarray, scores: np.ndarray, threshold: float) -> dict:
    """Ranking and confusion metrics for scores on any scale, flagging scores at or above `threshold`."""
    predicted = scores >= threshold
    tp = int(np.sum(predicted & (labels == 1)))
    fp = int(np.sum(predicted & (labels == 0)))
    fn = int(np.sum(~predicted & (labels == 1)))
    tn = int(np.sum(~predicted & (labels == 0)))
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    both = len(set(labels.tolist())) == 2
    return {
        "averagePrecision": round(float(average_precision_score(labels, scores)), 4) if both else None,
        "rocAuc": round(float(roc_auc_score(labels, scores)), 4) if both else None,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(2 * precision * recall / (precision + recall), 4) if precision + recall else 0.0,
        "confusion": {"tp": tp, "fp": fp, "fn": fn, "tn": tn},
    }


def pr_curve(labels: np.ndarray, scores: np.ndarray) -> list[dict]:
    precision, recall, _ = precision_recall_curve(labels, scores)
    step = max(1, len(precision) // PR_CURVE_POINTS)
    points = [
        {"recall": round(float(r), 4), "precision": round(float(p), 4)} for p, r in zip(precision, recall, strict=True)
    ]
    sampled = points[::step]
    if sampled[-1] != points[-1]:
        sampled.append(points[-1])
    return sorted(sampled, key=lambda item: item["recall"])


def tune_weights(labels, probability, isolation, rule) -> dict:
    """Grid search the blend on the validation split for the best average precision."""
    best, best_score = None, -1.0
    steps = round(1 / WEIGHT_STEP)
    for a in range(steps + 1):
        for b in range(steps + 1 - a):
            weights = {"xgb": a / steps, "isolation": b / steps, "rule": (steps - a - b) / steps}
            score = average_precision_score(labels, blend(weights, probability, isolation, rule))
            if score > best_score + 1e-9:
                best, best_score = weights, score
    return {key: round(value, 2) for key, value in best.items()}


def tune_threshold(labels, blended) -> float:
    """The 0-100 cut that minimises review effort plus missed anomalies on the validation split."""
    best, best_cost = 50.0, float("inf")
    for threshold in range(1, 100):
        predicted = blended >= threshold
        cost = REVIEW_COST * int(np.sum(predicted)) + MISSED_ANOMALY_COST * int(np.sum(~predicted & (labels == 1)))
        if cost < best_cost:
            best, best_cost = float(threshold), cost
    return best


def train(*, rows: int = 10_000, seed: int = 11) -> RiskModel:
    if rows < 1000:
        raise TrainingError("Train on at least 1,000 generated rows so every split has anomalies.")
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="audit-ml-") as scratch:
        data = _dataset(rows, seed, Path(scratch))
    matrix, labels, rule = data["matrix"], data["labels"], data["rule"]
    split = split_indices(data["groups"])
    for name, index in split.items():
        if labels[index].sum() == 0 or labels[index].sum() == len(index):
            raise TrainingError(f"The {name} split needs both anomalies and normal rows; generate more rows.")

    train_idx, val_idx, test_idx = split["train"], split["validation"], split["test"]
    positives = int(labels[train_idx].sum())
    logistic = make_pipeline(StandardScaler(), LogisticRegression(class_weight="balanced", max_iter=2000))
    logistic.fit(matrix[train_idx], labels[train_idx])
    isolation = IsolationForest(n_estimators=200, random_state=seed, n_jobs=1).fit(matrix[train_idx])
    raw = -isolation.score_samples(matrix[train_idx])
    isolation_range = [float(raw.min()), float(raw.max())]
    params = {
        "n_estimators": 200,
        "max_depth": 4,
        "learning_rate": 0.1,
        "subsample": 0.9,
        "colsample_bytree": 0.9,
        "scale_pos_weight": round((len(train_idx) - positives) / max(positives, 1), 3),
    }
    booster = xgb.XGBClassifier(**params, random_state=seed, n_jobs=1, tree_method="hist", eval_metric="aucpr")
    booster.fit(matrix[train_idx], labels[train_idx])

    def components(index):
        return (
            booster.predict_proba(matrix[index])[:, 1],
            isolation_scores(isolation, matrix[index], isolation_range),
            rule[index],
        )

    val_parts = components(val_idx)
    weights = tune_weights(labels[val_idx], *val_parts)
    threshold = tune_threshold(labels[val_idx], blend(weights, *val_parts))

    test_labels = labels[test_idx]
    probability, iso, rules = components(test_idx)
    blended = blend(weights, probability, iso, rules)
    contributions = booster.get_booster().predict(xgb.DMatrix(matrix[test_idx]), pred_contribs=True)
    importance = np.abs(contributions[:, :-1]).mean(axis=0)
    metrics = {
        "split": "test",
        "threshold": threshold,
        "models": {
            "logistic": metrics_at(test_labels, logistic.predict_proba(matrix[test_idx])[:, 1], 0.5),
            "isolationForest": metrics_at(test_labels, iso, 0.5),
            "xgboost": metrics_at(test_labels, probability, 0.5),
            "rules": metrics_at(test_labels, rules, 1e-9),
            "blended": metrics_at(test_labels, blended, threshold),
        },
        "prCurve": pr_curve(test_labels, blended),
        "featureImportance": sorted(
            [
                {"feature": name, "meanAbsShap": round(float(value), 4)}
                for name, value in zip(FEATURE_NAMES, importance, strict=True)
            ],
            key=lambda item: -item["meanAbsShap"],
        ),
    }
    dates = data["dates"]
    training = {
        "trainedOn": date.today().isoformat(),
        "generator": {"rows": rows, "seed": seed, "source": "data/generator/generate.py (synthetic)"},
        "transactions": len(labels),
        "splitMethod": "chronological 60/20/20 by posting order, grouped by invoice or purchase order",
        "splits": {
            name: {
                "transactions": int(len(index)),
                "anomalies": int(labels[index].sum()),
                "from": min(dates[i] for i in index).date().isoformat(),
                "to": max(dates[i] for i in index).date().isoformat(),
            }
            for name, index in split.items()
        },
        "costs": {"review": REVIEW_COST, "missedAnomaly": MISSED_ANOMALY_COST},
        "hyperparameters": {"xgboost": params, "isolationForest": {"n_estimators": 200}, "logistic": "balanced"},
        "libraries": {"scikit-learn": sklearn.__version__, "xgboost": xgb.__version__},
        "limitations": LIMITATIONS,
        "seconds": round(time.perf_counter() - started, 2),
    }
    with transaction.atomic():
        version = (RiskModel.objects.aggregate(n=Max("version"))["n"] or 0) + 1
        return RiskModel.objects.create(
            version=version,
            feature_names=list(FEATURE_NAMES),
            weights=weights,
            threshold=threshold,
            isolation_range=isolation_range,
            reference=reference_bins(matrix[train_idx]),
            metrics=metrics,
            training=training,
            artifact=dump_bundle({"logistic": logistic, "isolation": isolation, "xgb": booster}),
        )
