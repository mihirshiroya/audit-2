"""Seed the fictional P2P risk and control matrix, build RCM rows and record control tests."""

from django.db import transaction
from django.db.models import Count, Q

from audits.events import record_event
from cases.services import display_name
from detection.models import Finding

from .models import Control, ControlTest, Risk, RiskControlMapping

CLOSED_FINDINGS = ("false_positive", "closed")

RISKS = [
    (
        "RSK-01",
        "Unauthorised or unbudgeted purchases",
        "Spend is committed without an approved purchase order.",
        "medium",
        "high",
    ),
    (
        "RSK-02",
        "Paying for goods not received",
        "Invoices are paid before goods or services are received.",
        "medium",
        "high",
    ),
    ("RSK-03", "Conflicts of interest in approval", "The same person requests and approves a purchase.", "low", "high"),
    (
        "RSK-04",
        "Duplicate or incorrect payments",
        "An invoice is paid twice or for the wrong amount.",
        "medium",
        "medium",
    ),
    (
        "RSK-05",
        "Fictitious or compromised vendors",
        "Payments go to inactive vendors or redirected bank accounts.",
        "low",
        "high",
    ),
    (
        "RSK-06",
        "Circumventing approval thresholds",
        "Purchases are split or approved above the approver's limit.",
        "medium",
        "medium",
    ),
    (
        "RSK-07",
        "Unreviewed off-cycle payments",
        "High-value payments are posted at weekends without justification.",
        "low",
        "medium",
    ),
]

CONTROLS = [
    (
        "CTRL-001",
        "Purchase order required above INR 50,000",
        "preventive",
        "it_dependent",
        "Per transaction",
        "Procurement Manager",
        "3.1",
        ["RSK-01"],
    ),
    (
        "CTRL-002",
        "Goods receipt before payment",
        "preventive",
        "automated",
        "Per transaction",
        "Warehouse Supervisor",
        "3.1",
        ["RSK-02"],
    ),
    (
        "CTRL-003",
        "Independent approval of purchases",
        "preventive",
        "automated",
        "Per transaction",
        "Head of Procurement",
        "4.2",
        ["RSK-03"],
    ),
    (
        "CTRL-004",
        "Approval matrix limits enforced",
        "preventive",
        "automated",
        "Per transaction",
        "Finance Controller",
        "3.4",
        ["RSK-06"],
    ),
    (
        "CTRL-005",
        "Related purchases assessed together",
        "detective",
        "manual",
        "Monthly",
        "Procurement Manager",
        "4.5",
        ["RSK-06"],
    ),
    (
        "CTRL-006",
        "Invoice, PO and payment matching",
        "preventive",
        "it_dependent",
        "Per transaction",
        "AP Manager",
        "6.2",
        ["RSK-04", "RSK-02"],
    ),
    (
        "CTRL-007",
        "Vendor master KYC and conflict checks",
        "detective",
        "manual",
        "Quarterly",
        "Vendor Master Data Lead",
        "5.1",
        ["RSK-05", "RSK-03"],
    ),
    (
        "CTRL-008",
        "Dual verification of vendor bank changes",
        "preventive",
        "manual",
        "Per change",
        "AP Manager",
        "5.1",
        ["RSK-05"],
    ),
    (
        "CTRL-009",
        "Weekend payment justification",
        "detective",
        "manual",
        "Weekly",
        "Finance Controller",
        "7.1",
        ["RSK-07"],
    ),
]


class ControlTestError(Exception):
    pass


@transaction.atomic
def seed_controls(organization) -> tuple[int, int]:
    risks = {}
    created_risks = created_controls = 0
    for code, title, description, likelihood, impact in RISKS:
        risk, created = Risk.objects.get_or_create(
            organization=organization,
            code=code,
            defaults={"title": title, "description": description, "likelihood": likelihood, "impact": impact},
        )
        risks[code] = risk
        created_risks += created
    for code, title, kind, nature, frequency, owner, clause, risk_codes in CONTROLS:
        control, created = Control.objects.get_or_create(
            organization=organization,
            code=code,
            defaults={
                "title": title,
                "control_type": kind,
                "nature": nature,
                "frequency": frequency,
                "owner_title": owner,
                "policy_clause": clause,
            },
        )
        created_controls += created
        for risk_code in risk_codes:
            RiskControlMapping.objects.get_or_create(risk=risks[risk_code], control=control)
    return created_risks, created_controls


def findings_for(organization, control):
    return Finding.objects.filter(organization=organization, rule__control_id=control.code)


def latest_test(control):
    return control.tests.order_by("-tested_on", "-created_at").first()


def test_payload(test) -> dict | None:
    if test is None:
        return None
    return {
        "id": str(test.pk),
        "designResult": test.design_result,
        "operatingResult": test.operating_result,
        "testedOn": test.tested_on.isoformat(),
        "sampleSize": test.sample_size,
        "exceptions": test.exceptions,
        "procedure": test.procedure,
        "conclusion": test.conclusion,
        "testedBy": test.tested_by_name,
        "engagement": {"id": str(test.engagement_id), "name": test.engagement.name} if test.engagement_id else None,
        "createdAt": test.created_at.isoformat(),
    }


def rcm_rows(organization) -> list[dict]:
    controls = list(Control.objects.filter(organization=organization).prefetch_related("risks").order_by("code"))
    counts = {
        row["rule__control_id"]: row
        for row in Finding.objects.filter(organization=organization)
        .values("rule__control_id")
        .annotate(total=Count("pk"), open=Count("pk", filter=~Q(status__in=CLOSED_FINDINGS)))
    }
    rules = {}
    for code, control_id in (
        Finding.objects.filter(organization=organization).values_list("rule_code", "rule__control_id").distinct()
    ):
        rules.setdefault(control_id, set()).add(code)
    from detection.registry import load_definitions

    for definition in load_definitions():
        rules.setdefault(definition["control_id"], set()).add(definition["id"])
    latest = {}
    for test in (
        ControlTest.objects.filter(control__in=controls)
        .select_related("engagement")
        .order_by("control_id", "-tested_on", "-created_at")
    ):
        latest.setdefault(test.control_id, test)
    return [
        {
            "id": str(control.pk),
            "code": control.code,
            "title": control.title,
            "controlType": control.control_type,
            "nature": control.nature,
            "frequency": control.frequency,
            "ownerTitle": control.owner_title,
            "policyClause": control.policy_clause,
            "risks": [
                {"id": str(r.pk), "code": r.code, "title": r.title, "rating": r.rating}
                for r in sorted(control.risks.all(), key=lambda r: r.code)
            ],
            "rules": sorted(rules.get(control.code, ())),
            "findings": counts.get(control.code, {}).get("total", 0),
            "openFindings": counts.get(control.code, {}).get("open", 0),
            "latestTest": test_payload(latest.get(control.pk)),
        }
        for control in controls
    ]


def validate_test(data: dict) -> None:
    design, operating = data["design_result"], data["operating_result"]
    if design == ControlTest.Design.INEFFECTIVE and operating == ControlTest.Operating.EFFECTIVE:
        raise ControlTestError("A control with inadequate design cannot be rated as operating effectively.")
    if operating in (ControlTest.Operating.EFFECTIVE, ControlTest.Operating.INEFFECTIVE):
        if data["sample_size"] < 1:
            raise ControlTestError("Record the sample size used to test operating effectiveness.")
        if data["exceptions"] > data["sample_size"]:
            raise ControlTestError("Exceptions cannot exceed the sample size.")
        if operating == ControlTest.Operating.EFFECTIVE and data["exceptions"] > 0 and not data["conclusion"]:
            raise ControlTestError("Explain why the control is effective despite exceptions.")
        if operating == ControlTest.Operating.INEFFECTIVE and data["exceptions"] == 0 and not data["conclusion"]:
            raise ControlTestError("Explain why the control is ineffective without sample exceptions.")
    elif data["exceptions"] > 0:
        raise ControlTestError("Exceptions are only recorded when operating effectiveness was tested.")


@transaction.atomic
def record_test(*, control, actor, data: dict) -> ControlTest:
    validate_test(data)
    test = ControlTest.objects.create(
        organization=control.organization,
        control=control,
        tested_by=actor,
        tested_by_name=display_name(actor),
        **data,
    )
    record_event(
        organization=control.organization,
        actor=actor,
        action="control.tested",
        entity_type="control",
        entity_id=control.pk,
        entity_label=f"{control.code} {control.title}",
        before={},
        after={
            "designResult": test.design_result,
            "operatingResult": test.operating_result,
            "testedOn": test.tested_on.isoformat(),
            "sampleSize": test.sample_size,
            "exceptions": test.exceptions,
        },
        metadata={"testId": str(test.pk)},
    )
    return test
