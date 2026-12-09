from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers

ApiEnvelope = inline_serializer(
    "ApiEnvelope",
    {
        "success": serializers.BooleanField(),
        "message": serializers.CharField(),
        "data": serializers.JSONField(required=False),
    },
)

ApiError = inline_serializer(
    "ApiError",
    {
        "success": serializers.BooleanField(default=False),
        "message": serializers.CharField(),
        "errors": serializers.ListField(child=serializers.DictField(), required=False),
    },
)

GoogleCredential = inline_serializer(
    "GoogleCredential",
    {"credential": serializers.CharField(help_text="Google ID token. `googleToken` is also accepted.")},
)


def envelope(name, data):
    """Schema for the {success, message, data} envelope around a serializer."""
    return inline_serializer(
        name,
        {"success": serializers.BooleanField(), "message": serializers.CharField(), "data": data},
    )


def documented(summary, *, tags, request=None, parameters=None, methods=None, operation_id=None):
    """Describe a function view that returns the shared {success, message, data} envelope."""
    return extend_schema(
        summary=summary,
        operation_id=operation_id,
        tags=tags,
        request=request,
        parameters=parameters,
        methods=methods,
        responses={200: ApiEnvelope, 400: ApiError, 401: ApiError, 403: ApiError},
    )
