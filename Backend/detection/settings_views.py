from math import isfinite

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from accounts.permissions import Capability, HasCapability
from accounts.responses import failure, success
from common.schema import ApiError
from organizations.scope import InOrganization

from .registry import StaleRuleVersion, configure_rule, load_definitions, sync_rules
from .serializers import rule_payload


class RuleSettingsInput(serializers.Serializer):
    version = serializers.IntegerField(min_value=1)
    enabled = serializers.BooleanField()
    thresholds = serializers.DictField()

    def validate_thresholds(self, value):
        defaults = self.context["defaults"]
        if value.keys() != defaults.keys():
            raise serializers.ValidationError("Provide exactly the thresholds defined for this rule.")
        for key, default in defaults.items():
            item = value[key]
            if isinstance(default, list):
                if (
                    not isinstance(item, list)
                    or len(item) > 30
                    or not all(isinstance(entry, str) and 0 < len(entry.strip()) <= 100 for entry in item)
                ):
                    raise serializers.ValidationError({key: "Enter a list of short, non-empty strings."})
                continue
            numeric_types = (
                (int,)
                if type(default) is int
                and key not in {"amount_tolerance", "po_threshold", "weekend_threshold", "min_difference"}
                else (int, float)
            )
            if type(item) not in numeric_types or not 0 <= item <= 10**12 or not isfinite(item):
                raise serializers.ValidationError({key: "Enter a valid nonnegative number."})
            if key.endswith("_ratio") and not 0 <= item <= 1:
                raise serializers.ValidationError({key: "Enter a ratio from 0 to 1."})
            if key == "min_pieces" and item < 2:
                raise serializers.ValidationError({key: "Enter at least two pieces."})
            if key == "min_history" and not 3 <= item <= 1000:
                raise serializers.ValidationError({key: "Enter a history size from 3 to 1,000."})
            if key == "median_multiple" and item < 1:
                raise serializers.ValidationError({key: "Enter a multiplier of at least one."})
            if key == "min_population" and not 500 <= item <= 200_000:
                raise serializers.ValidationError({key: "Enter a population from 500 to 200,000."})
            if key == "min_mad" and not 0 < item <= 1:
                raise serializers.ValidationError({key: "Enter a deviation greater than zero and at most one."})
        return value


class RuleSettingsAccess:
    permission_classes = [IsAuthenticated, HasCapability(Capability.MANAGE_USERS), InOrganization]


@extend_schema(tags=["settings"])
class RuleSettings(RuleSettingsAccess, APIView):
    @extend_schema(summary="Current rule settings for this organization", responses=OpenApiTypes.OBJECT)
    def get(self, request):
        rules = sync_rules(organization=request.organization)
        return success("Rule settings", [rule_payload(rule) for rule in rules.values()])


@extend_schema(tags=["settings"])
class RuleSettingsDetail(RuleSettingsAccess, APIView):
    @extend_schema(
        summary="Create a new rule version for this organization",
        request=RuleSettingsInput,
        responses={200: OpenApiTypes.OBJECT, 400: ApiError, 404: ApiError, 409: ApiError},
    )
    def patch(self, request, code):
        definition = next((item for item in load_definitions() if item["id"] == code), None)
        if definition is None:
            return failure("Rule not found.", status=404)
        body = RuleSettingsInput(data=request.data, context={"defaults": definition["thresholds"]})
        body.is_valid(raise_exception=True)
        try:
            rule = configure_rule(
                organization=request.organization, actor=request.user, code=code, **body.validated_data
            )
        except StaleRuleVersion as error:
            return failure(str(error), status=409)
        return success("Rule settings saved", rule_payload(rule))
