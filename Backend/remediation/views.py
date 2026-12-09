from django.db.models import Q
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, serializers
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.views import APIView

from accounts.permissions import Capability, HasCapability, capabilities_for
from accounts.responses import failure, success
from cases.models import Case
from cases.views import person
from common.attachments import AttachmentError, attachment_response, file_exists
from common.pagination import StandardPagination
from common.schema import ApiError
from detection.models import Finding
from organizations.scope import InOrganization

from .models import CorrectiveAction, RemediationEvidence
from .services import (
    RemediationError,
    create_action,
    owners,
    review_action,
    reviewers,
    start_action,
    submit_evidence,
    visible_actions,
)

ORDERING = {"dueDate": "due_date", "createdAt": "created_at", "priority": "priority", "number": "number"}


class CanUseRemediation(BasePermission):
    message = "Insufficient permissions"

    def has_permission(self, request, view):
        granted = capabilities_for(request.user)
        return Capability.ASSIGN_REMEDIATION in granted or Capability.SUBMIT_EVIDENCE in granted


class RemediationAccess:
    permission_classes = [IsAuthenticated, CanUseRemediation, InOrganization]


def action_row(action, today=None) -> dict:
    today = today or timezone.localdate()
    return {
        "id": str(action.pk),
        "reference": action.reference,
        "title": action.title,
        "status": action.status,
        "priority": action.priority,
        "dueDate": action.due_date.isoformat(),
        "overdue": action.is_overdue(today),
        "daysOverdue": max((today - action.due_date).days, 0) if action.is_overdue(today) else 0,
        "owner": person(action.owner),
        "reviewer": person(action.reviewer),
        "finding": {"id": str(action.finding_id), "ruleCode": action.finding.rule_code, "title": action.finding.title}
        if action.finding_id
        else None,
        "case": {"id": str(action.case_id), "reference": action.case.reference} if action.case_id else None,
        "createdAt": action.created_at.isoformat(),
        "closedAt": action.closed_at.isoformat() if action.closed_at else None,
    }


def action_detail(action, user) -> dict:
    granted = capabilities_for(user)
    is_owner = action.owner_id == user.pk
    reviewer = Capability.ASSIGN_REMEDIATION in granted and action.reviewer_id == user.pk and not is_owner
    return {
        **action_row(action),
        "description": action.description,
        "closureNote": action.closure_note,
        "createdBy": person(action.created_by),
        "closedBy": person(action.closed_by),
        "can": {
            "start": is_owner and action.status == CorrectiveAction.Status.OPEN,
            "submit": is_owner
            and Capability.SUBMIT_EVIDENCE in granted
            and action.status in (CorrectiveAction.Status.OPEN, CorrectiveAction.Status.IN_PROGRESS),
            "review": reviewer and action.status == CorrectiveAction.Status.SUBMITTED,
        },
        "history": [
            {
                "id": str(item.pk),
                "kind": item.kind,
                "author": item.author_name,
                "note": item.note,
                "file": {"name": item.original_name, "sizeBytes": item.size_bytes, "sha256": item.sha256}
                if item.stored_path
                else None,
                "createdAt": item.created_at.isoformat(),
            }
            for item in action.evidence.order_by("created_at")
        ],
    }


class ActionWriteSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=200)
    description = serializers.CharField(max_length=5000, allow_blank=True, required=False, default="")
    ownerId = serializers.CharField(max_length=64)
    reviewerId = serializers.CharField(max_length=64, required=False, allow_null=True)
    priority = serializers.ChoiceField(choices=CorrectiveAction.Priority.choices, default="medium")
    dueDate = serializers.DateField()
    findingId = serializers.UUIDField(required=False, allow_null=True)
    caseId = serializers.UUIDField(required=False, allow_null=True)


class ReviewSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=[("close", "Close"), ("return", "Return")])
    comment = serializers.CharField(max_length=4000)


@extend_schema(tags=["remediation"])
class ActionListCreate(RemediationAccess, generics.ListAPIView):
    pagination_class = StandardPagination

    def get_queryset(self):
        params = self.request.query_params
        queryset = visible_actions(self.request.organization, self.request.user)
        status = params.get("status", "")
        if status == "active":
            queryset = queryset.exclude(status=CorrectiveAction.Status.CLOSED)
        elif status:
            if status not in CorrectiveAction.Status.values:
                raise ValidationError({"status": "Unknown status."})
            queryset = queryset.filter(status=status)
        if params.get("overdue") in ("1", "true"):
            queryset = queryset.exclude(status=CorrectiveAction.Status.CLOSED).filter(due_date__lt=timezone.localdate())
        if params.get("owner") == "me":
            queryset = queryset.filter(owner=self.request.user)
        finding = params.get("finding", "")
        if finding:
            try:
                queryset = queryset.filter(finding_id=serializers.UUIDField().to_internal_value(finding))
            except serializers.ValidationError:
                raise ValidationError({"finding": "Must be a valid UUID."}) from None
        search = params.get("search", "").strip()[:100]
        if search:
            number = search.upper().removeprefix("CA-").lstrip("0")
            query = Q(title__icontains=search)
            if number.isdigit():
                query |= Q(number=int(number))
            queryset = queryset.filter(query)
        ordering = params.get("ordering", "")
        key = ordering.removeprefix("-")
        order = f"{'-' if ordering.startswith('-') else ''}{ORDERING[key]}" if key in ORDERING else "due_date"
        return queryset.order_by(order, "number")

    def list(self, request, *args, **kwargs):
        today = timezone.localdate()
        page = self.paginate_queryset(self.get_queryset())
        return self.get_paginated_response([action_row(action, today) for action in page])

    @extend_schema(
        summary="Corrective actions (Business Owners only see their own)",
        operation_id="remediation_list",
        parameters=[
            OpenApiParameter("status", OpenApiTypes.STR, enum=["active", *CorrectiveAction.Status.values]),
            OpenApiParameter("overdue", OpenApiTypes.BOOL),
            OpenApiParameter("owner", OpenApiTypes.STR, enum=["me"]),
            OpenApiParameter("finding", OpenApiTypes.UUID),
            OpenApiParameter("search", OpenApiTypes.STR),
            OpenApiParameter("ordering", OpenApiTypes.STR, enum=[*ORDERING, *(f"-{k}" for k in ORDERING)]),
        ],
        responses=OpenApiTypes.OBJECT,
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(
        summary="Assign a corrective action to a business owner",
        request=ActionWriteSerializer,
        responses={201: OpenApiTypes.OBJECT, 400: ApiError, 403: ApiError},
    )
    def post(self, request):
        if Capability.ASSIGN_REMEDIATION not in capabilities_for(request.user):
            return failure("Insufficient permissions", status=403)
        unknown = set(request.data) - set(ActionWriteSerializer().fields)
        if unknown:
            raise ValidationError({field: "This field cannot be written." for field in sorted(unknown)})
        body = ActionWriteSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        data = body.validated_data
        organization = request.organization
        owner = owners(organization).filter(pk=data["ownerId"]).first()
        if owner is None:
            raise ValidationError({"ownerId": "Choose a business owner in your organization."})
        reviewer = None
        if data.get("reviewerId"):
            reviewer = reviewers(organization).filter(pk=data["reviewerId"]).first()
            if reviewer is None:
                raise ValidationError({"reviewerId": "Choose an auditor or risk manager in your organization."})
        finding = case = None
        if data.get("findingId"):
            finding = Finding.objects.filter(organization=organization, pk=data["findingId"]).first()
            if finding is None:
                raise ValidationError({"findingId": "Finding not found."})
        if data.get("caseId"):
            case = Case.objects.filter(organization=organization, pk=data["caseId"]).first()
            if case is None:
                raise ValidationError({"caseId": "Case not found."})
        try:
            action = create_action(
                organization=organization,
                actor=request.user,
                data={
                    "title": data["title"].strip(),
                    "description": data["description"].strip(),
                    "owner": owner,
                    "reviewer": reviewer,
                    "priority": data["priority"],
                    "due_date": data["dueDate"],
                    "finding": finding,
                    "case": case,
                },
            )
        except RemediationError as error:
            return failure(str(error), status=error.status)
        return success("Corrective action assigned", action_detail(action, request.user), status=201)


@extend_schema(tags=["remediation"])
class ActionOptions(RemediationAccess, APIView):
    permission_classes = [IsAuthenticated, HasCapability(Capability.ASSIGN_REMEDIATION), InOrganization]

    @extend_schema(summary="People who can own or review corrective actions", responses=OpenApiTypes.OBJECT)
    def get(self, request):
        return success(
            "Remediation options",
            {
                "owners": [person(user) for user in owners(request.organization)],
                "reviewers": [person(user) for user in reviewers(request.organization)],
                "priorities": [{"value": v, "label": label} for v, label in CorrectiveAction.Priority.choices],
            },
        )


class ActionObject(RemediationAccess):
    def _action(self, request, action_id):
        return visible_actions(request.organization, request.user).filter(pk=action_id).first()


@extend_schema(tags=["remediation"])
class ActionDetail(ActionObject, APIView):
    @extend_schema(summary="A corrective action with its evidence trail", responses=OpenApiTypes.OBJECT)
    def get(self, request, action_id):
        action = self._action(request, action_id)
        if action is None:
            return failure("Corrective action not found.", status=404)
        return success("Corrective action", action_detail(action, request.user))


@extend_schema(tags=["remediation"])
class ActionStart(ActionObject, APIView):
    @extend_schema(summary="Owner starts work on an action", request=None, responses=OpenApiTypes.OBJECT)
    def post(self, request, action_id):
        action = self._action(request, action_id)
        if action is None:
            return failure("Corrective action not found.", status=404)
        try:
            start_action(action=action, actor=request.user)
        except RemediationError as error:
            return failure(str(error), status=error.status)
        return success("Work started", action_detail(self._action(request, action_id), request.user))


@extend_schema(tags=["remediation"])
class ActionEvidence(ActionObject, APIView):
    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(
        summary="Owner submits closure evidence (a note and an optional file)",
        request={
            "multipart/form-data": {
                "type": "object",
                "properties": {"note": {"type": "string"}, "file": {"type": "string", "format": "binary"}},
                "required": ["note"],
            }
        },
        responses={201: OpenApiTypes.OBJECT, 400: ApiError, 403: ApiError, 404: ApiError, 409: ApiError},
    )
    def post(self, request, action_id):
        action = self._action(request, action_id)
        if action is None:
            return failure("Corrective action not found.", status=404)
        if Capability.SUBMIT_EVIDENCE not in capabilities_for(request.user):
            return failure("Insufficient permissions", status=403)
        note = str(request.data.get("note", "")).strip()[:4000]
        try:
            submit_evidence(action=action, actor=request.user, note=note, upload=request.FILES.get("file"))
        except AttachmentError as error:
            return failure(str(error), status=400)
        except RemediationError as error:
            return failure(str(error), status=error.status)
        return success("Evidence submitted", action_detail(self._action(request, action_id), request.user), status=201)


@extend_schema(tags=["remediation"])
class ActionReview(ActionObject, APIView):
    @extend_schema(
        summary="Close the action or return it for more evidence",
        request=ReviewSerializer,
        responses={200: OpenApiTypes.OBJECT, 400: ApiError, 403: ApiError, 404: ApiError, 409: ApiError},
    )
    def post(self, request, action_id):
        action = self._action(request, action_id)
        if action is None:
            return failure("Corrective action not found.", status=404)
        body = ReviewSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        try:
            review_action(
                action=action,
                actor=request.user,
                decision=body.validated_data["decision"],
                comment=body.validated_data["comment"].strip(),
            )
        except RemediationError as error:
            return failure(str(error), status=error.status)
        message = "Action closed" if body.validated_data["decision"] == "close" else "Returned to owner"
        return success(message, action_detail(self._action(request, action_id), request.user))


@extend_schema(tags=["remediation"])
class ActionEvidenceFile(ActionObject, APIView):
    @extend_schema(
        summary="Download a submitted evidence file", responses={(200, "application/octet-stream"): OpenApiTypes.BINARY}
    )
    def get(self, request, action_id, evidence_id):
        action = self._action(request, action_id)
        if action is None:
            return failure("File not found.", status=404)
        item = RemediationEvidence.objects.filter(action=action, pk=evidence_id).exclude(stored_path="").first()
        if item is None or not file_exists(item.stored_path):
            return failure("File not found.", status=404)
        return attachment_response(item.stored_path, item.original_name, item.content_type)
