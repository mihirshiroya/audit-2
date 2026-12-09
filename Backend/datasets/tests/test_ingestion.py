from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from accounts.models import User
from audits.models import AuditEvent
from datasets import services
from datasets.models import DatasetVersion
from ledger.models import Transaction, Vendor
from organizations.models import Department, Membership, Organization

pytestmark = pytest.mark.django_db
FIXTURE = Path(__file__).resolve().parents[3] / "data" / "fixtures" / "p2p-500"
DEPARTMENTS = ("PROC", "FIN", "AP", "PROD", "QA", "SCM", "WH", "MNT", "SALES", "HR", "IT", "RND")


@pytest.fixture(autouse=True)
def private_root(settings, tmp_path):
    settings.PRIVATE_UPLOAD_ROOT = tmp_path / "private"


@pytest.fixture
def org():
    organization = Organization.objects.create(name="Apex", slug="apex")
    for code in DEPARTMENTS:
        Department.objects.create(organization=organization, code=code, name=code)
    return organization


def member(org, role, email):
    user = User.objects.create_user(email, "x", first_name="T", last_name="U", role=role)
    Membership.objects.create(user=user, organization=org)
    client = APIClient()
    client.force_authenticate(user)
    return client


@pytest.fixture
def auditor(org):
    return member(org, User.Role.AUDITOR, "auditor@apex.test")


def fixture_files(*skip):
    return [
        SimpleUploadedFile(path.name, path.read_bytes(), content_type="text/csv")
        for path in sorted(FIXTURE.glob("*.csv"))
        if path.stem not in skip and path.stem != "labels"
    ]


def upload(client, files, name="FY26 P2P"):
    return client.post("/api/v1/datasets", {"name": name, "files": files}, format="multipart")


def test_fixture_uploads_validates_and_loads(auditor, org):
    response = upload(auditor, fixture_files())
    assert response.status_code == 201, response.data
    dataset_id = response.data["data"]["datasetId"]
    version_id = response.data["data"]["id"]
    assert response.data["data"]["status"] == "uploaded"
    stored = Path(services._storage_dir(DatasetVersion.objects.get(pk=version_id)))
    assert (stored / "transactions.csv").exists()

    result = auditor.post(f"/api/v1/datasets/{dataset_id}/validate", {}, format="json")
    assert result.status_code == 200, result.data
    body = result.data["data"]
    assert body["status"] == "loaded", body["profile"]["structuralErrors"]
    assert body["profile"]["files"]["transactions"]["accepted"] == 500
    assert body["profile"]["totals"]["rejected"] == 0
    assert body["profile"]["currencies"] == {"INR": 500}
    assert Transaction.objects.filter(organization=org).count() == 500
    assert set(AuditEvent.objects.values_list("action", flat=True)) >= {"dataset.uploaded", "dataset.validated"}

    again = auditor.post(f"/api/v1/datasets/{dataset_id}/validate", {}, format="json")
    assert again.status_code == 409


def test_labels_file_is_refused(auditor):
    labels = SimpleUploadedFile("labels.csv", b"transaction_id,is_anomaly\nTXN-1,1\n", content_type="text/csv")
    response = upload(auditor, [labels])
    assert response.status_code == 400
    assert "labels.csv" in response.data["errors"]


def test_malformed_csv_is_rejected(auditor):
    broken = SimpleUploadedFile("vendors.csv", b'vendor_code,name\n"VEN-1,unterminated\n', content_type="text/csv")
    response = upload(auditor, [broken])
    assert response.status_code == 400
    assert "vendors.csv" in response.data["errors"]


def test_non_csv_and_binary_are_rejected(auditor):
    excel = SimpleUploadedFile("vendors.xlsx", b"PK\x03\x04", content_type="application/vnd.openxmlformats")
    assert upload(auditor, [excel]).status_code == 400
    binary = SimpleUploadedFile("vendors.csv", b"vendor_code\x00,name\n", content_type="text/csv")
    assert upload(auditor, [binary]).status_code == 400
    image = SimpleUploadedFile("vendors.csv", b"a,b\n", content_type="image/png")
    assert upload(auditor, [image]).status_code == 400


def test_oversized_file_is_rejected(auditor, monkeypatch):
    monkeypatch.setattr(services, "MAX_FILE_BYTES", 64)
    big = SimpleUploadedFile("vendors.csv", b"vendor_code,name\n" + b"VEN-1,Acme\n" * 20, content_type="text/csv")
    response = upload(auditor, [big])
    assert response.status_code == 400
    assert "MB" in response.data["errors"]["vendors.csv"]
    assert not DatasetVersion.objects.exists()


def test_wrong_types_and_unknown_references_reject_rows(auditor, org):
    files = fixture_files("transactions")
    rows = (FIXTURE / "transactions.csv").read_text().splitlines()
    header, first, second, third = rows[0], rows[1].split(","), rows[2].split(","), rows[3].split(",")
    columns = header.split(",")
    first[columns.index("amount")] = "twelve"
    second[columns.index("vendor_code")] = "VEN-99999"
    third[columns.index("currency")] = "XYZ"
    body = "\n".join([header, ",".join(first), ",".join(second), ",".join(third), *rows[4:]]) + "\n"
    files.append(SimpleUploadedFile("transactions.csv", body.encode(), content_type="text/csv"))
    dataset_id = upload(auditor, files).data["data"]["datasetId"]

    profile = auditor.post(f"/api/v1/datasets/{dataset_id}/validate", {}, format="json").data["data"]["profile"]
    assert profile["files"]["transactions"]["rejected"] == 3
    reasons = {(r["row"], r["column"], r["reason"]) for r in profile["rejectedRows"]}
    assert (2, "amount", "Not a number") in reasons
    assert (3, "vendor_code", "Unknown vendor") in reasons
    assert (4, "currency", "Unsupported currency XYZ") in reasons
    assert Transaction.objects.count() == 497


def test_missing_required_file_and_bad_mapping_are_structural(auditor):
    dataset_id = upload(auditor, fixture_files("transactions")).data["data"]["datasetId"]
    result = auditor.post(
        f"/api/v1/datasets/{dataset_id}/validate", {"mapping": {"vendors": {"name": "nope"}}}, format="json"
    ).data["data"]
    assert result["status"] == "rejected"
    errors = " ".join(result["profile"]["structuralErrors"])
    assert "transactions.csv is required" in errors
    assert "'nope'" in errors
    assert not Vendor.objects.exists()


def test_column_mapping_accepts_erp_headers(auditor):
    files = fixture_files("vendors")
    text = (FIXTURE / "vendors.csv").read_text().replace("vendor_code,", "LIFNR,", 1)
    files.append(SimpleUploadedFile("vendors.csv", text.encode(), content_type="text/csv"))
    data = upload(auditor, files).data["data"]
    vendors = next(f for f in data["files"] if f["kind"] == "vendors")
    assert vendors["columnMapping"]["vendor_code"] == "LIFNR"


def test_rejected_row_values_are_masked(auditor):
    files = fixture_files("employees")
    rows = (FIXTURE / "employees.csv").read_text().splitlines()
    import csv
    import io

    parsed = list(csv.reader(io.StringIO("\n".join(rows))))
    parsed[1][parsed[0].index("bank_account")] = "1234567890123456789012345678901234567"
    out = io.StringIO()
    csv.writer(out).writerows(parsed)
    files.append(SimpleUploadedFile("employees.csv", out.getvalue().encode(), content_type="text/csv"))
    dataset_id = upload(auditor, files).data["data"]["datasetId"]
    profile = auditor.post(f"/api/v1/datasets/{dataset_id}/validate", {}, format="json").data["data"]["profile"]
    shown = next(r for r in profile["rejectedRows"] if r["column"] == "bank_account")
    assert shown["value"].startswith("XXXX") and "123456789012" not in shown["value"]


def test_permissions_and_organization_scope(org, auditor):
    business_owner = member(org, User.Role.BUSINESS_OWNER, "owner@apex.test")
    assert business_owner.get("/api/v1/datasets").status_code == 403
    dataset_id = upload(auditor, fixture_files()).data["data"]["datasetId"]

    other = Organization.objects.create(name="Other", slug="other")
    outsider = member(other, User.Role.AUDITOR, "auditor@other.test")
    assert outsider.get("/api/v1/datasets").data["data"] == []
    assert outsider.post(f"/api/v1/datasets/{dataset_id}/validate", {}, format="json").status_code == 404
