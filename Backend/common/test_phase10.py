from datetime import timedelta
from io import BytesIO

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from docx import Document
from openpyxl import Workbook, load_workbook

from accounts.models import User
from audits.models import AuditEvent
from controls.models import Control
from controls.services import seed_controls
from detection.models import Finding
from detection.tests.test_review import person
from detection.tests.test_runs import load_fixture, setup_org
from ledger.models import VendorBankHistory
from organizations.models import Organization
from remediation.models import CorrectiveAction

pytestmark = pytest.mark.django_db
R = User.Role


@pytest.fixture
def setup(settings, tmp_path):
    settings.PRIVATE_UPLOAD_ROOT = tmp_path / "uploads"
    organization, auditor, engagement = setup_org()
    owner, owner_client = person(organization, R.BUSINESS_OWNER, "owner@apex.test")
    risk, risk_client = person(organization, R.RISK_MANAGER, "risk@apex.test")
    other_organization = Organization.objects.create(name="Other organization", slug="other")
    _, outsider = person(other_organization, R.ADMIN, "admin@other.test")
    return organization, auditor, engagement, owner, owner_client, risk, risk_client, outsider


def data(response, status=200):
    assert response.status_code == status, response.data
    return response.data["data"]


def test_investigation_case_actions_and_private_file_scope(setup):
    _org, auditor, engagement, _owner, owner_client, risk, _risk_client, outsider = setup
    load_fixture(auditor)
    data(auditor.post(f"/api/v1/audits/{engagement.pk}/runs", {}, format="json"), 201)
    finding = Finding.objects.filter(engagement=engagement).first()
    item = data(
        auditor.post("/api/v1/cases", {"title": "Review flagged payment", "findingIds": [str(finding.pk)]}), 201
    )
    route = f"/api/v1/cases/{item['id']}"
    assert item["findings"][0]["id"] == str(finding.pk)
    assert auditor.get("/api/v1/cases").data["pagination"]["total"] == 1
    assert data(auditor.patch(route, {"assigneeId": risk.pk}))["assignee"]["id"] == risk.pk
    assert outsider.get(route).status_code == 404
    assert owner_client.get("/api/v1/cases").status_code == 403
    assert owner_client.get("/api/v1/cases/options").status_code == 403
    assert owner_client.post(f"{route}/transition", {"status": "under_review"}).status_code == 403
    assert auditor.post(f"{route}/transition", {"status": "closed"}).status_code == 409
    data(auditor.post(f"{route}/transition", {"status": "under_review"}))
    data(auditor.post(f"{route}/comments", {"body": "Asked for matching evidence."}), 201)
    assert owner_client.post(f"{route}/comments", {"body": "Unscoped"}).status_code == 403
    upload = SimpleUploadedFile("evidence.txt", b"Verified sample", "text/plain")
    result = data(auditor.post(f"{route}/attachments", {"file": upload}, format="multipart"), 201)
    file_route = f"{route}/attachments/{result['attachments'][0]['id']}"
    assert b"".join(auditor.get(file_route).streaming_content) == b"Verified sample"
    assert outsider.get(file_route).status_code == 404
    assert owner_client.get(file_route).status_code == 403
    assert owner_client.post(f"{route}/attachments", {}, format="multipart").status_code == 403
    assert {entry["kind"] for entry in result["activity"]} >= {"created", "assigned", "status", "comment", "attachment"}
    assert AuditEvent.objects.filter(action="case.commented").exists()


def test_remediation_owner_scope_review_and_overdue_filter(setup):
    org, auditor, _engagement, owner, owner_client, risk, risk_client, outsider = setup
    other, other_owner = person(org, R.BUSINESS_OWNER, "second@apex.test")
    create = {
        "title": "Prevent repeated payments",
        "ownerId": owner.pk,
        "reviewerId": risk.pk,
        "dueDate": timezone.localdate().isoformat(),
    }
    assert owner_client.post("/api/v1/remediation", create).status_code == 403
    assert owner_client.get("/api/v1/remediation/options").status_code == 403
    item = data(auditor.post("/api/v1/remediation", create), 201)
    data(auditor.post("/api/v1/remediation", {**create, "ownerId": other.pk}), 201)
    route = f"/api/v1/remediation/{item['id']}"
    assert len(data(owner_client.get("/api/v1/remediation"))) == 1
    assert other_owner.get(route).status_code == 404
    assert outsider.get(route).status_code == 403
    assert risk_client.post(f"{route}/start").status_code == 403
    data(owner_client.post(f"{route}/start"))
    CorrectiveAction.objects.filter(pk=item["id"]).update(due_date=timezone.localdate() - timedelta(days=3))
    assert data(owner_client.get("/api/v1/remediation?overdue=1"))[0]["daysOverdue"] == 3
    upload = SimpleUploadedFile("closure.txt", b"Work confirmed", "text/plain")
    assert auditor.post(f"{route}/evidence", {"note": "Unassigned"}, format="multipart").status_code == 403
    result = data(
        owner_client.post(f"{route}/evidence", {"note": "Updated control", "file": upload}, format="multipart"), 201
    )
    file_route = f"{route}/evidence/{result['history'][-1]['id']}"
    assert b"".join(owner_client.get(file_route).streaming_content) == b"Work confirmed"
    assert other_owner.get(file_route).status_code == 404
    review = {"decision": "close", "comment": "Verified corrective work"}
    assert auditor.post(f"{route}/review", review).status_code == 403
    assert owner_client.post(f"{route}/review", review).status_code == 403
    assert data(risk_client.post(f"{route}/review", review))["status"] == "closed"
    assert not data(owner_client.get("/api/v1/remediation?overdue=1"))


def test_vendor_risk_masks_bank_accounts_and_controls_record_distinct_results(setup):
    org, auditor, engagement, _owner, owner_client, _risk, _risk_client, outsider = setup
    load_fixture(auditor)
    data(auditor.post(f"/api/v1/audits/{engagement.pk}/runs", {}, format="json"), 201)
    assert data(auditor.get("/api/v1/vendors?ordering=-totalPaid"))
    bank = VendorBankHistory.objects.filter(organization=org).first()
    vendor_route = f"/api/v1/vendors/{bank.vendor_id}/risk"
    vendor = data(auditor.get(vendor_route))
    assert vendor["monthly"] and vendor["bankTimeline"]
    assert bank.account_number not in {record["accountNumber"] for record in vendor["bankTimeline"]}
    assert outsider.get(vendor_route).status_code == 404
    assert owner_client.get("/api/v1/vendors").status_code == 403

    seed_controls(org)
    control = Control.objects.get(organization=org, code="CTRL-006")
    test_route = f"/api/v1/controls/{control.pk}/tests"
    payload = {
        "engagementId": str(engagement.pk),
        "designResult": "effective",
        "operatingResult": "insufficient_evidence",
        "testedOn": timezone.localdate().isoformat(),
        "procedure": "Inspect the matching workflow",
    }
    assert outsider.get(test_route).status_code == 404
    assert owner_client.get("/api/v1/controls/rcm").status_code == 403
    assert owner_client.post(test_route, payload).status_code == 403
    assert auditor.post(test_route, {**payload, "operatingResult": "effective"}).status_code == 400
    test = data(auditor.post(test_route, payload), 201)
    matrix = data(auditor.get("/api/v1/controls/rcm"))
    row = next(row for row in matrix if row["id"] == str(control.pk))
    assert row["latestTest"]["designResult"] == "effective"
    assert row["latestTest"]["operatingResult"] == "insufficient_evidence"
    assert row["findings"] == len(data(auditor.get("/api/v1/findings?control=CTRL-006"))) > 0
    assert data(auditor.get(test_route))[0]["id"] == test["id"]


def test_settings_are_admin_only_and_run_uses_organization_version(setup):
    org, auditor, engagement, _owner, _owner_client, _risk, _risk_client, outsider = setup
    _, admin = person(org, R.ADMIN, "admin@apex.test")
    route = "/api/v1/settings/rules"
    assert auditor.get(route).status_code == 403
    rules = data(admin.get(route))
    rule = next(rule for rule in rules if rule["code"] == "R-004")
    payload = {"version": rule["version"], "enabled": False, "thresholds": {"po_threshold": 55000}}
    assert auditor.patch(f"{route}/R-004", payload, format="json").status_code == 403
    updated = data(admin.patch(f"{route}/R-004", payload, format="json"))
    assert updated["version"] > rule["version"] and not updated["enabled"]
    assert admin.patch(f"{route}/R-004", payload, format="json").status_code == 409
    assert next(item for item in data(outsider.get(route)) if item["code"] == "R-004") == rule
    load_fixture(auditor)
    run = data(auditor.post(f"/api/v1/audits/{engagement.pk}/runs", {}, format="json"), 201)
    assert run["ruleVersions"]["R-004"] == updated["version"]
    assert next(step for step in run["executions"] if step["rule"] == "R-004")["status"] == "skipped"
    assert AuditEvent.objects.filter(action="rule.configured").count() == 1


def test_synthetic_evaluation_returns_database_independent_aggregates(setup):
    _org, auditor, _engagement, _owner, owner_client, _risk, _risk_client, _outsider = setup
    route = "/api/v1/ai/evaluation"
    assert owner_client.get(route).status_code == 403
    evaluation = data(auditor.get(route))["retrieval"]
    assert len(evaluation["cases"]) == 50 == sum(evaluation["confusion"].values())
    assert evaluation["precisionRecall"]
    assert 0 < evaluation["hitAt5"] <= 1


def test_xlsx_upload_routes_through_existing_validation(setup):
    org, auditor, _engagement, _owner, _owner_client, _risk, _risk_client, _outsider = setup

    def workbook_upload(value):
        workbook = Workbook()
        workbook.active.append(
            [
                "voucher",
                "vendor_account",
                "accounting_date",
                "document_date",
                "amountcur",
                "financial_dimension",
                "currencycode",
            ]
        )
        workbook.active.append(["000126", "VEN-009", "2025-06-01", "2025-06-01", value, "FIN", "INR"])
        stream = BytesIO()
        workbook.save(stream)
        return SimpleUploadedFile("transactions.xlsx", stream.getvalue(), "application/octet-stream")

    response = auditor.post(
        "/api/v1/datasets",
        {
            "name": "Simulated Dynamics",
            "sourceSystem": "dynamics",
            "files": [workbook_upload(100)],
        },
        format="multipart",
    )
    item = data(response, 201)["files"][0]
    assert item["originalName"] == "transactions.xlsx" and item["rowCount"] == 1
    assert item["columnMapping"]["transaction_id"] == "voucher"
    assert item["columnMapping"]["department_code"] == "financial_dimension"
    assert (
        auditor.post(
            "/api/v1/datasets",
            {
                "name": "Simulated Dynamics",
                "files": [workbook_upload("=1+2")],
            },
            format="multipart",
        ).status_code
        == 400
    )
    assert org.datasets.count() == 1


@pytest.mark.parametrize("format", ["docx", "xlsx"])
def test_office_exports_are_versioned_and_downloadable(setup, format):
    _org, auditor, engagement, _owner, owner_client, _risk, _risk_client, outsider = setup
    load_fixture(auditor)
    data(auditor.post(f"/api/v1/audits/{engagement.pk}/runs", {}, format="json"), 201)
    generated = data(auditor.post("/api/v1/reports", {"engagementId": str(engagement.pk), "format": format}), 201)
    route = f"/api/v1/reports/{generated['id']}/file?inline=1"
    file = auditor.get(route)
    assert file["Content-Disposition"].startswith("attachment") and f".{format}" in file["Content-Disposition"]
    contents = BytesIO(b"".join(file.streaming_content))
    if format == "docx":
        assert "Executive summary" in {paragraph.text for paragraph in Document(contents).paragraphs}
    else:
        workbook = load_workbook(contents, read_only=True)
        assert list(workbook["Finding register"].values)[1][1].startswith("R-")
        workbook.close()
    assert outsider.get(route).status_code == 404
    assert owner_client.get(route).status_code == 404
