from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from accounts.permissions import Capability, HasCapability
from accounts.responses import failure, success
from common.schema import ApiError
from organizations.scope import InOrganization

from .checks import CHECKS
from .models import CheckRun, Notification
from .tasks import run_check_for

MAX_NOTIFICATIONS = 50


def notification_payload(item: Notification) -> dict:
    return {
        "id": str(item.pk),
        "kind": item.kind,
        "level": item.level,
        "title": item.title,
        "body": item.body,
        "link": item.link or None,
        "createdAt": item.created_at.isoformat(),
        "readAt": item.read_at.isoformat() if item.read_at else None,
    }


def check_payload(item: CheckRun) -> dict:
    return {
        "id": str(item.pk),
        "check": item.check_code,
        "period": item.period,
        "status": item.status,
        "attempts": item.attempts,
        "idempotencyKey": item.idempotency_key,
        "result": item.result,
        "error": item.error or None,
        "startedAt": item.started_at.isoformat(),
        "finishedAt": item.finished_at.isoformat() if item.finished_at else None,
    }


class Inbox:
    permission_classes = [IsAuthenticated, InOrganization]

    def mine(self, request):
        return Notification.objects.filter(recipient=request.user, organization=request.organization)


@extend_schema(tags=["notifications"])
class NotificationList(Inbox, APIView):
    @extend_schema(
        summary="Your latest notifications and unread count",
        parameters=[OpenApiParameter("unread", OpenApiTypes.BOOL)],
        responses=OpenApiTypes.OBJECT,
    )
    def get(self, request):
        items = self.mine(request)
        unread = items.filter(read_at__isnull=True)
        shown = unread if request.query_params.get("unread") in ("1", "true") else items
        return success(
            "Notifications",
            {
                "unread": unread.count(),
                "items": [notification_payload(item) for item in shown[:MAX_NOTIFICATIONS]],
            },
        )


@extend_schema(tags=["notifications"])
class NotificationRead(Inbox, APIView):
    @extend_schema(summary="Mark one notification read", request=None, responses={200: OpenApiTypes.OBJECT, 404: ApiError})
    def post(self, request, notification_id):
        item = self.mine(request).filter(pk=notification_id).first()
        if item is None:
            return failure("Notification not found.", status=404)
        if item.read_at is None:
            item.read_at = timezone.now()
            item.save(update_fields=["read_at"])
        return success("Marked read", notification_payload(item))


@extend_schema(tags=["notifications"])
class NotificationReadAll(Inbox, APIView):
    @extend_schema(summary="Mark every notification read", request=None, responses=OpenApiTypes.OBJECT)
    def post(self, request):
        count = self.mine(request).filter(read_at__isnull=True).update(read_at=timezone.now())
        return success("Marked read", {"updated": count})


class TriggerCheckSerializer(serializers.Serializer):
    check = serializers.ChoiceField(choices=sorted(CHECKS))


@extend_schema(tags=["monitoring"])
class MonitoringChecks(APIView):
    permission_classes = [IsAuthenticated, HasCapability(Capability.MANAGE_USERS), InOrganization]

    @extend_schema(summary="Recent scheduled check runs for your organization (Admin)", responses=OpenApiTypes.OBJECT)
    def get(self, request):
        runs = CheckRun.objects.filter(organization=request.organization)[:50]
        return success(
            "Monitoring checks",
            {
                "schedule": [
                    {"check": code, "cadence": cadence} for code, (cadence, _) in sorted(CHECKS.items())
                ],
                "runs": [check_payload(item) for item in runs],
            },
        )

    @extend_schema(
        summary="Run a check now for the current period (no-op when it already completed this period)",
        request=TriggerCheckSerializer,
        responses={200: OpenApiTypes.OBJECT, 201: OpenApiTypes.OBJECT, 400: ApiError},
    )
    def post(self, request):
        body = TriggerCheckSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        check_run = run_check_for(request.organization, body.validated_data["check"])
        if check_run is None:
            return success("This check already ran for the current period", None, status=200)
        return success("Check finished", check_payload(check_run), status=201)
