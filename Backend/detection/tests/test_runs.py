import json
from datetime import date
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from accounts.models import User
from audits.models import AuditEngagement, AuditEvent
from detection.evaluation import evaluate_run
from detection.models import AuditRun, Finding, FindingEvidence, RuleExecution
from organizations.models import Department, Membership, Organization

pytestmark = pytest.mark.django_db
ROOT = Path(__file__).resolve().parents[3]
FIXTURE = ROOT / "data" / "fixtures" / "p2p-500"
DEPARTMENTS = ("PROC", "FIN", "AP", "PROD", "QA", "SCM", "WH", "MNT", "SALES", "HR", "IT", "RND")


@pytest.fixture(autouse=True)
def private_root(settings, tmp_path):
    settings.PRIVATE_UPLOAD_ROOT = tmp_path / "private"


def member(organization, role, email):
    user = User.objects.create_user(email, "x", first_name=role.label, last_name="User", role=role)
    Membership.objects.create(user=user, organization=organization)
    client = APIClient()
    client.force_authenticate(user)
    return client


def setup_org(slug="apex"):
    organization = Organization.objects.create(name=slug, slug=slug)
    for code in DEPARTMENTS:
        Department.objects.create(organization=organization, code=code, name=code)
    auditor = member(organization, User.Role.AUDITOR, f"auditor@{slug}.test")
    engagement = AuditEngagement.objects.create(
        organization=organization,
        name="FY26 P2P audit",
        department=Department.objects.get(organization=organization, code="PROC"),
        process="Procure to pay",
        period_start=date(2025, 4, 1),
        period_end=date(2026, 3, 31),
    )
    return organization, auditor, engagement


def load_fixture(client):
    files = [SimpleUploadedFile(p.name, p.read_bytes(), content_type="text/csv") for p in sorted(FIXTURE.glob("*.csv"))]
    created = client.post("/api/v1/datasets", {"name": "P2P", "files": files}, format="multipart")
    dataset_id = created.data["data"]["datasetId"]
    result = client.post(f"/api/v1/datasets/{dataset_id}/validate", {}, format="json").data["data"]
    assert result["status"] == "loaded"
    return result


@pytest.fixture
def audited():
    organization, auditor, engagement = setup_org()
    load_fixture(auditor)
    response = auditor.post(f"/api/v1/audits/{engagement.pk}/runs", {}, format="json")
    assert response.status_code == 201, response.data
    return organization, auditor, engagement, response.data["data"]


def test_run_completes_and_records_versions(audited):
    _org, auditor, engagement, run = audited
    assert run["status"] == "completed" and run["progress"] == 100
    assert run["number"] == 1 and run["modelVersion"] == "rules-v1"
    assert set(run["ruleVersions"]) == {
        "R-001",
        "R-002",
        "R-003",
        "R-004",
        "R-005",
        "R-006",
        "R-007",
        "R-008",
        "R-009",
        "R-010",
        "R-011",
        "R-013",
        "R-014",
    }
    assert {e["status"] for e in run["executions"]} == {"completed"}
    assert run["summary"]["findings"] == Finding.objects.filter(engagement=engagement).count() > 0

    polled = auditor.get(f"/api/v1/runs/{run['id']}").data["data"]
    assert polled["status"] == "completed" and len(polled["executions"]) == len(run["ruleVersions"])
    history = auditor.get(f"/api/v1/audits/{engagement.pk}/runs").data["data"]
    assert [r["id"] for r in history] == [run["id"]]
    actions = set(AuditEvent.objects.filter(entity_type="audit_run").values_list("action", flat=True))
    assert actions == {"run.started", "run.completed"}


def test_recall_on_500_row_labels(audited):
    _org, _auditor, _engagement, run = audited
    metrics = evaluate_run(AuditRun.objects.get(pk=run["id"]), FIXTURE / "ground_truth" / "labels.csv")
    print(json.dumps(metrics, indent=2))  # noqa: T201 - recorded in the implementation plan
    assert metrics["anomalies"] == 11
    assert metrics["recall"] >= 0.9, metrics["missed"]
    assert metrics["falsePositiveRate"] <= 0.05


def test_retry_does_not_duplicate_findings(audited):
    _org, auditor, engagement, first = audited
    before = set(Finding.objects.filter(engagement=engagement).values_list("fingerprint", flat=True))
    evidence_before = FindingEvidence.objects.filter(finding__engagement=engagement).count()
    finding = Finding.objects.filter(engagement=engagement).first()
    auditor.patch(f"/api/v1/findings/{finding.pk}", {"status": "under_review", "reviewNote": "Checking"}, format="json")

    second = auditor.post(f"/api/v1/audits/{engagement.pk}/runs", {}, format="json").data["data"]
    assert second["number"] == 2 and second["summary"]["newFindings"] == 0
    after = set(Finding.objects.filter(engagement=engagement).values_list("fingerprint", flat=True))
    assert after == before
    assert Finding.objects.filter(engagement=engagement).count() == len(before)
    assert FindingEvidence.objects.filter(finding__engagement=engagement).count() == evidence_before
    finding.refresh_from_db()
    assert finding.status == "under_review" and finding.review_note == "Checking"
    assert str(finding.first_run_id) == first["id"] and str(finding.last_run_id) == second["id"]
    assert RuleExecution.objects.filter(run_id=second["id"]).count() == len(first["ruleVersions"])


def test_r001_finding_has_evidence_and_rule(audited):
    _org, auditor, _engagement, _run = audited
    rows = auditor.get("/api/v1/findings", {"rule": "R-001"}).data
    assert rows["pagination"]["total"] == 1
    detail = auditor.get(f"/api/v1/findings/{rows['data'][0]['id']}").data["data"]
    assert detail["rule"]["code"] == "R-001" and detail["rule"]["policyClause"] == "6.2"
    assert detail["severity"] == "high" and detail["riskScore"] >= 80
    roles = {item["role"] for item in detail["evidence"]}
    assert roles == {"flagged", "related", "reference"}
    flagged = [item for item in detail["evidence"] if item["role"] == "flagged"]
    assert all(item["transactionId"] for item in flagged)
    assert all(item["data"]["bank_account"].startswith("X") for item in flagged)


def test_findings_filters_and_review(audited):
    _org, auditor, _engagement, _run = audited
    high = auditor.get("/api/v1/findings", {"severity": "high", "pageSize": 200}).data["data"]
    assert high and all(row["severity"] == "high" for row in high)
    scores = [row["riskScore"] for row in auditor.get("/api/v1/findings", {"pageSize": 200}).data["data"]]
    assert scores == sorted(scores, reverse=True)
    options = auditor.get("/api/v1/findings/filters").data["data"]
    assert {"R-001", "R-003", "R-004"} <= {rule["code"] for rule in options["rules"]}
    assert auditor.get("/api/v1/findings", {"severity": "critical"}).status_code == 400

    finding_id = high[0]["id"]
    approved = auditor.patch(f"/api/v1/findings/{finding_id}", {"status": "confirmed_exception"}, format="json")
    assert approved.status_code == 400
    smuggled = auditor.patch(f"/api/v1/findings/{finding_id}", {"riskScore": 1}, format="json")
    assert smuggled.status_code == 400
    ok = auditor.patch(f"/api/v1/findings/{finding_id}", {"status": "under_review"}, format="json")
    assert ok.status_code == 200 and ok.data["data"]["status"] == "under_review"
    assert AuditEvent.objects.filter(entity_type="finding", entity_id=finding_id, action="finding.reviewed").exists()


def test_dashboard_deduplicates_exposure(audited):
    organization, auditor, _engagement, _run = audited
    body = auditor.get("/api/v1/dashboard").data["data"]
    assert body["auditedVolume"]["count"] == 500
    assert 0 < body["flaggedVolume"]["count"] < 500
    exposure = float(body["potentialExposure"]["amount"])
    gross = float(body["potentialExposure"]["grossAmount"])
    assert 0 < exposure <= gross
    # The 500-row fixture posts from Apr 2025 to Jul 2026 (16 months, IST).
    months = [row["month"] for row in body["trend"]]
    assert months == sorted(months) and months[0] == "2025-04" and len(months) == 16
    assert sum(row["auditedCount"] for row in body["trend"]) == 500
    assert sum(row["flaggedCount"] for row in body["trend"]) == body["flaggedVolume"]["count"]
    assert body["riskByDepartment"]
    assert sum(d["flaggedTransactions"] for d in body["riskByDepartment"]) == body["flaggedVolume"]["count"]
    assert body["findings"]["total"] == Finding.objects.filter(organization=organization).count()
    assert body["latestRun"]["number"] == 1


def test_scope_and_role_denials(audited):
    _org, _auditor, engagement, run = audited
    other_org, other_auditor, _other = setup_org("other")
    finding = Finding.objects.filter(engagement=engagement).first()
    assert other_auditor.get(f"/api/v1/findings/{finding.pk}").status_code == 404
    assert other_auditor.get(f"/api/v1/runs/{run['id']}").status_code == 404
    assert other_auditor.get("/api/v1/findings").data["pagination"]["total"] == 0
    assert other_auditor.post(f"/api/v1/audits/{engagement.pk}/runs", {}, format="json").status_code == 404
    assert other_auditor.get("/api/v1/dashboard").data["data"]["datasetVersion"] is None

    owner = member(engagement.organization, User.Role.BUSINESS_OWNER, "owner@apex.test")
    assert owner.get("/api/v1/findings").status_code == 403
    assert owner.get(f"/api/v1/findings/{finding.pk}").status_code == 403
    assert owner.get("/api/v1/dashboard").status_code == 403
    assert owner.post(f"/api/v1/audits/{engagement.pk}/runs", {}, format="json").status_code == 403
    assert APIClient().get("/api/v1/findings").status_code == 401


def test_run_requires_a_loaded_dataset():
    _org, auditor, engagement = setup_org()
    response = auditor.post(f"/api/v1/audits/{engagement.pk}/runs", {}, format="json")
    assert response.status_code == 409
    assert not AuditRun.objects.exists()
