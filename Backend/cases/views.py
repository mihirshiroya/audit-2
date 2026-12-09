from django.db.models import Count, Q
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, serializers
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from accounts.permissions import Capability, HasCapability
from accounts.responses import failure, success
from common.attachments import AttachmentError, attachment_response, file_exists
from common.pagination import StandardPagination
from common.schema import ApiError
from detection.models import Finding
from organizations.scope import InOrganization

from .models import Case, CaseAttachment
from .services import (
    CaseError,
    add_attachment,
    add_comment,
    allowed_transitions,
    assignable_people,
    create_case,
    display_name,
    transition_case,
    update_case,
)

CASE_ORDERING = {"createdAt": "created_at", "updatedAt": "updated_at", "number": "number", "priority": "priority"}


class CaseAccess:
    permission_classes = [IsAuthenticated, HasCapability(Capability.INVESTIGATE), InOrganization]


def person(user):
    if user is None:
        return None
    return {"id": str(user.pk), "name": display_name(user), "email": user.email, "role": user.role}


def case_row(case) -> dict:
    return {
        "id": str(case.pk),
        "reference": case.reference,
        "title": case.title,
        "status": case.status,
        "priority": case.priority,
        "assignee": person(case.assignee),
        "findingCount": getattr(case, "finding_count", None),
        "createdAt": case.created_at.isoformat(),
        "updatedAt": case.updated_at.isoformat(),
        "closedAt": case.closed_at.isoformat() if case.closed_at else None,
    }


def case_detail(case) -> dict:
    findings = case.findings.select_related("engagement").order_by("-risk_score")
    return {
        **case_row(case),
        "findingCount": findings.count(),
        "description": case.description,
        "createdBy": person(case.created_by),
        "allowedTransitions": allowed_transitions(case.status),
        "findings": [
            {
                "id": str(f.pk),
                "ruleCode": f.rule_code,
                "title": f.title,
                "severity": f.severity,
                "riskScore": f.risk_score,
                "status": f.status,
                "exposure": str(f.exposure),
                "engagement": {"id": str(f.engagement_id), "name": f.engagement.name},
            }
            for f in findings
        ],
        "comments": [
            {"id": str(c.pk), "author": c.author_name, "body": c.body, "createdAt": c.created_at.isoformat()}
            for c in case.comments.all()
        ],
        "attachments": [
            {
                "id": str(a.pk),
                "name": a.original_name,
                "contentType": a.content_type,
                "sizeBytes": a.size_bytes,
                "sha256": a.sha256,
                "uploadedBy": display_name(a.uploaded_by) if a.uploaded_by_id else "",
                "createdAt": a.created_at.isoformat(),
            }
            for a in case.attachments.select_related("uploaded_by")
        ],
        "activity": [
            {
                "id": str(item.pk),
                "kind": item.kind,
                "actor": item.actor_name,
                "message": item.message,
                "data": item.data,
                "createdAt": item.created_at.isoformat(),
            }
            for item in case.activity.order_by("-created_at")
        ],
    }


class CaseWriteSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=200)
    description = serializers.CharField(max_length=5000, allow_blank=True, required=False, default="")
    priority = serializers.ChoiceField(choices=Case.Priority.choices, required=False, default=Case.Priority.MEDIUM)
    assigneeId = serializers.CharField(max_length=64, allow_null=True, required=False)
    findingIds = serializers.ListField(child=serializers.UUIDField(), max_length=50, required=False, default=list)


class CaseUpdateSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=200, required=False)
    description = serializers.CharField(max_length=5000, allow_blank=True, required=False)
    priority = serializers.ChoiceField(choices=Case.Priority.choices, required=False)
    assigneeId = serializers.CharField(max_length=64, allow_null=True, required=False)


class CaseTransitionSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=Case.Status.choices)
    note = serializers.CharField(max_length=2000, allow_blank=True, required=False, default="")


class CommentSerializer(serializers.Serializer):
    body = serializers.CharField(max_length=4000)


def _reject_unknown(request, serializer_class):
    unknown = set(request.data) - set(serializer_class().fields)
    if unknown:
        raise ValidationError({field: "This field cannot be written." for field in sorted(unknown)})


def _assignee(organization, value):
    if value in (None, ""):
        return None
    found = assignable_people(organization).filter(pk=value).first()
    if found is None:
        raise ValidationError({"assigneeId": "Choose an investigator in your organization."})
    return found


def _cases(request):
    return Case.objects.filter(organization=request.organization).select_related("assignee", "created_by")


@extend_schema(tags=["cases"])
class CaseListCreate(CaseAccess, generics.ListAPIView):
    pagination_class = StandardPagination

    def get_queryset(self):
        params = self.request.query_params
        queryset = _cases(self.request).annotate(finding_count=Count("findings"))
        status = params.get("status", "")
        if status == "active":
            queryset = queryset.exclude(status=Case.Status.CLOSED)
        elif status:
            if status not in Case.Status.values:
                raise ValidationError({"status": "Unknown status."})
            queryset = queryset.filter(status=status)
        assignee = params.get("assignee", "")
        if assignee == "me":
            queryset = queryset.filter(assignee=self.request.user)
        elif assignee == "none":
            queryset = queryset.filter(assignee=None)
        elif assignee:
            queryset = queryset.filter(assignee_id=assignee[:64])
        priority = params.get("priority", "")
        if priority:
            if priority not in Case.Priority.values:
                raise ValidationError({"priority": "Unknown priority."})
            queryset = queryset.filter(priority=priority)
        finding = params.get("finding", "")
        if finding:
            try:
                queryset = queryset.filter(findings__id=serializers.UUIDField().to_internal_value(finding))
            except serializers.ValidationError:
                raise ValidationError({"finding": "Must be a valid UUID."}) from None
        search = params.get("search", "").strip()[:100]
        if search:
            number = search.upper().removeprefix("CASE-").lstrip("0")
            query = Q(title__icontains=search)
            if number.isdigit():
                query |= Q(number=int(number))
            queryset = queryset.filter(query)
        ordering = params.get("ordering", "")
        key = ordering.removeprefix("-")
        order = (
            f"{'-' if ordering.startswith('-') else ''}{CASE_ORDERING[key]}" if key in CASE_ORDERING else "-updated_at"
        )
        return queryset.order_by(order, "-number")

    def list(self, request, *args, **kwargs):
        page = self.paginate_queryset(self.get_queryset())
        return self.get_paginated_response([case_row(case) for case in page])

    @extend_schema(
        summary="List investigation cases",
        operation_id="cases_list",
        parameters=[
            OpenApiParameter("status", OpenApiTypes.STR, enum=["active", *Case.Status.values]),
            OpenApiParameter("assignee", OpenApiTypes.STR, description="'me', 'none' or a user id"),
            OpenApiParameter("priority", OpenApiTypes.STR, enum=Case.Priority.values),
            OpenApiParameter("finding", OpenApiTypes.UUID),
            OpenApiParameter("search", OpenApiTypes.STR),
            OpenApiParameter("ordering", OpenApiTypes.STR, enum=[*CASE_ORDERING, *(f"-{k}" for k in CASE_ORDERING)]),
        ],
        responses=OpenApiTypes.OBJECT,
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(
        summary="Open a case, optionally linked to findings and assigned to an investigator",
        request=CaseWriteSerializer,
        responses={201: OpenApiTypes.OBJECT, 400: ApiError},
    )
    def post(self, request):
        _reject_unknown(request, CaseWriteSerializer)
        body = CaseWriteSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        data = body.validated_data
        ids = set(data["findingIds"])
        findings = list(Finding.objects.filter(organization=request.organization, pk__in=ids))
        if len(findings) != len(ids):
            raise ValidationError({"findingIds": "Every finding must belong to your organization."})
        case = create_case(
            organization=request.organization,
            actor=request.user,
            title=data["title"].strip(),
            description=data["description"].strip(),
            priority=data["priority"],
            findings=findings,
            assignee=_assignee(request.organization, data.get("assigneeId")),
        )
        return success("Case opened", case_detail(case), status=201)


@extend_schema(tags=["cases"])
class CaseOptions(CaseAccess, APIView):
    @extend_schema(summary="Statuses, priorities and assignable investigators", responses=OpenApiTypes.OBJECT)
    def get(self, request):
        return success(
            "Case options",
            {
                "statuses": [{"value": v, "label": label} for v, label in Case.Status.choices],
                "priorities": [{"value": v, "label": label} for v, label in Case.Priority.choices],
                "assignees": [person(user) for user in assignable_people(request.organization)],
            },
        )


class CaseObjectMixin(CaseAccess):
    def _case(self, request, case_id):
        return _cases(request).filter(pk=case_id).first()


@extend_schema(tags=["cases"])
class CaseDetail(CaseObjectMixin, APIView):
    @extend_schema(summary="A case with findings, comments, evidence and activity", responses=OpenApiTypes.OBJECT)
    def get(self, request, case_id):
        case = self._case(request, case_id)
        if case is None:
            return failure("Case not found.", status=404)
        return success("Case", case_detail(case))

    @extend_schema(
        summary="Edit a case or reassign it",
        request=CaseUpdateSerializer,
        responses={200: OpenApiTypes.OBJECT, 400: ApiError, 404: ApiError, 409: ApiError},
    )
    def patch(self, request, case_id):
        case = self._case(request, case_id)
        if case is None:
            return failure("Case not found.", status=404)
        _reject_unknown(request, CaseUpdateSerializer)
        body = CaseUpdateSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        changes = {k: v.strip() if isinstance(v, str) else v for k, v in body.validated_data.items()}
        if "assigneeId" in changes:
            changes["assignee"] = _assignee(request.organization, changes.pop("assigneeId"))
        try:
            update_case(case=case, actor=request.user, changes=changes)
        except CaseError as error:
            return failure(str(error), status=error.status)
        return success("Case updated", case_detail(self._case(request, case_id)))


@extend_schema(tags=["cases"])
class CaseTransition(CaseObjectMixin, APIView):
    @extend_schema(
        summary="Move a case through its lifecycle",
        request=CaseTransitionSerializer,
        responses={200: OpenApiTypes.OBJECT, 400: ApiError, 404: ApiError, 409: ApiError},
    )
    def post(self, request, case_id):
        case = self._case(request, case_id)
        if case is None:
            return failure("Case not found.", status=404)
        body = CaseTransitionSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        try:
            transition_case(
                case=case,
                actor=request.user,
                status=body.validated_data["status"],
                note=body.validated_data["note"].strip(),
            )
        except CaseError as error:
            return failure(str(error), status=error.status)
        return success("Case updated", case_detail(self._case(request, case_id)))


@extend_schema(tags=["cases"])
class CaseComments(CaseObjectMixin, APIView):
    @extend_schema(
        summary="Comment on a case",
        request=CommentSerializer,
        responses={201: OpenApiTypes.OBJECT, 400: ApiError, 404: ApiError, 409: ApiError},
    )
    def post(self, request, case_id):
        case = self._case(request, case_id)
        if case is None:
            return failure("Case not found.", status=404)
        body = CommentSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        text = body.validated_data["body"].strip()
        if not text:
            raise ValidationError({"body": "Write a comment."})
        try:
            add_comment(case=case, actor=request.user, body=text)
        except CaseError as error:
            return failure(str(error), status=error.status)
        return success("Comment added", case_detail(self._case(request, case_id)), status=201)


@extend_schema(tags=["cases"])
class CaseAttachments(CaseObjectMixin, APIView):
    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(
        summary="Attach an evidence file (PDF, image, text, CSV, XLSX or DOCX, up to 10 MB)",
        request={
            "multipart/form-data": {"type": "object", "properties": {"file": {"type": "string", "format": "binary"}}}
        },
        responses={201: OpenApiTypes.OBJECT, 400: ApiError, 404: ApiError, 409: ApiError},
    )
    def post(self, request, case_id):
        case = self._case(request, case_id)
        if case is None:
            return failure("Case not found.", status=404)
        upload = request.FILES.get("file")
        if upload is None:
            return failure("Attach a file.", status=400)
        try:
            add_attachment(case=case, actor=request.user, upload=upload)
        except AttachmentError as error:
            return failure(str(error), status=400)
        except CaseError as error:
            return failure(str(error), status=error.status)
        return success("Evidence attached", case_detail(self._case(request, case_id)), status=201)


@extend_schema(tags=["cases"])
class CaseAttachmentFile(CaseObjectMixin, APIView):
    @extend_schema(
        summary="Download an evidence file", responses={(200, "application/octet-stream"): OpenApiTypes.BINARY}
    )
    def get(self, request, case_id, attachment_id):
        attachment = CaseAttachment.objects.filter(
            case__organization=request.organization, case_id=case_id, pk=attachment_id
        ).first()
        if attachment is None or not file_exists(attachment.stored_path):
            return failure("File not found.", status=404)
        return attachment_response(attachment.stored_path, attachment.original_name, attachment.content_type)
