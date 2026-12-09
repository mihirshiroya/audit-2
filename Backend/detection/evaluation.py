"""Compare a run's flagged transactions with the generator's ground-truth labels (never loaded as features)."""

import csv
from collections import defaultdict
from pathlib import Path

from ledger.models import Transaction

from .models import FindingEvidence


def read_labels(path: Path) -> dict[str, set[str]]:
    """Transaction codes per label ("anomaly", "hard_negative") from ground_truth/labels.csv."""
    labels: dict[str, set[str]] = defaultdict(set)
    with Path(path).open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if row["entity_type"] == "transactions":
                labels[row["label"]].add(row["entity_code"])
    return labels


def evaluate_run(run, labels_path: Path) -> dict:
    labels = read_labels(labels_path)
    anomalies = labels.get("anomaly", set())
    all_codes = set(Transaction.objects.filter(dataset_version=run.dataset_version).values_list("code", flat=True))
    flagged_rows = FindingEvidence.objects.filter(
        finding__last_run=run, role=FindingEvidence.Role.FLAGGED, transaction__isnull=False
    ).values_list("transaction__code", "finding__rule_code")
    flagged: set[str] = set()
    by_rule: dict[str, set[str]] = defaultdict(set)
    for code, rule in flagged_rows:
        flagged.add(code)
        by_rule[rule].add(code)
    negatives = all_codes - anomalies
    true_positives = flagged & anomalies
    false_positives = flagged - anomalies
    return {
        "transactions": len(all_codes),
        "anomalies": len(anomalies),
        "flagged": len(flagged),
        "truePositives": len(true_positives),
        "falsePositives": len(false_positives),
        "missed": sorted(anomalies - flagged),
        "recall": round(len(true_positives) / len(anomalies), 4) if anomalies else None,
        "precision": round(len(true_positives) / len(flagged), 4) if flagged else None,
        "falsePositiveRate": round(len(false_positives) / len(negatives), 4) if negatives else None,
        "hardNegativesFlagged": sorted(flagged & labels.get("hard_negative", set())),
        "byRule": {
            rule: {"flagged": len(codes), "truePositives": len(codes & anomalies)}
            for rule, codes in sorted(by_rule.items())
        },
    }
