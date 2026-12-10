"""Deterministic planning: which read-only tools answer a question.

Planning never uses the model, so the set of queries an assistant run can make is fixed by code, explainable in the
trace and impossible to steer with prompt text. Record codes (TXN-000123, VEN-00001, ...) are pulled out with strict
patterns; everything else is keyword intent.
"""

import re
from dataclasses import dataclass, field

from organizations.models import Department

MAX_CODES_PER_KIND = 3
MAX_CALLS = 8

CODE_PATTERNS = [
    (re.compile(r"\bTXN-\d{4,8}\b", re.I), ["get_transaction", "get_approval_history"]),
    (re.compile(r"\bVEN-\d{3,8}\b", re.I), ["get_vendor_profile", "get_vendor_bank_changes"]),
    (re.compile(r"\bPO-\d{4,8}\b", re.I), ["get_purchase_order", "get_approval_history"]),
    (re.compile(r"\bINV-\d{4,8}\b", re.I), ["get_invoice_details", "get_related_payments"]),
    (re.compile(r"\bCTRL-\d{3}\b", re.I), ["get_control_test_results"]),
]

INTENTS = {
    "vendors": ("vendor", "supplier"),
    "policies": ("policy", "policies", "clause", "violat", "breach", "comply", "compliance"),
    "overdue": ("overdue", "late", "remediation", "corrective", "action"),
    "controls": ("control", "tested", "testing", "rcm"),
    "departments": ("department", "departments", "team", "function"),
    "evidence": ("evidence", "support", "prove", "why was", "flagged"),
}


@dataclass
class Plan:
    intents: list[str]
    calls: list[dict] = field(default_factory=list)
    department: str | None = None

    def add(self, tool: str, **arguments):
        call = {"tool": tool, "arguments": arguments}
        if call not in self.calls and len(self.calls) < MAX_CALLS:
            self.calls.append(call)


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def match_department(organization, question: str) -> Department | None:
    words = _words(question)
    for department in Department.objects.filter(organization=organization).order_by("code"):
        code, name = department.code.lower(), department.name.lower()
        if name in question.lower() and len(name) >= 3:
            return department
        for word in words:
            if word == code or (len(code) >= 3 and word.startswith(code) and len(word) <= len(code) + 9):
                return department
    return None


def plan_question(organization, question: str, *, finding_id=None) -> Plan:
    lowered = question.lower()
    intents = [name for name, keywords in INTENTS.items() if any(keyword in lowered for keyword in keywords)]
    plan = Plan(intents=intents)

    if finding_id:
        plan.add("get_finding_evidence", finding_id=str(finding_id))
    for pattern, tools in CODE_PATTERNS:
        for code in list(dict.fromkeys(match.upper() for match in pattern.findall(question)))[:MAX_CODES_PER_KIND]:
            for tool in tools:
                plan.add(tool, code=code)

    department = match_department(organization, question)
    if department is not None:
        plan.department = department.code
        plan.add("get_department_risk", code=department.code)
    elif "departments" in intents:
        plan.add("get_department_risk", code="")
    if "controls" in intents and not any(call["tool"] == "get_control_test_results" for call in plan.calls):
        plan.add("get_control_test_results", code="")

    # The organization summary answers vendor, policy and overdue questions and anchors every other answer.
    if not plan.calls or {"vendors", "policies", "overdue"} & set(intents) or department is not None:
        plan.add("get_audit_summary")
    return plan
