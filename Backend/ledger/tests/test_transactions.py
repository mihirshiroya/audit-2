import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from accounts.models import User
from ledger.models import Transaction
from organizations.models import Department, Membership, Organization

pytestmark = pytest.mark.django_db
ROOT = Path(__file__).resolve().parents[3]
DEPARTMENTS = ("PROC", "FIN", "AP", "PROD", "QA", "SCM", "WH", "MNT", "SALES", "HR", "IT", "RND")


@pytest.fixture(autouse=True)
def private_root(settings, tmp_path):
    settings.PRIVATE_UPLOAD_ROOT = tmp_path / "private"


def org_with_auditor(slug="apex"):
    organization = Organization.objects.create(name=slug, slug=slug)
    for code in DEPARTMENTS:
        Department.objects.create(organization=organization, code=code, name=code)
    user = User.objects.create_user(f"auditor@{slug}.test", "x", first_name="A", last_name="U", role=User.Role.AUDITOR)
    Membership.objects.create(user=user, organization=organization)
    client = APIClient()
    client.force_authenticate(user)
    return organization, client


def load(client, directory):
    files = [
        SimpleUploadedFile(p.name, p.read_bytes(), content_type="text/csv")
        for p in sorted(Path(directory).glob("*.csv"))
        if p.stem != "labels"
    ]
    dataset_id = client.post("/api/v1/datasets", {"name": "P2P", "files": files}, format="multipart").data["data"][
        "datasetId"
    ]
    result = client.post(f"/api/v1/datasets/{dataset_id}/validate", {}, format="json").data["data"]
    assert result["status"] == "loaded"
    return result


@pytest.fixture
def loaded():
    org, client = org_with_auditor()
    load(client, ROOT / "data" / "fixtures" / "p2p-500")
    return org, client


def test_list_paginates_and_filters(loaded):
    org, client = loaded
    page = client.get("/api/v1/transactions", {"pageSize": 50}).data
    assert page["pagination"]["total"] == 500 and len(page["data"]) == 50
    first = page["data"][0]
    assert first["vendor"]["name"] and first["department"]["code"]
    posting = [row["postingDate"] for row in page["data"]]
    assert posting == sorted(posting, reverse=True)

    vendor = first["vendor"]["id"]
    by_vendor = client.get("/api/v1/transactions", {"vendor": vendor, "pageSize": 200}).data["data"]
    assert by_vendor and all(row["vendor"]["id"] == vendor for row in by_vendor)

    department = Department.objects.get(organization=org, code="PROC")
    by_department = client.get("/api/v1/transactions", {"department": str(department.pk), "pageSize": 200}).data
    assert by_department["pagination"]["total"] == Transaction.objects.filter(department=department).count()

    ranged = client.get("/api/v1/transactions", {"amountMin": 100000, "amountMax": 200000, "pageSize": 200}).data
    assert all(100000 <= float(row["amount"]) <= 200000 for row in ranged["data"])

    dated = client.get("/api/v1/transactions", {"dateFrom": "2025-06-01", "dateTo": "2025-06-30", "pageSize": 200})
    assert all(row["postingDate"].startswith("2025-06") for row in dated.data["data"])

    ascending = client.get("/api/v1/transactions", {"ordering": "amount"}).data["data"]
    assert [float(r["amount"]) for r in ascending] == sorted(float(r["amount"]) for r in ascending)

    assert client.get("/api/v1/transactions", {"vendor": "not-a-uuid"}).status_code == 400
    assert client.get("/api/v1/transactions", {"amountMin": "abc"}).status_code == 400


def test_detail_expands_related_records_and_masks_accounts(loaded):
    _, client = loaded
    txn = Transaction.objects.exclude(purchase_order=None).exclude(payment=None).first()
    body = client.get(f"/api/v1/transactions/{txn.pk}").data["data"]
    assert body["purchaseOrder"]["number"] == txn.purchase_order.number
    assert body["purchaseOrder"]["items"]
    assert body["invoice"]["code"] == txn.invoice.code
    assert body["payment"]["bankAccount"].startswith("XXXX")
    assert body["vendor"]["bankHistory"]
    assert all(b["accountNumber"].startswith("XXXX") for b in body["vendor"]["bankHistory"])
    assert "address" not in body["vendor"]


def test_filters_endpoint(loaded):
    _, client = loaded
    data = client.get("/api/v1/transactions/filters").data["data"]
    assert data["datasetVersion"] and data["vendors"] and data["departments"]
    assert "posted" in data["statuses"]


def test_other_organizations_cannot_see_transactions(loaded):
    _, other = org_with_auditor("other")
    assert other.get("/api/v1/transactions").data["pagination"]["total"] == 0
    txn = Transaction.objects.first()
    assert other.get(f"/api/v1/transactions/{txn.pk}").status_code == 404


def test_business_owner_is_denied(loaded):
    org, _ = loaded
    user = User.objects.create_user("owner@apex.test", "x", role=User.Role.BUSINESS_OWNER)
    Membership.objects.create(user=user, organization=org)
    client = APIClient()
    client.force_authenticate(user)
    assert client.get("/api/v1/transactions").status_code == 403


@pytest.mark.skipif(os.environ.get("SKIP_PERF") == "1", reason="performance check disabled")
def test_p95_under_500ms_on_10k_rows(tmp_path):
    out = tmp_path / "p2p-10k"
    subprocess.run(
        [
            sys.executable,
            str(ROOT / "data" / "generator" / "generate.py"),
            "--rows",
            "10000",
            "--seed",
            "7",
            "--out",
            str(out),
        ],
        check=True,
        capture_output=True,
    )
    _, client = org_with_auditor("perf")
    result = load(client, out)
    assert result["profile"]["files"]["transactions"]["accepted"] >= 9900
    queries = [
        {},
        {"pageSize": 100},
        {"page": 40},
        {"amountMin": 50000},
        {"dateFrom": "2025-09-01", "dateTo": "2025-12-31"},
        {"search": "pump"},
        {"ordering": "amount"},
        {"status": "posted", "pageSize": 200},
    ]
    timings = []
    for _ in range(5):
        for params in queries:
            start = time.perf_counter()
            assert client.get("/api/v1/transactions", params).status_code == 200
            timings.append(time.perf_counter() - start)
    p95 = statistics.quantiles(timings, n=20)[18]
    assert p95 < 0.5, f"p95 {p95 * 1000:.0f} ms"
