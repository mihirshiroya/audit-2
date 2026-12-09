"""Retrieval v1: the rule's mapped clause in the version in force on the finding date, plus keyword matches.

pgvector retrieval with reranking replaces the keyword step in Phase 10; the mapped clause stays first.
"""

import re
from dataclasses import dataclass
from datetime import date

from django.db.models import Q
from django.utils import timezone

from .models import PolicyClause, PolicyVersion

_WORD = re.compile(r"[a-z0-9]+")
STOPWORDS = frozenset(
    "a an and are as at be by for from has have in is it its may must no not of on or the to was were with "
    "without above below than that this which who before after each every any all only".split()
)
MAX_KEYWORD_HITS = 2
MIN_KEYWORD_SCORE = 2


@dataclass
class RetrievedClause:
    clause: PolicyClause
    source: str  # "rule_mapping" or "keyword"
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
    query = f"{finding.rule.name} {finding.rule.description} {finding.title}"
    results.extend(keyword_search(clauses, query, exclude={item.clause.pk for item in results}))
    return results
