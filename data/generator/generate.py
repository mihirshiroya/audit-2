"""Seeded synthetic procure-to-pay data for Apex Manufacturing (PRD §9).

    uv run --project Backend python data/generator/generate.py --rows 10000 --seed 42 --out data/generated/p2p-10k

Writes one CSV per upload kind, a manifest with SHA-256 hashes, and ground truth in ground_truth/labels.csv.
Labels are kept out of the upload files, and record codes are assigned after sorting by date so a code
never reveals whether a row was seeded as an anomaly. The same seed and row count produce identical bytes.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path

import numpy as np
from faker import Faker

PERIOD_START = date(2025, 4, 1)
PERIOD_END = date(2026, 3, 31)
PO_THRESHOLD = 50_000_00  # paise, policy 3.1
WEEKEND_THRESHOLD = 25_000_00  # paise, policy 7.1
DEPARTMENTS = ["PROC", "FIN", "AP", "PROD", "QA", "SCM", "WH", "MNT", "SALES", "HR", "IT", "RND"]
GL_BY_DEPARTMENT = {
    "PROC": "510100", "FIN": "620100", "AP": "620200", "PROD": "510200", "QA": "530100", "SCM": "540100",
    "WH": "540200", "MNT": "550100", "SALES": "610100", "HR": "630100", "IT": "640100", "RND": "650100",
}
# Designation, approval limit in paise. Policy 3.4.
DESIGNATIONS = [
    ("Executive", 25_000_00), ("Manager", 1_00_000_00), ("Senior Manager", 5_00_000_00),
    ("Head", 20_00_000_00), ("Director", 1_00_00_000_00),
]
DESIGNATION_WEIGHTS = [0.5, 0.25, 0.13, 0.08, 0.04]
ITEMS = [
    "Steel coil", "Hydraulic pump", "Bearing set", "Packaging cartons", "Lubricant drum", "CNC tooling",
    "Safety gloves", "Control panel", "Copper wire", "Forklift service", "Calibration service", "Laptop",
    "Software licence", "Conveyor belt", "Welding rods", "Office supplies", "Freight charges", "Pallets",
]
# Month weights for seasonal spend: festival quarter and year-end are heavier.
MONTH_WEIGHTS = {4: 0.8, 5: 0.85, 6: 0.9, 7: 0.9, 8: 0.95, 9: 1.0, 10: 1.25, 11: 1.15, 12: 1.0, 1: 0.95, 2: 1.0, 3: 1.4}

FILES = {
    "vendors": ["vendor_code", "name", "gstin", "address", "city", "kyc_status", "onboarded_on"],
    "vendor_bank_history": [
        "vendor_code", "account_number", "ifsc", "bank_name", "effective_from", "changed_by", "verified"
    ],
    "employees": [
        "employee_code", "name", "email", "department_code", "designation", "approval_limit", "bank_account",
        "address",
    ],
    "approval_matrix": ["department_code", "min_amount", "max_amount", "approver_designation"],
    "purchase_orders": [
        "po_number", "vendor_code", "department_code", "requester_code", "approver_code", "po_date",
        "total_amount", "currency", "status",
    ],
    "purchase_order_items": ["po_number", "line_number", "description", "quantity", "unit_price", "amount"],
    "goods_receipts": ["grn_number", "po_number", "received_date", "quantity_received", "status"],
    "invoices": [
        "invoice_id", "invoice_number", "vendor_code", "po_number", "invoice_date", "amount", "tax_amount",
        "currency", "status",
    ],
    "payments": [
        "payment_reference", "invoice_id", "vendor_code", "payment_date", "amount", "currency", "method",
        "bank_account",
    ],
    "transactions": [
        "transaction_id", "vendor_code", "employee_code", "approver_code", "po_number", "invoice_id",
        "payment_reference", "department_code", "transaction_date", "posting_date", "amount", "currency",
        "payment_method", "gl_account", "description", "status",
    ],
}


def rupees(paise: int) -> str:
    sign = "-" if paise < 0 else ""
    paise = abs(paise)
    return f"{sign}{paise // 100}.{paise % 100:02d}"


@dataclass
class Store:
    rows: dict[str, list[dict]] = field(default_factory=lambda: {kind: [] for kind in FILES})
    labels: list[dict] = field(default_factory=list)

    def add(self, kind: str, **row) -> dict:
        row["_key"] = len(self.rows[kind])
        self.rows[kind].append(row)
        return row

    def label(self, kind: str, row: dict, label: str, scenario: str, description: str):
        self.labels.append({"kind": kind, "row": row, "label": label, "scenario": scenario, "description": description})


class Generator:
    def __init__(self, rows: int, seed: int, anomaly_rate: float):
        self.target = rows
        self.anomaly_rate = anomaly_rate
        self.rng = np.random.default_rng(seed)
        self.fake = Faker("en_IN")
        self.fake.seed_instance(seed)
        self.store = Store()
        self.transactions = 0

    # Small helpers on top of the seeded generator. ----------------------------------------------------------
    def pick(self, items, weights=None):
        if weights is not None:
            weights = np.asarray(weights, dtype=float)
            weights = weights / weights.sum()
        return items[int(self.rng.choice(len(items), p=weights))]

    def chance(self, probability: float) -> bool:
        return bool(self.rng.random() < probability)

    def between(self, low: int, high: int) -> int:
        return int(self.rng.integers(low, high + 1))

    def account(self) -> str:
        return "".join(str(self.between(0, 9)) for _ in range(12))

    def business_day(self, day: date) -> date:
        while day.weekday() >= 5:
            day += timedelta(days=1)
        return day

    def period_date(self) -> date:
        months = list(MONTH_WEIGHTS)
        month = self.pick(months, [MONTH_WEIGHTS[m] for m in months])
        year = 2026 if month <= 3 else 2025
        start = date(year, month, 1)
        end = (date(year + (month == 12), month % 12 + 1, 1)) - timedelta(days=1)
        return self.business_day(start + timedelta(days=self.between(0, (end - start).days)))

    def amount(self) -> int:
        value = float(self.rng.lognormal(mean=np.log(42_000), sigma=1.05))
        return int(min(max(value, 800), 45_00_000) * 100) // 100 * 100

    def stamp(self, day: date, weekend_ok: bool = False) -> str:
        if not weekend_ok:
            day = self.business_day(day)
        moment = datetime.combine(day, time(self.between(9, 18), self.between(0, 59)))
        return moment.isoformat() + "+05:30"

    # Master data. -------------------------------------------------------------------------------------------
    def master_data(self):
        employee_count = max(40, self.target // 10)
        vendor_count = max(25, self.target // 20)
        self.employees_by_dept = {code: [] for code in DEPARTMENTS}
        for index in range(employee_count):
            department = DEPARTMENTS[index % len(DEPARTMENTS)] if index < 60 else self.pick(DEPARTMENTS)
            designation, limit = self.pick(DESIGNATIONS, DESIGNATION_WEIGHTS)
            # Every department keeps a Head so there is always an approver for large purchases.
            if index < len(DEPARTMENTS):
                designation, limit = DESIGNATIONS[3]
            elif index < 2 * len(DEPARTMENTS):
                designation, limit = DESIGNATIONS[1]
            name = self.fake.name()
            employee = self.store.add(
                "employees", employee_code=f"EMP-{index + 1:05d}", name=name,
                email=f"{name.lower().replace(' ', '.').replace('..', '.')}.{index + 1}@apex-mfg.example",
                department_code=department, designation=designation, approval_limit=limit,
                bank_account=self.account(), address=self.fake.address().replace("\n", ", "),
            )
            self.employees_by_dept[department].append(employee)
        self.employees = self.store.rows["employees"]

        for department in DEPARTMENTS:
            low = 0
            for designation, limit in DESIGNATIONS:
                self.store.add(
                    "approval_matrix", department_code=department, min_amount=low, max_amount=limit,
                    approver_designation=designation,
                )
                low = limit + 1

        self.vendors = []
        for index in range(vendor_count):
            vendor = self.store.add(
                "vendors", vendor_code=f"VEN-{index + 1:05d}", name=self.fake.company(),
                gstin=f"{self.between(10, 37)}{self.fake.lexify('?????').upper()}{self.between(1000, 9999)}"
                f"{self.fake.lexify('?').upper()}{self.between(1, 9)}Z{self.between(0, 9)}",
                address=self.fake.street_address(), city=self.fake.city(),
                kyc_status=self.pick(["verified", "pending", "expired"], [0.88, 0.08, 0.04]),
                onboarded_on=PERIOD_START - timedelta(days=self.between(30, 2000)),
            )
            bank = self.store.add(
                "vendor_bank_history", vendor_code=vendor["vendor_code"], account_number=self.account(),
                ifsc=f"{self.pick(['HDFC', 'ICIC', 'SBIN', 'UTIB', 'KKBK'])}0{self.between(100000, 999999)}",
                bank_name=self.pick(["HDFC Bank", "ICICI Bank", "State Bank of India", "Axis Bank", "Kotak Bank"]),
                effective_from=vendor["onboarded_on"], changed_by="", verified=True,
            )
            vendor["banks"] = [bank]
            self.vendors.append(vendor)
            # A verified mid-year bank change is routine and must not look suspicious on its own.
            if self.chance(0.12):
                changed = dict(bank, account_number=self.account(), effective_from=self.period_date(), verified=True)
                changed["changed_by"] = self.pick(self.employees_by_dept["AP"])["employee_code"]
                changed.pop("_key")
                vendor["banks"].append(self.store.add("vendor_bank_history", **changed))
        # A few vendors take most of the spend.
        self.vendor_weights = 1 / np.arange(1, vendor_count + 1) ** 0.8
        self.recurring = self.vendors[: max(3, vendor_count // 25)]

    def bank_on(self, vendor: dict, day: date) -> str:
        current = vendor["banks"][0]
        for bank in vendor["banks"]:
            if bank["effective_from"] <= day:
                current = bank
        return current["account_number"]

    def approver_for(self, department: str, amount: int, requester: dict) -> dict:
        pool = [e for e in self.employees_by_dept[department] if e["approval_limit"] >= amount and e is not requester]
        if not pool:
            pool = [e for e in self.employees if e["approval_limit"] >= amount and e is not requester]
        return self.pick(pool)

    # One purchase cycle: PO -> receipt -> invoice -> payment(s) -> transaction(s). -----------------------------
    def purchase(self, *, vendor=None, amount=None, day=None, department=None, requester=None, approver=None,
                 with_po=None, receipt=True, installments=None, description=None, weekend=False,
                 pay_amount=None, pay_account=None) -> dict:
        vendor = vendor or self.pick(self.vendors, self.vendor_weights)
        amount = amount or self.amount()
        department = department or self.pick(DEPARTMENTS)
        requester = requester or self.pick(self.employees_by_dept[department])
        approver = approver or self.approver_for(department, amount, requester)
        day = day or self.period_date()
        with_po = (amount > PO_THRESHOLD or self.chance(0.45)) if with_po is None else with_po
        item = self.pick(ITEMS)
        result = {"po": None, "receipts": [], "transactions": []}

        if with_po:
            po = self.store.add(
                "purchase_orders", vendor=vendor, department_code=department, requester=requester,
                approver=approver, po_date=day, total_amount=amount, currency="INR", status="closed",
            )
            result["po"] = po
            lines = self.between(1, 3)
            remaining = amount
            for line in range(1, lines + 1):
                line_amount = remaining if line == lines else remaining // (lines - line + 1)
                remaining -= line_amount
                quantity = self.between(1, 40)
                self.store.add(
                    "purchase_order_items", po=po, line_number=line,
                    description=self.pick(ITEMS) if line > 1 else item, quantity=quantity,
                    unit_price=line_amount // quantity, amount=line_amount,
                )
            if receipt:
                received = day + timedelta(days=self.between(3, 20))
                if self.chance(0.08):
                    result["receipts"].append(self.store.add(
                        "goods_receipts", po=po, received_date=received, quantity_received=0.6, status="partial",
                    ))
                    received += timedelta(days=self.between(5, 15))
                    self.store.label("purchase_orders", po, "hard_negative", "partial_delivery",
                                     "Delivered in two receipts; the second completes the order.")
                result["receipts"].append(self.store.add(
                    "goods_receipts", po=po, received_date=received, quantity_received=1, status="complete",
                ))
                day = received
        invoice_day = self.business_day(day + timedelta(days=self.between(1, 10)))
        invoice = self.store.add(
            "invoices", invoice_number=f"{vendor['vendor_code'][-3:]}/{invoice_day:%y%m}/{self.between(100, 9999)}",
            vendor=vendor, po=result["po"], invoice_date=invoice_day, amount=amount,
            tax_amount=amount * 18 // 100 // 100 * 100, currency="INR", status="paid",
        )
        result["invoice"] = invoice

        parts = installments or 1
        pay_total = pay_amount or amount
        pay_day = invoice_day + timedelta(days=self.between(15, 45))
        if weekend:
            pay_day += timedelta(days=(5 - pay_day.weekday()) % 7 + self.between(0, 1))
        paid = 0
        for part in range(parts):
            part_amount = pay_total - paid if part == parts - 1 else pay_total // parts // 100 * 100
            paid += part_amount
            method = "RTGS" if part_amount > 2_00_000_00 else self.pick(["NEFT", "NEFT", "Cheque", "UPI"])
            payment = self.store.add(
                "payments", invoice=invoice, vendor=vendor, payment_date=pay_day, amount=part_amount,
                currency="INR", method=method, bank_account=pay_account or self.bank_on(vendor, pay_day),
            )
            text = description or f"{item} - {vendor['name']}"
            if parts > 1:
                text = f"{text} (instalment {part + 1} of {parts})"
            result["transactions"].append(self.store.add(
                "transactions", vendor=vendor, employee=requester, approver=approver, po=result["po"],
                invoice=invoice, payment=payment, department_code=department,
                transaction_date=self.stamp(invoice_day), posting_date=self.stamp(pay_day, weekend_ok=weekend),
                amount=part_amount, currency="INR", payment_method=method, gl_account=GL_BY_DEPARTMENT[department],
                description=text, status="posted",
            ))
            self.transactions += 1
            pay_day += timedelta(days=30)
        if parts > 1:
            self.store.label("invoices", invoice, "hard_negative", "installments",
                             f"Paid in {parts} agreed instalments that sum to the invoice.")
        return result

    def reversal(self, original: dict):
        posted = datetime.fromisoformat(original["posting_date"]).date() + timedelta(days=self.between(1, 6))
        original["status"] = "reversed"
        row = dict(original, amount=-original["amount"], posting_date=self.stamp(posted), status="reversal",
                   description=f"Reversal: {original['description']}", payment=None)
        row.pop("_key")
        reversal = self.store.add("transactions", **row)
        reversal["reverses"] = original
        self.transactions += 1
        self.store.label("transactions", reversal, "hard_negative", "reversal",
                         "Offsets an earlier posting with the same amount.")

    # Normal activity and hard negatives. ---------------------------------------------------------------------
    def normal_activity(self, budget: int):
        months = [date(2025 + (m <= 3), m, 1) for m in list(range(4, 13)) + [1, 2, 3]]
        for vendor in self.recurring:
            fee = self.between(15_000, 40_000) * 100
            department = self.pick(["MNT", "IT", "FIN"])
            for month in months:
                if self.transactions >= budget:
                    return
                result = self.purchase(vendor=vendor, amount=fee, day=self.business_day(month + timedelta(days=4)),
                                       department=department, with_po=False,
                                       description=f"Monthly service fee {month:%b %Y} - {vendor['name']}")
                self.store.label("transactions", result["transactions"][0], "hard_negative", "recurring",
                                 "Same monthly fee from a contracted vendor, each with its own invoice.")
        while self.transactions < budget:
            roll = self.rng.random()
            if roll < 0.04:
                self.purchase(installments=self.between(2, 3), amount=self.between(3, 12) * 1_00_000_00 // 10)
            elif roll < 0.07:
                small = self.chance(0.6)
                result = self.purchase(
                    weekend=True, with_po=not small,
                    amount=self.between(2_000, 24_000) * 100 if small else None,
                    description=None if small else "Year-end close: emergency spares, justification on file",
                )
                self.store.label("transactions", result["transactions"][0], "hard_negative", "weekend_posting",
                                 "Weekend posting below the threshold or with recorded justification.")
            else:
                result = self.purchase()
                if self.chance(0.015) and self.transactions < budget:
                    self.reversal(result["transactions"][0])

    # Seeded anomalies (2-3%). ----------------------------------------------------------------------------------
    def anomalies(self):
        scenarios = [
            self.duplicate_invoice, self.split_purchase, self.missing_po, self.self_approval,
            self.approval_limit_exceeded, self.weekend_without_justification, self.shared_bank_account,
            self.bank_change_before_payment, self.payment_exceeds_invoice, self.payment_without_receipt,
        ]
        index = 0
        while self.transactions < self.target:
            scenarios[index % len(scenarios)]()
            index += 1

    def flag(self, rows, scenario, description, kind="transactions"):
        for row in rows:
            self.store.label(kind, row, "anomaly", scenario, description)

    def duplicate_invoice(self):
        original = self.purchase(with_po=False)
        source = original["invoice"]
        copy = self.purchase(vendor=source["vendor"], amount=source["amount"], with_po=False,
                             day=source["invoice_date"] + timedelta(days=self.between(5, 40)))
        copy["invoice"]["invoice_number"] = source["invoice_number"]
        self.flag([copy["invoice"]], "duplicate_invoice", "Same vendor, invoice number and amount paid twice.",
                  kind="invoices")
        self.flag(copy["transactions"], "duplicate_invoice", "Second payment of an already paid invoice.")

    def split_purchase(self):
        vendor = self.pick(self.vendors, self.vendor_weights)
        department = self.pick(DEPARTMENTS)
        requester = self.pick(self.employees_by_dept[department])
        day = self.period_date()
        rows = []
        for offset in range(self.between(2, 3)):
            result = self.purchase(vendor=vendor, department=department, requester=requester, with_po=False,
                                   amount=self.between(42_000, 49_900) * 100,
                                   day=self.business_day(day + timedelta(days=offset)))
            rows += result["transactions"]
        self.flag(rows, "split_purchase", "Purchases kept under the PO threshold within a few days.")

    def missing_po(self):
        result = self.purchase(with_po=False, amount=self.between(60_000, 4_00_000) * 100)
        self.flag(result["transactions"], "missing_po", "Above the PO threshold but paid without a purchase order.")

    def self_approval(self):
        department = self.pick(DEPARTMENTS)
        senior = [e for e in self.employees_by_dept[department] if e["approval_limit"] >= 1_00_000_00]
        person = self.pick(senior or self.employees_by_dept[department])
        result = self.purchase(department=department, requester=person, approver=person, with_po=True,
                               amount=min(person["approval_limit"], self.between(55_000, 90_000) * 100))
        self.flag(result["transactions"], "self_approval", "Requester approved their own purchase order.")

    def approval_limit_exceeded(self):
        department = self.pick(DEPARTMENTS)
        juniors = [e for e in self.employees_by_dept[department] if e["approval_limit"] <= 1_00_000_00]
        approver = self.pick(juniors or self.employees)
        requester = self.pick([e for e in self.employees_by_dept[department] if e is not approver] or self.employees)
        result = self.purchase(department=department, requester=requester, approver=approver, with_po=True,
                               amount=approver["approval_limit"] + self.between(5_000, 80_000) * 100)
        self.flag(result["transactions"], "approval_limit_exceeded", "Approved above the approver's limit.")

    def weekend_without_justification(self):
        result = self.purchase(weekend=True, amount=self.between(30_000, 3_00_000) * 100)
        self.flag(result["transactions"], "weekend_posting", "Weekend posting above threshold without justification.")

    def shared_bank_account(self):
        vendor = self.pick(self.vendors[len(self.recurring):])
        employee = self.pick(self.employees)
        changed = self.period_date()
        bank = self.store.add(
            "vendor_bank_history", vendor_code=vendor["vendor_code"], account_number=employee["bank_account"],
            ifsc=vendor["banks"][0]["ifsc"], bank_name=vendor["banks"][0]["bank_name"], effective_from=changed,
            changed_by=self.pick(self.employees_by_dept["AP"])["employee_code"], verified=self.chance(0.5),
        )
        vendor["banks"].append(bank)
        vendor["banks"].sort(key=lambda b: b["effective_from"])
        result = self.purchase(vendor=vendor, day=changed + timedelta(days=2), pay_account=employee["bank_account"])
        self.flag([bank], "shared_bank_account", "Vendor bank account matches an employee's account.",
                  kind="vendor_bank_history")
        self.flag(result["transactions"], "shared_bank_account", "Paid into an account shared with an employee.")

    def bank_change_before_payment(self):
        vendor = self.pick(self.vendors[len(self.recurring):])
        result = self.purchase(vendor=vendor, amount=self.between(2_00_000, 9_00_000) * 100)
        payment = result["transactions"][-1]
        paid_on = datetime.fromisoformat(payment["posting_date"]).date()
        bank = self.store.add(
            "vendor_bank_history", vendor_code=vendor["vendor_code"], account_number=self.account(),
            ifsc=f"YESB0{self.between(100000, 999999)}", bank_name="Yes Bank",
            effective_from=paid_on - timedelta(days=self.between(1, 6)), changed_by="", verified=False,
        )
        vendor["banks"].append(bank)
        vendor["banks"].sort(key=lambda b: b["effective_from"])
        for row in result["transactions"]:
            row["payment"]["bank_account"] = bank["account_number"]
        self.flag([bank], "bank_change_before_payment", "Unverified bank change days before a large payment.",
                  kind="vendor_bank_history")
        self.flag(result["transactions"], "bank_change_before_payment", "Paid to a bank account changed days earlier.")

    def payment_exceeds_invoice(self):
        amount = self.amount()
        result = self.purchase(amount=amount, pay_amount=amount + max(amount // 10 // 100 * 100, 1_000_00))
        self.flag(result["transactions"], "payment_exceeds_invoice", "Paid more than the invoice amount.")

    def payment_without_receipt(self):
        result = self.purchase(with_po=True, receipt=False, amount=self.between(60_000, 5_00_000) * 100)
        result["po"]["status"] = "open"
        self.flag(result["transactions"], "payment_without_receipt", "Invoice paid with no goods receipt recorded.")

    # Output. ---------------------------------------------------------------------------------------------------
    def assign_codes(self):
        """Sort each table by date with a seeded tiebreak, then number it, so codes carry no label signal."""
        spec = {
            "purchase_orders": ("po_number", "PO", "po_date"),
            "goods_receipts": ("grn_number", "GRN", "received_date"),
            "invoices": ("invoice_id", "INV", "invoice_date"),
            "payments": ("payment_reference", "PAY", "payment_date"),
            "transactions": ("transaction_id", "TXN", "posting_date"),
        }
        for kind, (column, prefix, by) in spec.items():
            rows = self.store.rows[kind]
            tiebreak = self.rng.permutation(len(rows))
            rows.sort(key=lambda row: (str(row[by]), int(tiebreak[row["_key"]])))
            for number, row in enumerate(rows, start=1):
                row[column] = f"{prefix}-{number:06d}"
        for kind in ("vendor_bank_history", "purchase_order_items"):
            self.store.rows[kind].sort(key=lambda row: (row.get("vendor_code") or row["po"]["po_number"],
                                                        str(row.get("effective_from") or row.get("line_number"))))

    def render(self, kind: str, row: dict) -> dict:
        def code(ref, column):
            return ref[column] if ref else ""

        out = {key: value for key, value in row.items() if key in FILES[kind]}
        if kind in ("purchase_orders", "invoices", "payments", "transactions"):
            out["vendor_code"] = code(row.get("vendor"), "vendor_code")
        if kind == "purchase_orders":
            out["requester_code"] = row["requester"]["employee_code"]
            out["approver_code"] = code(row["approver"], "employee_code")
            out["total_amount"] = rupees(row["total_amount"])
        if kind in ("purchase_order_items", "goods_receipts", "invoices", "transactions"):
            out["po_number"] = code(row.get("po"), "po_number")
        if kind == "purchase_order_items":
            out["unit_price"], out["amount"] = rupees(row["unit_price"]), rupees(row["amount"])
        if kind == "invoices":
            out["amount"], out["tax_amount"] = rupees(row["amount"]), rupees(row["tax_amount"])
        if kind == "payments":
            out["invoice_id"] = code(row["invoice"], "invoice_id")
            out["amount"] = rupees(row["amount"])
        if kind == "transactions":
            out["employee_code"] = code(row["employee"], "employee_code")
            out["approver_code"] = code(row["approver"], "employee_code")
            out["invoice_id"] = code(row["invoice"], "invoice_id")
            out["payment_reference"] = code(row["payment"], "payment_reference")
            out["amount"] = rupees(row["amount"])
        if kind == "employees":
            out["approval_limit"] = rupees(row["approval_limit"])
        if kind == "approval_matrix":
            out["min_amount"], out["max_amount"] = rupees(row["min_amount"]), rupees(row["max_amount"])
        if kind == "vendor_bank_history":
            out["verified"] = "true" if row["verified"] else "false"
        return {column: out.get(column, "") for column in FILES[kind]}

    def label_code(self, kind: str, row: dict) -> str:
        if kind == "vendor_bank_history":
            return f"{row['vendor_code']}@{row['effective_from']}"
        column = {"purchase_orders": "po_number", "invoices": "invoice_id", "transactions": "transaction_id"}[kind]
        return row[column]

    def write(self, out: Path) -> dict:
        out.mkdir(parents=True, exist_ok=True)
        (out / "ground_truth").mkdir(exist_ok=True)
        hashes = {}
        for kind, columns in FILES.items():
            path = out / f"{kind}.csv"
            with path.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=columns, lineterminator="\n")
                writer.writeheader()
                for row in self.store.rows[kind]:
                    writer.writerow(self.render(kind, row))
            hashes[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
        labels = sorted(
            {(entry["kind"], self.label_code(entry["kind"], entry["row"]), entry["label"], entry["scenario"],
              entry["description"]) for entry in self.store.labels}
        )
        path = out / "ground_truth" / "labels.csv"
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow(["entity_type", "entity_code", "label", "scenario", "description"])
            writer.writerows(labels)
        hashes["ground_truth/labels.csv"] = hashlib.sha256(path.read_bytes()).hexdigest()
        anomalous = {code for kind, code, label, *_ in labels if kind == "transactions" and label == "anomaly"}
        manifest = {
            "generator": "apex-p2p", "version": 1, "rows": self.target, "transactions": self.transactions,
            "anomalous_transactions": len(anomalous), "anomaly_rate": round(len(anomalous) / self.transactions, 4),
            "period": [PERIOD_START.isoformat(), PERIOD_END.isoformat()],
            "counts": {kind: len(rows) for kind, rows in self.store.rows.items()}, "sha256": hashes,
        }
        (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        return manifest

    def run(self, out: Path) -> dict:
        self.master_data()
        self.normal_activity(budget=self.target - round(self.target * self.anomaly_rate))
        self.anomalies()
        self.assign_codes()
        return self.write(out)


def generate(rows: int, seed: int, out: Path, anomaly_rate: float = 0.025) -> dict:
    return Generator(rows, seed, anomaly_rate).run(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--rows", type=int, default=10_000, help="Number of ledger transactions to generate.")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--anomaly-rate", type=float, default=0.025)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.rows < 100:
        parser.error("--rows must be at least 100")
    manifest = generate(args.rows, args.seed, args.out, args.anomaly_rate)
    print(json.dumps({key: manifest[key] for key in ("transactions", "anomalous_transactions", "anomaly_rate")}))


if __name__ == "__main__":
    main()
