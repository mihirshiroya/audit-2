"""Mask personal data before it can reach an LLM or an untrusted surface (PRD §13).

`mask_value` handles a known field type; `mask_text` scrubs free text; `mask_record` applies both to a dict
using a field-name registry, so callers do not have to know which columns are personal.
"""

import re

_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")
_GSTIN = re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z]\d[A-Z][0-9A-Z]\b")
_IFSC = re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b")
_PAN = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
_PHONE = re.compile(r"(?<!\d)(?:\+91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")
_ACCOUNT = re.compile(r"(?<!\d)\d{9,18}(?!\d)")

NAME_FIELDS = {"name", "employee_name", "vendor_name", "requester_name", "approver_name", "actor_name", "full_name"}
ADDRESS_FIELDS = {"address", "street", "street_address"}
ACCOUNT_FIELDS = {"account_number", "bank_account", "iban"}
EMAIL_FIELDS = {"email", "actor_email"}
IDENTIFIER_FIELDS = {"gstin", "ifsc", "pan"}
TEXT_FIELDS = {"description", "narration", "notes", "comment"}


def mask_account(value: str) -> str:
    digits = re.sub(r"\s", "", value or "")
    if len(digits) <= 4:
        return "X" * len(digits)
    return "X" * (len(digits) - 4) + digits[-4:]


def mask_name(value: str) -> str:
    return " ".join(f"{part[0]}{'*' * 3}" for part in (value or "").split() if part)


def mask_email(value: str) -> str:
    local, _, domain = (value or "").partition("@")
    if not domain:
        return "[email]"
    return f"{local[:1]}***@{domain}"


def mask_text(text: str) -> str:
    """Scrub identifiers that commonly leak into free text. Names in free text are not detectable reliably,
    so prompts must pass masked name fields rather than raw descriptions that may contain them."""
    if not text:
        return text
    text = _EMAIL.sub("[email]", text)
    text = _GSTIN.sub("[gstin]", text)
    text = _IFSC.sub("[ifsc]", text)
    text = _PAN.sub("[pan]", text)
    text = _PHONE.sub("[phone]", text)
    return _ACCOUNT.sub(lambda match: mask_account(match.group()), text)


def mask_value(field: str, value):
    if value is None or value == "":
        return value
    key = field.lower()
    if key in ACCOUNT_FIELDS:
        return mask_account(str(value))
    if key in NAME_FIELDS:
        return mask_name(str(value))
    if key in ADDRESS_FIELDS:
        return "[address]"
    if key in EMAIL_FIELDS:
        return mask_email(str(value))
    if key in IDENTIFIER_FIELDS:
        return f"[{key}]"
    if isinstance(value, str):
        return mask_text(value)
    return value


def mask_record(record):
    """Return a masked deep copy of a dict, list or scalar."""
    if isinstance(record, dict):
        return {
            key: mask_record(value) if isinstance(value, (dict, list)) else mask_value(str(key), value)
            for key, value in record.items()
        }
    if isinstance(record, list):
        return [mask_record(item) for item in record]
    return mask_text(record) if isinstance(record, str) else record
