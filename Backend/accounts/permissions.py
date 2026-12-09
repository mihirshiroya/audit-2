from enum import StrEnum

from rest_framework.permissions import BasePermission

from .models import User


class Capability(StrEnum):
    MANAGE_USERS = "manage_users"
    UPLOAD_DATA = "upload_data"
    RUN_AUDIT = "run_audit"
    INVESTIGATE = "investigate"
    SUBMIT_FINDING = "submit_finding"
    APPROVE_FINDING = "approve_finding"
    ASSIGN_REMEDIATION = "assign_remediation"
    SUBMIT_EVIDENCE = "submit_evidence"
    VIEW_REPORTS = "view_reports"


Role = User.Role

# PRD §3. Business Owners hold VIEW_REPORTS, but views must also limit them to reports for their own assignments.
# Legacy USER and MODERATOR accounts keep account access and get no audit capabilities.
ROLE_CAPABILITIES: dict[str, frozenset[Capability]] = {
    Role.ADMIN: frozenset(
        {
            Capability.MANAGE_USERS,
            Capability.UPLOAD_DATA,
            Capability.RUN_AUDIT,
            Capability.INVESTIGATE,
            Capability.VIEW_REPORTS,
        }
    ),
    Role.AUDITOR: frozenset(
        {
            Capability.UPLOAD_DATA,
            Capability.RUN_AUDIT,
            Capability.INVESTIGATE,
            Capability.SUBMIT_FINDING,
            Capability.ASSIGN_REMEDIATION,
            Capability.VIEW_REPORTS,
        }
    ),
    Role.RISK_MANAGER: frozenset(
        {
            Capability.RUN_AUDIT,
            Capability.INVESTIGATE,
            Capability.APPROVE_FINDING,
            Capability.ASSIGN_REMEDIATION,
            Capability.VIEW_REPORTS,
        }
    ),
    Role.BUSINESS_OWNER: frozenset({Capability.SUBMIT_EVIDENCE, Capability.VIEW_REPORTS}),
    Role.USER: frozenset(),
    Role.MODERATOR: frozenset(),
}

SCOPED_REPORT_ROLES = frozenset({Role.BUSINESS_OWNER})


def capabilities_for(user) -> frozenset[Capability]:
    if not getattr(user, "is_authenticated", False) or not user.is_active:
        return frozenset()
    return ROLE_CAPABILITIES.get(user.role, frozenset())


def has_capability(user, capability: Capability) -> bool:
    return capability in capabilities_for(user)


def HasCapability(*required: Capability):
    """Build a DRF permission class that requires every listed capability."""

    class _HasCapability(BasePermission):
        message = "Insufficient permissions"

        def has_permission(self, request, view):
            granted = capabilities_for(request.user)
            return all(capability in granted for capability in required)

    _HasCapability.__name__ = "HasCapability_" + "_".join(required)
    return _HasCapability
