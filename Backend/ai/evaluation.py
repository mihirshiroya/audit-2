import csv
import hashlib
import json
from functools import cache
from pathlib import Path
from types import SimpleNamespace

from django.conf import settings
from rest_framework.exceptions import ValidationError

from policies.embeddings import clause_passage, cosine, get_embedder, get_reranker
from policies.parsing import parse_document
from policies.retrieval import MIN_KEYWORD_SCORE, VECTOR_CANDIDATES, keyword_search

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


METHOD_LABELS = {
    "keyword": "Keyword retrieval",
    "vector": "Vector retrieval (top 5 of 8)",
    "vector_rerank": "Vector top 8 reranked to top 5",
}


def _keyword_ranker(clauses):
    def rank(query):
        hits = keyword_search(clauses, query, limit=5)
        return [(hit.clause.clause_id, hit.score) for hit in hits], (hits[0].score if hits else 0.0)

    return rank, MIN_KEYWORD_SCORE


def _vector_rankers(clauses, embedder, reranker):
    """In-memory equivalents of `semantic_search` (no database), so the gold set runs anywhere."""
    vectors = embedder.embed_passages([clause_passage(clause) for clause in clauses])
    passages = {clause.clause_id: clause_passage(clause) for clause in clauses}

    def candidates(query):
        query_vector = embedder.embed_query(query)
        scored = sorted(
            ((cosine(query_vector, vector), clause.clause_id) for clause, vector in zip(clauses, vectors, strict=True)),
            reverse=True,
        )
        return [(code, round(score, 4)) for score, code in scored[:VECTOR_CANDIDATES]]

    def vector(query):
        top = candidates(query)
        kept = [item for item in top if item[1] >= embedder.min_similarity][:5]
        return kept, (top[0][1] if top else 0.0)

    rankers = {"vector": (vector, embedder.min_similarity)}
    if reranker is not None:

        def reranked(query):
            top = candidates(query)
            scores = reranker.score(query, [passages[code] for code, _ in top])
            ordered = sorted(zip(scores, (code for code, _ in top), strict=True), reverse=True)
            kept = [(code, round(score, 4)) for score, code in ordered if score >= reranker.min_score][:5]
            return kept, (ordered[0][0] if ordered else 0.0)

        rankers["vector_rerank"] = (reranked, reranker.min_score)
    return rankers


def _summarize(method, rank, threshold, cases):
    rows = []
    for item in cases:
        ranked, top_score = rank(item["scenario"])
        rows.append(
            {
                "scenario": item["scenario"],
                "expectedClause": item["clause"] or None,
                "expectedVerdict": item["verdict"],
                "retrieved": [code for code, _ in ranked],
                "score": round(float(top_score), 4),
            }
        )
    predictions = [(row["expectedClause"] is not None, row["score"]) for row in rows]
    matrix = confusion(predictions, threshold)
    curve = []
    for cut in sorted({score for _, score in predictions}, reverse=True):
        result = confusion(predictions, cut)
        tp = result["truePositive"]
        curve.append(
            {
                "threshold": cut,
                "precision": ratio(tp, tp + result["falsePositive"]),
                "recall": ratio(tp, tp + result["falseNegative"]),
            }
        )
    covered = [row for row in rows if row["expectedClause"]]
    cited = [row for row in rows if row["retrieved"]]

    def hit_at(k):
        return ratio(sum(row["expectedClause"] in row["retrieved"][:k] for row in covered), len(covered))

    reciprocal = [
        1 / (row["retrieved"].index(row["expectedClause"]) + 1) if row["expectedClause"] in row["retrieved"] else 0
        for row in covered
    ]
    return {
        "key": method,
        "method": METHOD_LABELS[method],
        "cases": rows,
        "confusion": matrix,
        "precisionRecall": curve,
        "hitAt1": hit_at(1),
        "hitAt3": hit_at(3),
        "hitAt5": hit_at(5),
        "mrr": ratio(sum(reciprocal), len(reciprocal)),
        "topCitationAccuracy": ratio(sum(row["retrieved"][0] == row["expectedClause"] for row in cited), len(cited)),
        "retrievalRefusalRate": ratio(matrix["trueNegative"], matrix["trueNegative"] + matrix["falsePositive"]),
    }


def evaluate_retrieval() -> dict:
    return _evaluate_retrieval(
        settings.POLICY_EMBEDDINGS, settings.POLICY_EMBEDDING_MODEL, settings.POLICY_RERANKER, settings.POLICY_RERANKER_MODEL
    )


@cache
def _evaluate_retrieval(*config) -> dict:
    """Score every available retrieval method on the gold set. The primary result is the one findings use."""
    clauses = gold_clauses()
    cases = policy_gold_set()
    rankers = {"keyword": _keyword_ranker(clauses)}
    embedder = get_embedder()
    if embedder is not None:
        rankers.update(_vector_rankers(clauses, embedder, get_reranker()))
    results = {method: _summarize(method, rank, threshold, cases) for method, (rank, threshold) in rankers.items()}
    primary_key = next(key for key in ("vector_rerank", "vector", "keyword") if key in results)
    primary = results[primary_key]
    return {
        **primary,
        "corpus": "Fictional Procure-to-Pay Policy v1.0",
        "embeddingModel": embedder.name if embedder else None,
        "rerankerModel": get_reranker().name if embedder is not None and get_reranker() else None,
        "comparison": [
            {key: value for key, value in result.items() if key not in {"cases", "precisionRecall"}}
            for result in results.values()
        ],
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
