"""Procure-to-pay records loaded from a validated dataset version.

Every row belongs to one organization and one dataset version, so audit runs can name the exact data they used.
Codes (vendor_code, po_number, ...) are the source-system keys and are unique within a dataset version.
"""

from uuid import uuid4

from django.db import models
from django.utils import timezone

from organizations.models import Department, Organization

AMOUNT = {"max_digits": 15, "decimal_places": 2}


class LedgerRecord(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    dataset_version = models.ForeignKey("datasets.DatasetVersion", on_delete=models.CASCADE, related_name="+")
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        abstract = True


def _unique(model, field):
    return models.UniqueConstraint(fields=["dataset_version", field], name=f"ledger_{model}_{field}_unique")


def _org_index(model):
    return models.Index(fields=["organization", "dataset_version"], name=f"ledger_{model}_org_ver_idx")


class Vendor(LedgerRecord):
    class KycStatus(models.TextChoices):
        VERIFIED = "verified", "Verified"
        PENDING = "pending", "Pending"
        EXPIRED = "expired", "Expired"

    code = models.CharField(max_length=32)
    name = models.CharField(max_length=200)
    gstin = models.CharField(max_length=15, blank=True)
    address = models.CharField(max_length=300, blank=True)
    city = models.CharField(max_length=100, blank=True)
    kyc_status = models.CharField(max_length=16, choices=KycStatus.choices, default=KycStatus.PENDING)
    onboarded_on = models.DateField()

    class Meta:
        ordering = ["name"]
        constraints = [_unique("vendor", "code")]
        indexes = [_org_index("vendor")]

    def __str__(self):
        return self.name


class VendorBankHistory(LedgerRecord):
    vendor = models.ForeignKey(Vendor, on_delete=models.CASCADE, related_name="bank_history")
    account_number = models.CharField(max_length=34)
    ifsc = models.CharField(max_length=11)
    bank_name = models.CharField(max_length=120)
    effective_from = models.DateField()
    changed_by = models.ForeignKey("Employee", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    verified = models.BooleanField(default=False)

    class Meta:
        ordering = ["vendor", "-effective_from"]
        indexes = [
            _org_index("vendorbank"),
            models.Index(fields=["organization", "account_number"], name="ledger_vendorbank_account_idx"),
        ]

    def __str__(self):
        return f"{self.vendor_id} from {self.effective_from}"


class Employee(LedgerRecord):
    code = models.CharField(max_length=32)
    name = models.CharField(max_length=200)
    email = models.EmailField(blank=True)
    department = models.ForeignKey(Department, on_delete=models.PROTECT, related_name="+")
    designation = models.CharField(max_length=80)
    approval_limit = models.DecimalField(**AMOUNT, default=0)
    bank_account = models.CharField(max_length=34, blank=True)
    address = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["name"]
        constraints = [_unique("employee", "code")]
        indexes = [
            _org_index("employee"),
            models.Index(fields=["organization", "bank_account"], name="ledger_employee_account_idx"),
        ]

    def __str__(self):
        return self.name


class ApprovalMatrix(LedgerRecord):
    department = models.ForeignKey(Department, on_delete=models.PROTECT, related_name="+")
    min_amount = models.DecimalField(**AMOUNT)
    max_amount = models.DecimalField(**AMOUNT)
    approver_designation = models.CharField(max_length=80)

    class Meta:
        ordering = ["department", "min_amount"]
        indexes = [_org_index("approval")]

    def __str__(self):
        return f"{self.approver_designation}: {self.min_amount}-{self.max_amount}"


class PurchaseOrder(LedgerRecord):
    number = models.CharField(max_length=32)
    vendor = models.ForeignKey(Vendor, on_delete=models.PROTECT, related_name="purchase_orders")
    department = models.ForeignKey(Department, on_delete=models.PROTECT, related_name="+")
    requester = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="+")
    approver = models.ForeignKey(Employee, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    po_date = models.DateField()
    total_amount = models.DecimalField(**AMOUNT)
    currency = models.CharField(max_length=3, default="INR")
    status = models.CharField(max_length=30)

    class Meta:
        ordering = ["-po_date"]
        constraints = [_unique("po", "number")]
        indexes = [_org_index("po"), models.Index(fields=["organization", "vendor"], name="ledger_po_org_vendor_idx")]

    def __str__(self):
        return self.number


class PurchaseOrderItem(LedgerRecord):
    purchase_order = models.ForeignKey(PurchaseOrder, on_delete=models.CASCADE, related_name="items")
    line_number = models.PositiveIntegerField()
    description = models.CharField(max_length=300)
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    unit_price = models.DecimalField(**AMOUNT)
    amount = models.DecimalField(**AMOUNT)

    class Meta:
        ordering = ["purchase_order", "line_number"]
        constraints = [
            models.UniqueConstraint(fields=["purchase_order", "line_number"], name="ledger_poitem_line_unique")
        ]

    def __str__(self):
        return f"{self.purchase_order_id} line {self.line_number}"


class GoodsReceipt(LedgerRecord):
    number = models.CharField(max_length=32)
    purchase_order = models.ForeignKey(PurchaseOrder, on_delete=models.PROTECT, related_name="receipts")
    received_date = models.DateField()
    quantity_received = models.DecimalField(max_digits=12, decimal_places=3)
    status = models.CharField(max_length=30)

    class Meta:
        ordering = ["-received_date"]
        constraints = [_unique("grn", "number")]
        indexes = [_org_index("grn")]

    def __str__(self):
        return self.number


class Invoice(LedgerRecord):
    code = models.CharField(max_length=32)
    invoice_number = models.CharField(max_length=64)
    vendor = models.ForeignKey(Vendor, on_delete=models.PROTECT, related_name="invoices")
    purchase_order = models.ForeignKey(
        PurchaseOrder, on_delete=models.PROTECT, null=True, blank=True, related_name="invoices"
    )
    invoice_date = models.DateField()
    amount = models.DecimalField(**AMOUNT)
    tax_amount = models.DecimalField(**AMOUNT, default=0)
    currency = models.CharField(max_length=3, default="INR")
    status = models.CharField(max_length=30)

    class Meta:
        ordering = ["-invoice_date"]
        constraints = [_unique("invoice", "code")]
        indexes = [
            _org_index("invoice"),
            models.Index(fields=["organization", "vendor", "invoice_number"], name="ledger_invoice_vendor_no_idx"),
        ]

    def __str__(self):
        return self.code


class Payment(LedgerRecord):
    reference = models.CharField(max_length=32)
    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, null=True, blank=True, related_name="payments")
    vendor = models.ForeignKey(Vendor, on_delete=models.PROTECT, related_name="payments")
    payment_date = models.DateField()
    amount = models.DecimalField(**AMOUNT)
    currency = models.CharField(max_length=3, default="INR")
    method = models.CharField(max_length=50)
    bank_account = models.CharField(max_length=34, blank=True)

    class Meta:
        ordering = ["-payment_date"]
        constraints = [_unique("payment", "reference")]
        indexes = [
            _org_index("payment"),
            models.Index(fields=["organization", "invoice"], name="ledger_payment_org_inv_idx"),
        ]

    def __str__(self):
        return self.reference


class Transaction(LedgerRecord):
    """A posted ledger line (PRD §8). Amounts are signed: reversals are negative."""

    code = models.CharField(max_length=32)
    vendor = models.ForeignKey(Vendor, on_delete=models.PROTECT, null=True, blank=True, related_name="transactions")
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    approver = models.ForeignKey(Employee, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    purchase_order = models.ForeignKey(PurchaseOrder, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    payment = models.ForeignKey(Payment, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    department = models.ForeignKey(Department, on_delete=models.PROTECT, related_name="+")
    transaction_date = models.DateTimeField()
    posting_date = models.DateTimeField()
    amount = models.DecimalField(**AMOUNT)
    currency = models.CharField(max_length=3, default="INR")
    payment_method = models.CharField(max_length=50, blank=True)
    gl_account = models.CharField(max_length=50, blank=True)
    description = models.TextField(blank=True)
    status = models.CharField(max_length=30)

    class Meta:
        ordering = ["-posting_date"]
        constraints = [_unique("txn", "code")]
        indexes = [
            models.Index(
                fields=["organization", "dataset_version", "-posting_date"], name="ledger_txn_org_ver_post_idx"
            ),
            models.Index(fields=["organization", "vendor"], name="ledger_txn_org_vendor_idx"),
            models.Index(fields=["organization", "invoice"], name="ledger_txn_org_invoice_idx"),
            models.Index(fields=["organization", "department", "posting_date"], name="ledger_txn_org_dept_idx"),
            models.Index(fields=["dataset_version", "amount"], name="ledger_txn_ver_amount_idx"),
        ]

    def __str__(self):
        return self.code
