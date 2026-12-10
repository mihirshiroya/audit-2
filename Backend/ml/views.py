from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from accounts.permissions import Capability, HasCapability
from accounts.responses import failure, success
from common.schema import ApiError
from organizations.scope import InOrganization

from .scoring import configuration_for
from .services import ConfigurationError, configuration_payload, update_configuration


class BandsInput(serializers.Serializer):
    high = serializers.IntegerField(min_value=1, max_value=100)
    medium = serializers.IntegerField(min_value=1, max_value=99)


class WeightsInput(serializers.Serializer):
    xgb = serializers.FloatField(min_value=0, max_value=1)
    isolation = serializers.FloatField(min_value=0, max_value=1)
    rule = serializers.FloatField(min_value=0, max_value=1)


class ModelSettingsInput(serializers.Serializer):
    enabled = serializers.BooleanField(required=False)
    useTunedWeights = serializers.BooleanField(required=False)
    weights = WeightsInput(required=False, allow_null=True)
    bands = BandsInput(required=False)

    def validate(self, attrs):
        unknown = set(self.initial_data) - set(self.fields)
        if unknown:
            raise serializers.ValidationError({field: "This field cannot be set." for field in sorted(unknown)})
        if not attrs:
            raise serializers.ValidationError("Send at least one setting to change.")
        return attrs


@extend_schema(tags=["settings"])
class ModelSettings(APIView):
    permission_classes = [IsAuthenticated, HasCapability(Capability.MANAGE_USERS), InOrganization]

    @extend_schema(summary="ML risk scoring settings and the active model card", responses=OpenApiTypes.OBJECT)
    def get(self, request):
        return success("Model settings", configuration_payload(configuration_for(request.organization)))

    @extend_schema(
        summary="Turn ML scoring on or off, or change its blend and bands",
        request=ModelSettingsInput,
        responses={200: OpenApiTypes.OBJECT, 400: ApiError},
    )
    def patch(self, request):
        body = ModelSettingsInput(data=request.data)
        body.is_valid(raise_exception=True)
        try:
            config = update_configuration(
                organization=request.organization, actor=request.user, data=dict(body.validated_data)
            )
        except ConfigurationError as error:
            return failure(str(error), status=400)
        return success("Model settings updated", configuration_payload(config))
