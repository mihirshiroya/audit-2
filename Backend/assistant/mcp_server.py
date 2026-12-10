"""Read-only FastMCP server over the assistant tool registry (PRD §11).

The organization is bound when the server is built (by the operator, via `manage.py mcp_server --organization`),
so an MCP client can never choose or widen its scope through tool arguments. Every call goes through
`call_tool`, which validates arguments, runs in a READ ONLY transaction with a statement timeout and caps rows.
"""

from typing import Annotated

from asgiref.sync import sync_to_async
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError as MCPToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from .tools import TOOLS, ToolError, call_tool

READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
Code = Annotated[str, Field(min_length=1, max_length=64, description="Record code, e.g. TXN-000123 or VEN-00001")]
OptionalCode = Annotated[str, Field(max_length=64, description="Optional code; empty for all")]
Query = Annotated[str, Field(min_length=1, max_length=500, description="Question or keywords")]
FindingId = Annotated[str, Field(min_length=36, max_length=36, description="Finding UUID")]


def build_server(organization) -> FastMCP:
    server = FastMCP(
        name="audit-copilot",
        instructions=(
            f"Read-only audit data for {organization.name}. Results are masked and capped at 25 rows. "
            "Cite the tool and record codes you rely on."
        ),
    )

    async def run(name: str, **arguments):
        try:
            return await sync_to_async(call_tool, thread_sensitive=True)(organization, name, arguments)
        except ToolError as error:
            raise MCPToolError(str(error)) from None

    def register(fn, name):
        server.tool(fn, name=name, description=TOOLS[name].description, annotations=READ_ONLY)

    async def get_transaction(code: Code) -> dict:
        return await run("get_transaction", code=code)

    async def get_vendor_profile(code: Code) -> dict:
        return await run("get_vendor_profile", code=code)

    async def get_related_payments(code: Code) -> dict:
        return await run("get_related_payments", code=code)

    async def get_purchase_order(code: Code) -> dict:
        return await run("get_purchase_order", code=code)

    async def get_invoice_details(code: Code) -> dict:
        return await run("get_invoice_details", code=code)

    async def get_approval_history(code: Code) -> dict:
        return await run("get_approval_history", code=code)

    async def get_vendor_bank_changes(code: Code) -> dict:
        return await run("get_vendor_bank_changes", code=code)

    async def get_department_risk(code: OptionalCode = "") -> dict:
        return await run("get_department_risk", code=code)

    async def search_policy_clauses(query: Query) -> dict:
        return await run("search_policy_clauses", query=query)

    async def get_control_test_results(code: OptionalCode = "") -> dict:
        return await run("get_control_test_results", code=code)

    async def get_audit_summary() -> dict:
        return await run("get_audit_summary")

    async def get_finding_evidence(finding_id: FindingId) -> dict:
        return await run("get_finding_evidence", finding_id=finding_id)

    for fn in (
        get_transaction,
        get_vendor_profile,
        get_related_payments,
        get_purchase_order,
        get_invoice_details,
        get_approval_history,
        get_vendor_bank_changes,
        get_department_risk,
        search_policy_clauses,
        get_control_test_results,
        get_audit_summary,
        get_finding_evidence,
    ):
        register(fn, fn.__name__)
    return server
