import logging

from celery import shared_task
from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from detection.models import AuditRun
from detection.services import execute_run
from organizations.models import Organization

from .checks import CHECKS, period_for
from .models import CheckRun

logger = logging.getLogger(__name__)


@shared_task(name="monitoring.tasks.execute_audit_run", acks_late=True)
def execute_audit_run(run_id: str) -> str:
    """Worker entry point for a queued run. Redelivery after a crash finds the run already started and stops."""
    with transaction.atomic():
        claimed = AuditRun.objects.filter(pk=run_id, status=AuditRun.Status.QUEUED).update(
            status=AuditRun.Status.RUNNING, started_at=timezone.now()
        )
    if not claimed:
        return "skipped"
    execute_run(AuditRun.objects.select_related("engagement", "dataset_version").get(pk=run_id))
    return "done"


def dispatch_run(run: AuditRun) -> bool:
    """Queue the run on Celery when a broker is configured; otherwise run it now. Returns True when queued."""
    if settings.CELERY_TASK_ALWAYS_EAGER:
        execute_run(run)
        return False
    transaction.on_commit(lambda: execute_audit_run.delay(str(run.pk)))
    return True


def _claim(organization, code: str, period: str) -> CheckRun | None:
    """Take the idempotency key, or return None when this period's check already completed or is running."""
    try:
        with transaction.atomic():
            return CheckRun.objects.create(organization=organization, check_code=code, period=period)
    except IntegrityError:
        pass
    with transaction.atomic():
        existing = CheckRun.objects.select_for_update().get(organization=organization, check_code=code, period=period)
        if existing.status != CheckRun.Status.FAILED:
            return None
        existing.status = CheckRun.Status.RUNNING
        existing.attempts += 1
        existing.error = ""
        existing.started_at = timezone.now()
        existing.save(update_fields=["status", "attempts", "error", "started_at"])
        return existing


def run_check_for(organization, code: str, *, today=None) -> CheckRun | None:
    cadence, check = CHECKS[code]
    period = period_for(cadence, today or timezone.localdate())
    check_run = _claim(organization, code, period)
    if check_run is None:
        return None
    try:
        result = check(organization, check_run)
    except Exception as error:
        logger.exception("Check %s failed for %s", code, organization.pk)
        check_run.status, check_run.error = CheckRun.Status.FAILED, error.__class__.__name__
    else:
        check_run.status, check_run.result = CheckRun.Status.COMPLETED, result
    check_run.finished_at = timezone.now()
    check_run.save(update_fields=["status", "result", "error", "finished_at"])
    return check_run


@shared_task(name="monitoring.tasks.run_scheduled_check")
def run_scheduled_check(code: str, organization_id: str | None = None) -> dict:
    if code not in CHECKS:
        raise ValueError(f"Unknown check {code}")
    organizations = Organization.objects.all()
    if organization_id:
        organizations = organizations.filter(pk=organization_id)
    outcome = {}
    for organization in organizations:
        check_run = run_check_for(organization, code)
        outcome[str(organization.pk)] = check_run.status if check_run else "already_done"
    return outcome
