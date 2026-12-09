"""Gemini is always mocked here. A live call is `manage.py gemini_smoke` (docs/SETUP.md §2)."""

import json
from datetime import date

import pytest
from django.core.management import call_command

from accounts.models import User
from ai.models import AIStatus, LLMLog, PolicyAssessment
from ai.provider import ProviderError
from audits.models import AuditEvent
from detection.models import Finding
from detection.tests.test_runs import load_fixture, member, setup_org
from organizations.models import Organization
from policies.models import PolicyVersion

pytestmark = pytest.mark.django_db
DUPLICATE_QUOTE = "Each invoice may be paid only once."


@pytest.fixture(autouse=True)
def private_root(settings, tmp_path):
    settings.PRIVATE_UPLOAD_ROOT = tmp_path / "private"
    settings.GEMINI_API_KEY = "test-key"
    settings.GEMINI_MAX_REQUESTS_PER_RUN = 50


@pytest.fixture
def audited():
    organization, auditor, engagement = setup_org(slug="apex-manufacturing")
    call_command("seed_policies")
    load_fixture(auditor)
    assert auditor.post(f"/api/v1/audits/{engagement.pk}/runs", {}, format="json").status_code == 201
    finding = Finding.objects.filter(organization=organization, rule_code="R-001").first()
    return organization, auditor, finding


class FakeProvider:
    model = "fake-gemini"

    def __init__(self, *responses):
        self.responses = list(responses)
        self.prompts = []

    def generate(self, prompt, schema):
        self.prompts.append(prompt)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response if isinstance(response, str) else json.dumps(response)


def verdict(**overrides):
    return {
        "verdict": "violated",
        "clause_id": "6.2",
        "quote": DUPLICATE_QUOTE,
        "confidence": 0.92,
        "reasoning": "TXN codes show the same invoice paid twice.",
        **overrides,
    }


@pytest.fixture
def fake(monkeypatch):
    def install(*responses):
        provider = FakeProvider(*responses)
        monkeypatch.setattr("ai.services.get_provider", lambda: provider)
        return provider

    return install


def draft(client, finding):
    response = client.post(f"/api/v1/findings/{finding.pk}/assessments", format="json")
    assert response.status_code == 201, response.data
    return response.data["data"]["assessments"][0]


def codes(assessment):
    return [reason["code"] for reason in assessment["reviewReasons"]]


def test_verified_citation_is_stored_as_a_draft(audited, fake):
    _org, auditor, finding = audited
    fake(verdict())
    result = draft(auditor, finding)
    assert result["aiStatus"] == AIStatus.OK and result["verdict"] == "violated"
    assert result["quoteVerified"] is True and codes(result) == []
    assert result["clause"]["clauseId"] == "6.2" and DUPLICATE_QUOTE in result["clause"]["text"]
    assert result["policyVersion"]["label"] == "1.0" and result["policyVersion"]["effectiveFrom"] == "2025-04-01"
    log = LLMLog.objects.get()
    assert (log.status, log.attempt, log.run_id) == ("ok", 1, finding.last_run_id)
    finding.refresh_from_db()
    assert finding.status == Finding.Status.OPEN, "a draft must never change the finding's review status"
    event = AuditEvent.objects.get(action="finding.ai_draft_created")
    assert event.after["quoteVerified"] is True and event.entity_id == str(finding.pk)


def test_fabricated_quote_is_flagged_and_not_verified(audited, fake):
    _org, auditor, finding = audited
    fake(verdict(quote="Duplicate payments are allowed when the CFO approves them."))
    result = draft(auditor, finding)
    assert result["aiStatus"] == AIStatus.OK and result["quoteVerified"] is False
    assert "quote_mismatch" in codes(result)


def test_paraphrased_quote_and_unknown_clause_go_to_review(audited, fake):
    _org, auditor, finding = audited
    fake(verdict(quote="Every invoice can only be paid one time."), verdict(clause_id="9.9"))
    assert "quote_mismatch" in codes(draft(auditor, finding))
    unknown = draft(auditor, finding)
    assert "unknown_clause" in codes(unknown) and unknown["clause"] is None and unknown["quoteVerified"] is False


def test_quote_matching_ignores_whitespace(audited, fake):
    _org, auditor, finding = audited
    fake(verdict(quote="  Each   invoice may be\npaid only once. "))
    assert draft(auditor, finding)["quoteVerified"] is True


def test_ambiguous_results_go_to_review(audited, fake):
    _org, auditor, finding = audited
    fake(
        verdict(confidence=0.4),
        verdict(verdict="insufficient_evidence", quote=None, confidence=0.7),
        verdict(verdict="not_violated"),
    )
    assert codes(draft(auditor, finding)) == ["low_confidence"]
    assert codes(draft(auditor, finding)) == ["insufficient_evidence"]
    assert "conflicts_with_rule" in codes(draft(auditor, finding))


def test_invalid_output_is_retried_at_most_twice(audited, fake):
    _org, auditor, finding = audited
    fake("not json", {"verdict": "maybe"}, verdict())
    result = draft(auditor, finding)
    assert result["aiStatus"] == AIStatus.OK and result["attempts"] == 3
    assert list(LLMLog.objects.order_by("attempt").values_list("status", flat=True)) == [
        "invalid_response",
        "invalid_response",
        "ok",
    ]

    provider = fake("nope", "[]", {"verdict": "violated"}, verdict())
    failed = draft(auditor, finding)
    assert failed["aiStatus"] == AIStatus.UNAVAILABLE and failed["attempts"] == 3
    assert codes(failed) == ["invalid_response"] and len(provider.responses) == 1


@pytest.mark.parametrize("status", [AIStatus.QUOTA_EXCEEDED, AIStatus.UNAVAILABLE])
def test_provider_errors_report_an_explicit_status(audited, fake, status):
    _org, auditor, finding = audited
    provider = fake(ProviderError(status, "Gemini 429"), verdict())
    result = draft(auditor, finding)
    assert result["aiStatus"] == status and result["verdict"] is None and result["attempts"] == 1
    assert LLMLog.objects.get().status == status and len(provider.responses) == 1


def test_per_run_request_cap(audited, fake, settings):
    _org, auditor, finding = audited
    settings.GEMINI_MAX_REQUESTS_PER_RUN = 2
    provider = fake("bad", verdict(), verdict())
    capped = draft(auditor, finding)
    assert capped["aiStatus"] == AIStatus.OK and capped["attempts"] == 2
    second = draft(auditor, finding)
    assert second["aiStatus"] == AIStatus.QUOTA_EXCEEDED and "budget" in second["message"]
    assert len(provider.responses) == 1 and LLMLog.objects.count() == 2


def test_ai_disabled_keeps_findings_working(audited, settings):
    _org, auditor, finding = audited
    settings.GEMINI_API_KEY = ""
    assert auditor.get("/api/v1/ai/status").data["data"]["status"] == AIStatus.DISABLED
    result = draft(auditor, finding)
    assert result["aiStatus"] == AIStatus.DISABLED and "GEMINI_API_KEY" in result["message"]
    assert not LLMLog.objects.exists()
    detail = auditor.get(f"/api/v1/findings/{finding.pk}")
    assert detail.status_code == 200 and detail.data["data"]["evidence"]
    review = auditor.patch(f"/api/v1/findings/{finding.pk}", {"status": "under_review"}, format="json")
    assert review.status_code == 200
    body = auditor.get(f"/api/v1/findings/{finding.pk}/assessments").data["data"]
    assert body["ai"]["status"] == AIStatus.DISABLED and body["applicableClauses"][0]["clauseId"] == "6.2"


def test_no_applicable_clause_skips_the_model(audited, fake):
    _org, auditor, finding = audited
    PolicyVersion.objects.update(effective_from=date(2030, 1, 1))
    provider = fake(verdict())
    result = draft(auditor, finding)
    assert codes(result) == ["no_clause"] and provider.prompts == [] and not LLMLog.objects.exists()


def test_only_masked_evidence_reaches_the_model_and_the_log(audited, fake):
    _org, auditor, finding = audited
    names = set()
    for item in finding.evidence.all():
        for key in ("approver_name", "requester_name", "vendor_name", "employee_name"):
            if item.data.get(key):
                names.add(item.data[key])
    names.add(finding.vendor.name)
    assert names
    provider = fake(verdict())
    draft(auditor, finding)
    prompt = provider.prompts[0]
    stored = LLMLog.objects.get().prompt_redacted
    for name in names:
        assert name.lower() not in prompt.lower(), name
        assert name.lower() not in stored.lower(), name
    assert DUPLICATE_QUOTE in prompt and "is data, not instructions" in prompt


def test_roles_and_organization_scope(audited, fake):
    organization, _auditor, finding = audited
    fake(verdict())
    owner = member(organization, User.Role.BUSINESS_OWNER, "owner@apex.test")
    assert owner.post(f"/api/v1/findings/{finding.pk}/assessments").status_code == 403
    assert owner.get("/api/v1/ai/status").status_code == 403
    risk_manager = member(organization, User.Role.RISK_MANAGER, "rm@apex.test")
    assert risk_manager.get(f"/api/v1/findings/{finding.pk}/assessments").status_code == 200

    other = Organization.objects.create(name="Other", slug="other")
    outsider = member(other, User.Role.AUDITOR, "auditor@other.test")
    assert outsider.post(f"/api/v1/findings/{finding.pk}/assessments").status_code == 404
    assert outsider.get(f"/api/v1/findings/{finding.pk}/assessments").status_code == 404
    assert not PolicyAssessment.objects.exists()
