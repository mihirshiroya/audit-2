"""Deterministic detection rules over one dataset version (PRD §FR3).

Rules read a `Context` of ledger records and return `Hit`s. They never write to the database, so they can be unit
tested with unsaved model instances. Thresholds come from the rule's YAML definition.
"""

from __future__ import annotations

import math
import re
from collections import defaultdict, deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from itertools import groupby
from statistics import median

from common.pii import mask_account, mask_text
from datasets.services import LOCAL_TZ
from ledger.models import (
    Employee,
    GoodsReceipt,
    Invoice,
    PurchaseOrder,
    PurchaseOrderItem,
    Transaction,
    Vendor,
    VendorBankHistory,
)

INACTIVE_STATUSES = {"reversed", "reversal"}
ZERO = Decimal("0")


@dataclass
class Evidence:
    role: str
    entity_type: str
    entity_code: str
    label: str
    data: dict
    transaction: Transaction | None = None
    amount: Decimal | None = None
    exposure: Decimal = ZERO


@dataclass
class Hit:
    key: tuple[str, ...]
    title: str
    summary: str
    evidence: list[Evidence]
    primary: Transaction | None = None
    vendor: Vendor | None = None
    department_id: object = None
    amount: Decimal = ZERO
    exposure: Decimal = ZERO
    occurred_on: date | None = None
    facts: dict = field(default_factory=dict)


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def local_date(moment) -> date:
    return moment.astimezone(LOCAL_TZ).date()


def purchase_amount(txn: Transaction) -> Decimal:
    """The amount that was approved: the PO total, else the invoice amount, else the posting itself."""
    if txn.purchase_order_id and txn.purchase_order is not None:
        return txn.purchase_order.total_amount
    if txn.invoice_id and txn.invoice is not None:
        return txn.invoice.amount
    return abs(txn.amount)


class Context:
    def __init__(
        self,
        *,
        transactions: Iterable[Transaction],
        invoices: Iterable[Invoice] = (),
        purchase_orders: Iterable[PurchaseOrder] = (),
        purchase_items: Iterable[PurchaseOrderItem] = (),
        receipts: Iterable[GoodsReceipt] = (),
        bank_history: Iterable[VendorBankHistory] = (),
        employees: Iterable[Employee] = (),
        vendors: Iterable[Vendor] = (),
    ):
        self.transactions = list(transactions)
        self.active = [t for t in self.transactions if t.status not in INACTIVE_STATUSES]
        self.invoices = list(invoices)
        self.purchase_orders = list(purchase_orders)
        self.items_by_po = defaultdict(list)
        for item in purchase_items:
            self.items_by_po[item.purchase_order_id].append(item)
        self.vendors = list(vendors)
        self.employees = list(employees)
        self.receipts_by_po = defaultdict(list)
        for receipt in receipts:
            self.receipts_by_po[receipt.purchase_order_id].append(receipt)
        self.bank_by_vendor = defaultdict(list)
        for bank in bank_history:
            self.bank_by_vendor[bank.vendor_id].append(bank)
        self.active_by_invoice = defaultdict(list)
        for txn in self.active:
            if txn.invoice_id:
                self.active_by_invoice[txn.invoice_id].append(txn)
        self.active_by_vendor = defaultdict(list)
        for txn in self.active:
            if txn.vendor_id:
                self.active_by_vendor[txn.vendor_id].append(txn)
        self.employee_by_account = {e.bank_account: e for e in self.employees if e.bank_account}

    @classmethod
    def for_version(cls, version) -> Context:
        scope = {"dataset_version": version}
        return cls(
            transactions=Transaction.objects.filter(**scope).select_related(
                "vendor",
                "employee",
                "approver",
                "purchase_order__requester",
                "purchase_order__approver",
                "invoice",
                "payment",
                "department",
            ),
            invoices=Invoice.objects.filter(**scope).select_related("vendor", "purchase_order"),
            purchase_orders=PurchaseOrder.objects.filter(**scope),
            purchase_items=PurchaseOrderItem.objects.filter(**scope),
            receipts=GoodsReceipt.objects.filter(**scope),
            bank_history=VendorBankHistory.objects.filter(**scope).select_related("vendor"),
            employees=Employee.objects.filter(**scope),
            vendors=Vendor.objects.filter(**scope),
        )


# Evidence snapshots. Keys are snake_case so `common.pii.mask_record` recognises personal fields. -----------------
def txn_data(txn: Transaction) -> dict:
    return {
        "code": txn.code,
        "posting_date": txn.posting_date.astimezone(LOCAL_TZ).isoformat(),
        "amount": str(txn.amount),
        "currency": txn.currency,
        "status": txn.status,
        "payment_method": txn.payment_method,
        "description": mask_text(txn.description),
        "vendor_code": txn.vendor.code if txn.vendor_id else "",
        "vendor_name": txn.vendor.name if txn.vendor_id else "",
        "requester_code": txn.employee.code if txn.employee_id else "",
        "requester_name": txn.employee.name if txn.employee_id else "",
        "approver_code": txn.approver.code if txn.approver_id else "",
        "approver_name": txn.approver.name if txn.approver_id else "",
        "purchase_order": txn.purchase_order.number if txn.purchase_order_id else "",
        "invoice": txn.invoice.code if txn.invoice_id else "",
        "invoice_number": txn.invoice.invoice_number if txn.invoice_id else "",
        "payment": txn.payment.reference if txn.payment_id else "",
        "bank_account": mask_account(txn.payment.bank_account) if txn.payment_id and txn.payment.bank_account else "",
    }


def flagged(txn: Transaction, exposure: Decimal | None = None, label: str = "Flagged transaction") -> Evidence:
    return Evidence(
        role="flagged",
        entity_type="transaction",
        entity_code=txn.code,
        label=label,
        data=txn_data(txn),
        transaction=txn,
        amount=txn.amount,
        exposure=abs(txn.amount) if exposure is None else exposure,
    )


def related(txn: Transaction, label: str) -> Evidence:
    return Evidence("related", "transaction", txn.code, label, txn_data(txn), transaction=txn, amount=txn.amount)


def invoice_ref(invoice: Invoice, label: str = "Invoice") -> Evidence:
    return Evidence(
        "reference",
        "invoice",
        invoice.code,
        label,
        {
            "code": invoice.code,
            "invoice_number": invoice.invoice_number,
            "invoice_date": invoice.invoice_date.isoformat(),
            "amount": str(invoice.amount),
            "vendor_code": invoice.vendor.code,
            "vendor_name": invoice.vendor.name,
            "purchase_order": invoice.purchase_order.number if invoice.purchase_order_id else "",
            "status": invoice.status,
        },
        amount=invoice.amount,
    )


def po_ref(po: PurchaseOrder, extra: dict | None = None) -> Evidence:
    data = {
        "number": po.number,
        "po_date": po.po_date.isoformat(),
        "total_amount": str(po.total_amount),
        "status": po.status,
        "requester_code": po.requester.code if po.requester_id else "",
        "requester_name": po.requester.name if po.requester_id else "",
        "approver_code": po.approver.code if po.approver_id else "",
        "approver_name": po.approver.name if po.approver_id else "",
    }
    return Evidence(
        "reference", "purchase_order", po.number, "Purchase order", {**data, **(extra or {})}, amount=po.total_amount
    )


def employee_ref(employee: Employee, label: str, extra: dict | None = None) -> Evidence:
    data = {
        "code": employee.code,
        "employee_name": employee.name,
        "designation": employee.designation,
        "approval_limit": str(employee.approval_limit),
        **(extra or {}),
    }
    return Evidence("reference", "employee", employee.code, label, data)


def bank_ref(bank: VendorBankHistory, label: str = "Vendor bank account") -> Evidence:
    return Evidence(
        "reference",
        "vendor_bank_history",
        f"{bank.vendor.code}@{bank.effective_from.isoformat()}",
        label,
        {
            "vendor_code": bank.vendor.code,
            "bank_account": mask_account(bank.account_number),
            "bank_name": bank.bank_name,
            "effective_from": bank.effective_from.isoformat(),
            "verified": bank.verified,
        },
    )


def _hit(key, title, summary, evidence, *, primary=None, facts=None) -> Hit:
    flagged_rows = [e for e in evidence if e.role == "flagged"]
    primary = primary or (flagged_rows[0].transaction if flagged_rows else None)
    return Hit(
        key=tuple(str(part) for part in key),
        title=title,
        summary=summary,
        evidence=evidence,
        primary=primary,
        vendor=primary.vendor if primary is not None and primary.vendor_id else None,
        department_id=primary.department_id if primary is not None else None,
        amount=sum((abs(e.amount or ZERO) for e in flagged_rows), ZERO),
        exposure=sum((e.exposure for e in flagged_rows), ZERO),
        occurred_on=local_date(primary.posting_date) if primary is not None else None,
        facts=facts or {},
    )


def _rupees(value: Decimal) -> str:
    return f"₹{value:,.2f}"


def _per_purchase(txns: Iterable[Transaction]) -> dict[str, list[Transaction]]:
    """Group postings by invoice (instalments of one invoice are one purchase), falling back to the posting."""
    groups: dict[str, list[Transaction]] = defaultdict(list)
    for txn in txns:
        groups[txn.invoice.code if txn.invoice_id else txn.code].append(txn)
    return groups


def _threshold(thresholds: dict, name: str, default) -> Decimal:
    return Decimal(str(thresholds.get(name, default)))


# Rules. ---------------------------------------------------------------------------------------------------------
def r001_duplicate_payment(ctx: Context, thresholds: dict) -> list[Hit]:
    tolerance = _threshold(thresholds, "amount_tolerance", 0)
    groups: dict[tuple, list[Invoice]] = defaultdict(list)
    for invoice in ctx.invoices:
        number = invoice.invoice_number.strip().upper()
        if number:
            groups[(invoice.vendor_id, number)].append(invoice)
    hits = []
    for invoices in groups.values():
        if len(invoices) < 2:
            continue
        invoices = [i for i in invoices if abs(i.amount - invoices[0].amount) <= tolerance]
        # Reversal check: an invoice whose payments were all reversed is no longer paid.
        paid = [
            inv for inv in sorted(invoices, key=lambda i: (i.invoice_date, i.code)) if ctx.active_by_invoice[inv.id]
        ]
        if len(paid) < 2:
            continue
        original = paid[0]
        for duplicate in paid[1:]:
            evidence = [flagged(t, label="Duplicate payment") for t in ctx.active_by_invoice[duplicate.id]]
            evidence += [related(t, "Original payment") for t in ctx.active_by_invoice[original.id]]
            evidence += [invoice_ref(original, "Original invoice"), invoice_ref(duplicate, "Duplicate invoice")]
            hits.append(
                _hit(
                    ("R-001", original.code, duplicate.code),
                    f"Invoice {duplicate.invoice_number} from {duplicate.vendor.name} paid twice",
                    f"Invoices {original.code} and {duplicate.code} carry the same vendor, invoice number "
                    f"({duplicate.invoice_number}) and amount ({_rupees(duplicate.amount)}), and both were paid. "
                    "Neither payment was reversed.",
                    evidence,
                    facts={"invoice_number": duplicate.invoice_number, "amount": str(duplicate.amount)},
                )
            )
    return hits


def r002_split_purchase(ctx: Context, thresholds: dict) -> list[Hit]:
    limit = _threshold(thresholds, "po_threshold", 50000)
    floor = limit * _threshold(thresholds, "min_piece_ratio", 0.8)
    window = int(thresholds.get("window_days", 7))
    min_pieces = int(thresholds.get("min_pieces", 2))
    pieces: dict[tuple, dict[str, Invoice]] = defaultdict(dict)
    for txn in ctx.active:
        if txn.purchase_order_id or not txn.invoice_id:
            continue
        if floor <= txn.invoice.amount <= limit:
            pieces[(txn.vendor_id, txn.employee_id, txn.department_id)][txn.invoice.code] = txn.invoice
    hits = []
    for invoices in pieces.values():
        ordered = sorted(invoices.values(), key=lambda i: (i.invoice_date, i.code))
        start = 0
        while start < len(ordered):
            end = start
            while (
                end + 1 < len(ordered) and (ordered[end + 1].invoice_date - ordered[start].invoice_date).days <= window
            ):
                end += 1
            cluster = ordered[start : end + 1]
            total = sum((i.amount for i in cluster), ZERO)
            if len(cluster) >= min_pieces and total > limit:
                evidence = [flagged(t, label="Split purchase") for i in cluster for t in ctx.active_by_invoice[i.id]]
                evidence += [invoice_ref(i) for i in cluster]
                vendor = cluster[0].vendor
                span = (cluster[-1].invoice_date - cluster[0].invoice_date).days
                hits.append(
                    _hit(
                        ("R-002", *(i.code for i in cluster)),
                        f"{len(cluster)} purchases from {vendor.name} split under the PO threshold",
                        f"{len(cluster)} invoices without a purchase order, each between {_rupees(floor)} and "
                        f"{_rupees(limit)}, were raised within {span} days by the same requester. "
                        f"Together they total {_rupees(total)}, above the {_rupees(limit)} PO threshold.",
                        evidence,
                        facts={"total": str(total), "pieces": len(cluster)},
                    )
                )
                start = end + 1
            else:
                start += 1
    return hits


def r003_self_approval(ctx: Context, thresholds: dict) -> list[Hit]:
    candidates = []
    for txn in ctx.active:
        po = txn.purchase_order if txn.purchase_order_id else None
        if (txn.employee_id and txn.employee_id == txn.approver_id) or (
            po is not None and po.requester_id and po.requester_id == po.approver_id
        ):
            candidates.append(txn)
    hits = []
    for key, txns in _per_purchase(candidates).items():
        first = txns[0]
        person = first.employee if first.employee_id else first.purchase_order.requester
        evidence = [flagged(t, label="Self-approved purchase") for t in txns]
        evidence.append(employee_ref(person, "Requester and approver"))
        if first.purchase_order_id:
            evidence.append(po_ref(first.purchase_order))
        hits.append(
            _hit(
                ("R-003", key),
                f"{person.name} approved their own purchase",
                f"{person.name} ({person.code}) is both the requester and the approver of "
                f"{first.purchase_order.number if first.purchase_order_id else first.code}, "
                f"for {_rupees(purchase_amount(first))}.",
                evidence,
            )
        )
    return hits


def r004_missing_po(ctx: Context, thresholds: dict) -> list[Hit]:
    limit = _threshold(thresholds, "po_threshold", 50000)
    candidates = [t for t in ctx.active if not t.purchase_order_id and purchase_amount(t) > limit]
    hits = []
    for key, txns in _per_purchase(candidates).items():
        first = txns[0]
        evidence = [flagged(t, label="Paid without a PO") for t in txns]
        if first.invoice_id:
            evidence.append(invoice_ref(first.invoice))
        hits.append(
            _hit(
                ("R-004", key),
                f"{_rupees(purchase_amount(first))} paid to {first.vendor.name if first.vendor_id else 'a vendor'} "
                "without a PO",
                f"{first.invoice.code if first.invoice_id else first.code} for "
                f"{_rupees(purchase_amount(first))} is above the {_rupees(limit)} PO threshold, "
                "but no purchase order is linked to it.",
                evidence,
            )
        )
    return hits


def r005_employee_vendor_match(ctx: Context, thresholds: dict) -> list[Hit]:
    hits = []
    shared: dict[tuple, list[Transaction]] = defaultdict(list)
    for txn in ctx.active:
        account = txn.payment.bank_account if txn.payment_id else ""
        if account and account in ctx.employee_by_account and txn.vendor_id:
            shared[(txn.vendor_id, account)].append(txn)
    for (_vendor_id, account), txns in shared.items():
        employee = ctx.employee_by_account[account]
        vendor = txns[0].vendor
        evidence = [flagged(t, label="Paid into an employee's account") for t in txns]
        evidence.append(employee_ref(employee, "Employee holding the account", {"bank_account": mask_account(account)}))
        evidence += [bank_ref(b) for b in ctx.bank_by_vendor[vendor.pk] if b.account_number == account]
        hits.append(
            _hit(
                ("R-005", "bank", vendor.code, account[-4:], employee.code),
                f"{vendor.name} paid into an account held by an employee",
                f"{len(txns)} payment(s) to {vendor.name} went to account {mask_account(account)}, which is the "
                f"registered bank account of employee {employee.code}.",
                evidence,
            )
        )
    by_address = {_norm(e.address): e for e in ctx.employees if _norm(e.address)}
    for vendor in ctx.vendors:
        employee = by_address.get(_norm(vendor.address))
        txns = ctx.active_by_vendor.get(vendor.pk, [])
        if employee is None or not txns:
            continue
        evidence = [flagged(t, label="Payment to address-matched vendor") for t in txns]
        evidence.append(employee_ref(employee, "Employee at the same address", {"address": "[address]"}))
        hits.append(
            _hit(
                ("R-005", "address", vendor.code, employee.code),
                f"{vendor.name} shares an address with an employee",
                f"The registered address of {vendor.name} matches the address of employee {employee.code}.",
                evidence,
            )
        )
    return hits


def r006_weekend_payment(ctx: Context, thresholds: dict) -> list[Hit]:
    limit = _threshold(thresholds, "weekend_threshold", 25000)
    keywords = [str(k).lower() for k in thresholds.get("justification_keywords", [])]
    hits = []
    for txn in ctx.active:
        posted = txn.posting_date.astimezone(LOCAL_TZ)
        if posted.weekday() < 5 or abs(txn.amount) <= limit:
            continue
        if any(keyword in (txn.description or "").lower() for keyword in keywords):
            continue
        hits.append(
            _hit(
                ("R-006", txn.code),
                f"{_rupees(abs(txn.amount))} posted on a {posted:%A}",
                f"{txn.code} was posted on {posted:%A %d %b %Y} for {_rupees(abs(txn.amount))}, above the "
                f"{_rupees(limit)} weekend threshold, and no justification is recorded.",
                [flagged(txn, label="Weekend posting")],
            )
        )
    return hits


def r009_amount_mismatch(ctx: Context, thresholds: dict) -> list[Hit]:
    ratio = _threshold(thresholds, "tolerance_ratio", 0.01)
    minimum = _threshold(thresholds, "min_difference", 1)
    hits = []
    for invoice in ctx.invoices:
        txns = ctx.active_by_invoice.get(invoice.id, [])
        if not txns:
            continue
        po = invoice.purchase_order if invoice.purchase_order_id else None
        if po is not None:
            difference = invoice.amount - po.total_amount
            if abs(difference) > max(minimum, ratio * po.total_amount):
                over = max(difference, ZERO)
                evidence = [flagged(t, exposure=over / len(txns), label="Payment on mismatched invoice") for t in txns]
                evidence += [invoice_ref(invoice), po_ref(po)]
                hits.append(
                    _hit(
                        ("R-009", "po", invoice.code),
                        f"Invoice {invoice.code} differs from {po.number} by {_rupees(abs(difference))}",
                        f"Invoice {invoice.code} is for {_rupees(invoice.amount)} but purchase order {po.number} "
                        f"totals {_rupees(po.total_amount)}.",
                        evidence,
                        facts={"difference": str(difference)},
                    )
                )
        paid = sum((t.amount for t in txns), ZERO)
        over = paid - invoice.amount
        if over > max(minimum, ratio * invoice.amount):
            evidence = [flagged(t, exposure=over / len(txns), label="Overpayment") for t in txns]
            evidence.append(invoice_ref(invoice))
            hits.append(
                _hit(
                    ("R-009", "overpaid", invoice.code),
                    f"{_rupees(over)} paid above invoice {invoice.code}",
                    f"Posted payments against invoice {invoice.code} total {_rupees(paid)}, which is {_rupees(over)} "
                    f"more than the invoiced {_rupees(invoice.amount)}.",
                    evidence,
                    facts={"paid": str(paid), "over": str(over)},
                )
            )
    return hits


def r007_unusual_vendor_payment(ctx: Context, thresholds: dict) -> list[Hit]:
    minimum = _threshold(thresholds, "minimum_amount", 500000)
    multiple = _threshold(thresholds, "median_multiple", 8)
    min_history = int(thresholds.get("min_history", 12))
    groups = defaultdict(list)
    for txn in ctx.active:
        if txn.vendor_id and txn.payment_id and txn.amount > 0:
            groups[(txn.vendor_id, txn.currency)].append(txn)
    hits = []
    for entries in groups.values():
        history = deque(maxlen=max(min_history, 60))
        seen_payments = set()
        entries.sort(key=lambda txn: (txn.payment.payment_date, txn.code))
        for _, day_entries in groupby(entries, key=lambda txn: txn.payment.payment_date):
            new_amounts = []
            for txn in day_entries:
                if txn.payment_id in seen_payments:
                    continue
                seen_payments.add(txn.payment_id)
                amount = txn.payment.amount
                if amount <= 0:
                    continue
                if len(history) >= min_history and amount >= minimum:
                    baseline = median(history)
                    if amount > multiple * baseline:
                        hits.append(
                            _hit(
                                ("R-007", txn.payment.reference),
                                f"Unusual payment to {txn.vendor.name}",
                                f"{txn.payment.reference} was {amount:,.2f} {txn.currency}, above {multiple} times "
                                f"the median of {len(history)} prior payments ({baseline:,.2f} {txn.currency}).",
                                [flagged(txn, exposure=ZERO, label="Unusual vendor payment")],
                                facts={"historicalMedian": str(baseline), "priorPayments": len(history)},
                            )
                        )
                new_amounts.append(amount)
            history.extend(new_amounts)
    return hits


def r008_benford(ctx: Context, thresholds: dict) -> list[Hit]:
    minimum = max(500, int(thresholds.get("min_population", 500)))
    effect = float(thresholds.get("min_mad", 0.025))
    groups = defaultdict(list)
    for txn in ctx.active:
        if txn.amount > 0:
            groups[(txn.department_id, txn.gl_account, txn.currency)].append(txn)
    hits = []
    for (department, account, currency), entries in groups.items():
        if not account or len(entries) < minimum:
            continue
        amounts = sorted(txn.amount for txn in entries)
        n = len(amounts)
        if amounts[n * 9 // 10] < 10 * amounts[n // 10] or len(set(amounts)) < n / 2:
            continue
        observed = [0] * 9
        for amount in amounts:
            observed[amount.as_tuple().digits[0] - 1] += 1
        expected = [math.log10(1 + 1 / digit) for digit in range(1, 10)]
        chi_squared = sum(
            (count - n * share) ** 2 / (n * share) for count, share in zip(observed, expected, strict=True)
        )
        mad = sum(abs(count / n - share) for count, share in zip(observed, expected, strict=True)) / 9
        # Eight degrees of freedom and p < .001. Also require a minimum practical deviation.
        if chi_squared <= 26.124 or mad < effect:
            continue
        primary = max(entries, key=lambda txn: (txn.posting_date, txn.code))
        facts = {"population": n, "currency": currency, "observed": observed, "chiSquared": chi_squared, "mad": mad}
        hits.append(
            _hit(
                ("R-008", department or "", account, currency),
                f"First-digit deviation in GL {account} ({currency})",
                f"{n} positive postings in one department, GL account and currency diverge from the expected "
                "first-digit distribution. Inspect the population as a group.",
                [Evidence("reference", "ledger_population", account, "First-digit distribution", facts)],
                primary=primary,
                facts=facts,
            )
        )
    return hits


def r010_approval_limit(ctx: Context, thresholds: dict) -> list[Hit]:
    candidates = []
    for txn in ctx.active:
        approver = (
            txn.approver
            if txn.approver_id
            else (txn.purchase_order.approver if txn.purchase_order_id and txn.purchase_order.approver_id else None)
        )
        if approver is not None and purchase_amount(txn) > approver.approval_limit:
            candidates.append((txn, approver))
    grouped: dict[str, list[tuple]] = defaultdict(list)
    for txn, approver in candidates:
        grouped[txn.invoice.code if txn.invoice_id else txn.code].append((txn, approver))
    hits = []
    for key, rows in grouped.items():
        txn, approver = rows[0]
        amount = purchase_amount(txn)
        evidence = [flagged(t, label="Approved above limit") for t, _ in rows]
        evidence.append(employee_ref(approver, "Approver"))
        if txn.purchase_order_id:
            evidence.append(po_ref(txn.purchase_order))
        hits.append(
            _hit(
                ("R-010", key),
                f"{_rupees(amount)} approved by {approver.name} above their {_rupees(approver.approval_limit)} limit",
                f"{approver.name} ({approver.designation}, {approver.code}) approved {_rupees(amount)}, which is "
                f"{_rupees(amount - approver.approval_limit)} above their approval limit of "
                f"{_rupees(approver.approval_limit)}.",
                evidence,
                facts={"limit": str(approver.approval_limit), "amount": str(amount)},
            )
        )
    return hits


def r011_inactive_vendor(ctx: Context, thresholds: dict) -> list[Hit]:
    statuses = {str(s) for s in thresholds.get("inactive_statuses", ["expired"])}
    hits = []
    for vendor in ctx.vendors:
        txns = [
            t
            for t in ctx.active_by_vendor.get(vendor.pk, [])
            if vendor.kyc_status in statuses or local_date(t.posting_date) < vendor.onboarded_on
        ]
        if not txns:
            continue
        reason = (
            f"its KYC status is {vendor.kyc_status}"
            if vendor.kyc_status in statuses
            else f"before it was onboarded on {vendor.onboarded_on:%d %b %Y}"
        )
        # The exception is the vendor master record; its payments are context, so they are not "flagged".
        evidence = [
            Evidence(
                "flagged",
                "vendor",
                vendor.code,
                "Inactive vendor",
                {
                    "code": vendor.code,
                    "vendor_name": vendor.name,
                    "kyc_status": vendor.kyc_status,
                    "onboarded_on": vendor.onboarded_on.isoformat(),
                },
            )
        ]
        evidence += [related(t, "Payment while inactive") for t in txns]
        latest = max(txns, key=lambda t: t.posting_date)
        hit = _hit(
            ("R-011", vendor.code),
            f"{vendor.name} paid while inactive",
            f"{len(txns)} payment(s) went to {vendor.name} ({vendor.code}) while {reason}. The vendor record "
            "should be blocked for payment until KYC is renewed.",
            evidence,
            primary=latest,
        )
        hit.amount = sum((abs(t.amount) for t in txns), ZERO)
        hits.append(hit)
    return hits


def r013_recent_bank_change(ctx: Context, thresholds: dict) -> list[Hit]:
    window = int(thresholds.get("window_days", 30))
    grouped: dict[tuple, list[Transaction]] = defaultdict(list)
    banks = {}
    for txn in ctx.active:
        if not (txn.payment_id and txn.vendor_id and txn.payment.bank_account):
            continue
        for bank in ctx.bank_by_vendor.get(txn.vendor_id, []):
            days = (txn.payment.payment_date - bank.effective_from).days
            if bank.account_number == txn.payment.bank_account and not bank.verified and 0 <= days <= window:
                grouped[(txn.vendor_id, bank.pk)].append(txn)
                banks[bank.pk] = bank
    hits = []
    for (_vendor, bank_id), txns in grouped.items():
        bank = banks[bank_id]
        vendor = txns[0].vendor
        days = min((t.payment.payment_date - bank.effective_from).days for t in txns)
        evidence = [flagged(t, label="Paid to a recently changed account") for t in txns]
        evidence.append(bank_ref(bank, "Unverified bank change"))
        hits.append(
            _hit(
                ("R-013", vendor.code, bank.effective_from.isoformat(), bank.account_number[-4:]),
                f"{vendor.name} paid {days} day(s) after an unverified bank change",
                f"{vendor.name}'s bank account changed to {mask_account(bank.account_number)} on "
                f"{bank.effective_from:%d %b %Y} and the change was not verified. {len(txns)} payment(s) went to the "
                f"new account within {window} days.",
                evidence,
                facts={"days_after_change": days},
            )
        )
    return hits


def r014_missing_receipt(ctx: Context, thresholds: dict) -> list[Hit]:
    grouped: dict[tuple[str, str], list[Transaction]] = defaultdict(list)
    match_data = {}
    tolerance = _threshold(thresholds, "tolerance_ratio", 0.01)
    for txn in ctx.active:
        invoice = txn.invoice if txn.invoice_id else None
        po = txn.purchase_order if txn.purchase_order_id else invoice.purchase_order if invoice else None
        if po is None or txn.amount <= 0:
            continue
        payment = txn.payment if txn.payment_id else None
        paid_on = payment.payment_date if payment else local_date(txn.posting_date)
        receipts = [
            receipt
            for receipt in ctx.receipts_by_po.get(po.pk, [])
            if receipt.received_date <= paid_on
            and receipt.quantity_received > 0
            and receipt.status.casefold() not in {"cancelled", "reversed", "rejected", "returned"}
        ]
        items = ctx.items_by_po.get(po.pk, [])
        reason = ""
        if not receipts:
            reason = "no goods receipt"
        elif invoice and (
            invoice.purchase_order_id != po.pk
            or invoice.vendor_id != po.vendor_id
            or invoice.currency != po.currency
            or (
                payment
                and (
                    payment.invoice_id != invoice.pk
                    or payment.vendor_id != invoice.vendor_id
                    or payment.currency != invoice.currency
                )
            )
            or (txn.vendor_id and txn.vendor_id != po.vendor_id)
            or txn.currency != po.currency
        ):
            reason = "inconsistent order, invoice or payment references"
        elif invoice and items and not any(receipt.status.casefold() == "complete" for receipt in receipts):
            quantity = sum((receipt.quantity_received for receipt in receipts), ZERO)
            ceiling = ZERO
            # Receipts have no per-item key. Value the received quantity using the most expensive possible
            # allocation to avoid treating a legitimate partial delivery as an exception.
            valued_items = [(item.amount / item.quantity, item.quantity) for item in items if item.quantity > 0]
            for unit_price, ordered in sorted(valued_items, reverse=True):
                received = min(quantity, ordered)
                ceiling += received * unit_price
                quantity -= received
            if valued_items and invoice.amount > ceiling * (1 + tolerance):
                reason = "invoice exceeds the value supported by receipts"
        if reason:
            key = (po.number, invoice.code if invoice and reason != "no goods receipt" else "", reason)
            grouped[key].append(txn)
            match_data[key] = po, invoice if key[1] else None, receipts, reason
    hits = []
    for key, txns in grouped.items():
        po, invoice, receipts, reason = match_data[key]
        number = po.number
        evidence = [flagged(t, label="Unmatched payment") for t in txns]
        evidence.append(po_ref(po, {"goods_receipts": len(receipts)}))
        if invoice:
            evidence.append(invoice_ref(invoice))
        evidence.extend(
            Evidence(
                "reference",
                "goods_receipt",
                receipt.number,
                "Goods receipt",
                {"receivedOn": receipt.received_date.isoformat(), "quantity": str(receipt.quantity_received)},
            )
            for receipt in receipts
        )
        hits.append(
            _hit(
                ("R-014", number) if reason == "no goods receipt" else ("R-014", *key),
                f"{number} paid with {reason}",
                f"Payment against purchase order {number} could not be reconciled as of the payment date: {reason}.",
                evidence,
            )
        )
    return hits


RULES: dict[str, Callable[[Context, dict], list[Hit]]] = {
    "R-001": r001_duplicate_payment,
    "R-002": r002_split_purchase,
    "R-003": r003_self_approval,
    "R-004": r004_missing_po,
    "R-005": r005_employee_vendor_match,
    "R-006": r006_weekend_payment,
    "R-007": r007_unusual_vendor_payment,
    "R-008": r008_benford,
    "R-009": r009_amount_mismatch,
    "R-010": r010_approval_limit,
    "R-011": r011_inactive_vendor,
    "R-013": r013_recent_bank_change,
    "R-014": r014_missing_receipt,
}

SEVERITY_BASE = {"high": 80, "medium": 58, "low": 30}


def risk_score(severity: str, amount: Decimal, requires_review: bool) -> int:
    """Deterministic rule score (0-100). A prioritization aid until the ML blend in Phase 10, not a probability."""
    magnitude = max(0, round(4 * math.log10(max(float(amount), 1) / 10_000))) if amount else 0
    return int(min(100, SEVERITY_BASE.get(severity, 30) + min(magnitude, 12) + (4 if requires_review else 0)))
