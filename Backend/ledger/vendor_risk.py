"""Vendor risk profile (PRD §8 Vendors): history, bank-change timeline and deterministic risk indicators.

Indicators are explanations, not verdicts. The score is the highest risk score among the vendor's open findings,
raised slightly for each additional indicator, so it stays comparable with the findings list.
"""

from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.db.models import Count, DecimalField, IntegerField, Max, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce

from common.pii import mask_account
from datasets.services import LOCAL_TZ

from .models import Payment, Transaction, Vendor, VendorBankHistory

INACTIVE = ("reversed", "reversal")
CLOSED_FINDINGS = ("false_positive", "closed")
BANK_CHANGE_WINDOW_DAYS = 30
RAPID_CHANGES_WINDOW_DAYS = 180
NEW_VENDOR_DAYS = 30
ZERO = Decimal("0")


def _subquery_count(queryset):
    return Coalesce(
        Subquery(queryset.order_by().values("vendor_id").annotate(n=Count("pk")).values("n")[:1]),
        Value(0),
        output_field=IntegerField(),
    )


def vendor_rows(organization, version):
    """Vendors in a dataset version annotated with the figures the list page needs."""
    from detection.models import Finding

    active = Transaction.objects.filter(vendor_id=OuterRef("pk")).exclude(status__in=INACTIVE)
    findings = Finding.objects.filter(
        organization=organization, dataset_version=version, vendor_id=OuterRef("pk")
    ).exclude(status__in=CLOSED_FINDINGS)
    return Vendor.objects.filter(organization=organization, dataset_version=version).annotate(
        transaction_count=_subquery_count(active),
        total_paid=Coalesce(
            Subquery(active.order_by().values("vendor_id").annotate(total=Sum("amount")).values("total")[:1]),
            Value(ZERO),
            output_field=DecimalField(max_digits=15, decimal_places=2),
        ),
        bank_accounts=_subquery_count(VendorBankHistory.objects.filter(vendor_id=OuterRef("pk"))),
        unverified_accounts=_subquery_count(VendorBankHistory.objects.filter(vendor_id=OuterRef("pk"), verified=False)),
        open_findings=_subquery_count(findings),
        top_risk=Coalesce(
            Subquery(findings.order_by().values("vendor_id").annotate(top=Max("risk_score")).values("top")[:1]),
            Value(0),
            output_field=IntegerField(),
        ),
    )


def _indicator(code, severity, title, detail, **facts):
    return {"code": code, "severity": severity, "title": title, "detail": detail, "facts": facts}


def build_indicators(vendor, banks, payments, findings) -> list[dict]:
    indicators = []
    if vendor.kyc_status != Vendor.KycStatus.VERIFIED:
        indicators.append(
            _indicator(
                "kyc",
                "high" if vendor.kyc_status == Vendor.KycStatus.EXPIRED else "medium",
                f"KYC {vendor.get_kyc_status_display().lower()}",
                "Payments to a vendor without current KYC need an approved exception (policy clause 4.5).",
                kycStatus=vendor.kyc_status,
            )
        )
    current = banks[-1] if banks else None
    if current is not None and not current.verified:
        indicators.append(
            _indicator(
                "unverified_bank",
                "high",
                "Current bank account is not verified",
                f"The account effective from {current.effective_from:%d %b %Y} has no verification on record.",
                effectiveFrom=current.effective_from.isoformat(),
            )
        )
    changes = banks[1:]
    for change in changes:
        window_end = change.effective_from + timedelta(days=BANK_CHANGE_WINDOW_DAYS)
        soon = [p for p in payments if change.effective_from <= p.payment_date <= window_end]
        if soon:
            total = sum((p.amount for p in soon), ZERO)
            indicators.append(
                _indicator(
                    "payment_after_bank_change",
                    "high" if not change.verified else "low",
                    f"Paid within {BANK_CHANGE_WINDOW_DAYS} days of a bank change",
                    f"{len(soon)} payment(s) totalling ₹{total:,.2f} followed the change on "
                    f"{change.effective_from:%d %b %Y}" + ("." if change.verified else " to an unverified account."),
                    changedOn=change.effective_from.isoformat(),
                    payments=len(soon),
                    verified=change.verified,
                )
            )
    for index in range(len(changes) - 1):
        gap = (changes[index + 1].effective_from - changes[index].effective_from).days
        if gap <= RAPID_CHANGES_WINDOW_DAYS:
            indicators.append(
                _indicator(
                    "rapid_bank_changes",
                    "medium",
                    "Repeated bank changes",
                    f"The bank account changed twice within {gap} days.",
                    days=gap,
                )
            )
            break
    if payments:
        first = min(p.payment_date for p in payments)
        age = (first - vendor.onboarded_on).days
        if 0 <= age <= NEW_VENDOR_DAYS:
            indicators.append(
                _indicator(
                    "new_vendor",
                    "low",
                    "Paid soon after onboarding",
                    f"The first payment came {age} day(s) after the vendor was onboarded.",
                    days=age,
                )
            )
        elif age < 0:
            indicators.append(
                _indicator(
                    "paid_before_onboarding",
                    "high",
                    "Paid before onboarding",
                    f"A payment is dated {-age} day(s) before the vendor's onboarding date.",
                    days=age,
                )
            )
    by_rule = defaultdict(list)
    for finding in findings:
        if finding.status not in CLOSED_FINDINGS:
            by_rule[finding.rule_code].append(finding)
    for code, items in sorted(by_rule.items()):
        top = max(items, key=lambda f: f.risk_score)
        indicators.append(
            _indicator(
                f"finding_{code}",
                top.severity,
                f"{len(items)} open {code} finding{'s' if len(items) != 1 else ''}",
                top.title,
                rule=code,
                findings=len(items),
            )
        )
    order = {"high": 0, "medium": 1, "low": 2}
    return sorted(indicators, key=lambda item: order.get(item["severity"], 3))


def risk_score(indicators, findings) -> int:
    open_scores = [f.risk_score for f in findings if f.status not in CLOSED_FINDINGS]
    weights = {"high": 20, "medium": 10, "low": 4}
    base = max(open_scores) if open_scores else 0
    extra = sum(weights.get(i["severity"], 0) for i in indicators if not i["code"].startswith("finding_"))
    if not open_scores:
        return min(79, extra)
    return min(100, base + extra // 4)


def vendor_profile(organization, vendor: Vendor) -> dict:
    from detection.models import Finding

    banks = list(
        VendorBankHistory.objects.filter(vendor=vendor).select_related("changed_by").order_by("effective_from", "pk")
    )
    payments = list(Payment.objects.filter(vendor=vendor).order_by("payment_date"))
    active = Transaction.objects.filter(vendor=vendor).exclude(status__in=INACTIVE)
    findings = list(
        Finding.objects.filter(organization=organization, dataset_version=vendor.dataset_version, vendor=vendor)
        .select_related("engagement")
        .order_by("-risk_score", "-created_at")
    )
    indicators = build_indicators(vendor, banks, payments, findings)

    monthly = defaultdict(lambda: {"count": 0, "amount": ZERO})
    for txn in active.only("posting_date", "amount"):
        month = txn.posting_date.astimezone(LOCAL_TZ).strftime("%Y-%m")
        monthly[month]["count"] += 1
        monthly[month]["amount"] += txn.amount
    totals = active.aggregate(total=Sum("amount"), count=Count("pk"), largest=Max("amount"))
    accounts_paid = Payment.objects.filter(vendor=vendor).exclude(bank_account="").values("bank_account").distinct()
    known = {b.account_number for b in banks}

    timeline = []
    previous = None
    for bank in banks:
        timeline.append(
            {
                "accountNumber": mask_account(bank.account_number),
                "ifsc": bank.ifsc,
                "bankName": bank.bank_name,
                "effectiveFrom": bank.effective_from.isoformat(),
                "verified": bank.verified,
                "changedBy": {"code": bank.changed_by.code} if bank.changed_by_id else None,
                "kind": "initial" if previous is None else "change",
                "daysSincePrevious": (bank.effective_from - previous.effective_from).days if previous else None,
                "paymentsWithin30Days": sum(
                    1
                    for p in payments
                    if bank.effective_from <= p.payment_date <= bank.effective_from + timedelta(days=30)
                ),
            }
        )
        previous = bank

    return {
        "id": str(vendor.pk),
        "code": vendor.code,
        "name": vendor.name,
        "gstin": vendor.gstin,
        "city": vendor.city,
        "kycStatus": vendor.kyc_status,
        "onboardedOn": vendor.onboarded_on.isoformat(),
        "datasetVersion": {"id": str(vendor.dataset_version_id), "label": str(vendor.dataset_version)},
        "riskScore": risk_score(indicators, findings),
        "indicators": indicators,
        "totals": {
            "transactions": totals["count"] or 0,
            "paid": str(totals["total"] or ZERO),
            "largest": str(totals["largest"] or ZERO),
            "payments": len(payments),
            "unknownPayeeAccounts": sum(1 for row in accounts_paid if row["bank_account"] not in known),
        },
        "monthly": [
            {"month": month, "count": values["count"], "amount": str(values["amount"])}
            for month, values in sorted(monthly.items())
        ],
        "bankTimeline": timeline,
        "findings": [
            {
                "id": str(f.pk),
                "ruleCode": f.rule_code,
                "title": f.title,
                "severity": f.severity,
                "riskScore": f.risk_score,
                "status": f.status,
                "exposure": str(f.exposure),
                "occurredOn": f.occurred_on.isoformat() if f.occurred_on else None,
                "engagement": {"id": str(f.engagement_id), "name": f.engagement.name},
            }
            for f in findings
        ],
    }


def has_risk_filter(queryset, value: str):
    if value == "flagged":
        return queryset.filter(Q(open_findings__gt=0) | Q(unverified_accounts__gt=0) | ~Q(kyc_status="verified"))
    return queryset
