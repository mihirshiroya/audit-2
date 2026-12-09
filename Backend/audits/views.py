from uuid import UUID

from django.db.models import Q
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated

from accounts.permissions import Capability, HasCapability
from accounts.responses import failure, success
from common.schema import ApiError, envelope
from organizations.scope import InOrganization

from .models import AuditEngagement, AuditEvent
from .serializers import AuditEventSerializer, EngagementSerializer, EngagementWriteSerializer, TransitionSerializer
from .services import TransitionError, create_engagement, transition_engagement, update_engagement

ENGAGEMENT_ORDERING = {
    "name": "name",
    "periodStart": "period_start",
    "status": "status",
    "createdAt": "created_at",
}


def _uuid_param(request, name):
    value = request.query_params.get(name)
    if not value:
        return None
    try:
        return UUID(value)
    except ValueError:
        raise ValidationError({name: "Must be a valid UUID."}) from None


def _ordering(request, allowed, default):
    value = request.query_params.get("ordering", "")
    key = value.removeprefix("-")
    if key not in allowed:
        return default
    return f"{'-' if value.startswith('-') else ''}{allowed[key]}"


def _engagements(request):
    return (
        AuditEngagement.objects.filter(organization=request.organization)
        .select_related("department", "created_by")
        .prefetch_related("auditors")
    )


class EngagementAccess:
    permission_classes = [IsAuthenticated, HasCapability(Capability.RUN_AUDIT), InOrganization]


@extend_schema(tags=["audits"])
class EngagementListCreate(EngagementAccess, generics.ListCreateAPIView):
    serializer_class = EngagementSerializer

    def get_queryset(self):
        queryset = _engagements(self.request)
        params = self.request.query_params
        status = params.get("status")
        if status:
            if status not in AuditEngagement.Status.values:
                raise ValidationError({"status": "Unknown status."})
            queryset = queryset.filter(status=status)
        department = _uuid_param(self.request, "department")
        if department:
            queryset = queryset.filter(department_id=department)
        search = params.get("search", "").strip()[:200]
        if search:
            queryset = queryset.filter(Q(name__icontains=search) | Q(process__icontains=search))
        return queryset.order_by(_ordering(self.request, ENGAGEMENT_ORDERING, "-created_at"), "-created_at")

    @extend_schema(
        summary="List audit engagements",
        parameters=[
            OpenApiParameter("status", OpenApiTypes.STR, enum=AuditEngagement.Status.values),
            OpenApiParameter("department", OpenApiTypes.UUID),
            OpenApiParameter("search", OpenApiTypes.STR),
            OpenApiParameter("ordering", OpenApiTypes.STR),
        ],
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(
        summary="Create an audit engagement",
        request=EngagementWriteSerializer,
        responses={201: envelope("EngagementResponse", EngagementSerializer()), 400: ApiError, 403: ApiError},
    )
    def post(self, request, *args, **kwargs):
        writer = EngagementWriteSerializer(data=request.data, context={"organization": request.organization})
        writer.is_valid(raise_exception=True)
        engagement = create_engagement(
            organization=request.organization, actor=request.user, data=writer.validated_data
        )
        engagement = _engagements(request).get(pk=engagement.pk)
        return success("Engagement created", EngagementSerializer(engagement).data, status=201)


@extend_schema(tags=["audits"])
class EngagementDetail(EngagementAccess, generics.GenericAPIView):
    serializer_class = EngagementSerializer
    lookup_url_kwarg = "engagement_id"

    def get_queryset(self):
        return _engagements(self.request)

    @extend_schema(
        summary="Read an audit engagement",
        responses={200: envelope("EngagementDetailResponse", EngagementSerializer()), 404: ApiError},
    )
    def get(self, request, engagement_id):
        return success("Engagement retrieved", EngagementSerializer(self.get_object()).data)

    @extend_schema(
        summary="Update an audit engagement",
        request=EngagementWriteSerializer(partial=True),
        responses={200: envelope("EngagementUpdateResponse", EngagementSerializer()), 400: ApiError, 404: ApiError},
    )
    def patch(self, request, engagement_id):
        engagement = self.get_object()
        writer = EngagementWriteSerializer(
            engagement, data=request.data, partial=True, context={"organization": request.organization}
        )
        writer.is_valid(raise_exception=True)
        update_engagement(engagement=engagement, actor=request.user, data=writer.validated_data)
        return success("Engagement updated", EngagementSerializer(self.get_queryset().get(pk=engagement.pk)).data)


@extend_schema(tags=["audits"])
class EngagementTransition(EngagementAccess, generics.GenericAPIView):
    serializer_class = TransitionSerializer
    lookup_url_kwarg = "engagement_id"

    def get_queryset(self):
        return _engagements(self.request)

    @extend_schema(
        summary="Move an engagement to the next or previous lifecycle stage",
        request=TransitionSerializer,
        responses={200: envelope("EngagementTransitionResponse", EngagementSerializer()), 409: ApiError},
    )
    def post(self, request, engagement_id):
        engagement = self.get_object()
        body = TransitionSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        try:
            transition_engagement(
                engagement=engagement,
                actor=request.user,
                to_status=body.validated_data["status"],
                comment=body.validated_data["comment"].strip(),
            )
        except TransitionError as error:
            return failure(str(error), status=409)
        return success(
            "Engagement status updated", EngagementSerializer(self.get_queryset().get(pk=engagement.pk)).data
        )


@extend_schema(tags=["audits"])
class AuditLogList(generics.ListAPIView):
    permission_classes = [IsAuthenticated, HasCapability(Capability.MANAGE_USERS), InOrganization]
    serializer_class = AuditEventSerializer

    def get_queryset(self):
        params = self.request.query_params
        queryset = AuditEvent.objects.filter(organization=self.request.organization)
        for param, field in (("entityType", "entity_type"), ("entityId", "entity_id"), ("action", "action")):
            value = params.get(param, "").strip()[:64]
            if value:
                queryset = queryset.filter(**{field: value})
        search = params.get("search", "").strip()[:200]
        if search:
            queryset = queryset.filter(
                Q(actor_email__icontains=search) | Q(actor_name__icontains=search) | Q(entity_label__icontains=search)
            )
        return queryset.order_by(_ordering(self.request, {"createdAt": "created_at"}, "-created_at"))

    @extend_schema(
        summary="List audit trail events",
        parameters=[
            OpenApiParameter("entityType", OpenApiTypes.STR),
            OpenApiParameter("entityId", OpenApiTypes.STR),
            OpenApiParameter("action", OpenApiTypes.STR),
            OpenApiParameter("search", OpenApiTypes.STR, description="Actor name or email, or entity name."),
            OpenApiParameter("ordering", OpenApiTypes.STR, enum=["createdAt", "-createdAt"]),
        ],
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)
