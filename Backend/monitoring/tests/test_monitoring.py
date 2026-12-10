from datetime import date, timedelta

import pytest
from django.utils import timezone

from accounts.models import User
from audits.models import AuditEngagement
from detection.models import AuditRun
from detection.tests.test_review import person
from detection.tests.test_runs import load_fixture, setup_org
from monitoring import tasks
from monitoring.checks import CHECKS, period_for
from monitoring.models import CheckRun, Notification
from organizations.models import Organization
from remediation.models import CorrectiveAction

pytestmark = pytest.mark.django_db
R = User.Role


@pytest.fixture(autouse=True)
def private_root(settings, tmp_path):
    settings.PRIVATE_UPLOAD_ROOT = tmp_path / "private"
    settings.GEMINI_API_KEY = ""


@pytest.fixture
def world():
    organization, auditor_client, engagement = setup_org()
    auditor = User.objects.get(email="auditor@apex.test")
    admin, admin_client = person(organization, R.ADMIN, "admin@apex.test")
    risk, risk_client = person(organization, R.RISK_MANAGER, "risk@apex.test")
    owner, owner_client = person(organization, R.BUSINESS_OWNER, "owner@apex.test")
    other = Organization.objects.create(name="Other", slug="other")
    outsider, outsider_client = person(other, R.ADMIN, "admin@other.test")
    return {
        "org": organization, "engagement": engagement, "auditor": auditor, "auditor_client": auditor_client,
        "admin": admin, "admin_client": admin_client, "risk": risk, "risk_client": risk_client,
        "owner": owner, "owner_client": owner_client, "other": other, "outsider": outsider,
        "outsider_client": outsider_client,
    }


def overdue_action(world, days=3, number=1):
    return CorrectiveAction.objects.create(
        organization=world["org"], number=number, title="Fix vendor master approvals", owner=world["owner"],
        reviewer=world["risk"], due_date=timezone.localdate() - timedelta(days=days),
    )


def test_period_keys_per_cadence():
    day = date(2026, 12, 10)
    assert period_for("day", day) == "2026-12-10"
    assert period_for("week", day) == "2026-W50"
    assert period_for("month", day) == "2026-12"


def test_check_is_idempotent_per_period(world):
    overdue_action(world)
    first = tasks.run_check_for(world["org"], "daily_remediation")
    assert first.status == CheckRun.Status.COMPLETED
    assert first.result == {"overdue": 1, "notifications": 2}
    assert tasks.run_check_for(world["org"], "daily_remediation") is None
    assert CheckRun.objects.filter(organization=world["org"], check_code="daily_remediation").count() == 1
    assert Notification.objects.filter(kind="monitoring.remediation_overdue").count() == 2
    assert first.idempotency_key == f"daily_remediation:{world['org'].pk}:{first.period}"


def test_failed_check_is_retried_in_the_same_period(world, monkeypatch):
    calls = {"n": 0}

    def flaky(organization, check_run):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("boom")
        return {"ok": True}

    monkeypatch.setitem(CHECKS, "daily_remediation", ("day", flaky))
    failed = tasks.run_check_for(world["org"], "daily_remediation")
    assert failed.status == CheckRun.Status.FAILED and failed.error == "RuntimeError"
    retried = tasks.run_check_for(world["org"], "daily_remediation")
    assert retried.pk == failed.pk and retried.status == CheckRun.Status.COMPLETED and retried.attempts == 2


def test_scheduled_task_covers_every_organization(world):
    outcome = tasks.run_scheduled_check("daily_remediation")
    assert outcome == {str(world["org"].pk): "completed", str(world["other"].pk): "completed"}
    assert set(tasks.run_scheduled_check("daily_remediation").values()) == {"already_done"}
    with pytest.raises(ValueError):
        tasks.run_scheduled_check("not_a_check")


def test_daily_detection_reruns_active_engagements_and_notifies(world):
    load_fixture(world["auditor_client"])
    AuditEngagement.objects.filter(pk=world["engagement"].pk).update(status=AuditEngagement.Status.ANALYSIS)
    check_run = tasks.run_check_for(world["org"], "daily_detection")
    assert check_run.status == CheckRun.Status.COMPLETED
    [entry] = check_run.result["engagements"]
    assert entry["status"] == AuditRun.Status.COMPLETED and entry["newFindings"] > 0
    recipients = set(Notification.objects.filter(kind="monitoring.new_findings").values_list("recipient", flat=True))
    assert recipients == {world["auditor"].pk, world["risk"].pk}


def test_month_and_week_checks_without_data(world):
    assert tasks.run_check_for(world["org"], "monthly_risk_summary").result == {"status": "no_dataset"}
    assert tasks.run_check_for(world["org"], "weekly_drift").result == {"status": "no_ml_scores"}


def test_notification_inbox_is_per_user(world):
    overdue_action(world)
    tasks.run_check_for(world["org"], "daily_remediation")
    inbox = world["owner_client"].get("/api/v1/notifications").data["data"]
    assert inbox["unread"] == 1 and len(inbox["items"]) == 1
    item = inbox["items"][0]
    assert item["link"].startswith("/remediation/") and item["level"] == "warning"
    assert world["admin_client"].post(f"/api/v1/notifications/{item['id']}/read").status_code == 404
    assert world["owner_client"].post(f"/api/v1/notifications/{item['id']}/read").status_code == 200
    assert world["owner_client"].get("/api/v1/notifications?unread=true").data["data"]["items"] == []
    assert world["risk_client"].post("/api/v1/notifications/read-all").data["data"]["updated"] == 1


def test_monitoring_checks_endpoint_is_admin_only_and_scoped(world):
    assert world["auditor_client"].get("/api/v1/monitoring/checks").status_code == 403
    assert world["owner_client"].post("/api/v1/monitoring/checks", {"check": "daily_remediation"}).status_code == 403
    created = world["admin_client"].post("/api/v1/monitoring/checks", {"check": "daily_remediation"}, format="json")
    assert created.status_code == 201
    again = world["admin_client"].post("/api/v1/monitoring/checks", {"check": "daily_remediation"}, format="json")
    assert again.status_code == 200 and again.data.get("data") is None
    assert world["admin_client"].post("/api/v1/monitoring/checks", {"check": "nope"}, format="json").status_code == 400
    listing = world["admin_client"].get("/api/v1/monitoring/checks").data["data"]
    assert {entry["check"] for entry in listing["schedule"]} == set(CHECKS)
    assert len(listing["runs"]) == 1
    assert world["outsider_client"].get("/api/v1/monitoring/checks").data["data"]["runs"] == []


def test_dispatch_runs_inline_without_a_broker(world, settings):
    load_fixture(world["auditor_client"])
    settings.CELERY_TASK_ALWAYS_EAGER = True
    response = world["auditor_client"].post(f"/api/v1/audits/{world['engagement'].pk}/runs", {}, format="json")
    assert response.data["data"]["status"] == "completed"
    run_id = response.data["data"]["id"]
    assert tasks.execute_audit_run(run_id) == "skipped"
