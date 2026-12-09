from datetime import date
from types import SimpleNamespace

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from rest_framework.test import APIClient

from accounts.models import User
from audits.models import AuditEvent
from organizations.models import Membership, Organization
from policies.models import Policy, PolicyClause, PolicyVersion
from policies.parsing import CHUNK_WORDS, parse_document
from policies.retrieval import clauses_for_finding
from policies.services import MAX_POLICY_BYTES

from .documents import docx_policy, pdf_policy, txt_policy

pytestmark = pytest.mark.django_db
DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


@pytest.fixture(autouse=True)
def private_root(settings, tmp_path):
    settings.PRIVATE_UPLOAD_ROOT = tmp_path / "private"


def member(organization, role, email=None):
    user = User.objects.create_user(email or f"{role}@{organization.slug}.test", "x", first_name="T", role=role)
    Membership.objects.create(user=user, organization=organization)
    client = APIClient()
    client.force_authenticate(user)
    return client


@pytest.fixture
def org():
    return Organization.objects.create(name="Apex", slug="apex")


def upload(client, raw, name="policy.txt", content_type="text/plain", **fields):
    body = {"title": "Test policy", "effectiveFrom": "2025-04-01", **fields}
    body["file"] = SimpleUploadedFile(name, raw, content_type=content_type)
    return client.post("/api/v1/policies", body, format="multipart")


# Parsing and upload. -------------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("raw", "name", "content_type", "pages"),
    [
        (txt_policy(), "policy.txt", "text/plain", [1, 1, 1]),
        (pdf_policy(), "policy.pdf", "application/pdf", [1, 1, 2]),
        (docx_policy(), "policy.docx", DOCX_TYPE, [None, None, None]),
    ],
)
def test_upload_splits_numbered_clauses(org, raw, name, content_type, pages):
    auditor = member(org, User.Role.AUDITOR)
    response = upload(auditor, raw, name, content_type, label="2.0")
    assert response.status_code == 201, response.data
    version = PolicyVersion.objects.get()
    assert version.label == "2.0" and version.chunking == "clauses"
    clauses = list(version.clauses.order_by("position"))
    assert [c.clause_id for c in clauses] == ["3.1", "3.4", "6.2"]
    assert [c.page for c in clauses] == pages
    assert clauses[0].section == "Purchasing" and clauses[0].title == "Purchase orders"
    # A continuation line belongs to the clause above it.
    assert clauses[2].text.endswith("Accounts payable must check the invoice number before paying.")
    assert (version.policy.organization_id, version.uploaded_by.role) == (org.pk, User.Role.AUDITOR)
    event = AuditEvent.objects.get(action="policy.version_uploaded")
    assert event.after["clauses"] == 3 and event.entity_id == str(version.pk)


def test_upload_stores_the_file_privately(org, settings):
    upload(member(org, User.Role.AUDITOR), txt_policy())
    version = PolicyVersion.objects.get()
    stored = settings.PRIVATE_UPLOAD_ROOT / version.stored_path
    assert stored.read_bytes() == txt_policy()
    assert str(org.pk) in version.stored_path


def test_unnumbered_document_falls_back_to_overlapping_token_chunks():
    words = [f"word{i}" for i in range(600)]
    document = parse_document(" ".join(words).encode(), "txt")
    assert document.chunking == "tokens"
    assert [c.clause_id for c in document.clauses] == ["chunk-001", "chunk-002", "chunk-003"]
    first, second = (c.text.split() for c in document.clauses[:2])
    assert len(first) == CHUNK_WORDS
    assert first[-40:] == second[:40]


def test_new_version_of_an_existing_policy_increments_the_number(org):
    auditor = member(org, User.Role.AUDITOR)
    upload(auditor, txt_policy())
    policy = Policy.objects.get()
    response = upload(auditor, txt_policy()[:-10], policyId=str(policy.pk), effectiveFrom="2026-01-01")
    assert response.status_code == 201
    assert [v["number"] for v in response.data["data"]["versions"]] == [2, 1]


@pytest.mark.parametrize(
    ("raw", "name", "content_type", "message"),
    [
        (b"MZ\x90\x00", "policy.exe", "application/octet-stream", "Upload a .txt, .pdf or .docx policy."),
        (txt_policy(), "policy.txt", "image/png", "does not match"),
        (b"hello\x00world", "policy.txt", "text/plain", "Binary content"),
        (b"not really a pdf", "policy.pdf", "application/pdf", "not a PDF"),
        (b"plain text", "policy.docx", DOCX_TYPE, "not a Word document"),
        (b"   \n  ", "policy.txt", "text/plain", "No text could be extracted"),
        (b"\xff\xfe\xfa", "policy.txt", "text/plain", "UTF-8"),
    ],
)
def test_upload_rejects_unsafe_or_unreadable_files(org, raw, name, content_type, message):
    response = upload(member(org, User.Role.AUDITOR), raw, name, content_type)
    assert response.status_code == 400
    assert message in response.data["message"]
    assert not PolicyVersion.objects.exists()


def test_upload_rejects_oversized_files_and_bad_dates(org):
    auditor = member(org, User.Role.AUDITOR)
    assert upload(auditor, b"3.1 x\n" * (MAX_POLICY_BYTES // 6 + 1)).status_code == 400
    response = upload(auditor, txt_policy(), effectiveTo="2025-01-01")
    assert response.status_code == 400 and "effectiveTo" in str(response.data)
    assert upload(auditor, txt_policy(), title="").status_code == 400


# Access. -------------------------------------------------------------------------------------------------------
def test_roles_and_organization_scope(org):
    auditor = member(org, User.Role.AUDITOR)
    upload(auditor, txt_policy())
    policy = Policy.objects.get()

    risk_manager = member(org, User.Role.RISK_MANAGER)
    assert risk_manager.get("/api/v1/policies").status_code == 200
    assert upload(risk_manager, txt_policy()).status_code == 403

    owner = member(org, User.Role.BUSINESS_OWNER)
    assert owner.get("/api/v1/policies").status_code == 403
    assert owner.get(f"/api/v1/policies/{policy.pk}/clauses").status_code == 403
    assert APIClient().get("/api/v1/policies").status_code == 401

    other = Organization.objects.create(name="Other", slug="other")
    outsider = member(other, User.Role.AUDITOR)
    assert outsider.get("/api/v1/policies").data["data"] == []
    assert outsider.get(f"/api/v1/policies/{policy.pk}/clauses").status_code == 404
    assert upload(outsider, txt_policy(), policyId=str(policy.pk)).status_code == 404


def test_clause_browser_versions_and_search(org):
    auditor = member(org, User.Role.AUDITOR)
    upload(auditor, txt_policy())
    policy = Policy.objects.get()
    upload(
        auditor,
        txt_policy(["6. Payments", "6.2 Duplicates. Pay once.", "6.3 Two. x", "6.4 Three. y"]),
        policyId=str(policy.pk),
        effectiveFrom="2026-01-01",
    )
    v1 = policy.versions.get(number=1)

    latest = auditor.get(f"/api/v1/policies/{policy.pk}/clauses").data["data"]
    assert latest["version"]["number"] == 2 and latest["clauses"][0]["clauseId"] == "6.2"
    older = auditor.get(f"/api/v1/policies/{policy.pk}/clauses", {"version": str(v1.pk)}).data["data"]
    assert [c["clauseId"] for c in older["clauses"]] == ["3.1", "3.4", "6.2"]
    searched = auditor.get(f"/api/v1/policies/{policy.pk}/clauses", {"version": str(v1.pk), "search": "invoice"})
    assert [c["clauseId"] for c in searched.data["data"]["clauses"]] == ["6.2"]
    assert auditor.get(f"/api/v1/policies/{policy.pk}/clauses", {"version": "nope"}).status_code == 404


# Retrieval. ----------------------------------------------------------------------------------------------------
def _finding(org, occurred_on, clause="6.2"):
    rule = SimpleNamespace(policy_clause=clause, name="Duplicate invoice payment", description="Same invoice paid")
    return SimpleNamespace(organization=org, occurred_on=occurred_on, rule=rule, title="Invoice paid twice")


def test_retrieval_uses_the_version_in_force_on_the_finding_date(org):
    auditor = member(org, User.Role.AUDITOR)
    upload(auditor, txt_policy(), effectiveTo="2025-12-31")
    policy = Policy.objects.get()
    new_text = [
        "6. Payments",
        "6.2 Duplicates. Each invoice is paid once, after a three-way match.",
        "6.3 Other. x",
        "6.4 More. y",
    ]
    upload(auditor, txt_policy(new_text), policyId=str(policy.pk), effectiveFrom="2026-01-01")

    old = clauses_for_finding(_finding(org, date(2025, 6, 1)))
    assert old[0].source == "rule_mapping" and old[0].clause.version.number == 1
    assert old[0].clause.text.startswith("Duplicate payments.")
    new = clauses_for_finding(_finding(org, date(2026, 2, 1)))
    assert new[0].clause.version.number == 2 and "three-way match" in new[0].clause.text
    assert clauses_for_finding(_finding(org, date(2024, 1, 1))) == []


def test_retrieval_adds_keyword_matches_after_the_mapped_clause(org):
    upload(member(org, User.Role.AUDITOR), txt_policy())
    results = clauses_for_finding(_finding(org, date(2025, 6, 1), clause="3.4"))
    assert results[0].clause.clause_id == "3.4" and results[0].source == "rule_mapping"
    assert [r.clause.clause_id for r in results[1:]] == ["6.2"]
    assert all(r.source == "keyword" for r in results[1:])


def test_seed_policies_loads_the_fictional_clauses_once(org):
    org.slug = "apex-manufacturing"
    org.save()
    call_command("seed_policies")
    call_command("seed_policies")
    assert PolicyVersion.objects.count() == 1
    assert set(PolicyClause.objects.values_list("clause_id", flat=True)) == {
        "3.1",
        "3.4",
        "4.2",
        "4.5",
        "5.1",
        "6.2",
        "7.1",
    }
