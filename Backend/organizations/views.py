from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated

from accounts.models import User
from accounts.permissions import Capability, HasCapability
from accounts.responses import success
from audits.serializers import AUDITOR_ROLES, DepartmentSerializer, PersonSerializer
from common.schema import ApiError, envelope

from .scope import InOrganization


@extend_schema(
    summary="Current organization, its departments and the people who can be assigned as auditors",
    tags=["organization"],
    responses={
        200: envelope(
            "OrganizationResponse",
            inline_serializer(
                "OrganizationDetail",
                {
                    "id": serializers.UUIDField(),
                    "name": serializers.CharField(),
                    "baseCurrency": serializers.CharField(),
                    "departments": DepartmentSerializer(many=True),
                    "auditors": PersonSerializer(many=True),
                },
            ),
        ),
        403: ApiError,
    },
)
@api_view(["GET"])
@permission_classes([IsAuthenticated, HasCapability(Capability.RUN_AUDIT), InOrganization])
def current_organization(request):
    organization = request.organization
    auditors = User.objects.filter(
        membership__organization=organization, is_active=True, role__in=AUDITOR_ROLES
    ).order_by("first_name", "last_name")
    return success(
        "Organization retrieved",
        {
            "id": organization.pk,
            "name": organization.name,
            "baseCurrency": organization.base_currency,
            "departments": DepartmentSerializer(organization.departments.all(), many=True).data,
            "auditors": PersonSerializer(auditors, many=True).data,
        },
    )
