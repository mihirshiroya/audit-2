"""Point-in-time transaction features (PRD §10).

Rows are processed in posting order and every historical feature (vendor history, GL statistics, duplicate counts,
Benford deviation) only sees earlier postings, so no feature uses future information. Ground-truth labels are never
read here.
"""

import calendar
import math
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import timedelta

import numpy as np

from detection.engine import INACTIVE_STATUSES, Context, _norm, local_date, purchase_amount

FEATURES: tuple[tuple[str, str], ...] = (
    ("log_amount", "Amount (log10)"),
    ("amount_to_limit", "Amount / approver limit"),
    ("vendor_age_days", "Vendor age (days)"),
    ("vendor_prior_payments", "Earlier payments to vendor"),
    ("duplicate_count", "Earlier same-vendor, same-amount postings"),
    ("self_approval", "Requester approved own purchase"),
    ("address_match", "Vendor matches an employee"),
    ("po_missing", "No purchase order"),
    ("invoice_po_gap", "Invoice vs PO amount gap"),
    ("receipt_missing", "No goods receipt before posting"),
    ("weekend", "Weekend posting"),
    ("month_end", "Month-end posting"),
    ("gl_zscore", "Amount z-score within GL account"),
    ("bank_change_recency", "Days since vendor bank change"),
    ("benford_deviation", "Vendor first-digit (Benford) deviation"),
)
FEATURE_NAMES = tuple(name for name, _ in FEATURES)
FEATURE_LABELS = dict(FEATURES)

DUPLICATE_WINDOW = timedelta(days=30)
NO_BANK_CHANGE_DAYS = 365
MIN_GL_HISTORY = 5
MIN_BENFORD_HISTORY = 10
BENFORD = np.log10(1 + 1 / np.arange(1, 10))


@dataclass
class FeatureFrame:
    transactions: list  # Transaction objects, posting order
    matrix: np.ndarray  # shape (n, len(FEATURE_NAMES))
    groups: list[str]  # related-record key used to keep anomaly groups in one split

    @property
    def codes(self) -> list[str]:
        return [txn.code for txn in self.transactions]


class _RunningStats:
    __slots__ = ("count", "mean", "m2")

    def __init__(self):
        self.count, self.mean, self.m2 = 0, 0.0, 0.0

    def zscore(self, value: float) -> float:
        if self.count < MIN_GL_HISTORY:
            return 0.0
        std = math.sqrt(self.m2 / (self.count - 1))
        return (value - self.mean) / std if std > 1e-9 else 0.0

    def add(self, value: float):
        self.count += 1
        delta = value - self.mean
        self.mean += delta / self.count
        self.m2 += delta * (value - self.mean)


def _first_digit(amount: float) -> int:
    amount = abs(amount)
    if amount < 1:
        return 0
    return int(str(int(amount))[0])


def _benford_mad(counts: np.ndarray) -> float:
    total = counts.sum()
    if total < MIN_BENFORD_HISTORY:
        return 0.0
    return float(np.abs(counts / total - BENFORD).mean())


def group_key(txn) -> str:
    if txn.invoice_id:
        return f"invoice:{txn.invoice_id}"
    if txn.purchase_order_id:
        return f"po:{txn.purchase_order_id}"
    return f"txn:{txn.pk}"


def build_features(context: Context) -> FeatureFrame:
    transactions = sorted(context.transactions, key=lambda t: (t.posting_date, t.code))
    employee_addresses = {_norm(e.address) for e in context.employees if _norm(e.address)}
    employee_accounts = set(context.employee_by_account)
    bank_changes = {
        vendor_id: sorted(b.effective_from for b in history)[1:]  # the first record is onboarding, not a change
        for vendor_id, history in context.bank_by_vendor.items()
    }
    receipts_by_po = {po: sorted(r.received_date for r in items) for po, items in context.receipts_by_po.items()}

    vendor_payments: dict = defaultdict(int)
    recent_by_vendor_amount: dict = defaultdict(deque)
    gl_stats: dict = defaultdict(_RunningStats)
    vendor_digits: dict = defaultdict(lambda: np.zeros(9))

    rows = []
    for txn in transactions:
        active = txn.status not in INACTIVE_STATUSES
        amount = float(purchase_amount(txn))
        posted = local_date(txn.posting_date)
        log_amount = math.log10(1 + abs(amount))
        po = txn.purchase_order if txn.purchase_order_id else None
        approver = txn.approver if txn.approver_id else (po.approver if po and po.approver_id else None)
        limit = float(approver.approval_limit) if approver and approver.approval_limit else 0.0
        vendor = txn.vendor if txn.vendor_id else None

        recent = recent_by_vendor_amount[(txn.vendor_id, round(abs(float(txn.amount)), 2))]
        while recent and txn.posting_date - recent[0] > DUPLICATE_WINDOW:
            recent.popleft()

        requester = po.requester_id if po else txn.employee_id
        po_approver = po.approver_id if po else txn.approver_id
        account = txn.payment.bank_account if txn.payment_id and txn.payment else ""
        invoice = txn.invoice if txn.invoice_id else None
        changes = [day for day in bank_changes.get(txn.vendor_id, []) if day <= posted]
        receipts = receipts_by_po.get(txn.purchase_order_id, [])
        last_day = calendar.monthrange(posted.year, posted.month)[1]

        rows.append(
            [
                log_amount,
                min(amount / limit, 10.0) if limit else 0.0,
                max((posted - vendor.onboarded_on).days, 0) if vendor else 0,
                vendor_payments[txn.vendor_id] if vendor else 0,
                len(recent),
                float(bool(requester and po_approver and requester == po_approver)),
                float(
                    bool(vendor and _norm(vendor.address) in employee_addresses)
                    or bool(account and account in employee_accounts)
                ),
                float(po is None),
                min(abs(float(invoice.amount) - float(po.total_amount)) / float(po.total_amount), 5.0)
                if invoice and po and po.total_amount
                else 0.0,
                float(bool(po) and not any(day <= posted for day in receipts)),
                float(posted.weekday() >= 5),
                float(posted.day >= last_day - 2),
                gl_stats[txn.gl_account].zscore(log_amount) if txn.gl_account else 0.0,
                min((posted - changes[-1]).days, NO_BANK_CHANGE_DAYS) if changes else NO_BANK_CHANGE_DAYS,
                _benford_mad(vendor_digits[txn.vendor_id]) if vendor else 0.0,
            ]
        )

        if active:
            vendor_payments[txn.vendor_id] += 1
            recent.append(txn.posting_date)
            if txn.gl_account:
                gl_stats[txn.gl_account].add(log_amount)
            digit = _first_digit(amount)
            if digit and vendor:
                vendor_digits[txn.vendor_id][digit - 1] += 1

    matrix = np.asarray(rows, dtype=float).reshape(len(rows), len(FEATURE_NAMES))
    return FeatureFrame(transactions=transactions, matrix=matrix, groups=[group_key(t) for t in transactions])
