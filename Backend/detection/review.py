"""Finding approval workflow (PRD §3, §11): an Auditor submits a conclusion, a Risk Manager approves or returns it.

Each decision snapshots the evidence and the policy version the actor relied on, and writes both an append-only
FindingDecision (the timeline) and an AuditEvent (the organization-wide trail) in the same transaction.
"""

from django.db import transaction
from django.utils import timezone

from accounts.permissions import Capability, has_capability
from ai.models import AIStatus, PolicyAssessment
from audits.events import record_event
from policies.retrieval import clauses_for_finding

from .models import Finding, FindingDecision

Status = Finding.Status
Action = FindingDecision.Action

SUBMITTABLE = frozenset({Status.OPEN, Status.UNDER_REVIEW})
OUTCOMES = (Status.CONFIRMED_EXCEPTION, Status.FALSE_POSITIVE, Status.ESCALATED)
DECIDED = frozenset(OUTCOMES)
MAX_SNAPSHOT_EVIDENCE = 50


class ReviewError(Exception):
    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.status = status


def _person_name(user) -> str:
    return f"{user.first_name} {user.last_name}".strip() or user.email


def _citation(finding):
    """The clause the decision relies on: the latest usable AI draft, otherwise the rule's mapped clause."""
    assessment = (
        PolicyAssessment.objects.filter(finding=finding, ai_status=AIStatus.OK, clause__isnull=False)
        .select_related("clause__version__policy")
        .order_by("-created_at")
        .first()
    )
    if assessment is not None:
        clause = assessment.clause
        return (
            assessment,
            clause.version,
            {
                "source": "ai_draft",
                "assessmentId": str(assessment.pk),
                "verdict": assessment.verdict,
                "clauseId": clause.clause_id,
                "clauseText": clause.text,
                "quote": assessment.quote,
                "quoteVerified": assessment.quote_verified,
                "confidence": assessment.confidence,
                "policyTitle": clause.version.policy.title,
                "versionId": str(clause.version_id),
                "versionLabel": clause.version.label,
            },
        )
    mapped = next((item for item in clauses_for_finding(finding) if item.source == "rule_mapping"), None)
    if mapped is None:
        return None, None, None
    clause = mapped.clause
    return (
        None,
        clause.version,
        {
            "source": "rule_mapping",
            "assessmentId": None,
            "verdict": None,
            "clauseId": clause.clause_id,
            "clauseText": clause.text,
            "quote": None,
            "quoteVerified": False,
            "confidence": None,
            "policyTitle": clause.version.policy.title,
            "versionId": str(clause.version_id),
            "versionLabel": clause.version.label,
        },
    )


def evidence_snapshot(finding) -> tuple[dict, object, object]:
    assessment, version, citation = _citation(finding)
    evidence = [
        {
            "role": item.role,
            "entityType": item.entity_type,
            "entityCode": item.entity_code,
            "label": item.label,
            "amount": str(item.amount) if item.amount is not None else None,
            "exposure": str(item.exposure),
            # Already masked when the finding was detected.
            "data": item.data,
        }
        for item in finding.evidence.order_by("position")[:MAX_SNAPSHOT_EVIDENCE]
    ]
    snapshot = {
        "finding": {
            "ruleCode": finding.rule_code,
            "ruleVersion": finding.rule.version,
            "severity": finding.severity,
            "riskScore": finding.risk_score,
            "amount": str(finding.amount),
            "exposure": str(finding.exposure),
            "datasetVersionId": str(finding.dataset_version_id),
            "lastRun": finding.last_run.number,
        },
        "evidence": evidence,
        "evidenceTotal": finding.evidence.count(),
        "citation": citation,
    }
    return snapshot, version, assessment


def available_actions(finding, user) -> list[str]:
    actions = []
    if finding.status in SUBMITTABLE and has_capability(user, Capability.SUBMIT_FINDING):
        actions.append("submit")
    if finding.status == Status.SUBMITTED and has_capability(user, Capability.APPROVE_FINDING):
        submission = latest_submission(finding)
        if submission is None or submission.actor_id != user.pk:
            actions.extend(["approve", "return"])
    return actions


def latest_submission(finding):
    return finding.decisions.filter(action=Action.SUBMITTED).order_by("-created_at").first()


def _record(finding, actor, action, from_status, comment, outcome=""):
    snapshot, version, assessment = evidence_snapshot(finding)
    citation = snapshot["citation"] or {}
    decision = FindingDecision.objects.create(
        organization=finding.organization,
        finding=finding,
        action=action,
        actor=actor,
        actor_name=_person_name(actor),
        actor_role=actor.role,
        from_status=from_status,
        to_status=finding.status,
        outcome=outcome,
        comment=comment,
        evidence_snapshot=snapshot,
        policy_version=version,
        clause_code=citation.get("clauseId") or "",
        assessment=assessment,
    )
    record_event(
        organization=finding.organization,
        actor=actor,
        action=f"finding.{action}",
        entity_type="finding",
        entity_id=finding.pk,
        entity_label=f"{finding.rule_code}: {finding.title}",
        before={"status": from_status},
        after={"status": finding.status, **({"outcome": outcome} if outcome else {}), "comment": comment},
        metadata={
            "decisionId": str(decision.pk),
            "policyVersionId": str(version.pk) if version else None,
            "policyVersionLabel": version.label if version else None,
            "clause": decision.clause_code or None,
            "assessmentId": str(assessment.pk) if assessment else None,
            "evidenceCodes": [item["entityCode"] for item in snapshot["evidence"]],
        },
    )
    return decision


def decide(*, finding: Finding, actor, action: str, comment: str, outcome: str | None = None) -> Finding:
    """Apply one workflow step. Raises ReviewError (403 for permission, 409 for state, 400 for input)."""
    comment = (comment or "").strip()
    with transaction.atomic():
        finding = (
            Finding.objects.select_for_update(of=("self",))
            .select_related("organization", "rule", "last_run", "vendor")
            .get(pk=finding.pk)
        )
        before = finding.status

        if action == "submit":
            if not has_capability(actor, Capability.SUBMIT_FINDING):
                raise ReviewError("Only Auditors can submit findings for approval.", status=403)
            if before not in SUBMITTABLE:
                raise ReviewError("Only open or in-review findings can be submitted.")
            if outcome not in OUTCOMES:
                raise ReviewError("Choose the proposed conclusion.", status=400)
            if not comment:
                raise ReviewError("Explain the conclusion for the approver.", status=400)
            finding.status = Status.SUBMITTED
            finding.save(update_fields=["status", "updated_at"])
            _record(finding, actor, Action.SUBMITTED, before, comment, outcome)
            return finding

        if action not in ("approve", "return"):
            raise ReviewError("Unknown review action.", status=400)
        if not has_capability(actor, Capability.APPROVE_FINDING):
            raise ReviewError("Only Risk Managers can approve or return findings.", status=403)
        if before != Status.SUBMITTED:
            raise ReviewError("This finding is not awaiting approval.")
        submission = latest_submission(finding)
        if submission is None:
            raise ReviewError("This finding has no submission to decide on.")
        if submission.actor_id == actor.pk:
            raise ReviewError("You cannot approve or return your own submission.", status=403)

        if action == "approve":
            finding.status = submission.outcome
            finding.reviewed_by = actor
            finding.reviewed_at = timezone.now()
            finding.save(update_fields=["status", "reviewed_by", "reviewed_at", "updated_at"])
            _record(finding, actor, Action.APPROVED, before, comment, submission.outcome)
            return finding

        if not comment:
            raise ReviewError("Tell the Auditor what to rework.", status=400)
        finding.status = Status.UNDER_REVIEW
        finding.save(update_fields=["status", "updated_at"])
        _record(finding, actor, Action.RETURNED, before, comment)
        return finding


def decision_payload(decision: FindingDecision) -> dict:
    citation = (decision.evidence_snapshot or {}).get("citation") or {}
    return {
        "id": str(decision.pk),
        "action": decision.action,
        "actor": {"id": decision.actor_id, "name": decision.actor_name, "role": decision.actor_role},
        "fromStatus": decision.from_status,
        "toStatus": decision.to_status,
        "outcome": decision.outcome or None,
        "comment": decision.comment,
        "policyVersion": (
            {
                "id": citation.get("versionId"),
                "label": citation.get("versionLabel"),
                "title": citation.get("policyTitle"),
            }
            if citation
            else None
        ),
        "clauseCode": decision.clause_code or None,
        "citationSource": citation.get("source"),
        "quoteVerified": bool(citation.get("quoteVerified")),
        "evidenceCount": len((decision.evidence_snapshot or {}).get("evidence", [])),
        "createdAt": decision.created_at.isoformat(),
    }
