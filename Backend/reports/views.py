from django.http import FileResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from accounts.permissions import SCOPED_REPORT_ROLES, Capability, HasCapability, has_capability
from accounts.responses import failure, success
from audits.models import AuditEngagement
from common.schema import ApiError
from organizations.scope import InOrganization

from .models import GeneratedReport, ReportJob
from .services import ReportError, generate_report, latest_completed_run, report_path
from .tasks import queue_report


class GenerateReportSerializer(serializers.Serializer):
    engagementId = serializers.UUIDField()
    format = serializers.ChoiceField(choices=GeneratedReport.Format.choices, default=GeneratedReport.Format.PDF)


REPORT_TYPES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


def _person(user):
    if user is None:
        return None
    return {"id": user.pk, "name": f"{user.first_name} {user.last_name}".strip() or user.email}


def report_payload(report: GeneratedReport) -> dict:
    return {
        "id": str(report.pk),
        "title": report.title,
        "version": report.version,
        "format": report.format,
        "engagement": {"id": str(report.engagement_id), "name": report.engagement.name},
        "run": {"id": str(report.run_id), "number": report.run.number},
        "sizeBytes": report.size_bytes,
        "pageCount": report.page_count,
        "generationMs": report.generation_ms,
        "sha256": report.sha256,
        "summary": report.summary,
        "createdBy": _person(report.created_by),
        "createdAt": report.created_at.isoformat(),
    }


def job_payload(job: ReportJob) -> dict:
    return {
        "jobId": str(job.pk),
        "status": job.status,
        "format": job.format,
        "engagementId": str(job.engagement_id),
        "reportId": str(job.report_id) if job.report_id else None,
        "error": job.error or None,
        "createdAt": job.created_at.isoformat(),
        "finishedAt": job.finished_at.isoformat() if job.finished_at else None,
    }


def visible_reports(request):
    reports = GeneratedReport.objects.filter(organization=request.organization).select_related(
        "engagement", "run", "created_by"
    )
    if request.user.role in SCOPED_REPORT_ROLES:
        # Business Owners only see reports for their own remediation assignments, which do not exist yet.
        return reports.none()
    return reports


class ReportAccess:
    permission_classes = [IsAuthenticated, HasCapability(Capability.VIEW_REPORTS), InOrganization]


@extend_schema(tags=["reports"])
class ReportListCreate(ReportAccess, APIView):
    @extend_schema(
        summary="Generated reports in your scope, newest first",
        operation_id="reports_list",
        parameters=[OpenApiParameter("engagement", OpenApiTypes.UUID)],
        responses=OpenApiTypes.OBJECT,
    )
    def get(self, request):
        reports = visible_reports(request)
        engagement = request.query_params.get("engagement")
        if engagement:
            try:
                reports = reports.filter(engagement_id=serializers.UUIDField().to_internal_value(engagement))
            except serializers.ValidationError:
                return failure("engagement must be a valid UUID.", status=400)
        return success(
            "Reports",
            {
                "reports": [report_payload(item) for item in reports[:100]],
                "scoped": request.user.role in SCOPED_REPORT_ROLES,
            },
        )

    @extend_schema(
        summary=(
            "Generate a PDF, DOCX or XLSX for an engagement's latest completed run "
            "(201 when built inline, 202 when queued on Celery; poll /reports/jobs/{jobId})"
        ),
        request=GenerateReportSerializer,
        responses={
            201: OpenApiTypes.OBJECT, 202: OpenApiTypes.OBJECT, 400: ApiError, 403: ApiError, 404: ApiError,
            409: ApiError,
        },
    )
    def post(self, request):
        if not has_capability(request.user, Capability.RUN_AUDIT):
            return failure("Insufficient permissions", status=403)
        body = GenerateReportSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        engagement = AuditEngagement.objects.filter(
            organization=request.organization, pk=body.validated_data["engagementId"]
        ).first()
        if engagement is None:
            return failure("Engagement not found.", status=404)
        if latest_completed_run(engagement) is None:
            return failure("Run detection on this engagement before generating a report.", status=409)
        job = queue_report(engagement=engagement, actor=request.user, format=body.validated_data["format"])
        if job is not None:
            return success("Report queued", job_payload(job), status=202)
        try:
            report = generate_report(engagement=engagement, actor=request.user, format=body.validated_data["format"])
        except ReportError as error:
            return failure(str(error), status=409)
        report = visible_reports(request).get(pk=report.pk)
        return success("Report generated", report_payload(report), status=201)


@extend_schema(tags=["reports"])
class ReportJobDetail(ReportAccess, APIView):
    @extend_schema(summary="Status of a queued report (poll until completed or failed)", responses=OpenApiTypes.OBJECT)
    def get(self, request, job_id):
        job = ReportJob.objects.filter(organization=request.organization, pk=job_id, requested_by=request.user).first()
        if job is None:
            return failure("Report job not found.", status=404)
        return success("Report job", job_payload(job))


@extend_schema(tags=["reports"])
class ReportDetail(ReportAccess, APIView):
    @extend_schema(summary="Report metadata", responses={200: OpenApiTypes.OBJECT, 404: ApiError})
    def get(self, request, report_id):
        report = visible_reports(request).filter(pk=report_id).first()
        if report is None:
            return failure("Report not found.", status=404)
        return success("Report", report_payload(report))


@extend_schema(tags=["reports"])
class ReportFile(ReportAccess, APIView):
    @extend_schema(
        summary="Download the stored report (inline=1 to preview a PDF in the browser)",
        parameters=[OpenApiParameter("inline", OpenApiTypes.BOOL)],
        responses={
            **{(200, content_type): OpenApiTypes.BINARY for content_type in REPORT_TYPES.values()},
            404: ApiError,
        },
    )
    def get(self, request, report_id):
        report = visible_reports(request).filter(pk=report_id).first()
        if report is None:
            return failure("Report not found.", status=404)
        path = report_path(report)
        if not path.is_file():
            return failure("The report file is missing.", status=404)
        inline = report.format == GeneratedReport.Format.PDF and request.query_params.get("inline") in ("1", "true")
        filename = f"{report.engagement.name[:80]} report v{report.version}.{report.format}".replace('"', "")
        response = FileResponse(
            path.open("rb"), content_type=REPORT_TYPES[report.format], as_attachment=not inline, filename=filename
        )
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
        return response
