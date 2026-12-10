"""The PRD §FR8 checks. Each takes (organization, check_run) and returns a JSON summary.

Checks only read data or start ordinary audit runs; stable finding fingerprints mean a repeated run never creates a
duplicate finding, and notification dedupe keys mean nobody is told the same thing twice.
"""

import logging
from datetime import date

from django.db import IntegrityError, transaction
from django.utils import timezone

from accounts.models import User
from audits.models import AuditEngagement
from detection.dashboard import build_dashboard
from detection.models import AuditRun, Finding
from detection.services import RunError, create_run, execute_run, latest_loaded_version
from ledger.vendor_risk import vendor_rows
from remediation.models import CorrectiveAction

from .models import Notification

logger = logging.getLogger(__name__)

ACTIVE_ENGAGEMENTS = [
    AuditEngagement.Status.ANALYSIS,
    AuditEngagement.Status.INVESTIGATION,
    AuditEngagement.Status.MANAGEMENT_REVIEW,
    AuditEngagement.Status.REMEDIATION,
]
DAILY_RULE_FAMILIES = {
    "Duplicate payments": {"R-001"},
    "Approvals": {"R-003", "R-010"},
    "Bank changes": {"R-005", "R-013"},
}
INVESTIGATORS = [User.Role.AUDITOR, User.Role.RISK_MANAGER]
RISK_OVERSIGHT = [User.Role.RISK_MANAGER, User.Role.ADMIN]


def members(organization, roles):
    return list(User.objects.filter(membership__organization=organization, role__in=roles, is_active=True))


def notify(recipients, *, organization, check_run, kind, title, body="", link="", level="info", dedupe: str) -> int:
    created = 0
    for user in {user.pk: user for user in recipients if user}.values():
        try:
            with transaction.atomic():
                Notification.objects.create(
                    organization=organization,
                    recipient=user,
                    kind=kind,
                    level=level,
                    title=title[:200],
                    body=body,
                    link=link[:300],
                    check_run=check_run,
                    dedupe_key=dedupe[:200],
                )
            created += 1
        except IntegrityError:
            continue
    return created


def daily_detection(organization, check_run) -> dict:
    """Re-run detection where a newer dataset version has been loaded, then report new findings by rule family."""
    version = latest_loaded_version(organization)
    if version is None:
        return {"status": "no_dataset"}
    engagements = AuditEngagement.objects.filter(organization=organization, status__in=ACTIVE_ENGAGEMENTS)
    summary = {"datasetVersion": str(version.pk), "engagements": []}
    for engagement in engagements:
        latest = AuditRun.objects.filter(engagement=engagement).order_by("-number").first()
        if latest and latest.dataset_version_id == version.pk and latest.status != AuditRun.Status.FAILED:
            summary["engagements"].append({"id": str(engagement.pk), "status": "up_to_date"})
            continue
        try:
            run = create_run(engagement=engagement, dataset_version=version, actor=None)
        except RunError as error:
            summary["engagements"].append({"id": str(engagement.pk), "status": "skipped", "reason": str(error)})
            continue
        run = execute_run(run)
        new = Finding.objects.filter(first_run=run)
        families = {name: new.filter(rule_code__in=codes).count() for name, codes in DAILY_RULE_FAMILIES.items()}
        summary["engagements"].append(
            {"id": str(engagement.pk), "status": run.status, "runId": str(run.pk), "newFindings": new.count(), **families}
        )
        if new.exists():
            detail = ", ".join(f"{name.lower()}: {count}" for name, count in families.items() if count)
            notify(
                members(organization, INVESTIGATORS),
                organization=organization,
                check_run=check_run,
                kind="monitoring.new_findings",
                level="warning",
                title=f"{new.count()} new findings in {engagement.name}",
                body=f"The daily check ran detection on {version}. {detail or 'Other rules raised them.'}",
                link=f"/engagements/{engagement.pk}",
                dedupe=f"run:{run.pk}",
            )
    return summary


def daily_remediation(organization, check_run) -> dict:
    today = timezone.localdate()
    overdue = CorrectiveAction.objects.filter(
        organization=organization, due_date__lt=today
    ).exclude(status=CorrectiveAction.Status.CLOSED).select_related("owner", "reviewer")
    sent = 0
    for action in overdue:
        days = (today - action.due_date).days
        sent += notify(
            [action.owner, action.reviewer],
            organization=organization,
            check_run=check_run,
            kind="monitoring.remediation_overdue",
            level="critical" if days > 30 else "warning",
            title=f"{action.reference} is {days} day{'s' if days != 1 else ''} overdue",
            body=action.title,
            link=f"/remediation/{action.pk}",
            dedupe=f"overdue:{action.pk}:{today.isoformat()}",
        )
    return {"overdue": overdue.count(), "notifications": sent}


def weekly_vendor_risk(organization, check_run) -> dict:
    version = latest_loaded_version(organization)
    if version is None:
        return {"status": "no_dataset"}
    top = [
        vendor
        for vendor in vendor_rows(organization, version).order_by("-top_risk", "-unverified_accounts", "code")[:5]
        if vendor.top_risk or vendor.unverified_accounts
    ]
    vendors = [
        {"id": str(v.pk), "code": v.code, "topRisk": v.top_risk, "openFindings": v.open_findings} for v in top
    ]
    if vendors:
        lines = "; ".join(f"{v['code']} (risk {v['topRisk']}, {v['openFindings']} open)" for v in vendors)
        notify(
            members(organization, RISK_OVERSIGHT),
            organization=organization,
            check_run=check_run,
            kind="monitoring.vendor_risk",
            title=f"Weekly vendor risk: {len(vendors)} vendors to watch",
            body=lines,
            link="/vendors",
            dedupe=f"vendor-risk:{check_run.period}",
        )
    return {"vendors": vendors}


def weekly_drift(organization, check_run) -> dict:
    run = (
        AuditRun.objects.filter(organization=organization, status=AuditRun.Status.COMPLETED)
        .order_by("-finished_at")
        .first()
    )
    ml = (run.summary or {}).get("ml") if run else None
    if not ml or "drift" not in ml:
        return {"status": "no_ml_scores"}
    flags = ml["drift"]
    if flags:
        worst = flags[0]
        notify(
            members(organization, RISK_OVERSIGHT),
            organization=organization,
            check_run=check_run,
            kind="monitoring.drift",
            level="critical" if worst["level"] == "significant" else "warning",
            title=f"Model input drift on {len(flags)} feature{'s' if len(flags) != 1 else ''}",
            body=", ".join(f"{flag['label']} (PSI {flag['psi']:.2f})" for flag in flags[:5]),
            link="/settings",
            dedupe=f"drift:{run.pk}",
        )
    return {"runId": str(run.pk), "drift": flags, "fairness": ml.get("fairness", {})}


def monthly_risk_summary(organization, check_run) -> dict:
    version = latest_loaded_version(organization)
    if version is None:
        return {"status": "no_dataset"}
    dashboard = build_dashboard(organization, version)
    findings = dashboard["findings"]
    overdue = (
        CorrectiveAction.objects.filter(organization=organization, due_date__lt=timezone.localdate())
        .exclude(status=CorrectiveAction.Status.CLOSED)
        .count()
    )
    summary = {
        "findings": findings["total"],
        "highFindings": findings["bySeverity"]["high"],
        "potentialExposure": dashboard["potentialExposure"]["amount"],
        "flaggedRate": dashboard["flaggedVolume"]["rate"],
        "overdueActions": overdue,
    }
    notify(
        members(organization, RISK_OVERSIGHT),
        organization=organization,
        check_run=check_run,
        kind="monitoring.monthly_summary",
        title=f"Monthly risk summary for {check_run.period}",
        body=(
            f"{summary['findings']} findings ({summary['highFindings']} high), potential exposure "
            f"{organization.base_currency} {summary['potentialExposure']}, {overdue} overdue corrective actions."
        ),
        link="/dashboard",
        dedupe=f"monthly:{check_run.period}",
    )
    return summary


CHECKS = {
    "daily_detection": ("day", daily_detection),
    "daily_remediation": ("day", daily_remediation),
    "weekly_vendor_risk": ("week", weekly_vendor_risk),
    "weekly_drift": ("week", weekly_drift),
    "monthly_risk_summary": ("month", monthly_risk_summary),
}


def period_for(cadence: str, today: date) -> str:
    if cadence == "day":
        return today.isoformat()
    if cadence == "week":
        year, week, _ = today.isocalendar()
        return f"{year}-W{week:02d}"
    return today.strftime("%Y-%m")
