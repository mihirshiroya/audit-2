"""Case lifecycle. Every change writes a CaseActivity row and an AuditEvent in the same transaction."""

from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from accounts.models import User
from accounts.permissions import ROLE_CAPABILITIES, Capability
from audits.events import record_event
from common.attachments import store_attachment

from .models import Case, CaseActivity, CaseAttachment, CaseComment

S = Case.Status
TRANSITIONS: dict[str, tuple[str, ...]] = {
    S.OPEN: (S.UNDER_REVIEW,),
    S.UNDER_REVIEW: (S.EVIDENCE_REQUESTED, S.CONFIRMED_EXCEPTION, S.FALSE_POSITIVE, S.ESCALATED),
    S.EVIDENCE_REQUESTED: (S.UNDER_REVIEW,),
    S.CONFIRMED_EXCEPTION: (S.CLOSED,),
    S.FALSE_POSITIVE: (S.CLOSED,),
    S.ESCALATED: (S.UNDER_REVIEW, S.CLOSED),
    S.CLOSED: (),
}
OUTCOMES = {S.CONFIRMED_EXCEPTION, S.FALSE_POSITIVE, S.ESCALATED}
INVESTIGATOR_ROLES = [role for role, granted in ROLE_CAPABILITIES.items() if Capability.INVESTIGATE in granted]


class CaseError(Exception):
    def __init__(self, message, status=409):
        super().__init__(message)
        self.status = status


def display_name(user) -> str:
    if user is None:
        return "System"
    return f"{user.first_name} {user.last_name}".strip() or user.email


def assignable_people(organization):
    return User.objects.filter(
        membership__organization=organization, is_active=True, role__in=INVESTIGATOR_ROLES
    ).order_by("first_name", "last_name")


def allowed_transitions(status: str) -> list[str]:
    return list(TRANSITIONS.get(status, ()))


def _activity(case, actor, kind, message, **data):
    return CaseActivity.objects.create(
        case=case, kind=kind, actor=actor, actor_name=display_name(actor), message=message[:500], data=data
    )


def _event(case, actor, action, before, after, **metadata):
    record_event(
        organization=case.organization,
        actor=actor,
        action=action,
        entity_type="case",
        entity_id=case.pk,
        entity_label=f"{case.reference} {case.title}",
        before=before,
        after=after,
        metadata=metadata,
    )


@transaction.atomic
def create_case(*, organization, actor, title, description, priority, findings, assignee) -> Case:
    # Lock the organization row so concurrent creates cannot reuse a case number.
    type(organization).objects.select_for_update().get(pk=organization.pk)
    number = (Case.objects.filter(organization=organization).aggregate(top=Max("number"))["top"] or 0) + 1
    case = Case.objects.create(
        organization=organization,
        number=number,
        title=title,
        description=description,
        priority=priority,
        assignee=assignee,
        created_by=actor,
    )
    if findings:
        case.findings.set(findings)
    _activity(case, actor, CaseActivity.Kind.CREATED, f"Opened {case.reference}")
    if assignee:
        _activity(case, actor, CaseActivity.Kind.ASSIGNED, f"Assigned to {display_name(assignee)}", to=str(assignee.pk))
    for finding in findings:
        _activity(case, actor, CaseActivity.Kind.FINDING, f"Linked {finding.rule_code}: {finding.title}"[:500])
    _event(
        case,
        actor,
        "case.created",
        {},
        {
            "title": title,
            "priority": priority,
            "status": case.status,
            "assignee": str(assignee.pk) if assignee else None,
            "findings": [str(f.pk) for f in findings],
        },
    )
    return case


@transaction.atomic
def update_case(*, case: Case, actor, changes: dict) -> Case:
    case = Case.objects.select_for_update().get(pk=case.pk)
    if case.status == S.CLOSED:
        raise CaseError("Closed cases cannot be edited.")
    before, after = {}, {}
    for field in ("title", "description", "priority"):
        if field in changes and getattr(case, field) != changes[field]:
            before[field], after[field] = getattr(case, field), changes[field]
            setattr(case, field, changes[field])
    if "assignee" in changes and case.assignee_id != (changes["assignee"].pk if changes["assignee"] else None):
        assignee = changes["assignee"]
        before["assignee"] = case.assignee_id
        after["assignee"] = assignee.pk if assignee else None
        case.assignee = assignee
        _activity(
            case,
            actor,
            CaseActivity.Kind.ASSIGNED,
            f"Assigned to {display_name(assignee)}" if assignee else "Unassigned",
            to=str(assignee.pk) if assignee else None,
        )
    if not after:
        return case
    case.save()
    edited = sorted(k for k in after if k != "assignee")
    if edited:
        _activity(case, actor, CaseActivity.Kind.UPDATED, f"Updated {', '.join(edited)}", fields=edited)
    _event(case, actor, "case.updated", before, after)
    return case


@transaction.atomic
def transition_case(*, case: Case, actor, status: str, note: str) -> Case:
    case = Case.objects.select_for_update().get(pk=case.pk)
    if status not in TRANSITIONS.get(case.status, ()):
        raise CaseError(f"A case cannot move from {case.get_status_display()} to {S(status).label}.")
    if status in OUTCOMES and not note:
        raise CaseError("Record the basis for this conclusion.", status=400)
    before = case.status
    case.status = status
    case.closed_at = timezone.now() if status == S.CLOSED else None
    case.save(update_fields=["status", "closed_at", "updated_at"])
    message = f"{S(before).label} → {S(status).label}"
    _activity(case, actor, CaseActivity.Kind.STATUS, message, **{"from": before, "to": status, "note": note})
    _event(case, actor, "case.transitioned", {"status": before}, {"status": status}, note=note)
    return case


@transaction.atomic
def add_comment(*, case: Case, actor, body: str) -> CaseComment:
    case = Case.objects.select_for_update().get(pk=case.pk)
    if case.status == S.CLOSED:
        raise CaseError("Closed cases cannot take new comments.")
    comment = CaseComment.objects.create(case=case, author=actor, author_name=display_name(actor), body=body)
    _activity(case, actor, CaseActivity.Kind.COMMENT, body[:140], commentId=str(comment.pk))
    _event(case, actor, "case.commented", {}, {"commentId": str(comment.pk)})
    case.save(update_fields=["updated_at"])
    return comment


@transaction.atomic
def add_attachment(*, case: Case, actor, upload) -> CaseAttachment:
    case = Case.objects.select_for_update().get(pk=case.pk)
    if case.status == S.CLOSED:
        raise CaseError("Closed cases cannot take new evidence.")
    stored = store_attachment(upload, organization_id=case.organization_id, area="cases")
    attachment = CaseAttachment.objects.create(
        case=case,
        uploaded_by=actor,
        original_name=stored.original_name,
        stored_path=stored.stored_path,
        content_type=stored.content_type,
        size_bytes=stored.size_bytes,
        sha256=stored.sha256,
    )
    _activity(
        case,
        actor,
        CaseActivity.Kind.ATTACHMENT,
        f"Attached {stored.original_name}",
        attachmentId=str(attachment.pk),
        sha256=stored.sha256,
    )
    _event(
        case,
        actor,
        "case.evidence_attached",
        {},
        {"file": stored.original_name, "sha256": stored.sha256, "sizeBytes": stored.size_bytes},
    )
    case.save(update_fields=["updated_at"])
    return attachment
