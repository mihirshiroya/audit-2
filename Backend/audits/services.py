from django.db import transaction

from .events import changed_fields, record_event
from .models import AuditEngagement

Status = AuditEngagement.Status
LIFECYCLE = list(Status)
ENTITY = "audit_engagement"


class TransitionError(Exception):
    pass


def allowed_transitions(status: str) -> list[str]:
    """An engagement moves one stage forward, or one stage back to redo work."""
    index = LIFECYCLE.index(Status(status))
    neighbours = [LIFECYCLE[index + 1]] if index + 1 < len(LIFECYCLE) else []
    if index > 0:
        neighbours.append(LIFECYCLE[index - 1])
    return [stage.value for stage in neighbours]


def snapshot(engagement: AuditEngagement) -> dict:
    return {
        "name": engagement.name,
        "department": engagement.department.name,
        "process": engagement.process,
        "periodStart": engagement.period_start.isoformat(),
        "periodEnd": engagement.period_end.isoformat(),
        "objectives": engagement.objectives,
        "auditors": sorted(user.email for user in engagement.auditors.all()),
        "policyVersions": list(engagement.policy_versions),
        "status": engagement.status,
    }


def _record(engagement, actor, action, before, after, metadata=None):
    record_event(
        organization=engagement.organization,
        actor=actor,
        action=action,
        entity_type=ENTITY,
        entity_id=engagement.pk,
        entity_label=engagement.name,
        before=before,
        after=after,
        metadata=metadata,
    )


def _apply(engagement: AuditEngagement, data: dict):
    auditors = data.pop("auditors", None)
    for field, value in data.items():
        setattr(engagement, field, value)
    engagement.save()
    if auditors is not None:
        engagement.auditors.set(auditors)


@transaction.atomic
def create_engagement(*, organization, actor, data: dict) -> AuditEngagement:
    engagement = AuditEngagement(organization=organization, created_by=actor)
    _apply(engagement, dict(data))
    _record(engagement, actor, "engagement.created", None, snapshot(engagement))
    return engagement


@transaction.atomic
def update_engagement(*, engagement: AuditEngagement, actor, data: dict) -> AuditEngagement:
    engagement = AuditEngagement.objects.select_for_update().get(pk=engagement.pk)
    before = snapshot(engagement)
    _apply(engagement, dict(data))
    changes_before, changes_after = changed_fields(before, snapshot(engagement))
    if changes_after:
        _record(engagement, actor, "engagement.updated", changes_before, changes_after)
    return engagement


@transaction.atomic
def transition_engagement(*, engagement: AuditEngagement, actor, to_status: str, comment: str = "") -> AuditEngagement:
    engagement = AuditEngagement.objects.select_for_update().get(pk=engagement.pk)
    if to_status not in allowed_transitions(engagement.status):
        raise TransitionError(
            f"An engagement in {Status(engagement.status).label.lower()} cannot move to "
            f"{Status(to_status).label.lower() if to_status in Status.values else to_status}."
        )
    previous = engagement.status
    engagement.status = to_status
    engagement.save(update_fields=["status", "updated_at"])
    metadata = {"comment": comment} if comment else None
    _record(engagement, actor, "engagement.transitioned", {"status": previous}, {"status": to_status}, metadata)
    return engagement
