"""Unit tests for each MVP detection rule: positive, negative and hard-negative cases.

Rules only read a `Context`, so these tests build unsaved ledger instances and never touch the database.
Thresholds come from the real YAML definitions so the tests break if a threshold drifts.
"""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from datasets.services import LOCAL_TZ
from detection import engine
from detection.registry import load_definitions
from ledger.models import (
    Employee,
    GoodsReceipt,
    Invoice,
    Payment,
    PurchaseOrder,
    PurchaseOrderItem,
    Transaction,
    Vendor,
    VendorBankHistory,
)
from organizations.models import Department, Organization

THRESHOLDS = {d["id"]: d["thresholds"] for d in load_definitions()}
MONDAY = datetime(2025, 6, 2, 10, 0, tzinfo=LOCAL_TZ)
SATURDAY = datetime(2025, 6, 7, 11, 0, tzinfo=LOCAL_TZ)


def test_r007_uses_only_prior_payments_in_the_same_currency():
    ledger = Ledger()
    vendor = ledger.vendor()
    for offset in range(1, 14):
        moment = MONDAY - timedelta(days=offset)
        ledger.txn(50_000, vendor=vendor, posted=moment, paid_on=moment.date())
    journal = ledger.txn(900_000, vendor=vendor)
    unusual = ledger.txn(900_000, vendor=vendor, posted=SATURDAY, paid_on=SATURDAY.date())
    foreign = ledger.txn(900_000, vendor=vendor, posted=SATURDAY, paid_on=SATURDAY.date())
    foreign.currency = "USD"
    reversal = ledger.txn(900_000, vendor=vendor, paid_on=SATURDAY.date(), status="reversed")

    hits = engine.r007_unusual_vendor_payment(ledger.context(), THRESHOLDS["R-007"])
    assert [hit.primary for hit in hits] == [unusual]
    assert all(hit.primary not in (journal, foreign, reversal) and hit.exposure == 0 for hit in hits)


def test_r008_requires_an_eligible_population():
    ledger = Ledger()
    for index in range(700):
        # All values lead with nine, but span three orders of magnitude.
        power, offset = divmod(index, 234)
        amount = D(900 + offset / 3) * 10**power
        ledger.txn(amount).gl_account = "6200"
    hits = engine.r008_benford(ledger.context(), THRESHOLDS["R-008"])
    assert len(hits) == 1
    assert hits[0].facts["population"] == 700 and hits[0].exposure == 0
    assert not engine.r008_benford(engine.Context(transactions=ledger.txns[:400]), THRESHOLDS["R-008"])
    for txn in ledger.txns:
        txn.amount = D("999.99")
    assert not engine.r008_benford(ledger.context(), THRESHOLDS["R-008"])


def test_three_way_match_handles_partial_delivery_and_receipts_after_payment():
    ledger = Ledger()
    vendor = ledger.vendor()
    po = ledger.po(vendor, ledger.employee(), 1000)
    item = PurchaseOrderItem(purchase_order=po, quantity=D(10), amount=D(1000))
    ledger.receipt(po, quantity_received=D(4), status="partial")
    ledger.receipt(po, quantity_received=D(10), status="complete", received_date=SATURDAY.date())
    matched = ledger.invoice(vendor, 400, po)
    excess = ledger.invoice(vendor, 700, po)
    ledger.txn(400, vendor=vendor, po=po, invoice=matched, paid_on=MONDAY.date())
    early = ledger.txn(700, vendor=vendor, po=po, invoice=excess, paid_on=MONDAY.date())
    ledger.txn(700, vendor=vendor, po=po, invoice=excess, paid_on=SATURDAY.date())
    hits = engine.r014_missing_receipt(
        engine.Context(transactions=ledger.txns, purchase_items=[item], receipts=ledger.receipts),
        THRESHOLDS["R-014"],
    )
    assert [hit.primary for hit in hits] == [early]
    assert any(entry.entity_type == "goods_receipt" for entry in hits[0].evidence)


def D(value) -> Decimal:
    return Decimal(str(value))


class Ledger:
    """A tiny in-memory ledger. Every builder returns the unsaved instance and remembers it for `context()`."""

    def __init__(self):
        self.org = Organization(name="Test org", slug="test")
        self.dept = Department(organization=self.org, code="PROC", name="Procurement")
        self.vendors, self.employees, self.pos, self.invoices = [], [], [], []
        self.receipts, self.banks, self.payments, self.txns = [], [], [], []
        self._n = 0

    def _next(self, prefix):
        self._n += 1
        return f"{prefix}-{self._n:05d}"

    def vendor(self, **kw):
        kw.setdefault("code", self._next("VEN"))
        kw.setdefault("name", f"Vendor {kw['code']}")
        kw.setdefault("kyc_status", "verified")
        kw.setdefault("onboarded_on", date(2024, 1, 1))
        vendor = Vendor(organization=self.org, **kw)
        self.vendors.append(vendor)
        return vendor

    def employee(self, **kw):
        kw.setdefault("code", self._next("EMP"))
        kw.setdefault("name", f"Employee {kw['code']}")
        kw.setdefault("designation", "Manager")
        kw.setdefault("approval_limit", D(100000))
        employee = Employee(organization=self.org, department=self.dept, **kw)
        self.employees.append(employee)
        return employee

    def po(self, vendor, requester, amount, approver=None, **kw):
        kw.setdefault("number", self._next("PO"))
        kw.setdefault("po_date", date(2025, 5, 20))
        kw.setdefault("status", "approved")
        po = PurchaseOrder(
            organization=self.org,
            vendor=vendor,
            department=self.dept,
            requester=requester,
            approver=approver,
            total_amount=D(amount),
            **kw,
        )
        self.pos.append(po)
        return po

    def receipt(self, po, **kw):
        kw.setdefault("number", self._next("GRN"))
        kw.setdefault("received_date", date(2025, 5, 25))
        kw.setdefault("quantity_received", D(1))
        kw.setdefault("status", "received")
        receipt = GoodsReceipt(organization=self.org, purchase_order=po, **kw)
        self.receipts.append(receipt)
        return receipt

    def invoice(self, vendor, amount, po=None, **kw):
        kw.setdefault("code", self._next("INV"))
        kw.setdefault("invoice_number", kw["code"])
        kw.setdefault("invoice_date", date(2025, 5, 28))
        kw.setdefault("status", "approved")
        invoice = Invoice(organization=self.org, vendor=vendor, purchase_order=po, amount=D(amount), **kw)
        self.invoices.append(invoice)
        return invoice

    def bank(self, vendor, account, effective_from, verified=False):
        bank = VendorBankHistory(
            organization=self.org,
            vendor=vendor,
            account_number=account,
            ifsc="HDFC0000001",
            bank_name="HDFC Bank",
            effective_from=effective_from,
            verified=verified,
        )
        self.banks.append(bank)
        return bank

    def txn(
        self,
        amount,
        *,
        vendor=None,
        employee=None,
        approver=None,
        po=None,
        invoice=None,
        posted=MONDAY,
        status="posted",
        description="",
        bank_account="",
        paid_on=None,
    ):
        payment = None
        if vendor is not None and (bank_account or paid_on):
            payment = Payment(
                organization=self.org,
                reference=self._next("PAY"),
                invoice=invoice,
                vendor=vendor,
                payment_date=paid_on or posted.astimezone(LOCAL_TZ).date(),
                amount=D(amount),
                method="NEFT",
                bank_account=bank_account,
            )
            self.payments.append(payment)
        txn = Transaction(
            organization=self.org,
            code=self._next("TXN"),
            vendor=vendor,
            employee=employee,
            approver=approver,
            purchase_order=po,
            invoice=invoice,
            payment=payment,
            department=self.dept,
            transaction_date=posted,
            posting_date=posted,
            amount=D(amount),
            payment_method="NEFT",
            description=description,
            status=status,
        )
        self.txns.append(txn)
        return txn

    def context(self):
        return engine.Context(
            transactions=self.txns,
            invoices=self.invoices,
            purchase_orders=self.pos,
            receipts=self.receipts,
            bank_history=self.banks,
            employees=self.employees,
            vendors=self.vendors,
        )

    def run(self, code):
        return engine.RULES[code](self.context(), THRESHOLDS[code])


@pytest.fixture
def ledger():
    return Ledger()


def test_every_yaml_rule_has_an_implementation():
    assert set(THRESHOLDS) == set(engine.RULES)


# R-001 duplicate payment ----------------------------------------------------------------------------------------
def r001_pair(ledger, *, second_number="A-100", second_amount=75000):
    vendor = ledger.vendor()
    first = ledger.invoice(vendor, 75000, invoice_number="A-100")
    second = ledger.invoice(vendor, second_amount, invoice_number=second_number, invoice_date=date(2025, 6, 3))
    return vendor, first, second


def test_r001_positive_flags_the_second_payment(ledger):
    vendor, first, second = r001_pair(ledger)
    original = ledger.txn(75000, vendor=vendor, invoice=first)
    duplicate = ledger.txn(75000, vendor=vendor, invoice=second)
    hits = ledger.run("R-001")
    assert len(hits) == 1
    hit = hits[0]
    assert hit.key == ("R-001", first.code, second.code)
    assert [e.entity_code for e in hit.evidence if e.role == "flagged"] == [duplicate.code]
    assert [e.entity_code for e in hit.evidence if e.role == "related"] == [original.code]
    assert hit.exposure == D(75000)


def test_r001_negative_different_invoice_numbers_or_amounts(ledger):
    vendor, first, second = r001_pair(ledger, second_number="A-101")
    ledger.txn(75000, vendor=vendor, invoice=first)
    ledger.txn(75000, vendor=vendor, invoice=second)
    other = Ledger()
    vendor2, first2, second2 = r001_pair(other, second_amount=75500)
    other.txn(75000, vendor=vendor2, invoice=first2)
    other.txn(75500, vendor=vendor2, invoice=second2)
    assert ledger.run("R-001") == [] and other.run("R-001") == []


def test_r001_hard_negative_reversed_duplicate(ledger):
    vendor, first, second = r001_pair(ledger)
    ledger.txn(75000, vendor=vendor, invoice=first)
    ledger.txn(75000, vendor=vendor, invoice=second, status="reversed")
    assert ledger.run("R-001") == []


def test_r001_hard_negative_instalments_of_one_invoice(ledger):
    vendor = ledger.vendor()
    invoice = ledger.invoice(vendor, 150000, invoice_number="A-200")
    ledger.txn(75000, vendor=vendor, invoice=invoice)
    ledger.txn(75000, vendor=vendor, invoice=invoice, posted=MONDAY + timedelta(days=30))
    assert ledger.run("R-001") == []


# R-002 split purchase -------------------------------------------------------------------------------------------
def r002_pieces(ledger, amounts, gap_days=2, with_po=False):
    vendor, requester = ledger.vendor(), ledger.employee()
    for index, amount in enumerate(amounts):
        po = ledger.po(vendor, requester, amount) if with_po else None
        invoice_date = date(2025, 6, 2) + timedelta(days=gap_days * index)
        invoice = ledger.invoice(vendor, amount, po=po, invoice_date=invoice_date)
        ledger.txn(amount, vendor=vendor, employee=requester, po=po, invoice=invoice)


def test_r002_positive_two_pieces_over_the_threshold(ledger):
    r002_pieces(ledger, [45000, 46000])
    hits = ledger.run("R-002")
    assert len(hits) == 1 and hits[0].facts == {"total": "91000", "pieces": 2}


def test_r002_negative_pieces_too_far_apart(ledger):
    r002_pieces(ledger, [45000, 46000], gap_days=10)
    assert ledger.run("R-002") == []


def test_r002_hard_negative_small_piece_or_po_backed(ledger):
    r002_pieces(ledger, [30000, 46000])
    other = Ledger()
    r002_pieces(other, [45000, 46000], with_po=True)
    assert ledger.run("R-002") == [] and other.run("R-002") == []


# R-003 self-approval --------------------------------------------------------------------------------------------
def test_r003_positive_direct_and_via_po(ledger):
    vendor, person, other = ledger.vendor(), ledger.employee(), ledger.employee()
    ledger.txn(20000, vendor=vendor, employee=person, approver=person)
    po = ledger.po(vendor, other, 30000, approver=other)
    ledger.txn(30000, vendor=vendor, employee=person, approver=person, po=po)
    po2 = ledger.po(vendor, other, 40000, approver=other)
    ledger.txn(40000, vendor=vendor, employee=other, approver=person, po=po2)
    assert len(ledger.run("R-003")) == 3


def test_r003_negative_independent_approver(ledger):
    vendor, requester, approver = ledger.vendor(), ledger.employee(), ledger.employee()
    po = ledger.po(vendor, requester, 30000, approver=approver)
    ledger.txn(30000, vendor=vendor, employee=requester, approver=approver, po=po)
    assert ledger.run("R-003") == []


def test_r003_hard_negative_instalments_are_one_finding_and_reversals_ignored(ledger):
    vendor, person = ledger.vendor(), ledger.employee()
    invoice = ledger.invoice(vendor, 60000)
    ledger.txn(30000, vendor=vendor, employee=person, approver=person, invoice=invoice)
    ledger.txn(30000, vendor=vendor, employee=person, approver=person, invoice=invoice)
    ledger.txn(10000, vendor=vendor, employee=person, approver=person, status="reversed")
    hits = ledger.run("R-003")
    assert len(hits) == 1 and len([e for e in hits[0].evidence if e.role == "flagged"]) == 2


# R-004 missing mandatory PO -------------------------------------------------------------------------------------
def test_r004_positive_above_threshold_without_po(ledger):
    vendor = ledger.vendor()
    invoice = ledger.invoice(vendor, 60000)
    ledger.txn(60000, vendor=vendor, invoice=invoice)
    hits = ledger.run("R-004")
    assert len(hits) == 1 and hits[0].key == ("R-004", invoice.code)


def test_r004_negative_po_linked_or_at_threshold(ledger):
    vendor, requester = ledger.vendor(), ledger.employee()
    po = ledger.po(vendor, requester, 90000)
    ledger.txn(90000, vendor=vendor, po=po, invoice=ledger.invoice(vendor, 90000, po=po))
    ledger.txn(50000, vendor=vendor, invoice=ledger.invoice(vendor, 50000))
    assert ledger.run("R-004") == []


def test_r004_hard_negative_instalments_judged_on_invoice_total(ledger):
    vendor = ledger.vendor()
    invoice = ledger.invoice(vendor, 80000)
    ledger.txn(40000, vendor=vendor, invoice=invoice)
    ledger.txn(40000, vendor=vendor, invoice=invoice)
    ledger.txn(70000, vendor=vendor, invoice=ledger.invoice(vendor, 70000), status="reversed")
    hits = ledger.run("R-004")
    assert len(hits) == 1 and len([e for e in hits[0].evidence if e.role == "flagged"]) == 2


# R-005 employee-vendor match ------------------------------------------------------------------------------------
def test_r005_positive_shared_bank_account_and_address(ledger):
    ledger.employee(bank_account="50100012345678", address="12, MG Road, Pune")
    vendor = ledger.vendor(address="12 MG ROAD PUNE")
    paid = ledger.vendor()
    ledger.txn(20000, vendor=vendor)
    ledger.txn(15000, vendor=paid, bank_account="50100012345678")
    hits = ledger.run("R-005")
    assert {hit.key[1] for hit in hits} == {"bank", "address"}
    bank_hit = next(hit for hit in hits if hit.key[1] == "bank")
    assert "50100012345678" not in str([e.data for e in bank_hit.evidence])


def test_r005_negative_unrelated_accounts(ledger):
    ledger.employee(bank_account="50100012345678", address="12, MG Road, Pune")
    vendor = ledger.vendor(address="Plot 7, MIDC Chakan")
    ledger.txn(15000, vendor=vendor, bank_account="99900011112222")
    assert ledger.run("R-005") == []


def test_r005_hard_negative_matching_address_but_never_paid(ledger):
    ledger.employee(address="12, MG Road, Pune")
    vendor = ledger.vendor(address="12 MG Road Pune")
    ledger.txn(15000, vendor=vendor, status="reversed")
    assert ledger.run("R-005") == []


# R-006 weekend payment ------------------------------------------------------------------------------------------
def test_r006_positive_saturday_above_threshold(ledger):
    ledger.txn(30000, vendor=ledger.vendor(), posted=SATURDAY)
    hits = ledger.run("R-006")
    assert len(hits) == 1 and "Saturday" in hits[0].title


def test_r006_negative_weekday_or_small_amount(ledger):
    vendor = ledger.vendor()
    ledger.txn(90000, vendor=vendor, posted=MONDAY)
    ledger.txn(25000, vendor=vendor, posted=SATURDAY)
    assert ledger.run("R-006") == []


def test_r006_hard_negative_justified_or_weekday_in_india(ledger):
    vendor = ledger.vendor()
    ledger.txn(60000, vendor=vendor, posted=SATURDAY, description="Plant shutdown - justification on file")
    # Sunday 19:00 UTC is Monday 00:30 in India, so it is a weekday posting.
    ledger.txn(60000, vendor=vendor, posted=datetime(2025, 6, 8, 19, 0, tzinfo=UTC))
    assert ledger.run("R-006") == []


# R-009 amount mismatch ------------------------------------------------------------------------------------------
def test_r009_positive_po_mismatch_and_overpayment(ledger):
    vendor, requester = ledger.vendor(), ledger.employee()
    po = ledger.po(vendor, requester, 100000)
    mismatched = ledger.invoice(vendor, 106000, po=po)
    ledger.txn(106000, vendor=vendor, po=po, invoice=mismatched)
    overpaid = ledger.invoice(vendor, 40000)
    ledger.txn(25000, vendor=vendor, invoice=overpaid)
    ledger.txn(25000, vendor=vendor, invoice=overpaid)
    hits = {hit.key[1]: hit for hit in ledger.run("R-009")}
    assert set(hits) == {"po", "overpaid"}
    assert hits["po"].exposure == D(6000) and hits["overpaid"].exposure == D(10000)


def test_r009_negative_within_tolerance(ledger):
    vendor, requester = ledger.vendor(), ledger.employee()
    po = ledger.po(vendor, requester, 100000)
    invoice = ledger.invoice(vendor, 100500, po=po)
    ledger.txn(100500, vendor=vendor, po=po, invoice=invoice)
    assert ledger.run("R-009") == []


def test_r009_hard_negative_instalments_and_partial_payment(ledger):
    vendor = ledger.vendor()
    instalments = ledger.invoice(vendor, 90000)
    for _ in range(3):
        ledger.txn(30000, vendor=vendor, invoice=instalments)
    partial = ledger.invoice(vendor, 50000)
    ledger.txn(20000, vendor=vendor, invoice=partial)
    reversed_invoice = ledger.invoice(vendor, 10000)
    ledger.txn(10000, vendor=vendor, invoice=reversed_invoice)
    ledger.txn(10000, vendor=vendor, invoice=reversed_invoice, status="reversed")
    assert ledger.run("R-009") == []


# R-010 approval limit -------------------------------------------------------------------------------------------
def test_r010_positive_approved_above_limit(ledger):
    vendor, requester = ledger.vendor(), ledger.employee()
    approver = ledger.employee(approval_limit=D(50000))
    po = ledger.po(vendor, requester, 80000, approver=approver)
    ledger.txn(80000, vendor=vendor, employee=requester, po=po)
    hits = ledger.run("R-010")
    assert len(hits) == 1 and hits[0].facts == {"limit": "50000", "amount": "80000"}


def test_r010_negative_within_limit(ledger):
    vendor, requester = ledger.vendor(), ledger.employee()
    approver = ledger.employee(approval_limit=D(100000))
    ledger.txn(80000, vendor=vendor, employee=requester, approver=approver)
    assert ledger.run("R-010") == []


def test_r010_hard_negative_exact_limit_and_instalments_counted_once(ledger):
    vendor, requester = ledger.vendor(), ledger.employee()
    approver = ledger.employee(approval_limit=D(50000))
    ledger.txn(50000, vendor=vendor, employee=requester, approver=approver)
    invoice = ledger.invoice(vendor, 70000)
    ledger.txn(35000, vendor=vendor, employee=requester, approver=approver, invoice=invoice)
    ledger.txn(35000, vendor=vendor, employee=requester, approver=approver, invoice=invoice)
    hits = ledger.run("R-010")
    assert len(hits) == 1 and hits[0].key == ("R-010", invoice.code)


# R-011 inactive vendor ------------------------------------------------------------------------------------------
def test_r011_positive_expired_kyc_and_before_onboarding(ledger):
    expired = ledger.vendor(kyc_status="expired")
    early = ledger.vendor(onboarded_on=date(2025, 7, 1))
    ledger.txn(12000, vendor=expired)
    ledger.txn(12000, vendor=expired)
    ledger.txn(8000, vendor=early)
    hits = {hit.key[1]: hit for hit in ledger.run("R-011")}
    assert set(hits) == {expired.code, early.code}
    assert hits[expired.code].amount == D(24000)


def test_r011_negative_active_vendor(ledger):
    ledger.txn(12000, vendor=ledger.vendor())
    assert ledger.run("R-011") == []


def test_r011_hard_negative_expired_vendor_with_only_reversed_payments(ledger):
    vendor = ledger.vendor(kyc_status="expired")
    ledger.txn(12000, vendor=vendor, status="reversed")
    ledger.vendor(kyc_status="pending")
    assert ledger.run("R-011") == []


# R-013 recent unverified bank change ----------------------------------------------------------------------------
def test_r013_positive_paid_soon_after_unverified_change(ledger):
    vendor = ledger.vendor()
    ledger.bank(vendor, "11112222333344", date(2025, 5, 1), verified=True)
    ledger.bank(vendor, "99998888777766", date(2025, 5, 28))
    ledger.txn(45000, vendor=vendor, bank_account="99998888777766", paid_on=date(2025, 6, 2))
    hits = ledger.run("R-013")
    assert len(hits) == 1 and hits[0].facts == {"days_after_change": 5}


def test_r013_negative_verified_change(ledger):
    vendor = ledger.vendor()
    ledger.bank(vendor, "99998888777766", date(2025, 5, 28), verified=True)
    ledger.txn(45000, vendor=vendor, bank_account="99998888777766", paid_on=date(2025, 6, 2))
    assert ledger.run("R-013") == []


def test_r013_hard_negative_outside_window_or_old_account(ledger):
    vendor = ledger.vendor()
    ledger.bank(vendor, "11112222333344", date(2025, 1, 1), verified=True)
    ledger.bank(vendor, "99998888777766", date(2025, 5, 1))
    ledger.txn(45000, vendor=vendor, bank_account="99998888777766", paid_on=date(2025, 6, 2))
    ledger.txn(45000, vendor=vendor, bank_account="11112222333344", paid_on=date(2025, 5, 5))
    ledger.txn(45000, vendor=vendor, bank_account="99998888777766", paid_on=date(2025, 4, 28))
    assert ledger.run("R-013") == []


# R-014 missing goods receipt ------------------------------------------------------------------------------------
def test_r014_positive_po_paid_without_receipt(ledger):
    vendor, requester = ledger.vendor(), ledger.employee()
    po = ledger.po(vendor, requester, 60000)
    ledger.txn(30000, vendor=vendor, po=po)
    ledger.txn(30000, vendor=vendor, po=po)
    hits = ledger.run("R-014")
    assert len(hits) == 1 and hits[0].amount == D(60000)


def test_r014_negative_receipt_recorded(ledger):
    vendor, requester = ledger.vendor(), ledger.employee()
    po = ledger.po(vendor, requester, 60000)
    ledger.receipt(po)
    ledger.txn(60000, vendor=vendor, po=po)
    assert ledger.run("R-014") == []


def test_r014_hard_negative_partial_delivery_and_non_po_spend(ledger):
    vendor, requester = ledger.vendor(), ledger.employee()
    po = ledger.po(vendor, requester, 60000)
    ledger.receipt(po, quantity_received=D("0.5"), status="partial")
    ledger.txn(30000, vendor=vendor, po=po)
    ledger.txn(12000, vendor=vendor)
    assert ledger.run("R-014") == []


# Scoring --------------------------------------------------------------------------------------------------------
def test_risk_score_is_bounded_and_monotonic():
    low = engine.risk_score("low", D(1000), False)
    high_small = engine.risk_score("high", D(10000), True)
    high_large = engine.risk_score("high", D(10_000_000), True)
    assert 0 <= low < high_small <= high_large <= 100
