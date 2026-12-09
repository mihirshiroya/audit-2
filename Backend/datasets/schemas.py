"""Canonical upload columns for each file kind, their types and their cross-file references."""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Column:
    name: str
    type: str = "str"  # str | date | datetime | decimal | int | bool | currency
    required: bool = True
    max_length: int = 200
    references: str | None = None  # "kind" or "department"
    choices: tuple[str, ...] = ()


C = Column
KINDS: dict[str, dict] = {
    "vendors": {
        "key": "vendor_code",
        "columns": [
            C("vendor_code", max_length=32),
            C("name"),
            C("gstin", required=False, max_length=15),
            C("address", required=False, max_length=300),
            C("city", required=False, max_length=100),
            C("kyc_status", choices=("verified", "pending", "expired")),
            C("onboarded_on", "date"),
        ],
    },
    "employees": {
        "key": "employee_code",
        "columns": [
            C("employee_code", max_length=32),
            C("name"),
            C("email", required=False, max_length=254),
            C("department_code", references="department"),
            C("designation", max_length=80),
            C("approval_limit", "decimal"),
            C("bank_account", required=False, max_length=34),
            C("address", required=False, max_length=300),
        ],
    },
    "vendor_bank_history": {
        "key": None,
        "columns": [
            C("vendor_code", references="vendors"),
            C("account_number", max_length=34),
            C("ifsc", max_length=11),
            C("bank_name", max_length=120),
            C("effective_from", "date"),
            C("changed_by", required=False, references="employees"),
            C("verified", "bool"),
        ],
    },
    "approval_matrix": {
        "key": None,
        "columns": [
            C("department_code", references="department"),
            C("min_amount", "decimal"),
            C("max_amount", "decimal"),
            C("approver_designation", max_length=80),
        ],
    },
    "purchase_orders": {
        "key": "po_number",
        "columns": [
            C("po_number", max_length=32),
            C("vendor_code", references="vendors"),
            C("department_code", references="department"),
            C("requester_code", references="employees"),
            C("approver_code", required=False, references="employees"),
            C("po_date", "date"),
            C("total_amount", "decimal"),
            C("currency", "currency"),
            C("status", max_length=30),
        ],
    },
    "purchase_order_items": {
        "key": None,
        "columns": [
            C("po_number", references="purchase_orders"),
            C("line_number", "int"),
            C("description", max_length=300),
            C("quantity", "decimal"),
            C("unit_price", "decimal"),
            C("amount", "decimal"),
        ],
    },
    "goods_receipts": {
        "key": "grn_number",
        "columns": [
            C("grn_number", max_length=32),
            C("po_number", references="purchase_orders"),
            C("received_date", "date"),
            C("quantity_received", "decimal"),
            C("status", max_length=30),
        ],
    },
    "invoices": {
        "key": "invoice_id",
        "columns": [
            C("invoice_id", max_length=32),
            C("invoice_number", max_length=64),
            C("vendor_code", references="vendors"),
            C("po_number", required=False, references="purchase_orders"),
            C("invoice_date", "date"),
            C("amount", "decimal"),
            C("tax_amount", "decimal", required=False),
            C("currency", "currency"),
            C("status", max_length=30),
        ],
    },
    "payments": {
        "key": "payment_reference",
        "columns": [
            C("payment_reference", max_length=32),
            C("invoice_id", required=False, references="invoices"),
            C("vendor_code", references="vendors"),
            C("payment_date", "date"),
            C("amount", "decimal"),
            C("currency", "currency"),
            C("method", max_length=50),
            C("bank_account", required=False, max_length=34),
        ],
    },
    "transactions": {
        "key": "transaction_id",
        "columns": [
            C("transaction_id", max_length=32),
            C("vendor_code", required=False, references="vendors"),
            C("employee_code", required=False, references="employees"),
            C("approver_code", required=False, references="employees"),
            C("po_number", required=False, references="purchase_orders"),
            C("invoice_id", required=False, references="invoices"),
            C("payment_reference", required=False, references="payments"),
            C("department_code", references="department"),
            C("transaction_date", "datetime"),
            C("posting_date", "datetime"),
            C("amount", "decimal"),
            C("currency", "currency"),
            C("payment_method", required=False, max_length=50),
            C("gl_account", required=False, max_length=50),
            C("description", required=False, max_length=2000),
            C("status", max_length=30),
        ],
    },
}
# Load order so every reference resolves to an already accepted row.
LOAD_ORDER = [
    "vendors",
    "employees",
    "vendor_bank_history",
    "approval_matrix",
    "purchase_orders",
    "purchase_order_items",
    "goods_receipts",
    "invoices",
    "payments",
    "transactions",
]
REQUIRED_KINDS = {"vendors", "employees", "transactions"}
CURRENCIES = {"INR", "USD", "EUR", "GBP", "SGD", "AED"}
# Files that must never be ingested as inference data.
FORBIDDEN_KINDS = {"labels", "ground_truth"}

_SYNONYMS = {
    "vendor_code": ["vendor_id", "supplier_id", "supplier_code", "lifnr", "vendor"],
    "employee_code": ["employee_id", "emp_id", "pernr"],
    "transaction_id": ["txn_id", "document_number", "belnr", "journal_id"],
    "invoice_id": ["invoice_code", "invoice_ref"],
    "po_number": ["purchase_order", "po", "ebeln", "po_id"],
    "posting_date": ["budat", "posted_at", "gl_date"],
    "transaction_date": ["document_date", "bldat", "txn_date"],
    "amount": ["value", "amount_inr", "wrbtr", "dmbtr"],
    "department_code": ["department", "dept", "cost_center", "dept_code"],
    "currency": ["waers", "currency_code", "curr"],
}


def normalize_header(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.strip().lower()).strip("_")


def suggest_mapping(kind: str, headers: list[str]) -> dict[str, str]:
    """Map canonical column -> source header using exact names, then known ERP synonyms."""
    normalized = {normalize_header(header): header for header in headers}
    mapping = {}
    for column in KINDS[kind]["columns"]:
        for candidate in [column.name, *_SYNONYMS.get(column.name, [])]:
            if candidate in normalized:
                mapping[column.name] = normalized[candidate]
                break
    return mapping
