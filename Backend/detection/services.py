import hashlib
import logging
import time
from decimal import Decimal

from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from audits.events import record_event
from audits.models import AuditEngagement
from datasets.models import DatasetVersion
from ml.scoring import add_rule_hits
from ml.services import score_run

from .engine import RULES, Context, Hit, risk_score
from .models import AuditRun, Finding, FindingEvidence, RuleExecution
from .registry import sync_rules

logger = logging.getLogger(__name__)
MODEL_VERSION = "rules-v1"
CENT = Decimal("0.01")


class RunError(Exception):
    pass


def fingerprint(rule_code: str, dataset_version_id, key: tuple[str, ...]) -> str:
    raw = "|".join([rule_code, str(dataset_version_id), *sorted(key)])
    return hashlib.sha256(raw.encode()).hexdigest()


def latest_loaded_version(organization):
    return (
        DatasetVersion.objects.filter(dataset__organization=organization, status=DatasetVersion.Status.LOADED)
        .select_related("dataset")
        .order_by("-loaded_at")
        .first()
    )


@transaction.atomic
def create_run(*, engagement, dataset_version, actor) -> AuditRun:
    if dataset_version.dataset.organization_id != engagement.organization_id:
        raise RunError("The dataset belongs to another organization.")
    if dataset_version.status != DatasetVersion.Status.LOADED:
        raise RunError("Only a validated and loaded dataset version can be audited.")
    AuditEngagement.objects.select_for_update().get(pk=engagement.pk)
    number = (AuditRun.objects.filter(engagement=engagement).aggregate(n=Max("number"))["n"] or 0) + 1
    run = AuditRun.objects.create(
        organization=engagement.organization,
        engagement=engagement,
        dataset_version=dataset_version,
        number=number,
        started_by=actor,
        model_version=MODEL_VERSION,
    )
    record_event(
        organization=engagement.organization,
        actor=actor,
        action="run.started",
        entity_type="audit_run",
        entity_id=run.pk,
        entity_label=f"{engagement.name} run {number}",
        before=None,
        after={"datasetVersion": str(dataset_version), "number": number},
        metadata={"engagementId": str(engagement.pk)},
    )
    return run


def _save_hit(run: AuditRun, rule, hit: Hit) -> bool:
    """Create or refresh the finding for a hit. Returns True when the finding is new."""
    print_ = fingerprint(rule.code, run.dataset_version_id, hit.key)
    score = risk_score(rule.severity, hit.amount, rule.requires_human_review)
    values = {
        "rule": rule,
        "rule_code": rule.code,
        "last_run": run,
        "title": hit.title[:300],
        "summary": hit.summary,
        "severity": rule.severity,
        "risk_score": score,
        "requires_human_review": rule.requires_human_review,
        "department_id": hit.department_id,
        "vendor": hit.vendor,
        "primary_transaction": hit.primary,
        "amount": hit.amount,
        "exposure": hit.exposure.quantize(CENT),
        "occurred_on": hit.occurred_on,
        "thresholds": rule.thresholds,
    }
    finding, created = Finding.objects.get_or_create(
        engagement=run.engagement,
        fingerprint=print_,
        defaults={
            **values,
            "organization": run.organization,
            "dataset_version": run.dataset_version,
            "first_run": run,
        },
    )
    if not created:
        # Review state belongs to people; a re-run only refreshes what the rule measured.
        for name, value in values.items():
            setattr(finding, name, value)
        finding.save()
        finding.evidence.all().delete()
    FindingEvidence.objects.bulk_create(
        [
            FindingEvidence(
                finding=finding,
                role=item.role,
                entity_type=item.entity_type,
                entity_code=item.entity_code,
                transaction=item.transaction,
                label=item.label[:200],
                data=item.data,
                amount=item.amount,
                exposure=item.exposure.quantize(CENT),
                position=position,
            )
            for position, item in enumerate(hit.evidence)
        ]
    )
    return created


def execute_run(run: AuditRun) -> AuditRun:
    """Run every enabled rule synchronously and persist progress after each one (Celery replaces this later)."""
    rules = sync_rules(organization=run.organization)
    run.status = AuditRun.Status.RUNNING
    run.started_at = timezone.now()
    run.rule_versions = {code: rule.version for code, rule in rules.items()}
    run.save(update_fields=["status", "started_at", "rule_versions"])

    try:
        context = Context.for_version(run.dataset_version)
    except Exception as error:
        logger.exception("Could not load dataset for run %s", run.pk)
        return _finish(run, AuditRun.Status.FAILED, error=f"Could not load the dataset: {error.__class__.__name__}")

    totals = {"hits": 0, "newFindings": 0, "failedRules": 0}
    rule_scores, review = {}, set()
    ordered = sorted(rules.values(), key=lambda rule: rule.code)
    for index, rule in enumerate(ordered, start=1):
        started = time.monotonic()
        implementation = RULES.get(rule.code)
        if not rule.enabled or implementation is None:
            RuleExecution.objects.create(run=run, rule=rule, status=RuleExecution.Status.SKIPPED)
        else:
            try:
                with transaction.atomic():
                    hits = implementation(context, rule.thresholds)
                    new = sum(_save_hit(run, rule, hit) for hit in hits)
                    RuleExecution.objects.create(
                        run=run,
                        rule=rule,
                        status=RuleExecution.Status.COMPLETED,
                        hits=len(hits),
                        new_findings=new,
                        duration_ms=round((time.monotonic() - started) * 1000),
                    )
                totals["hits"] += len(hits)
                totals["newFindings"] += new
                add_rule_hits(rule_scores, review, rule, hits)
            except Exception as error:
                logger.exception("Rule %s failed in run %s", rule.code, run.pk)
                totals["failedRules"] += 1
                RuleExecution.objects.create(
                    run=run,
                    rule=rule,
                    status=RuleExecution.Status.FAILED,
                    duration_ms=round((time.monotonic() - started) * 1000),
                    error=error.__class__.__name__,
                )
        run.progress = round(index * 100 / len(ordered))
        run.save(update_fields=["progress"])

    totals["findings"] = Finding.objects.filter(last_run=run).count()
    totals["transactions"] = len(context.transactions)
    status = AuditRun.Status.FAILED if totals["failedRules"] == len(ordered) else AuditRun.Status.COMPLETED
    if status == AuditRun.Status.COMPLETED:
        try:
            ml = score_run(run, context, rule_scores, review)
        except Exception as error:
            # ML only ranks work; if it breaks, the run still completes on rules alone.
            logger.exception("ML scoring failed for run %s", run.pk)
            ml = {"status": "failed", "error": error.__class__.__name__}
        if ml is not None:
            totals["ml"] = ml
            if "modelVersion" in ml:
                run.model_version = f"{MODEL_VERSION}+{ml['modelVersion']}"
                run.save(update_fields=["model_version"])
    return _finish(run, status, summary=totals)


def _finish(run, status, *, summary=None, error=""):
    run.status = status
    run.finished_at = timezone.now()
    run.progress = 100
    run.summary = summary or {}
    run.error = error
    run.save(update_fields=["status", "finished_at", "progress", "summary", "error"])
    record_event(
        organization=run.organization,
        actor=run.started_by,
        action=f"run.{status}",
        entity_type="audit_run",
        entity_id=run.pk,
        entity_label=f"{run.engagement.name} run {run.number}",
        before={"status": AuditRun.Status.RUNNING},
        after={
            "status": status,
            **({"summary": run.summary} if run.summary else {}),
            **({"error": error} if error else {}),
        },
        metadata={"engagementId": str(run.engagement_id)},
    )
    return run


REVIEW_STATUSES = {Finding.Status.OPEN, Finding.Status.UNDER_REVIEW}


@transaction.atomic
def review_finding(*, finding: Finding, actor, status: str | None, note: str | None) -> Finding:
    finding = Finding.objects.select_for_update().get(pk=finding.pk)
    before = {"status": finding.status, "reviewNote": finding.review_note}
    if status is not None:
        if status not in REVIEW_STATUSES:
            raise RunError("Approval decisions are recorded through the review workflow.")
        if finding.status == Finding.Status.SUBMITTED:
            raise RunError("This finding is awaiting approval.")
        if finding.status not in REVIEW_STATUSES:
            raise RunError("This finding has already been decided.")
        finding.status = status
    if note is not None:
        finding.review_note = note
    finding.reviewed_by = actor
    finding.reviewed_at = timezone.now()
    finding.save(update_fields=["status", "review_note", "reviewed_by", "reviewed_at", "updated_at"])
    after = {"status": finding.status, "reviewNote": finding.review_note}
    changed = {key for key in after if before[key] != after[key]}
    if changed:
        record_event(
            organization=finding.organization,
            actor=actor,
            action="finding.reviewed",
            entity_type="finding",
            entity_id=finding.pk,
            entity_label=finding.title,
            before={key: before[key] for key in changed},
            after={key: after[key] for key in changed},
        )
    return finding
