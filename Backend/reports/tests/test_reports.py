import io
import time
from decimal import Decimal

import pytest
from django.core.management import call_command
from pypdf import PdfReader

from accounts.models import User
from audits.models import AuditEngagement, AuditEvent
from detection.models import Finding
from detection.tests.test_review import person
from detection.tests.test_runs import load_fixture, setup_org
from organizations.models import Department, Organization
from reports.builder import inr
from reports.models import GeneratedReport

pytestmark = pytest.mark.django_db
R = User.Role


@pytest.fixture(autouse=True)
def private_root(settings, tmp_path):
    settings.PRIVATE_UPLOAD_ROOT = tmp_path / "private"
    settings.GEMINI_API_KEY = ""


@pytest.fixture
def world():
    organization, auditor, engagement = setup_org(slug="apex-manufacturing")
    call_command("seed_policies")
    load_fixture(auditor)
    assert auditor.post(f"/api/v1/audits/{engagement.pk}/runs", {}, format="json").status_code == 201
    clients = {R.AUDITOR: auditor}
    for role, email in (
        (R.RISK_MANAGER, "rm@apex.test"),
        (R.ADMIN, "admin@apex.test"),
        (R.BUSINESS_OWNER, "owner@apex.test"),
    ):
        _user, clients[role] = person(organization, role, email)
    return organization, engagement, clients


def review(clients, finding, outcome, comment):
    url = f"/api/v1/findings/{finding.pk}/review"
    body = {"action": "submit", "outcome": outcome, "comment": comment}
    assert clients[R.AUDITOR].post(url, body, format="json").status_code == 200
    assert clients[R.RISK_MANAGER].post(url, {"action": "approve"}, format="json").status_code == 200


def pdf_text(raw: bytes) -> str:
    return "\n".join(page.extract_text() for page in PdfReader(io.BytesIO(raw)).pages)


def generate(client, engagement):
    return client.post("/api/v1/reports", {"engagementId": str(engagement.pk)}, format="json")


def test_report_contains_reviewed_findings_citations_and_exposure_under_15s(world):
    organization, engagement, clients = world
    duplicate = Finding.objects.filter(organization=organization, rule_code="R-001").order_by("-risk_score").first()
    other = Finding.objects.filter(organization=organization).exclude(rule_code="R-001").first()
    review(clients, duplicate, "confirmed_exception", "Invoice paid twice with no reversal.")
    review(clients, other, "false_positive", "Legitimate installment payment.")

    started = time.monotonic()
    response = generate(clients[R.AUDITOR], engagement)
    elapsed = time.monotonic() - started
    assert response.status_code == 201, response.data
    assert elapsed < 15, f"report took {elapsed:.1f}s"
    data = response.data["data"]
    assert data["version"] == 1 and data["pageCount"] >= 3 and data["run"]["number"] == 1
    assert data["summary"]["approvedExceptions"] == 1 and data["summary"]["falsePositives"] == 1
    assert data["summary"]["pending"] == Finding.objects.filter(organization=organization).count() - 2

    file = clients[R.AUDITOR].get(f"/api/v1/reports/{data['id']}/file")
    assert file.status_code == 200 and file["Content-Type"] == "application/pdf"
    assert file["Content-Disposition"].startswith("attachment") and file["Cache-Control"] == "private, no-store"
    raw = b"".join(file.streaming_content)
    assert raw.startswith(b"%PDF") and len(raw) == data["sizeBytes"]
    # Some labels are uppercased by CSS, so compare without case.
    text = pdf_text(raw).lower()
    for expected in (
        "Executive summary",
        "Scope",
        "Methodology",
        "Approved findings",
        "Limitations",
        "Potential exposure",
        "Confirmed loss",
        "Not yet determined",
        "Clause 6.2",
        "Procure-to-Pay Policy v1.0",
        "Invoice paid twice with no reversal.",
        "Closed as false positive",
        "Synthetic demonstration data",
    ):
        assert expected.lower() in text, expected
    assert duplicate.title[:40].lower() in text.replace("\n", " ")
    inline = clients[R.RISK_MANAGER].get(f"/api/v1/reports/{data['id']}/file?inline=1")
    assert inline["Content-Disposition"].startswith("inline")

    event = AuditEvent.objects.get(action="report.generated")
    assert event.entity_id == data["id"] and event.after["sha256"] == data["sha256"]


def test_each_generation_is_a_new_version(world):
    _org, engagement, clients = world
    first = generate(clients[R.AUDITOR], engagement).data["data"]
    second = generate(clients[R.RISK_MANAGER], engagement).data["data"]
    assert (first["version"], second["version"]) == (1, 2)
    listed = clients[R.ADMIN].get("/api/v1/reports").data["data"]["reports"]
    assert [item["version"] for item in listed] == [2, 1]
    assert GeneratedReport.objects.count() == 2


def test_report_needs_a_completed_run(world):
    organization, _engagement, clients = world
    fresh = AuditEngagement.objects.create(
        organization=organization,
        name="No runs yet",
        department=Department.objects.filter(organization=organization).first(),
        process="P2P",
        period_start="2025-04-01",
        period_end="2026-03-31",
    )
    response = generate(clients[R.AUDITOR], fresh)
    assert response.status_code == 409 and "Run detection" in response.data["message"]


@pytest.mark.parametrize(
    ("role", "expected"),
    [(R.AUDITOR, 201), (R.RISK_MANAGER, 201), (R.ADMIN, 201), (R.BUSINESS_OWNER, 403)],
)
def test_generation_roles(world, role, expected):
    _org, engagement, clients = world
    assert generate(clients[role], engagement).status_code == expected


def test_business_owner_scope_and_other_organizations(world):
    _org, engagement, clients = world
    report = generate(clients[R.AUDITOR], engagement).data["data"]

    owner = clients[R.BUSINESS_OWNER].get("/api/v1/reports")
    assert owner.status_code == 200 and owner.data["data"] == {"reports": [], "scoped": True}
    assert clients[R.BUSINESS_OWNER].get(f"/api/v1/reports/{report['id']}").status_code == 404
    assert clients[R.BUSINESS_OWNER].get(f"/api/v1/reports/{report['id']}/file").status_code == 404

    other = Organization.objects.create(name="Other", slug="other")
    _user, outsider = person(other, R.AUDITOR, "auditor@other.test")
    assert outsider.get("/api/v1/reports").data["data"]["reports"] == []
    assert outsider.get(f"/api/v1/reports/{report['id']}/file").status_code == 404
    assert generate(outsider, engagement).status_code == 404


def test_inr_uses_indian_grouping():
    assert inr(Decimal("1234567.5")) == "INR 12,34,567.50"
    assert inr(Decimal("999")) == "INR 999.00"
    assert inr(Decimal("-100000")) == "-INR 1,00,000.00"
    assert inr(None) == "INR 0.00"
