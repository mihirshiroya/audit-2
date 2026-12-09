from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from accounts.permissions import Capability, HasCapability
from accounts.responses import failure, success
from audits.models import AuditEngagement
from common.schema import ApiError
from organizations.scope import InOrganization

from .models import Control, ControlTest
from .services import ControlTestError, rcm_rows, record_test, test_payload


class ControlTestInput(serializers.Serializer):
    engagementId = serializers.UUIDField(required=False)
    designResult = serializers.ChoiceField(choices=ControlTest.Design.choices)
    operatingResult = serializers.ChoiceField(choices=ControlTest.Operating.choices)
    testedOn = serializers.DateField()
    sampleSize = serializers.IntegerField(min_value=0, max_value=2_147_483_647, default=0)
    exceptions = serializers.IntegerField(min_value=0, max_value=2_147_483_647, default=0)
    procedure = serializers.CharField(max_length=5000)
    conclusion = serializers.CharField(max_length=5000, allow_blank=True, default="")

    def validate_testedOn(self, value):
        if value > timezone.localdate():
            raise serializers.ValidationError("Test date cannot be in the future.")
        return value


class ControlAccess:
    permission_classes = [IsAuthenticated, HasCapability(Capability.RUN_AUDIT), InOrganization]


@extend_schema(tags=["controls"])
class ControlMatrix(ControlAccess, APIView):
    @extend_schema(summary="Organization risk and control matrix", responses=OpenApiTypes.OBJECT)
    def get(self, request):
        return success("Risk and control matrix", rcm_rows(request.organization))


@extend_schema(tags=["controls"])
class ControlTests(ControlAccess, APIView):
    def _control(self, request, control_id):
        return Control.objects.filter(organization=request.organization, pk=control_id).first()

    @extend_schema(summary="Control test history", responses={200: OpenApiTypes.OBJECT, 404: ApiError})
    def get(self, request, control_id):
        control = self._control(request, control_id)
        if control is None:
            return failure("Control not found.", status=404)
        tests = control.tests.select_related("engagement").order_by("-tested_on", "-created_at")
        return success("Control tests", [test_payload(test) for test in tests])

    @extend_schema(
        summary="Record an immutable control test",
        request=ControlTestInput,
        responses={201: OpenApiTypes.OBJECT, 400: ApiError, 404: ApiError},
    )
    def post(self, request, control_id):
        control = self._control(request, control_id)
        if control is None:
            return failure("Control not found.", status=404)
        body = ControlTestInput(data=request.data)
        body.is_valid(raise_exception=True)
        data = body.validated_data
        engagement = None
        if data.get("engagementId"):
            engagement = AuditEngagement.objects.filter(
                organization=request.organization, pk=data["engagementId"]
            ).first()
            if engagement is None:
                return failure("Engagement not found.", status=404)
        try:
            test = record_test(
                control=control,
                actor=request.user,
                data={
                    "engagement": engagement,
                    "design_result": data["designResult"],
                    "operating_result": data["operatingResult"],
                    "tested_on": data["testedOn"],
                    "sample_size": data["sampleSize"],
                    "exceptions": data["exceptions"],
                    "procedure": data["procedure"],
                    "conclusion": data["conclusion"],
                },
            )
        except ControlTestError as error:
            return failure(str(error), status=400)
        return success("Control test recorded", test_payload(test), status=201)
