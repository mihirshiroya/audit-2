from datetime import date
from types import SimpleNamespace

import pytest
from django.core.management import call_command

from accounts.models import User
from ai.evaluation import evaluate_retrieval
from policies.embeddings import HashingEmbedder, cosine
from policies.models import ClauseEmbedding, PolicyClause
from policies.retrieval import clauses_for_finding, search_clauses

from .documents import txt_policy
from .test_policies import member, org, private_root, upload  # noqa: F401

pytestmark = pytest.mark.django_db


@pytest.fixture
def embeddings_on(settings):
    settings.POLICY_EMBEDDINGS = "hashing"


def _finding(org, clause="3.4", title="Approval above grade limit"):  # noqa: F811
    rule = SimpleNamespace(policy_clause=clause, name="Approval limit breach", description="Approved above the limit")
    return SimpleNamespace(organization=org, occurred_on=date(2025, 6, 1), rule=rule, title=title)


def test_hashing_embedder_is_deterministic_and_normalized():
    embedder = HashingEmbedder()
    first, second = embedder.embed_passages(["Duplicate invoice payment", "Duplicate invoice payment"])
    assert first == second and len(first) == 384
    assert cosine(first, first) == pytest.approx(1.0)
    assert cosine(first, embedder.embed_query("travel allowance for interns")) < 0.5


def test_upload_embeds_each_clause_once(org, embeddings_on):  # noqa: F811
    upload(member(org, User.Role.AUDITOR), txt_policy())
    assert ClauseEmbedding.objects.count() == PolicyClause.objects.count() > 0
    assert set(ClauseEmbedding.objects.values_list("model", flat=True)) == {"hashing-384"}
    call_command("embed_policy_clauses")
    assert ClauseEmbedding.objects.count() == PolicyClause.objects.count()


def test_findings_use_vector_retrieval_after_the_mapped_clause(org, embeddings_on):  # noqa: F811
    upload(member(org, User.Role.AUDITOR), txt_policy())
    results = clauses_for_finding(_finding(org, title="Duplicate payment of the same invoice"))
    assert results[0].source == "rule_mapping" and results[0].clause.clause_id == "3.4"
    assert len(results) <= 5
    assert all(item.source == "vector" for item in results[1:])
    assert "3.4" not in [item.clause.clause_id for item in results[1:]]


def test_missing_vectors_are_built_lazily_and_keyword_is_the_fallback(org, settings):  # noqa: F811
    upload(member(org, User.Role.AUDITOR), txt_policy())
    assert not ClauseEmbedding.objects.exists()
    keyword = clauses_for_finding(_finding(org))
    assert all(item.source == "keyword" for item in keyword[1:])

    settings.POLICY_EMBEDDINGS = "hashing"
    hits = search_clauses(org, "invoice paid twice duplicate payment", on=date(2025, 6, 1))
    assert ClauseEmbedding.objects.exists()
    assert hits and hits[0].clause.clause_id == "6.2"


def test_search_is_scoped_to_the_organization(org, embeddings_on):  # noqa: F811
    from organizations.models import Organization

    other = Organization.objects.create(name="Other", slug="other")
    upload(member(other, User.Role.AUDITOR, "a@other.test"), txt_policy())
    assert search_clauses(org, "duplicate invoice payment", on=date(2025, 6, 1)) == []


def test_evaluation_compares_methods(settings):
    settings.POLICY_EMBEDDINGS = "hashing"
    result = evaluate_retrieval()
    methods = [item["key"] for item in result["comparison"]]
    assert methods == ["keyword", "vector"]
    assert result["key"] == "vector" and result["embeddingModel"] == "hashing-384"
    for item in result["comparison"]:
        assert 0 <= item["hitAt5"] <= 1 and item["hitAt1"] <= item["hitAt3"] <= item["hitAt5"]
        assert 0 <= item["mrr"] <= 1
