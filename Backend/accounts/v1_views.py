from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.decorators import api_view

from .models import User
from .permissions import SCOPED_REPORT_ROLES, Capability, capabilities_for
from .responses import success


@extend_schema(
    summary="Current user's capabilities",
    responses=inline_serializer(
        "CapabilitiesResponse",
        {
            "success": serializers.BooleanField(),
            "message": serializers.CharField(),
            "data": inline_serializer(
                "Capabilities",
                {
                    "role": serializers.ChoiceField(choices=User.Role.choices),
                    "capabilities": serializers.ListField(
                        child=serializers.ChoiceField(choices=[capability.value for capability in Capability])
                    ),
                    "reportsScoped": serializers.BooleanField(),
                },
            ),
        },
    ),
)
@api_view(["GET"])
def my_capabilities(request):
    return success(
        "Capabilities retrieved",
        {
            "role": request.user.role,
            "capabilities": sorted(capabilities_for(request.user)),
            "reportsScoped": request.user.role in SCOPED_REPORT_ROLES,
        },
    )
