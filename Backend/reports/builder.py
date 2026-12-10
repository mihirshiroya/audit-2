"""Collect everything the report template shows, from persisted records only (PRD §FR7).

Detailed findings are limited to those a Risk Manager approved. Their evidence and citation come from the approval
decision's snapshot, so the report shows exactly what the approver saw, even if a later run changes the finding.
"""

from collections import Counter
from decimal import Decimal

from django.conf import settings
from django.db.models import Count, Q, Sum

from detection.models import AuditRun, Finding, FindingDecision, FindingEvidence, Severity
from detection.review import DECIDED
from ledger.models import Transaction
from ml.features import FEATURES
from ml.models import RiskModel

ZERO = Decimal("0")
Status = Finding.Status
PENDING = (Status.OPEN, Status.UNDER_REVIEW, Status.SUBMITTED)
MAX_EVIDENCE_ROWS = 12
MAX_PENDING_ROWS = 25
SEVERITY_ORDER = {Severity.HIGH: 0, Severity.MEDIUM: 1, Severity.LOW: 2}


def inr(value) -> str:
    """INR with Indian digit grouping: 12,34,567.89."""
    amount = Decimal(value or 0).quantize(Decimal("0.01"))
    sign = "-" if amount < 0 else ""
    whole, fraction = f"{abs(amount):.2f}".split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join([*groups, tail])
    return f"{sign}INR {whole}.{fraction}"


def deduplicated_exposure(findings) -> Decimal:
    """Count each flagged transaction's exposure once, taking the largest across related findings."""
    per_txn: dict = {}
    for row in FindingEvidence.objects.filter(
        finding__in=findings, role=FindingEvidence.Role.FLAGGED, transaction__isnull=False
    ).values("transaction_id", "exposure"):
        per_txn[row["transaction_id"]] = max(per_txn.get(row["transaction_id"], ZERO), row["exposure"])
    # Findings without a linked transaction (for example vendor-level findings) count once on their own.
    unlinked = (
        findings.exclude(
            pk__in=FindingEvidence.objects.filter(role=FindingEvidence.Role.FLAGGED, transaction__isnull=False).values(
                "finding_id"
            )
        ).aggregate(total=Sum("exposure"))["total"]
        or ZERO
    )
    return sum(per_txn.values(), ZERO) + unlinked


def _approval(finding):
    decisions = list(finding.decisions.order_by("created_at"))
    approved = next((d for d in reversed(decisions) if d.action == FindingDecision.Action.APPROVED), None)
    if approved is None:
        return None
    submitted = next(
        (
            d
            for d in reversed(decisions)
            if d.action == FindingDecision.Action.SUBMITTED and d.created_at <= approved.created_at
        ),
        None,
    )
    return submitted, approved


def _finding_section(finding, submitted, approved):
    snapshot = approved.evidence_snapshot or {}
    evidence = snapshot.get("evidence", [])
    citation = snapshot.get("citation")
    return {
        "finding": finding,
        "severity": finding.get_severity_display(),
        "outcome": Status(approved.outcome).label if approved.outcome else finding.get_status_display(),
        "amount": inr(finding.amount),
        "exposure": inr(finding.exposure),
        "evidence": [
            {**row, "amount": inr(row["amount"]) if row.get("amount") is not None else "—"}
            for row in evidence[:MAX_EVIDENCE_ROWS]
        ],
        "evidence_more": max(snapshot.get("evidenceTotal", len(evidence)) - MAX_EVIDENCE_ROWS, 0),
        "citation": citation,
        "submitted": submitted,
        "approved": approved,
    }


def model_card(run: AuditRun) -> dict | None:
    """The model risk card for a run scored by ML: what it was trained on, how it tested, and this run's drift."""
    ml = (run.summary or {}).get("ml") or {}
    label = ml.get("modelVersion", "")
    if not label.startswith("ml-v"):
        return None
    model = RiskModel.objects.filter(version=int(label.removeprefix("ml-v"))).first()
    if model is None:
        return None
    labels = dict(FEATURES)
    tested = model.metrics["models"]
    training = model.training
    return {
        "version": model.label,
        "trained_on": training.get("trainedOn"),
        "rows": training.get("generator", {}).get("rows"),
        "seed": training.get("generator", {}).get("seed"),
        "split_method": training.get("splitMethod"),
        "splits": training.get("splits", {}),
        "weights": ml.get("weights", model.weights),
        "threshold": model.threshold,
        "blended": tested["blended"],
        "rules": tested["rules"],
        "xgboost": tested["xgboost"],
        "top_features": [
            labels.get(item["feature"], item["feature"]) for item in model.metrics["featureImportance"][:5]
        ],
        "scored": ml.get("scored", 0),
        "bands": ml.get("bands", {}),
        "drift": ml.get("drift", []),
        "disparities": (ml.get("fairness") or {}).get("disparities", []),
        "limitations": training.get("limitations", []),
    }


def build_context(engagement, run: AuditRun) -> dict:
    organization = engagement.organization
    version = run.dataset_version
    findings = Finding.objects.filter(engagement=engagement, dataset_version=version).select_related(
        "rule", "department", "vendor"
    )
    txns = Transaction.objects.filter(organization=organization, dataset_version=version)
    audited = txns.aggregate(count=Count("id"), amount=Sum("amount", filter=Q(amount__gt=0)))

    by_status = Counter(findings.values_list("status", flat=True))
    by_severity = Counter(findings.values_list("severity", flat=True))
    unrejected = findings.exclude(status=Status.FALSE_POSITIVE)
    approved_exceptions = findings.filter(status__in=[Status.CONFIRMED_EXCEPTION, Status.ESCALATED])

    reviewed, false_positives = [], []
    for finding in findings.filter(status__in=DECIDED).prefetch_related("decisions"):
        approval = _approval(finding)
        if approval is None:
            continue
        section = _finding_section(finding, *approval)
        (false_positives if finding.status == Status.FALSE_POSITIVE else reviewed).append(section)
    reviewed.sort(key=lambda s: (SEVERITY_ORDER.get(s["finding"].severity, 9), -s["finding"].risk_score))

    pending = list(findings.filter(status__in=PENDING).order_by("-risk_score", "rule_code")[:MAX_PENDING_ROWS])
    executions = list(run.executions.select_related("rule").order_by("rule__code"))
    policy_versions = sorted(
        {(c["policyTitle"], c["versionLabel"]) for s in reviewed + false_positives if (c := s["citation"])}
    )

    return {
        "organization": organization,
        "engagement": engagement,
        "run": run,
        "dataset_version": version,
        "audited_count": audited["count"] or 0,
        "audited_amount": inr(audited["amount"]),
        "findings_total": sum(by_status.values()),
        "severity_counts": [(Severity(s).label, by_severity.get(s, 0)) for s in Severity.values],
        "status_counts": [(Status(s).label, n) for s, n in sorted(by_status.items(), key=lambda kv: -kv[1])],
        "reviewed_count": len(reviewed) + len(false_positives),
        "pending_count": sum(by_status.get(s, 0) for s in PENDING),
        "submitted_count": by_status.get(Status.SUBMITTED, 0),
        "potential_exposure": inr(deduplicated_exposure(unrejected)),
        "gross_exposure": inr(unrejected.aggregate(total=Sum("exposure"))["total"]),
        "approved_exposure": inr(deduplicated_exposure(approved_exceptions)),
        "approved_exception_count": len(reviewed),
        "reviewed": reviewed,
        "false_positives": false_positives,
        "pending": [{"finding": f, "status": f.get_status_display(), "exposure": inr(f.exposure)} for f in pending],
        "pending_more": max(sum(by_status.get(s, 0) for s in PENDING) - len(pending), 0),
        "executions": executions,
        "policy_versions": policy_versions,
        "ai_model": settings.GEMINI_MODEL,
        "model_card": model_card(run),
    }
