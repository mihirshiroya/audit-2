from rest_framework.permissions import BasePermission

from .models import Membership, Organization


def organization_for(user) -> Organization | None:
    if not getattr(user, "is_authenticated", False) or not user.is_active:
        return None
    membership = Membership.objects.select_related("organization").filter(user=user).first()
    return membership.organization if membership else None


class InOrganization(BasePermission):
    """Deny audit endpoints to accounts without an organization and expose it as `request.organization`."""

    message = "Your account is not assigned to an organization"

    def has_permission(self, request, view):
        organization = organization_for(request.user)
        request.organization = organization
        return organization is not None
