"""Policy retrieval for a finding.

1. The rule's mapped clause, in the version in force on the finding date, always comes first.
2. RAG v2: the top 8 clauses by pgvector cosine distance (BGE-small), reranked by a cross-encoder to the top 3-5.
3. Keyword search is the fallback when embeddings are switched off, unavailable or not built yet.
"""

import logging
import re
from dataclasses import dataclass
from datetime import date

from django.db.models import Q
from django.utils import timezone
from pgvector.django import CosineDistance

from .embeddings import clause_passage, get_embedder, get_reranker
from .models import ClauseEmbedding, PolicyClause, PolicyVersion

logger = logging.getLogger(__name__)

_WORD = re.compile(r"[a-z0-9]+")
STOPWORDS = frozenset(
    "a an and are as at be by for from has have in is it its may must no not of on or the to was were with "
    "without above below than that this which who before after each every any all only".split()
)
MAX_KEYWORD_HITS = 2
MIN_KEYWORD_SCORE = 2
VECTOR_CANDIDATES = 8
MAX_CLAUSES = 5


@dataclass
class RetrievedClause:
    clause: PolicyClause
    source: str  # "rule_mapping", "vector", "vector_rerank" or "keyword"
    score: float


def terms(text: str) -> set[str]:
    return {word for word in _WORD.findall((text or "").lower()) if word not in STOPWORDS and len(word) > 2}


def applicable_versions(organization, on: date | None):
    """The newest version of each policy whose effective range covers `on` (today when unknown)."""
    on = on or timezone.localdate()
    candidates = (
        PolicyVersion.objects.filter(policy__organization=organization, effective_from__lte=on)
        .filter(Q(effective_to__isnull=True) | Q(effective_to__gte=on))
        .select_related("policy")
        .order_by("policy_id", "-effective_from", "-number")
    )
    newest: dict = {}
    for version in candidates:
        newest.setdefault(version.policy_id, version)
    return list(newest.values())


def keyword_search(clauses, query: str, *, exclude=(), limit=MAX_KEYWORD_HITS):
    wanted = terms(query)
    if not wanted:
        return []
    scored = []
    for clause in clauses:
        if clause.pk in exclude:
            continue
        score = len(wanted & terms(f"{clause.title} {clause.text}"))
        if score >= MIN_KEYWORD_SCORE:
            scored.append((score, clause.position, clause))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [RetrievedClause(clause, "keyword", float(score)) for score, _, clause in scored[:limit]]


# Embeddings. ---------------------------------------------------------------------------------------------------
def index_clauses(clauses) -> int:
    """Embed clauses that have no vector for the current model. Returns how many were added; never raises."""
    embedder = get_embedder()
    clauses = list(clauses)
    if embedder is None or not clauses:
        return 0
    done = set(
        ClauseEmbedding.objects.filter(clause__in=clauses, model=embedder.name).values_list("clause_id", flat=True)
    )
    pending = [clause for clause in clauses if clause.pk not in done]
    if not pending:
        return 0
    try:
        vectors = embedder.embed_passages([clause_passage(clause) for clause in pending])
    except Exception:
        logger.exception("Embedding %s policy clauses failed", len(pending))
        return 0
    ClauseEmbedding.objects.bulk_create(
        [
            ClauseEmbedding(clause=clause, model=embedder.name, vector=vector)
            for clause, vector in zip(pending, vectors, strict=True)
        ],
        ignore_conflicts=True,
    )
    return len(pending)


def rerank(query: str, candidates: list[RetrievedClause], limit: int) -> list[RetrievedClause]:
    """Cross-encoder reranking. Without a reranker, keep vector order and similarity cut-off."""
    reranker = get_reranker()
    if reranker is None or not candidates:
        embedder = get_embedder()
        floor = embedder.min_similarity if embedder else 0.0
        return [item for item in candidates if item.score >= floor][:limit]
    try:
        scores = reranker.score(query, [clause_passage(item.clause) for item in candidates])
    except Exception:
        logger.exception("Reranking failed; keeping vector order")
        return candidates[:limit]
    ranked = sorted(zip(scores, candidates, strict=True), key=lambda pair: -pair[0])
    return [
        RetrievedClause(item.clause, "vector_rerank", round(score, 4))
        for score, item in ranked
        if score >= reranker.min_score
    ][:limit]


def semantic_search(clauses, query: str, *, exclude=(), limit=MAX_CLAUSES) -> list[RetrievedClause] | None:
    """Top 8 by cosine distance, reranked to `limit`. None means "no vectors available, use keyword search"."""
    embedder = get_embedder()
    clause_ids = [clause.pk for clause in clauses if clause.pk not in exclude]
    if embedder is None or not clause_ids:
        return None
    index_clauses([clause for clause in clauses if clause.pk in set(clause_ids)])
    by_id = {clause.pk: clause for clause in clauses}
    try:
        query_vector = embedder.embed_query(query)
    except Exception:
        logger.exception("Embedding the retrieval query failed")
        return None
    nearest = (
        ClauseEmbedding.objects.filter(clause_id__in=clause_ids, model=embedder.name)
        .annotate(distance=CosineDistance("vector", query_vector))
        .order_by("distance")
        .values_list("clause_id", "distance")[:VECTOR_CANDIDATES]
    )
    candidates = [RetrievedClause(by_id[pk], "vector", round(1 - distance, 4)) for pk, distance in nearest]
    if not candidates:
        return None
    return rerank(query, candidates, limit)


def finding_query(finding) -> str:
    return f"{finding.rule.name}. {finding.rule.description} {finding.title}"


def clauses_for_finding(finding) -> list[RetrievedClause]:
    versions = applicable_versions(finding.organization, finding.occurred_on)
    if not versions:
        return []
    clauses = list(
        PolicyClause.objects.filter(version__in=versions).select_related("version__policy").order_by("position")
    )
    results: list[RetrievedClause] = []
    mapped_code = (finding.rule.policy_clause or "").strip()
    if mapped_code:
        mapped = [clause for clause in clauses if clause.clause_id == mapped_code]
        # Prefer the most recently effective version when two policies share a clause number.
        mapped.sort(key=lambda clause: clause.version.effective_from, reverse=True)
        if mapped:
            results.append(RetrievedClause(mapped[0], "rule_mapping", 1.0))
    query = finding_query(finding)
    exclude = {item.clause.pk for item in results}
    semantic = semantic_search(clauses, query, exclude=exclude, limit=MAX_CLAUSES - len(results))
    results.extend(semantic if semantic is not None else keyword_search(clauses, query, exclude=exclude))
    return results


def search_clauses(organization, query: str, *, on: date | None = None, limit: int = MAX_CLAUSES):
    """Free-text retrieval across every policy in force (assistant and MCP `search_policy_clauses`)."""
    versions = applicable_versions(organization, on)
    clauses = list(
        PolicyClause.objects.filter(version__in=versions).select_related("version__policy").order_by("position")
    )
    semantic = semantic_search(clauses, query, limit=limit)
    return semantic if semantic is not None else keyword_search(clauses, query, limit=limit)
