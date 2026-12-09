import csv
import hashlib
import json
from functools import cache
from pathlib import Path
from types import SimpleNamespace

from rest_framework.exceptions import ValidationError

from policies.parsing import parse_document
from policies.retrieval import MIN_KEYWORD_SCORE, keyword_search

from .models import Verdict
from .provider import ProviderError
from .services import RESPONSE_SCHEMA, VerdictSerializer, build_prompt, verify

GOLD = Path(__file__).with_name("gold") / "policy_cases.tsv"
POLICY = GOLD.parents[2] / "policies" / "seed" / "procure-to-pay-policy-v1.txt"


@cache
def corpus_digest():
    return hashlib.sha256(
        (GOLD.read_text(encoding="utf-8") + "\0" + POLICY.read_text(encoding="utf-8")).encode()
    ).hexdigest()


@cache
def policy_gold_set():
    with GOLD.open(encoding="utf-8", newline="") as file:
        return tuple(csv.DictReader(file, delimiter="\t"))


def gold_clauses():
    clauses = parse_document(POLICY.read_bytes(), "txt").clauses
    return [
        SimpleNamespace(
            pk=position,
            position=position,
            clause_id=clause.clause_id,
            title=clause.title,
            text=clause.text,
            version=SimpleNamespace(label="1.0", policy=SimpleNamespace(title="Procure-to-Pay Policy")),
        )
        for position, clause in enumerate(clauses)
    ]


def ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def confusion(predictions, threshold):
    result = {"truePositive": 0, "falsePositive": 0, "trueNegative": 0, "falseNegative": 0}
    for expected, score in predictions:
        predicted = score >= threshold
        if expected:
            result["truePositive" if predicted else "falseNegative"] += 1
        else:
            result["falsePositive" if predicted else "trueNegative"] += 1
    return result


@cache
def evaluate_retrieval() -> dict:
    clauses = gold_clauses()
    rows = []
    for item in policy_gold_set():
        retrieved = keyword_search(clauses, item["scenario"], limit=5)
        predicted = [result.clause.clause_id for result in retrieved]
        expected = item["clause"]
        rows.append(
            {
                "scenario": item["scenario"],
                "expectedClause": expected or None,
                "expectedVerdict": item["verdict"],
                "retrieved": predicted,
                "score": retrieved[0].score if retrieved else 0,
            }
        )
    predictions = [(item["expectedClause"] is not None, item["score"]) for item in rows]
    matrix = confusion(predictions, MIN_KEYWORD_SCORE)
    thresholds = sorted({score for _, score in predictions if score}, reverse=True)
    curve = []
    for threshold in thresholds:
        result = confusion(predictions, threshold)
        tp = result["truePositive"]
        curve.append(
            {
                "threshold": threshold,
                "precision": ratio(tp, tp + result["falsePositive"]),
                "recall": ratio(tp, tp + result["falseNegative"]),
            }
        )
    covered = [item for item in rows if item["expectedClause"]]
    cited = [item for item in rows if item["retrieved"]]
    return {
        "corpus": "Fictional Procure-to-Pay Policy v1.0",
        "method": "Keyword retrieval",
        "cases": rows,
        "confusion": matrix,
        "precisionRecall": curve,
        "hitAt5": ratio(sum(item["expectedClause"] in item["retrieved"] for item in covered), len(covered)),
        "topCitationAccuracy": ratio(sum(item["retrieved"][0] == item["expectedClause"] for item in cited), len(cited)),
        "retrievalRefusalRate": ratio(matrix["trueNegative"], matrix["trueNegative"] + matrix["falsePositive"]),
    }


def evaluate_verdicts(provider, limit: int) -> dict:
    """Run budgeted live calls against fictional scenarios only. Provider failures remain distinct from refusals."""
    cases = policy_gold_set()
    clauses = gold_clauses()
    matrix = {expected: dict.fromkeys(Verdict.values, 0) for expected in Verdict.values}
    citations = correct_citations = refusals = expected_refusals = valid = unsupported = 0
    attempts = 0
    status = "ok"
    # Rotate across outcome classes and put out-of-scope examples in the first bounded sample.
    by_class = [
        [case for case in cases if case["verdict"] == verdict and case["clause"]] for verdict in Verdict.values
    ] + [[case for case in cases if not case["clause"]]]
    sample = [bucket[index] for index in range(max(map(len, by_class))) for bucket in by_class if index < len(bucket)][
        :limit
    ]
    for item in sample:
        retrieved = keyword_search(clauses, item["scenario"], limit=5)
        attempts += 1
        try:
            raw = provider.generate(build_prompt({"scenario": item["scenario"]}, retrieved), RESPONSE_SCHEMA)
        except ProviderError as error:
            status = error.status
            break
        try:
            result = VerdictSerializer(data=json.loads(raw))
            result.is_valid(raise_exception=True)
        except (TypeError, ValueError, ValidationError):
            continue
        valid += 1
        expected, predicted = item["verdict"], result.validated_data["verdict"]
        matrix[expected][predicted] += 1
        clause, verified, _ = verify(result.validated_data, retrieved)
        code = result.validated_data.get("clause_id")
        if code or predicted != Verdict.INSUFFICIENT_EVIDENCE:
            citations += 1
            correct_citations += int(verified and clause.clause_id == item["clause"])
        if predicted != Verdict.INSUFFICIENT_EVIDENCE and not (verified and clause.clause_id == item["clause"]):
            unsupported += 1
        if expected == Verdict.INSUFFICIENT_EVIDENCE:
            expected_refusals += 1
            refusals += int(predicted == expected and (bool(item["clause"]) or not code))
    return {
        "model": provider.model,
        "status": status,
        "requested": len(sample),
        "attempted": attempts,
        "valid": valid,
        "confusion": matrix,
        "schemaValidity": ratio(valid, attempts - (status != "ok")),
        "verdictAccuracy": ratio(sum(row[expected] for expected, row in matrix.items()), valid),
        "citationAccuracy": ratio(correct_citations, citations),
        "correctRefusalRate": ratio(refusals, expected_refusals),
        "unverifiedConclusionRate": ratio(unsupported, valid),
    }
