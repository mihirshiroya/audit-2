"""Executive analytics for one dataset version (PRD §6 Overview, §FR7 exposure deduplication)."""

from collections import defaultdict
from decimal import Decimal

from django.db.models import Count, Q, Sum
from django.db.models.functions import TruncMonth

from datasets.services import LOCAL_TZ
from ledger.models import Transaction
from organizations.models import Department

from .models import AuditRun, Finding, FindingEvidence

ZERO = Decimal("0")


def _money(value) -> str:
    return str((value or ZERO).quantize(Decimal("0.01")))


def build_dashboard(organization, version) -> dict:
    txns = Transaction.objects.filter(organization=organization, dataset_version=version)
    audited = txns.aggregate(count=Count("id"), amount=Sum("amount", filter=Q(amount__gt=0)))

    findings = Finding.objects.filter(organization=organization, dataset_version=version).exclude(
        status=Finding.Status.FALSE_POSITIVE
    )
    # One transaction can be flagged by several related findings; count its amount and exposure once.
    per_txn: dict = {}
    for row in FindingEvidence.objects.filter(
        finding__in=findings, role=FindingEvidence.Role.FLAGGED, transaction__isnull=False
    ).values(
        "transaction_id", "transaction__amount", "transaction__department_id", "transaction__posting_date", "exposure"
    ):
        current = per_txn.get(row["transaction_id"])
        if current is None or row["exposure"] > current["exposure"]:
            per_txn[row["transaction_id"]] = {
                "amount": abs(row["transaction__amount"]),
                "exposure": row["exposure"],
                "department": row["transaction__department_id"],
                "month": row["transaction__posting_date"].astimezone(LOCAL_TZ).strftime("%Y-%m"),
            }
    flagged_amount = sum((t["amount"] for t in per_txn.values()), ZERO)
    exposure = sum((t["exposure"] for t in per_txn.values()), ZERO)
    gross_exposure = findings.aggregate(total=Sum("exposure"))["total"] or ZERO

    flagged_by_month = defaultdict(lambda: {"count": 0, "amount": ZERO, "exposure": ZERO})
    for t in per_txn.values():
        bucket = flagged_by_month[t["month"]]
        bucket["count"] += 1
        bucket["amount"] += t["amount"]
        bucket["exposure"] += t["exposure"]
    trend = []
    for row in (
        txns.annotate(month=TruncMonth("posting_date", tzinfo=LOCAL_TZ))
        .values("month")
        .annotate(count=Count("id"), amount=Sum("amount", filter=Q(amount__gt=0)))
        .order_by("month")
    ):
        key = row["month"].strftime("%Y-%m")
        flagged = flagged_by_month[key]
        trend.append(
            {
                "month": key,
                "auditedCount": row["count"],
                "auditedAmount": _money(row["amount"]),
                "flaggedCount": flagged["count"],
                "flaggedAmount": _money(flagged["amount"]),
                "exposure": _money(flagged["exposure"]),
            }
        )

    by_department = {
        row["department_id"]: row
        for row in txns.values("department_id").annotate(
            count=Count("id"), amount=Sum("amount", filter=Q(amount__gt=0))
        )
    }
    finding_counts = {
        row["department_id"]: row
        for row in findings.values("department_id").annotate(
            total=Count("id"), high=Count("id", filter=Q(severity="high"))
        )
    }
    dept_flags = defaultdict(lambda: {"count": 0, "exposure": ZERO})
    for t in per_txn.values():
        dept_flags[t["department"]]["count"] += 1
        dept_flags[t["department"]]["exposure"] += t["exposure"]
    departments = []
    for department in Department.objects.filter(organization=organization, pk__in=by_department):
        base = by_department[department.pk]
        flags = dept_flags[department.pk]
        counts = finding_counts.get(department.pk, {"total": 0, "high": 0})
        departments.append(
            {
                "id": str(department.pk),
                "code": department.code,
                "name": department.name,
                "transactions": base["count"],
                "auditedAmount": _money(base["amount"]),
                "flaggedTransactions": flags["count"],
                "flagRate": round(flags["count"] / base["count"], 4) if base["count"] else 0,
                "exposure": _money(flags["exposure"]),
                "findings": counts["total"],
                "highFindings": counts["high"],
            }
        )
    departments.sort(key=lambda d: (Decimal(d["exposure"]), d["findings"]), reverse=True)

    by_rule = [
        {
            "rule": row["rule_code"],
            "name": row["rule__name"],
            "findings": row["count"],
            "exposure": _money(row["exposure"]),
        }
        for row in findings.values("rule_code", "rule__name")
        .annotate(count=Count("id"), exposure=Sum("exposure"))
        .order_by("rule_code")
    ]
    latest_run = (
        AuditRun.objects.filter(organization=organization, dataset_version=version, status=AuditRun.Status.COMPLETED)
        .select_related("engagement")
        .order_by("-finished_at")
        .first()
    )
    return {
        "datasetVersion": {"id": str(version.pk), "label": str(version)},
        "auditedVolume": {"count": audited["count"], "amount": _money(audited["amount"])},
        "flaggedVolume": {
            "count": len(per_txn),
            "amount": _money(flagged_amount),
            "rate": round(len(per_txn) / audited["count"], 4) if audited["count"] else 0,
        },
        "potentialExposure": {"amount": _money(exposure), "grossAmount": _money(gross_exposure)},
        "findings": {
            "total": findings.count(),
            "bySeverity": {s: findings.filter(severity=s).count() for s in ("high", "medium", "low")},
            "byStatus": dict(findings.values_list("status").annotate(n=Count("id")).order_by()),
            "byRule": by_rule,
        },
        "trend": trend,
        "riskByDepartment": departments,
        "latestRun": {
            "id": str(latest_run.pk),
            "number": latest_run.number,
            "engagementId": str(latest_run.engagement_id),
            "engagementName": latest_run.engagement.name,
            "finishedAt": latest_run.finished_at.isoformat(),
        }
        if latest_run
        else None,
    }
