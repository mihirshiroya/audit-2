"""Read-only, organization-scoped data tools (PRD §11). The same registry backs the LangGraph assistant and the
FastMCP server.

Guarantees for every tool:
- The organization comes from the authenticated caller, never from tool arguments.
- Arguments are validated by a DRF serializer; queries are parameterized ORM queries. There is no SQL tool.
- Each call runs in a READ ONLY transaction with a statement timeout, and lists are capped at MAX_ROWS.
- People's names and bank details are masked before results leave the tool.
"""

from dataclasses import dataclass
from decimal import Decimal

from django.db import InternalError, OperationalError, connection, transaction
from django.db.models import Count, Q, Sum
from django.utils import timezone
from rest_framework import serializers

from common.pii import mask_account, mask_name, mask_text
from controls.models import Control, ControlTest
from detection.dashboard import build_dashboard
from detection.models import Finding
from detection.services import latest_loaded_version
from ledger.models import ApprovalMatrix, Invoice, Payment, PurchaseOrder, Transaction, Vendor, VendorBankHistory
from ledger.vendor_risk import vendor_rows
from policies.models import PolicyClause
from policies.retrieval import applicable_versions, index_clauses, search_clauses
from remediation.models import CorrectiveAction

MAX_ROWS = 25
STATEMENT_TIMEOUT_MS = 3000
CLOSED = [Finding.Status.FALSE_POSITIVE, Finding.Status.CLOSED]


class ToolError(Exception):
    pass


def _money(value) -> str:
    return f"{(value or Decimal('0')):.2f}"


def _date(value):
    return value.isoformat() if value else None


def _person(employee):
    if employee is None:
        return None
    return {"code": employee.code, "name": mask_name(employee.name), "designation": employee.designation}


def _version(organization):
    version = latest_loaded_version(organization)
    if version is None:
        raise ToolError("No validated dataset is loaded for this organization.")
    return version


# Tools. --------------------------------------------------------------------------------------------------------
class CodeArgs(serializers.Serializer):
    code = serializers.CharField(max_length=64)


class OptionalCodeArgs(serializers.Serializer):
    code = serializers.CharField(max_length=64, required=False, allow_blank=True)


class QueryArgs(serializers.Serializer):
    query = serializers.CharField(max_length=500)


class NoArgs(serializers.Serializer):
    pass


class FindingArgs(serializers.Serializer):
    finding_id = serializers.UUIDField()


def _transaction_row(txn):
    return {
        "code": txn.code,
        "date": txn.posting_date.date().isoformat(),
        "amount": _money(txn.amount),
        "currency": txn.currency,
        "status": txn.status,
        "department": txn.department.name,
        "vendor": txn.vendor.code if txn.vendor_id else None,
        "purchaseOrder": txn.purchase_order.number if txn.purchase_order_id else None,
        "invoice": txn.invoice.code if txn.invoice_id else None,
        "payment": txn.payment.reference if txn.payment_id else None,
        "description": mask_text(txn.description)[:300],
    }


def get_transaction(organization, code):
    txn = (
        Transaction.objects.filter(organization=organization, dataset_version=_version(organization), code=code)
        .select_related("department", "vendor", "purchase_order", "invoice", "payment", "employee", "approver")
        .first()
    )
    if txn is None:
        raise ToolError(f"No transaction {code} in the current dataset.")
    findings = Finding.objects.filter(organization=organization, evidence__transaction=txn).distinct()
    return {
        **_transaction_row(txn),
        "requester": _person(txn.employee),
        "approver": _person(txn.approver),
        "findings": [{"id": str(f.pk), "rule": f.rule_code, "title": f.title, "status": f.status} for f in findings],
    }


def get_vendor_profile(organization, code):
    version = _version(organization)
    vendor = vendor_rows(organization, version).filter(code=code).first()
    if vendor is None:
        raise ToolError(f"No vendor {code} in the current dataset.")
    return {
        "code": vendor.code,
        "name": mask_name(vendor.name),
        "city": vendor.city,
        "kycStatus": vendor.kyc_status,
        "onboardedOn": _date(vendor.onboarded_on),
        "transactions": vendor.transaction_count,
        "totalPaid": _money(vendor.total_paid),
        "bankAccounts": vendor.bank_accounts,
        "unverifiedBankAccounts": vendor.unverified_accounts,
        "openFindings": vendor.open_findings,
        "topRiskScore": vendor.top_risk,
    }


def get_related_payments(organization, code):
    """Payments to a vendor (vendor code) or against an invoice (invoice code or invoice number)."""
    version = _version(organization)
    payments = Payment.objects.filter(organization=organization, dataset_version=version).select_related(
        "vendor", "invoice"
    )
    payments = payments.filter(Q(vendor__code=code) | Q(invoice__code=code) | Q(invoice__invoice_number=code))
    total = payments.count()
    rows = [
        {
            "reference": p.reference,
            "date": _date(p.payment_date),
            "amount": _money(p.amount),
            "vendor": p.vendor.code,
            "invoice": p.invoice.code if p.invoice_id else None,
            "invoiceNumber": p.invoice.invoice_number if p.invoice_id else None,
            "method": p.method,
            "bankAccount": mask_account(p.bank_account),
        }
        for p in payments.order_by("-payment_date", "reference")[:MAX_ROWS]
    ]
    return {"total": total, "truncated": total > len(rows), "payments": rows}


def get_purchase_order(organization, code):
    po = (
        PurchaseOrder.objects.filter(organization=organization, dataset_version=_version(organization), number=code)
        .select_related("vendor", "department", "requester", "approver")
        .prefetch_related("items", "receipts")
        .first()
    )
    if po is None:
        raise ToolError(f"No purchase order {code} in the current dataset.")
    return {
        "number": po.number,
        "date": _date(po.po_date),
        "vendor": po.vendor.code,
        "department": po.department.name,
        "total": _money(po.total_amount),
        "status": po.status,
        "requester": _person(po.requester),
        "approver": _person(po.approver),
        "items": [
            {"line": i.line_number, "description": i.description[:200], "quantity": str(i.quantity), "amount": _money(i.amount)}
            for i in list(po.items.all())[:MAX_ROWS]
        ],
        "receipts": [
            {"number": r.number, "date": _date(r.received_date), "quantity": str(r.quantity_received), "status": r.status}
            for r in list(po.receipts.all())[:MAX_ROWS]
        ],
    }


def get_invoice_details(organization, code):
    invoice = (
        Invoice.objects.filter(organization=organization, dataset_version=_version(organization))
        .filter(Q(code=code) | Q(invoice_number=code))
        .select_related("vendor", "purchase_order")
        .first()
    )
    if invoice is None:
        raise ToolError(f"No invoice {code} in the current dataset.")
    paid = invoice.payments.aggregate(total=Sum("amount"), count=Count("id"))
    return {
        "code": invoice.code,
        "invoiceNumber": invoice.invoice_number,
        "vendor": invoice.vendor.code,
        "purchaseOrder": invoice.purchase_order.number if invoice.purchase_order_id else None,
        "date": _date(invoice.invoice_date),
        "amount": _money(invoice.amount),
        "tax": _money(invoice.tax_amount),
        "status": invoice.status,
        "payments": paid["count"],
        "paidTotal": _money(paid["total"]),
    }


def get_approval_history(organization, code):
    """Requester, approver and the approval-matrix band for a transaction code or purchase order number."""
    version = _version(organization)
    txn = (
        Transaction.objects.filter(organization=organization, dataset_version=version, code=code)
        .select_related("employee", "approver", "department", "purchase_order__requester", "purchase_order__approver")
        .first()
    )
    po = txn.purchase_order if txn and txn.purchase_order_id else None
    if txn is None:
        po = (
            PurchaseOrder.objects.filter(organization=organization, dataset_version=version, number=code)
            .select_related("requester", "approver", "department")
            .first()
        )
    if txn is None and po is None:
        raise ToolError(f"No transaction or purchase order {code} in the current dataset.")
    amount = txn.amount if txn else po.total_amount
    department = txn.department if txn else po.department
    requester = (po.requester if po else None) or (txn.employee if txn else None)
    approver = (po.approver if po else None) or (txn.approver if txn else None)
    band = (
        ApprovalMatrix.objects.filter(
            organization=organization, dataset_version=version, department=department,
            min_amount__lte=abs(amount), max_amount__gte=abs(amount),
        ).first()
    )
    return {
        "subject": code,
        "amount": _money(amount),
        "department": department.name,
        "requester": _person(requester),
        "approver": _person(approver),
        "selfApproved": bool(requester and approver and requester.pk == approver.pk),
        "approverLimit": _money(approver.approval_limit) if approver else None,
        "withinApproverLimit": bool(approver and abs(amount) <= approver.approval_limit),
        "requiredDesignation": band.approver_designation if band else None,
    }


def get_vendor_bank_changes(organization, code):
    history = VendorBankHistory.objects.filter(
        organization=organization, dataset_version=_version(organization), vendor__code=code
    ).select_related("changed_by").order_by("effective_from")
    rows = [
        {
            "effectiveFrom": _date(h.effective_from),
            "bank": h.bank_name,
            "account": mask_account(h.account_number),
            "verified": h.verified,
            "changedBy": h.changed_by.code if h.changed_by_id else None,
        }
        for h in history[:MAX_ROWS]
    ]
    if not rows and not Vendor.objects.filter(organization=organization, code=code).exists():
        raise ToolError(f"No vendor {code}.")
    return {"vendor": code, "changes": rows}


def get_department_risk(organization, code=""):
    dashboard = build_dashboard(organization, _version(organization))
    departments = dashboard["riskByDepartment"]
    if code:
        wanted = code.lower()
        departments = [d for d in departments if wanted in (d["code"].lower(), d["name"].lower())]
        if not departments:
            raise ToolError(f"No department {code}.")
    return {"departments": departments[:MAX_ROWS], "datasetVersion": dashboard["datasetVersion"]["label"]}


def prepare_policy_index(organization):
    """Embedding writes happen here, before the read-only transaction (a no-op when embeddings are off)."""
    versions = applicable_versions(organization, None)
    index_clauses(list(PolicyClause.objects.filter(version__in=versions)))


def search_policy_clauses(organization, query):
    hits = search_clauses(organization, query)
    return {
        "clauses": [
            {
                "clauseId": hit.clause.clause_id,
                "title": hit.clause.title,
                "policy": hit.clause.version.policy.title,
                "version": hit.clause.version.label,
                "versionId": str(hit.clause.version_id),
                "text": hit.clause.text,
                "retrieval": hit.source,
                "score": hit.score,
            }
            for hit in hits
        ]
    }


def get_control_test_results(organization, code=""):
    controls = Control.objects.filter(organization=organization).order_by("code")
    if code:
        controls = controls.filter(code=code)
    rows = []
    for control in controls[:MAX_ROWS]:
        latest = ControlTest.objects.filter(control=control).order_by("-tested_on", "-created_at").first()
        rows.append(
            {
                "code": control.code,
                "title": control.title,
                "policyClause": control.policy_clause or None,
                "latestTest": None
                if latest is None
                else {
                    "testedOn": _date(latest.tested_on),
                    "design": latest.design_result,
                    "operating": latest.operating_result,
                    "sampleSize": latest.sample_size,
                    "exceptions": latest.exceptions,
                },
            }
        )
    if code and not rows:
        raise ToolError(f"No control {code}.")
    return {"controls": rows}


def get_audit_summary(organization):
    version = _version(organization)
    dashboard = build_dashboard(organization, version)
    today = timezone.localdate()
    overdue = (
        CorrectiveAction.objects.filter(organization=organization, due_date__lt=today)
        .exclude(status=CorrectiveAction.Status.CLOSED)
        .select_related("finding")
        .order_by("due_date")
    )
    vendors = vendor_rows(organization, version).filter(top_risk__gt=0).order_by("-top_risk", "code")[:5]
    clause_for_rule = dict(
        Finding.objects.filter(organization=organization, dataset_version=version)
        .exclude(status__in=CLOSED)
        .values_list("rule_code", "rule__policy_clause")
        .distinct()
    )
    return {
        "datasetVersion": dashboard["datasetVersion"]["label"],
        "auditedTransactions": dashboard["auditedVolume"]["count"],
        "flaggedTransactions": dashboard["flaggedVolume"]["count"],
        "potentialExposure": dashboard["potentialExposure"]["amount"],
        "findings": dashboard["findings"]["total"],
        "findingsBySeverity": dashboard["findings"]["bySeverity"],
        "findingsByRule": sorted(
            ({**row, "policyClause": clause_for_rule.get(row["rule"]) or None} for row in dashboard["findings"]["byRule"]),
            key=lambda row: -row["findings"],
        ),
        "topDepartments": dashboard["riskByDepartment"][:3],
        "topVendors": [{"code": v.code, "topRiskScore": v.top_risk, "openFindings": v.open_findings} for v in vendors],
        "overdueActions": [
            {
                "reference": action.reference,
                "title": action.title,
                "dueDate": _date(action.due_date),
                "daysOverdue": (today - action.due_date).days,
                "priority": action.priority,
            }
            for action in overdue[:MAX_ROWS]
        ],
    }


def get_finding_evidence(organization, finding_id):
    finding = Finding.objects.filter(organization=organization, pk=finding_id).select_related("rule").first()
    if finding is None:
        raise ToolError("Finding not found.")
    return {
        "id": str(finding.pk),
        "rule": finding.rule_code,
        "ruleName": finding.rule.name,
        "policyClause": finding.rule.policy_clause or None,
        "title": finding.title,
        "summary": mask_text(finding.summary),
        "status": finding.status,
        "severity": finding.severity,
        "riskScore": finding.risk_score,
        "amount": _money(finding.amount),
        "exposure": _money(finding.exposure),
        "evidence": [
            {"role": e.role, "type": e.entity_type, "code": e.entity_code, "label": mask_text(e.label)}
            for e in finding.evidence.order_by("position")[:MAX_ROWS]
        ],
    }


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    args: type[serializers.Serializer]
    fn: object
    prepare: object = None


TOOLS = {
    tool.name: tool
    for tool in [
        Tool("get_transaction", "One transaction by code (e.g. TXN-000123) with linked records.", CodeArgs, get_transaction),
        Tool("get_vendor_profile", "Vendor profile and risk figures by vendor code.", CodeArgs, get_vendor_profile),
        Tool(
            "get_related_payments",
            "Payments for a vendor code, invoice code or invoice number.",
            CodeArgs,
            get_related_payments,
        ),
        Tool("get_purchase_order", "Purchase order by number with items and receipts.", CodeArgs, get_purchase_order),
        Tool("get_invoice_details", "Invoice by code or invoice number with payment totals.", CodeArgs, get_invoice_details),
        Tool(
            "get_approval_history",
            "Requester, approver and approval-matrix band for a transaction or purchase order.",
            CodeArgs,
            get_approval_history,
        ),
        Tool("get_vendor_bank_changes", "Bank account history for a vendor code.", CodeArgs, get_vendor_bank_changes),
        Tool("get_department_risk", "Risk figures by department (optionally one code or name).", OptionalCodeArgs, get_department_risk),
        Tool(
            "search_policy_clauses",
            "Policy clauses in force that match a question.",
            QueryArgs,
            search_policy_clauses,
            prepare=prepare_policy_index,
        ),
        Tool(
            "get_control_test_results",
            "Latest test of each control (optionally one control code).",
            OptionalCodeArgs,
            get_control_test_results,
        ),
        Tool("get_audit_summary", "Organization-wide findings, exposure, top vendors and overdue actions.", NoArgs, get_audit_summary),
        Tool("get_finding_evidence", "Evidence and rule for one finding ID.", FindingArgs, get_finding_evidence),
    ]
}


def call_tool(organization, name: str, arguments: dict | None = None) -> dict:
    """Validate, run read-only with a timeout, and return the tool's JSON result. Raises ToolError."""
    tool = TOOLS.get(name)
    if tool is None:
        raise ToolError(f"Unknown tool {name}.")
    if organization is None:
        raise ToolError("An organization is required.")
    validator = tool.args(data=arguments or {})
    if not validator.is_valid():
        raise ToolError(f"Invalid arguments for {name}: {validator.errors}")
    if tool.prepare is not None:
        tool.prepare(organization)
    holder = {}
    try:
        # Always rolled back: nothing can be written, and when this is nested in a caller's transaction the
        # READ ONLY mode and timeout end with the savepoint instead of leaking into the caller.
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SET TRANSACTION READ ONLY")
                cursor.execute("SELECT set_config('statement_timeout', %s, true)", [str(STATEMENT_TIMEOUT_MS)])
            holder["result"] = tool.fn(organization, **validator.validated_data)
            raise _ReadOnlyDone
    except _ReadOnlyDone:
        pass
    except OperationalError as error:
        if "statement timeout" in str(error):
            raise ToolError(f"{name} took longer than {STATEMENT_TIMEOUT_MS // 1000} s and was stopped.") from None
        raise
    except InternalError as error:
        if "read-only transaction" in str(error):
            raise ToolError(f"{name} attempted a write and was blocked.") from None
        raise
    return holder["result"]


class _ReadOnlyDone(Exception):
    pass
