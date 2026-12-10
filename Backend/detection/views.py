from uuid import UUID

from django.db.models import Q
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from accounts.permissions import Capability, HasCapability
from accounts.responses import failure, success
from audits.models import AuditEngagement
from common.pagination import StandardPagination
from common.schema import ApiError
from datasets.models import DatasetVersion
from monitoring.tasks import dispatch_run
from organizations.models import Department
from organizations.scope import InOrganization

from .dashboard import build_dashboard
from .models import AuditRun, DetectionRule, Finding, Severity
from .registry import sync_rules
from .review import ReviewError, decide
from .serializers import (
    FindingDecisionSerializer,
    FindingReviewSerializer,
    FindingRowSerializer,
    RunSerializer,
    StartRunSerializer,
    finding_detail,
    rule_payload,
    run_detail,
)
from .services import RunError, create_run, latest_loaded_version, review_finding

FINDING_ORDERING = {
    "riskScore": "risk_score",
    "amount": "amount",
    "exposure": "exposure",
    "occurredOn": "occurred_on",
    "createdAt": "created_at",
}


def _uuid(params, name):
    value = params.get(name)
    if not value:
        return None
    try:
        return UUID(str(value))
    except ValueError:
        raise ValidationError({name: "Must be a valid UUID."}) from None


class RunAccess:
    permission_classes = [IsAuthenticated, HasCapability(Capability.RUN_AUDIT), InOrganization]


class FindingAccess:
    permission_classes = [IsAuthenticated, HasCapability(Capability.INVESTIGATE), InOrganization]


@extend_schema(tags=["runs"])
class EngagementRuns(RunAccess, APIView):
    def _engagement(self, request, engagement_id):
        return AuditEngagement.objects.filter(organization=request.organization, pk=engagement_id).first()

    @extend_schema(summary="Run history for an engagement", responses={200: OpenApiTypes.OBJECT, 404: ApiError})
    def get(self, request, engagement_id):
        engagement = self._engagement(request, engagement_id)
        if engagement is None:
            return failure("Engagement not found.", status=404)
        runs = AuditRun.objects.filter(engagement=engagement).select_related("dataset_version__dataset", "started_by")
        return success("Runs", [RunSerializer(run).data for run in runs.order_by("-number")[:50]])

    @extend_schema(
        summary="Start a persisted audit run (201 when it ran inline, 202 when queued on Celery; poll /runs/{id})",
        request=StartRunSerializer,
        responses={201: OpenApiTypes.OBJECT, 202: OpenApiTypes.OBJECT, 400: ApiError, 404: ApiError, 409: ApiError},
    )
    def post(self, request, engagement_id):
        engagement = self._engagement(request, engagement_id)
        if engagement is None:
            return failure("Engagement not found.", status=404)
        body = StartRunSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        requested = body.validated_data.get("datasetVersionId")
        if requested:
            version = (
                DatasetVersion.objects.filter(dataset__organization=request.organization, pk=requested)
                .select_related("dataset")
                .first()
            )
        else:
            version = latest_loaded_version(request.organization)
        if version is None:
            return failure("Load a validated dataset before running an audit.", status=409)
        try:
            run = create_run(engagement=engagement, dataset_version=version, actor=request.user)
        except RunError as error:
            return failure(str(error), status=409)
        if dispatch_run(run):
            return success("Run queued", run_detail(AuditRun.objects.get(pk=run.pk)), status=202)
        return success("Run finished", run_detail(AuditRun.objects.get(pk=run.pk)), status=201)


@extend_schema(tags=["runs"])
class RunDetail(RunAccess, APIView):
    @extend_schema(summary="Run status and rule executions (poll while running)", responses=OpenApiTypes.OBJECT)
    def get(self, request, run_id):
        run = (
            AuditRun.objects.filter(organization=request.organization, pk=run_id)
            .select_related("dataset_version__dataset", "started_by", "engagement")
            .first()
        )
        if run is None:
            return failure("Run not found.", status=404)
        return success("Run", run_detail(run))


@extend_schema(tags=["rules"])
class RuleList(RunAccess, APIView):
    @extend_schema(summary="Current version of every detection rule", responses=OpenApiTypes.OBJECT)
    def get(self, request):
        rules = sync_rules(organization=request.organization)
        return success("Rules", [rule_payload(rule) for rule in rules.values()])


def _findings(request):
    return Finding.objects.filter(organization=request.organization).select_related(
        "rule", "department", "vendor", "engagement"
    )


@extend_schema(tags=["findings"])
class FindingList(FindingAccess, generics.ListAPIView):
    serializer_class = FindingRowSerializer
    pagination_class = StandardPagination

    def get_queryset(self):
        params = self.request.query_params
        queryset = _findings(self.request)
        for name, field in (
            ("engagement", "engagement_id"),
            ("department", "department_id"),
            ("datasetVersion", "dataset_version_id"),
            ("run", "last_run_id"),
        ):
            value = _uuid(params, name)
            if value:
                queryset = queryset.filter(**{field: value})
        rule = params.get("rule", "").strip()[:16]
        if rule:
            queryset = queryset.filter(rule_code=rule)
        control = params.get("control", "").strip()[:20]
        if control:
            queryset = queryset.filter(rule__control_id=control)
        severity = params.get("severity", "")
        if severity:
            if severity not in Severity.values:
                raise ValidationError({"severity": "Unknown severity."})
            queryset = queryset.filter(severity=severity)
        status = params.get("status", "")
        if status:
            if status not in Finding.Status.values:
                raise ValidationError({"status": "Unknown status."})
            queryset = queryset.filter(status=status)
        search = params.get("search", "").strip()[:100]
        if search:
            queryset = queryset.filter(
                Q(title__icontains=search) | Q(vendor__name__icontains=search) | Q(evidence__entity_code=search)
            ).distinct()
        ordering = params.get("ordering", "")
        key = ordering.removeprefix("-")
        if key in FINDING_ORDERING:
            order = f"{'-' if ordering.startswith('-') else ''}{FINDING_ORDERING[key]}"
        else:
            order = "-risk_score"
        return queryset.order_by(order, "-created_at", "id")

    @extend_schema(
        summary="List findings",
        parameters=[
            OpenApiParameter("engagement", OpenApiTypes.UUID),
            OpenApiParameter("run", OpenApiTypes.UUID),
            OpenApiParameter("datasetVersion", OpenApiTypes.UUID),
            OpenApiParameter("department", OpenApiTypes.UUID),
            OpenApiParameter("rule", OpenApiTypes.STR),
            OpenApiParameter("control", OpenApiTypes.STR),
            OpenApiParameter("severity", OpenApiTypes.STR, enum=Severity.values),
            OpenApiParameter("status", OpenApiTypes.STR, enum=Finding.Status.values),
            OpenApiParameter("search", OpenApiTypes.STR),
            OpenApiParameter(
                "ordering", OpenApiTypes.STR, enum=[*FINDING_ORDERING, *(f"-{k}" for k in FINDING_ORDERING)]
            ),
        ],
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)


@extend_schema(tags=["findings"])
class FindingFilters(FindingAccess, APIView):
    @extend_schema(summary="Filter options for findings", responses=OpenApiTypes.OBJECT)
    def get(self, request):
        findings = Finding.objects.filter(organization=request.organization)
        rules = DetectionRule.objects.filter(code__in=findings.values("rule_code")).order_by("code", "-version")
        seen, rule_options = set(), []
        for rule in rules:
            if rule.code not in seen:
                seen.add(rule.code)
                rule_options.append({"code": rule.code, "name": rule.name})
        return success(
            "Finding filters",
            {
                "rules": rule_options,
                "departments": [
                    {"id": str(d.pk), "code": d.code, "name": d.name}
                    for d in Department.objects.filter(pk__in=findings.values("department_id")).order_by("name")
                ],
                "engagements": [
                    {"id": str(e.pk), "name": e.name}
                    for e in AuditEngagement.objects.filter(pk__in=findings.values("engagement_id")).order_by("name")
                ],
                "severities": Severity.values,
                "statuses": [{"value": v, "label": label} for v, label in Finding.Status.choices],
            },
        )


@extend_schema(tags=["findings"])
class FindingDetail(FindingAccess, APIView):
    def _finding(self, request, finding_id):
        return (
            _findings(request)
            .select_related("reviewed_by", "dataset_version__dataset", "first_run", "last_run")
            .filter(pk=finding_id)
            .first()
        )

    @extend_schema(summary="A finding with its evidence, rule and thresholds", responses=OpenApiTypes.OBJECT)
    def get(self, request, finding_id):
        finding = self._finding(request, finding_id)
        if finding is None:
            return failure("Finding not found.", status=404)
        return success("Finding", finding_detail(finding, request.user))

    @extend_schema(
        summary="Record review progress on a finding",
        request=FindingReviewSerializer,
        responses={200: OpenApiTypes.OBJECT, 400: ApiError, 404: ApiError, 409: ApiError},
    )
    def patch(self, request, finding_id):
        finding = self._finding(request, finding_id)
        if finding is None:
            return failure("Finding not found.", status=404)
        body = FindingReviewSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        try:
            review_finding(
                finding=finding,
                actor=request.user,
                status=body.validated_data.get("status"),
                note=body.validated_data["reviewNote"].strip() if "reviewNote" in body.validated_data else None,
            )
        except RunError as error:
            return failure(str(error), status=409)
        return success("Finding updated", finding_detail(self._finding(request, finding_id), request.user))


@extend_schema(tags=["findings"])
class FindingDecisionView(FindingAccess, APIView):
    @extend_schema(
        summary="Submit a finding for approval, or approve or return it (Risk Manager)",
        request=FindingDecisionSerializer,
        responses={200: OpenApiTypes.OBJECT, 400: ApiError, 403: ApiError, 404: ApiError, 409: ApiError},
    )
    def post(self, request, finding_id):
        finding = _findings(request).filter(pk=finding_id).first()
        if finding is None:
            return failure("Finding not found.", status=404)
        body = FindingDecisionSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        data = body.validated_data
        try:
            decide(
                finding=finding,
                actor=request.user,
                action=data["action"],
                comment=data.get("comment", ""),
                outcome=data.get("outcome"),
            )
        except ReviewError as error:
            return failure(str(error), status=error.status)
        detail = (
            _findings(request)
            .select_related("reviewed_by", "dataset_version__dataset", "first_run", "last_run")
            .get(pk=finding_id)
        )
        messages = {"submit": "Submitted for approval", "approve": "Finding approved", "return": "Finding returned"}
        return success(messages[data["action"]], finding_detail(detail, request.user))


@extend_schema(tags=["dashboard"])
class Dashboard(FindingAccess, APIView):
    @extend_schema(
        summary="Audited volume, flagged volume, deduplicated exposure, trends and risk by department",
        parameters=[OpenApiParameter("datasetVersion", OpenApiTypes.UUID)],
        responses=OpenApiTypes.OBJECT,
    )
    def get(self, request):
        requested = _uuid(request.query_params, "datasetVersion")
        loaded = DatasetVersion.objects.filter(
            dataset__organization=request.organization, status=DatasetVersion.Status.LOADED
        ).select_related("dataset")
        version = loaded.filter(pk=requested).first() if requested else loaded.order_by("-loaded_at").first()
        if version is None:
            return success("Dashboard", {"datasetVersion": None})
        return success("Dashboard", build_dashboard(request.organization, version))
