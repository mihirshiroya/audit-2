import logging

from celery import shared_task
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import ReportJob
from .services import ReportError, generate_report

logger = logging.getLogger(__name__)


@shared_task(name="reports.tasks.generate_report_job", acks_late=True)
def generate_report_job(job_id: str) -> str:
    """Claim the job (redelivery after a crash finds it already claimed and stops), then build the file."""
    claimed = ReportJob.objects.filter(pk=job_id, status=ReportJob.Status.QUEUED).update(
        status=ReportJob.Status.RUNNING
    )
    if not claimed:
        return "skipped"
    job = ReportJob.objects.select_related("engagement", "requested_by").get(pk=job_id)
    try:
        report = generate_report(engagement=job.engagement, actor=job.requested_by, format=job.format)
    except ReportError as error:
        job.status, job.error = ReportJob.Status.FAILED, str(error)[:300]
    except Exception as error:
        logger.exception("Report job %s failed", job_id)
        job.status, job.error = ReportJob.Status.FAILED, f"Report generation failed: {error.__class__.__name__}"
    else:
        job.status, job.report = ReportJob.Status.COMPLETED, report
    job.finished_at = timezone.now()
    job.save(update_fields=["status", "error", "report", "finished_at"])
    return job.status


def queue_report(*, engagement, actor, format) -> ReportJob | None:
    """Queue on Celery when a broker is configured. None means: generate inline (no Redis)."""
    if settings.CELERY_TASK_ALWAYS_EAGER:
        return None
    job = ReportJob.objects.create(
        organization=engagement.organization, engagement=engagement, format=format, requested_by=actor
    )
    transaction.on_commit(lambda: generate_report_job.delay(str(job.pk)))
    return job
