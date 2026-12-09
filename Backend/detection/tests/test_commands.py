import json
from io import StringIO

import pytest
from django.core.management import call_command

from audits.models import AuditEngagement
from datasets.models import DatasetVersion
from detection.models import AuditRun, Finding
from organizations.models import Organization

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def private_root(settings, tmp_path):
    settings.PRIVATE_UPLOAD_ROOT = tmp_path / "private"
    settings.GEMINI_API_KEY = ""


def test_benchmark_reports_metrics_and_rolls_back(tmp_path):
    out = tmp_path / "bench.json"
    call_command("benchmark_detection", rows=500, seed=42, latency_rounds=1, out=out, stdout=StringIO())
    metrics = json.loads(out.read_text())
    assert metrics["runStatus"] == "completed"
    assert metrics["acceptedTransactions"] == 500
    assert metrics["evaluation"]["recall"] == 1.0
    assert metrics["citation"]["ruleMappingResolved"] == 1.0
    assert metrics["report"]["status"] == 201
    assert metrics["targets"]["detectionUnder60s"] is True
    assert not Organization.objects.filter(slug__startswith="benchmark-").exists()


def test_seed_demo_is_idempotent(monkeypatch, settings):
    settings.DEBUG = True
    monkeypatch.setenv("DEMO_PASSWORD", "demo-password-for-tests")
    call_command("seed_demo", stdout=StringIO())
    call_command("seed_demo", stdout=StringIO())
    organization = Organization.objects.get(slug="apex-manufacturing")
    assert DatasetVersion.objects.filter(dataset__organization=organization, status="loaded").count() == 1
    engagement = AuditEngagement.objects.get(organization=organization)
    run = AuditRun.objects.get(engagement=engagement)
    assert run.status == AuditRun.Status.COMPLETED
    assert Finding.objects.filter(last_run=run).count() > 0
