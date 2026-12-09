"""Corrective action lifecycle: open → in progress → evidence submitted → closed (or returned to in progress)."""

from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from accounts.models import User
from accounts.permissions import ROLE_CAPABILITIES, Capability, has_capability
from audits.events import record_event
from cases.services import display_name
from common.attachments import store_attachment

from .models import CorrectiveAction, RemediationEvidence

S = CorrectiveAction.Status
OWNER_ROLES = [role for role, granted in ROLE_CAPABILITIES.items() if Capability.SUBMIT_EVIDENCE in granted]
REVIEWER_ROLES = [role for role, granted in ROLE_CAPABILITIES.items() if Capability.ASSIGN_REMEDIATION in granted]


class RemediationError(Exception):
    def __init__(self, message, status=409):
        super().__init__(message)
        self.status = status


def owners(organization):
    return User.objects.filter(membership__organization=organization, is_active=True, role__in=OWNER_ROLES).order_by(
        "first_name", "last_name"
    )


def reviewers(organization):
    return User.objects.filter(membership__organization=organization, is_active=True, role__in=REVIEWER_ROLES).order_by(
        "first_name", "last_name"
    )


def visible_actions(organization, user):
    """Assigners see every action. Business Owners only see the actions they own (PRD §3)."""
    queryset = CorrectiveAction.objects.filter(organization=organization).select_related(
        "owner", "reviewer", "created_by", "closed_by", "finding", "case"
    )
    if has_capability(user, Capability.ASSIGN_REMEDIATION):
        return queryset
    return queryset.filter(owner=user)


def _event(action, actor, name, before, after, **metadata):
    record_event(
        organization=action.organization,
        actor=actor,
        action=name,
        entity_type="corrective_action",
        entity_id=action.pk,
        entity_label=f"{action.reference} {action.title}",
        before=before,
        after=after,
        metadata=metadata,
    )


def _step(action, actor, kind, note="", stored=None):
    return RemediationEvidence.objects.create(
        action=action,
        kind=kind,
        author=actor,
        author_name=display_name(actor),
        note=note,
        original_name=stored.original_name if stored else "",
        stored_path=stored.stored_path if stored else "",
        content_type=stored.content_type if stored else "",
        size_bytes=stored.size_bytes if stored else 0,
        sha256=stored.sha256 if stored else "",
    )


@transaction.atomic
def create_action(*, organization, actor, data: dict) -> CorrectiveAction:
    if data["due_date"] < timezone.localdate():
        raise RemediationError("The due date cannot be in the past.", status=400)
    type(organization).objects.select_for_update().get(pk=organization.pk)
    number = (CorrectiveAction.objects.filter(organization=organization).aggregate(top=Max("number"))["top"] or 0) + 1
    action = CorrectiveAction.objects.create(
        organization=organization,
        number=number,
        created_by=actor,
        reviewer=data.get("reviewer") or actor,
        **{key: data[key] for key in ("title", "description", "finding", "case", "owner", "priority", "due_date")},
    )
    _event(
        action,
        actor,
        "remediation.created",
        {},
        {
            "title": action.title,
            "owner": action.owner_id,
            "reviewer": action.reviewer_id,
            "dueDate": action.due_date.isoformat(),
            "priority": action.priority,
            "finding": str(action.finding_id) if action.finding_id else None,
        },
    )
    return action


def _locked(action):
    return CorrectiveAction.objects.select_for_update().get(pk=action.pk)


@transaction.atomic
def start_action(*, action, actor) -> CorrectiveAction:
    action = _locked(action)
    if action.owner_id != actor.pk:
        raise RemediationError("Only the action owner can start work.", status=403)
    if action.status != S.OPEN:
        raise RemediationError("Work has already started on this action.")
    action.status = S.IN_PROGRESS
    action.save(update_fields=["status", "updated_at"])
    _step(action, actor, RemediationEvidence.Kind.STARTED)
    _event(action, actor, "remediation.started", {"status": S.OPEN}, {"status": S.IN_PROGRESS})
    return action


@transaction.atomic
def submit_evidence(*, action, actor, note: str, upload=None) -> CorrectiveAction:
    action = _locked(action)
    if action.owner_id != actor.pk:
        raise RemediationError("Only the action owner can submit evidence.", status=403)
    if action.status not in (S.OPEN, S.IN_PROGRESS):
        raise RemediationError("Evidence was already submitted or the action is closed.")
    if not note:
        raise RemediationError("Describe what was done.", status=400)
    stored = store_attachment(upload, organization_id=action.organization_id, area="remediation") if upload else None
    before = action.status
    action.status = S.SUBMITTED
    action.save(update_fields=["status", "updated_at"])
    _step(action, actor, RemediationEvidence.Kind.SUBMISSION, note, stored)
    _event(
        action,
        actor,
        "remediation.evidence_submitted",
        {"status": before},
        {"status": S.SUBMITTED, **({"file": stored.original_name, "sha256": stored.sha256} if stored else {})},
    )
    return action


@transaction.atomic
def review_action(*, action, actor, decision: str, comment: str) -> CorrectiveAction:
    action = _locked(action)
    if not has_capability(actor, Capability.ASSIGN_REMEDIATION):
        raise RemediationError("Only an auditor or risk manager can review remediation.", status=403)
    if action.owner_id == actor.pk:
        raise RemediationError("Owners cannot review their own evidence.", status=403)
    if action.reviewer_id != actor.pk:
        raise RemediationError("Only the assigned reviewer can review this action.", status=403)
    if action.status != S.SUBMITTED:
        raise RemediationError("There is no submitted evidence to review.")
    if not comment:
        raise RemediationError("Add a review comment.", status=400)
    if decision == "close":
        action.status = S.CLOSED
        action.closure_note = comment
        action.closed_at = timezone.now()
        action.closed_by = actor
        kind = RemediationEvidence.Kind.CLOSED
    else:
        action.status = S.IN_PROGRESS
        kind = RemediationEvidence.Kind.RETURNED
    action.save()
    _step(action, actor, kind, comment)
    _event(
        action,
        actor,
        f"remediation.{'closed' if decision == 'close' else 'returned'}",
        {"status": S.SUBMITTED},
        {"status": action.status},
        comment=comment,
    )
    return action
