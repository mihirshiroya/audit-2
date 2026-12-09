from django.conf import settings
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from accounts.permissions import Capability, HasCapability
from accounts.responses import failure, success
from common.schema import ApiError
from detection.models import Finding
from organizations.scope import InOrganization
from policies.retrieval import clauses_for_finding
from policies.views import clause_payload

from .evaluation import corpus_digest, evaluate_retrieval
from .models import AIStatus, LLMLog, PolicyAssessment, PolicyEvaluation
from .provider import ai_enabled
from .services import draft_assessment


def _person(user):
    if user is None:
        return None
    return {"id": user.pk, "name": f"{user.first_name} {user.last_name}".strip() or user.email}


def _version(version):
    if version is None:
        return None
    return {
        "id": str(version.pk),
        "policyId": str(version.policy_id),
        "policyTitle": version.policy.title,
        "label": version.label,
        "effectiveFrom": version.effective_from.isoformat(),
        "effectiveTo": version.effective_to.isoformat() if version.effective_to else None,
    }


def assessment_payload(assessment: PolicyAssessment) -> dict:
    return {
        "id": str(assessment.pk),
        "aiStatus": assessment.ai_status,
        "verdict": assessment.verdict or None,
        "clauseCode": assessment.clause_code or None,
        "clause": clause_payload(assessment.clause) if assessment.clause else None,
        "policyVersion": _version(assessment.policy_version),
        "quote": assessment.quote or None,
        "quoteVerified": assessment.quote_verified,
        "confidence": assessment.confidence,
        "reasoning": assessment.reasoning,
        "reviewReasons": assessment.review_reasons,
        "message": assessment.message,
        "model": assessment.model,
        "attempts": assessment.attempts,
        "latencyMs": assessment.latency_ms,
        "createdBy": _person(assessment.created_by),
        "createdAt": assessment.created_at.isoformat(),
    }


def configured_status() -> dict:
    return {"status": AIStatus.OK if ai_enabled() else AIStatus.DISABLED, "model": settings.GEMINI_MODEL}


class AIAccess:
    permission_classes = [IsAuthenticated, HasCapability(Capability.INVESTIGATE), InOrganization]


@extend_schema(tags=["ai"])
class AIStatusView(AIAccess, APIView):
    @extend_schema(summary="Whether Gemini drafts are configured", responses=OpenApiTypes.OBJECT)
    def get(self, request):
        return success("AI status", configured_status())


@extend_schema(tags=["ai"])
class AIEvaluation(AIAccess, APIView):
    @extend_schema(summary="Policy retrieval metrics on the fictional gold set", responses=OpenApiTypes.OBJECT)
    def get(self, request):
        latest = PolicyEvaluation.objects.filter(
            organization=request.organization, corpus_sha256=corpus_digest()
        ).first()
        return success(
            "Policy evaluation",
            {
                "retrieval": evaluate_retrieval(),
                "provider": configured_status(),
                "live": {**latest.metrics, "createdAt": latest.created_at.isoformat()} if latest else None,
            },
        )


@extend_schema(tags=["ai"])
class FindingAssessments(AIAccess, APIView):
    def _finding(self, request, finding_id):
        return (
            Finding.objects.filter(organization=request.organization, pk=finding_id)
            .select_related("organization", "rule", "vendor", "last_run")
            .first()
        )

    def _body(self, finding):
        assessments = (
            PolicyAssessment.objects.filter(finding=finding)
            .select_related("clause", "policy_version__policy", "created_by")
            .order_by("-created_at")[:20]
        )
        retrieved = clauses_for_finding(finding)
        return {
            "ai": {
                **configured_status(),
                "runBudget": settings.GEMINI_MAX_REQUESTS_PER_RUN,
                "runRequestsUsed": LLMLog.objects.filter(run=finding.last_run).count(),
            },
            "applicableClauses": [
                {**clause_payload(item.clause), "source": item.source, "policyVersion": _version(item.clause.version)}
                for item in retrieved
            ],
            "assessments": [assessment_payload(item) for item in assessments],
        }

    @extend_schema(
        summary="Policy assessment drafts for a finding, with the clauses that apply to it",
        responses={200: OpenApiTypes.OBJECT, 404: ApiError},
    )
    def get(self, request, finding_id):
        finding = self._finding(request, finding_id)
        if finding is None:
            return failure("Finding not found.", status=404)
        return success("Assessments", self._body(finding))

    @extend_schema(
        summary="Draft a grounded policy assessment with Gemini (a draft only; a human must review it)",
        request=None,
        responses={201: OpenApiTypes.OBJECT, 404: ApiError},
    )
    def post(self, request, finding_id):
        finding = self._finding(request, finding_id)
        if finding is None:
            return failure("Finding not found.", status=404)
        assessment = draft_assessment(finding, request.user)
        return success(assessment.message or "Draft recorded", self._body(finding), status=201)
