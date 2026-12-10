"""Normalize CSV and XLSX uploads to private CSVs and load them only after validation."""

import csv
import hashlib
import io
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zipfile import BadZipFile, ZipFile
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection, transaction
from django.db.models import Max
from django.utils import timezone
from lxml.etree import XMLSyntaxError
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from audits.events import record_event
from common.pii import mask_value
from ledger import models as ledger
from organizations.models import Department

from .models import Dataset, DatasetFile, DatasetVersion
from .schemas import (
    CURRENCIES,
    FORBIDDEN_KINDS,
    KINDS,
    LOAD_ORDER,
    REQUIRED_KINDS,
    normalize_header,
    suggest_mapping,
)

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_TOTAL_BYTES = 50 * 1024 * 1024
MAX_ROWS = 200_000
MAX_COLUMNS = 100
MAX_REJECTED_DETAILS = 500
XLSX_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
ALLOWED_CONTENT_TYPES = {
    "text/csv",
    "application/csv",
    "application/vnd.ms-excel",
    "text/plain",
    "application/octet-stream",
    "",
}
LOCAL_TZ = ZoneInfo("Asia/Kolkata")
EARLIEST_DATE = date(1990, 1, 1)


class UploadError(Exception):
    def __init__(self, message, errors=None):
        super().__init__(message)
        self.errors = errors or {}


class ValidationStateError(Exception):
    pass


# Upload. -----------------------------------------------------------------------------------------------------
def _kind_for(filename: str) -> str:
    return normalize_header(Path(filename).stem)


def _read_csv(upload) -> tuple[bytes, list[str], int]:
    name = upload.name or ""
    if not name.lower().endswith(".csv"):
        raise UploadError("Only .csv files are accepted.", {name: "Not a CSV file."})
    if (upload.content_type or "").split(";")[0].strip().lower() not in ALLOWED_CONTENT_TYPES:
        raise UploadError("Unsupported file type.", {name: f"Content type {upload.content_type} is not allowed."})
    limit = getattr(settings, "DATASET_MAX_CSV_BYTES", MAX_FILE_BYTES)
    if upload.size > limit:
        raise UploadError("File is too large.", {name: f"Files must be {limit // (1024 * 1024)} MB or less."})
    raw = upload.read(limit + 1)
    if len(raw) > limit:
        raise UploadError("File is too large.", {name: f"Files must be {limit // (1024 * 1024)} MB or less."})
    if b"\x00" in raw:
        raise UploadError("File is not a text CSV.", {name: "Binary content is not allowed."})
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise UploadError("File must be UTF-8 encoded.", {name: "Could not decode as UTF-8."}) from None
    try:
        reader = csv.reader(io.StringIO(text, newline=""), strict=True)
        headers = next(reader, None)
        if not headers or not any(h.strip() for h in headers):
            raise UploadError("File has no header row.", {name: "The first row must contain column names."})
        if len(headers) > MAX_COLUMNS:
            raise UploadError("Too many columns.", {name: f"At most {MAX_COLUMNS} columns are allowed."})
        normalized = [normalize_header(h) for h in headers]
        if len(set(normalized)) != len(normalized):
            raise UploadError("Duplicate column names.", {name: "Each column name must be unique."})
        rows = 0
        for _ in reader:
            rows += 1
            if rows > MAX_ROWS:
                raise UploadError("Too many rows.", {name: f"At most {MAX_ROWS:,} rows are allowed."})
    except csv.Error as error:
        raise UploadError("File is not valid CSV.", {name: f"Line {reader.line_num}: {error}"}) from None
    return raw, [h.strip() for h in headers], rows


def _storage_dir(version: DatasetVersion) -> Path:
    return Path(settings.PRIVATE_UPLOAD_ROOT) / str(version.dataset.organization_id) / str(version.pk)


def _read_export(upload):
    name = upload.name
    if Path(name).suffix.lower() != ".xlsx":
        return _read_csv(upload)
    if upload.content_type not in {XLSX_CONTENT_TYPE, "application/octet-stream", "", None}:
        raise UploadError("Unsupported workbook type.", {name: "Upload an XLSX workbook."})
    raw = upload.read(MAX_FILE_BYTES + 1)
    if len(raw) > MAX_FILE_BYTES:
        raise UploadError("Workbook is too large.", {name: "Files must be 10 MB or less."})
    try:
        archive = io.BytesIO(raw)
        with ZipFile(archive) as workbook_zip:
            entries = workbook_zip.infolist()
            if len(entries) > 1000 or sum(entry.file_size for entry in entries) > MAX_TOTAL_BYTES:
                raise UploadError("Workbook expands beyond the upload limit.", {name: "Reduce the workbook size."})
        book = load_workbook(archive, read_only=True, data_only=False, keep_links=False)
        try:
            if len(book.worksheets) != 1:
                raise UploadError("Use one worksheet per workbook.", {name: "Put each table in its own file."})
            sheet = book.worksheets[0]
            sheet.reset_dimensions()
            stream = io.StringIO(newline="")
            writer = csv.writer(stream)
            for index, cells in enumerate(sheet.iter_rows()):
                if index > MAX_ROWS or len(cells) > MAX_COLUMNS:
                    raise UploadError("Too many workbook rows or columns.", {name: "Reduce the size of the sheet."})
                if any(cell.data_type in {"f", "e"} for cell in cells):
                    raise UploadError(
                        "Workbook cells must contain values.", {name: f"Formula or error on row {index + 1}."}
                    )
                values = [cell.value for cell in cells]
                if any(value is not None for value in values) or index == 0:
                    writer.writerow(values)
                if stream.tell() > MAX_FILE_BYTES:
                    raise UploadError("Workbook data is too large.", {name: "Reduce the size of the sheet."})
        finally:
            book.close()
    except (BadZipFile, InvalidFileException, XMLSyntaxError, ValueError, KeyError, TypeError, OSError):
        raise UploadError("Invalid XLSX workbook.", {name: "The workbook could not be read."}) from None
    return _read_csv(SimpleUploadedFile(f"{Path(name).stem}.csv", stream.getvalue().encode(), content_type="text/csv"))


def create_upload(*, organization, actor, name: str, source_system: str, files, dataset: Dataset | None = None):
    if not files:
        raise UploadError("Attach at least one CSV or XLSX file.", {"files": "No files were uploaded."})
    total_limit = getattr(settings, "DATASET_MAX_TOTAL_BYTES", MAX_TOTAL_BYTES)
    if sum(upload.size for upload in files) > total_limit:
        limit = total_limit // (1024 * 1024)
        raise UploadError("Upload is too large.", {"files": f"Total size must be {limit} MB or less."})
    parsed, errors = {}, {}
    for upload in files:
        kind = _kind_for(upload.name or "")
        if kind in FORBIDDEN_KINDS:
            errors[upload.name] = "Ground-truth labels cannot be uploaded as audit data."
            continue
        if kind not in KINDS:
            errors[upload.name] = (
                f"Unknown table. Use a .csv or .xlsx file named for one of: {', '.join(sorted(KINDS))}."
            )
            continue
        if kind in parsed:
            errors[upload.name] = f"The {kind} table was attached twice."
            continue
        try:
            parsed[kind] = (upload.name, *_read_export(upload))
        except UploadError as error:
            errors[upload.name] = next(iter(error.errors.values()), str(error))
    if errors:
        raise UploadError("Some files were rejected.", errors)

    with transaction.atomic():
        if dataset is None:
            dataset = Dataset.objects.create(
                organization=organization, name=name, source_system=source_system, created_by=actor
            )
        else:
            dataset = Dataset.objects.select_for_update().get(pk=dataset.pk)
        number = (dataset.versions.aggregate(top=Max("number"))["top"] or 0) + 1
        version = DatasetVersion.objects.create(dataset=dataset, number=number, uploaded_by=actor)
        directory = _storage_dir(version)
        directory.mkdir(parents=True, exist_ok=True)
        for kind, (original, raw, headers, rows) in parsed.items():
            relative = f"{organization.pk}/{version.pk}/{kind}.csv"
            (directory / f"{kind}.csv").write_bytes(raw)
            DatasetFile.objects.create(
                version=version,
                kind=kind,
                original_name=original[:255],
                stored_path=relative,
                size_bytes=len(raw),
                sha256=hashlib.sha256(raw).hexdigest(),
                columns=headers,
                row_count=rows,
                column_mapping=suggest_mapping(kind, headers, dataset.source_system),
            )
        record_event(
            organization=organization,
            actor=actor,
            action="dataset.uploaded",
            entity_type="dataset_version",
            entity_id=version.pk,
            entity_label=str(version),
            before={},
            after={"files": sorted(parsed), "rows": sum(item[3] for item in parsed.values())},
        )
    return version


# Validation. -------------------------------------------------------------------------------------------------
def _parse(column, raw: str, today: date):
    value = raw.strip()
    if value == "":
        if column.required:
            raise ValueError("Required value is missing")
        return None
    if len(value) > column.max_length:
        raise ValueError(f"Longer than {column.max_length} characters")
    if column.type == "str":
        if column.choices and value.lower() not in column.choices:
            raise ValueError(f"Must be one of {', '.join(column.choices)}")
        return value.lower() if column.choices else value
    if column.type == "decimal":
        try:
            number = Decimal(value.replace(",", ""))
        except InvalidOperation:
            raise ValueError("Not a number") from None
        if not number.is_finite() or abs(number) >= Decimal("1e13"):
            raise ValueError("Number out of range")
        return number.quantize(Decimal("0.001") if column.name.startswith("quantity") else Decimal("0.01"))
    if column.type == "int":
        if not value.isdigit():
            raise ValueError("Not a whole number")
        return int(value)
    if column.type == "bool":
        lowered = value.lower()
        if lowered in {"true", "1", "yes", "y"}:
            return True
        if lowered in {"false", "0", "no", "n"}:
            return False
        raise ValueError("Not true or false")
    if column.type == "currency":
        if value.upper() not in CURRENCIES:
            raise ValueError(f"Unsupported currency {value[:8]}")
        return value.upper()
    if column.type in ("date", "datetime"):
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError:
            try:
                parsed = datetime.strptime(value, "%d/%m/%Y")
            except ValueError:
                raise ValueError("Not a valid date (use YYYY-MM-DD)") from None
        day = parsed.date()
        if day < EARLIEST_DATE or day > today + timedelta(days=366):
            raise ValueError("Date is out of range")
        if column.type == "date":
            return day
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=LOCAL_TZ)
    raise ValueError("Unknown column type")


def _resolve_mapping(version, overrides) -> tuple[dict, list[str]]:
    files = {item.kind: item for item in version.files.all()}
    mapping, errors = {}, []
    for kind, item in files.items():
        chosen = dict(item.column_mapping)
        if isinstance(overrides, dict) and isinstance(overrides.get(kind), dict):
            chosen.update({str(k): str(v) for k, v in overrides[kind].items() if v})
        for canonical, source in chosen.items():
            if source not in item.columns:
                errors.append(f"{kind}: column '{source[:60]}' mapped to {canonical} is not in the file.")
        known = {column.name for column in KINDS[kind]["columns"]}
        chosen = {k: v for k, v in chosen.items() if k in known}
        missing = [c.name for c in KINDS[kind]["columns"] if c.required and c.name not in chosen]
        if missing:
            errors.append(f"{kind}: required columns are not mapped: {', '.join(missing)}.")
        mapping[kind] = chosen
    for kind in sorted(REQUIRED_KINDS - files.keys()):
        errors.append(f"{kind}.csv is required.")
    return mapping, errors


def _rows(version, kind):
    item = version.files.get(kind=kind)
    path = Path(settings.PRIVATE_UPLOAD_ROOT) / item.stored_path
    with path.open(encoding="utf-8-sig", newline="") as handle:
        yield from csv.DictReader(handle)


def validate_version(*, version: DatasetVersion, actor, mapping=None) -> dict:
    if version.status == DatasetVersion.Status.LOADED:
        raise ValidationStateError("This version is already loaded. Upload a new version to change the data.")
    organization = version.dataset.organization
    resolved, structural = _resolve_mapping(version, mapping)
    today = timezone.localdate()
    departments = {d.code: d for d in Department.objects.filter(organization=organization)}
    accepted: dict[str, dict] = {}
    profile = {
        "files": {},
        "reasonCounts": {},
        "rejectedRows": [],
        "rejectedRowsTruncated": False,
        "structuralErrors": structural,
        "currencies": {},
        "dateRange": None,
        "totals": {"rows": 0, "accepted": 0, "rejected": 0},
    }

    def reject(kind, line, column, value, reason):
        profile["reasonCounts"][reason] = profile["reasonCounts"].get(reason, 0) + 1
        if len(profile["rejectedRows"]) < MAX_REJECTED_DETAILS:
            shown = mask_value(column or "", (value or "")[:80])
            profile["rejectedRows"].append(
                {"kind": kind, "row": line, "column": column, "value": shown, "reason": reason}
            )
        else:
            profile["rejectedRowsTruncated"] = True

    if not structural:
        for kind in LOAD_ORDER:
            if kind not in resolved:
                continue
            spec = KINDS[kind]
            key = spec["key"]
            columns = [c for c in spec["columns"] if c.name in resolved[kind]]
            stats = {"rows": 0, "accepted": 0, "rejected": 0, "nullCounts": {c.name: 0 for c in columns}}
            kept, seen = [], set()
            for index, source in enumerate(_rows(version, kind)):
                line = index + 2
                stats["rows"] += 1
                record, problem = {}, None
                for column in columns:
                    raw = source.get(resolved[kind][column.name]) or ""
                    if not raw.strip():
                        stats["nullCounts"][column.name] += 1
                    try:
                        value = _parse(column, raw, today)
                    except ValueError as error:
                        problem = (column.name, raw, str(error))
                        break
                    if value is not None and column.references:
                        target = departments if column.references == "department" else accepted.get(column.references)
                        if target is None or value not in target:
                            problem = (column.name, raw, f"Unknown {column.references.rstrip('s').replace('_', ' ')}")
                            break
                    record[column.name] = value
                if problem is None and key:
                    if record[key] in seen:
                        problem = (key, record[key], "Duplicate key")
                    seen.add(record[key])
                if problem:
                    stats["rejected"] += 1
                    reject(kind, line, *problem)
                    continue
                stats["accepted"] += 1
                kept.append(record)
            accepted[kind] = {r[key]: r for r in kept} if key else {i: r for i, r in enumerate(kept)}
            profile["files"][kind] = stats
            for name in ("rows", "accepted", "rejected"):
                profile["totals"][name] += stats[name]

        transactions = list(accepted.get("transactions", {}).values())
        if not transactions:
            profile["structuralErrors"].append("No transaction rows passed validation.")
        else:
            posted = [t["posting_date"] for t in transactions]
            profile["dateRange"] = {"from": min(posted).date().isoformat(), "to": max(posted).date().isoformat()}
            for t in transactions:
                profile["currencies"][t["currency"]] = profile["currencies"].get(t["currency"], 0) + 1

    ok = not profile["structuralErrors"]
    with transaction.atomic():
        version = DatasetVersion.objects.select_for_update().get(pk=version.pk)
        if version.status == DatasetVersion.Status.LOADED:
            raise ValidationStateError("This version is already loaded.")
        for item in version.files.all():
            if item.kind in resolved:
                item.column_mapping = resolved[item.kind]
                item.save(update_fields=["column_mapping"])
        version.profile = profile
        version.validated_at = timezone.now()
        version.status = DatasetVersion.Status.VALIDATED if ok else DatasetVersion.Status.REJECTED
        if ok:
            _load(version, organization, accepted, departments)
            _refresh_planner_statistics()
            version.status = DatasetVersion.Status.LOADED
            version.loaded_at = timezone.now()
        version.save(update_fields=["profile", "validated_at", "status", "loaded_at"])
        record_event(
            organization=organization,
            actor=actor,
            action="dataset.validated",
            entity_type="dataset_version",
            entity_id=version.pk,
            entity_label=str(version),
            before={},
            after={"status": version.status, **profile["totals"]},
        )
    return version


# Load. -------------------------------------------------------------------------------------------------------
def _refresh_planner_statistics():
    """Bulk loads outpace autovacuum; without fresh statistics the planner picks slow plans for the explorer."""
    tables = ", ".join(
        connection.ops.quote_name(model._meta.db_table)
        for model in (
            ledger.Vendor,
            ledger.Employee,
            ledger.PurchaseOrder,
            ledger.GoodsReceipt,
            ledger.Invoice,
            ledger.Payment,
            ledger.Transaction,
        )
    )
    with connection.cursor() as cursor:
        cursor.execute(f"ANALYZE {tables}")  # noqa: S608 - table names come from model metadata


def _load(version, organization, accepted, departments):
    base = {"organization": organization, "dataset_version": version}
    batch = 2000

    def create(model, rows):
        return model.objects.bulk_create([model(**base, **row) for row in rows], batch_size=batch)

    def pick(mapping, code):
        return mapping.get(code) if code else None

    vendors = {
        v.code: v
        for v in create(
            ledger.Vendor,
            [
                {
                    "code": r["vendor_code"],
                    "name": r["name"],
                    "gstin": r.get("gstin") or "",
                    "address": r.get("address") or "",
                    "city": r.get("city") or "",
                    "kyc_status": r["kyc_status"],
                    "onboarded_on": r["onboarded_on"],
                }
                for r in accepted.get("vendors", {}).values()
            ],
        )
    }
    employees = {
        e.code: e
        for e in create(
            ledger.Employee,
            [
                {
                    "code": r["employee_code"],
                    "name": r["name"],
                    "email": r.get("email") or "",
                    "department": departments[r["department_code"]],
                    "designation": r["designation"],
                    "approval_limit": r["approval_limit"],
                    "bank_account": r.get("bank_account") or "",
                    "address": r.get("address") or "",
                }
                for r in accepted.get("employees", {}).values()
            ],
        )
    }
    create(
        ledger.VendorBankHistory,
        [
            {
                "vendor": vendors[r["vendor_code"]],
                "account_number": r["account_number"],
                "ifsc": r["ifsc"],
                "bank_name": r["bank_name"],
                "effective_from": r["effective_from"],
                "changed_by": pick(employees, r.get("changed_by")),
                "verified": r["verified"],
            }
            for r in accepted.get("vendor_bank_history", {}).values()
        ],
    )
    create(
        ledger.ApprovalMatrix,
        [
            {
                "department": departments[r["department_code"]],
                "min_amount": r["min_amount"],
                "max_amount": r["max_amount"],
                "approver_designation": r["approver_designation"],
            }
            for r in accepted.get("approval_matrix", {}).values()
        ],
    )
    orders = {
        p.number: p
        for p in create(
            ledger.PurchaseOrder,
            [
                {
                    "number": r["po_number"],
                    "vendor": vendors[r["vendor_code"]],
                    "department": departments[r["department_code"]],
                    "requester": employees[r["requester_code"]],
                    "approver": pick(employees, r.get("approver_code")),
                    "po_date": r["po_date"],
                    "total_amount": r["total_amount"],
                    "currency": r["currency"],
                    "status": r["status"],
                }
                for r in accepted.get("purchase_orders", {}).values()
            ],
        )
    }
    create(
        ledger.PurchaseOrderItem,
        [
            {
                "purchase_order": orders[r["po_number"]],
                "line_number": r["line_number"],
                "description": r["description"],
                "quantity": r["quantity"],
                "unit_price": r["unit_price"],
                "amount": r["amount"],
            }
            for r in accepted.get("purchase_order_items", {}).values()
        ],
    )
    create(
        ledger.GoodsReceipt,
        [
            {
                "number": r["grn_number"],
                "purchase_order": orders[r["po_number"]],
                "received_date": r["received_date"],
                "quantity_received": r["quantity_received"],
                "status": r["status"],
            }
            for r in accepted.get("goods_receipts", {}).values()
        ],
    )
    invoices = {
        i.code: i
        for i in create(
            ledger.Invoice,
            [
                {
                    "code": r["invoice_id"],
                    "invoice_number": r["invoice_number"],
                    "vendor": vendors[r["vendor_code"]],
                    "purchase_order": pick(orders, r.get("po_number")),
                    "invoice_date": r["invoice_date"],
                    "amount": r["amount"],
                    "tax_amount": r.get("tax_amount") or 0,
                    "currency": r["currency"],
                    "status": r["status"],
                }
                for r in accepted.get("invoices", {}).values()
            ],
        )
    }
    payments = {
        p.reference: p
        for p in create(
            ledger.Payment,
            [
                {
                    "reference": r["payment_reference"],
                    "invoice": pick(invoices, r.get("invoice_id")),
                    "vendor": vendors[r["vendor_code"]],
                    "payment_date": r["payment_date"],
                    "amount": r["amount"],
                    "currency": r["currency"],
                    "method": r["method"],
                    "bank_account": r.get("bank_account") or "",
                }
                for r in accepted.get("payments", {}).values()
            ],
        )
    }
    create(
        ledger.Transaction,
        [
            {
                "code": r["transaction_id"],
                "vendor": pick(vendors, r.get("vendor_code")),
                "employee": pick(employees, r.get("employee_code")),
                "approver": pick(employees, r.get("approver_code")),
                "purchase_order": pick(orders, r.get("po_number")),
                "invoice": pick(invoices, r.get("invoice_id")),
                "payment": pick(payments, r.get("payment_reference")),
                "department": departments[r["department_code"]],
                "transaction_date": r["transaction_date"],
                "posting_date": r["posting_date"],
                "amount": r["amount"],
                "currency": r["currency"],
                "payment_method": r.get("payment_method") or "",
                "gl_account": r.get("gl_account") or "",
                "description": r.get("description") or "",
                "status": r["status"],
            }
            for r in accepted.get("transactions", {}).values()
        ],
    )
