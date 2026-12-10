from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView

from accounts.permissions import Capability, HasCapability, has_capability
from accounts.responses import failure, success
from common.schema import ApiError
from detection.models import Finding
from organizations.scope import InOrganization

from .graph import graph_layout, run_assistant
from .models import AgentRun
from .tools import TOOLS

MAX_QUESTION_CHARS = 1000
MAX_RUNS = 30


class ChatSerializer(serializers.Serializer):
    message = serializers.CharField(max_length=MAX_QUESTION_CHARS, trim_whitespace=True)
    findingId = serializers.UUIDField(required=False, allow_null=True)


class AssistantThrottle(UserRateThrottle):
    scope = "assistant"
    rate = "20/min"


def _person(user):
    if user is None:
        return None
    return {"id": str(user.pk), "name": f"{user.first_name} {user.last_name}".strip() or user.email}


def run_payload(run: AgentRun) -> dict:
    return {
        "id": str(run.pk),
        "workflow": run.workflow,
        "question": run.question,
        "findingId": str(run.finding_id) if run.finding_id else None,
        "status": run.status,
        "aiStatus": run.ai_status,
        "model": run.model or None,
        "answer": run.answer,
        "citations": run.citations,
        "reviewReasons": run.review_reasons,
        "needsReview": bool(run.review_reasons) or run.status != AgentRun.Status.COMPLETED,
        "error": run.error or None,
        "latencyMs": run.latency_ms,
        "user": _person(run.user),
        "createdAt": run.created_at.isoformat(),
    }


class AssistantAccess:
    permission_classes = [IsAuthenticated, HasCapability(Capability.INVESTIGATE), InOrganization]


def visible_runs(request):
    """Your own runs; Admins can review every run in the organization."""
    runs = AgentRun.objects.filter(organization=request.organization).select_related("user")
    if not has_capability(request.user, Capability.MANAGE_USERS):
        runs = runs.filter(user=request.user)
    return runs


@extend_schema(tags=["assistant"])
class AssistantChat(AssistantAccess, APIView):
    throttle_classes = [AssistantThrottle]

    @extend_schema(
        summary="Ask the audit assistant. Answers cite organization data and policy clauses gathered read-only.",
        request=ChatSerializer,
        responses={201: OpenApiTypes.OBJECT, 400: ApiError, 404: ApiError},
    )
    def post(self, request):
        body = ChatSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        finding = None
        if body.validated_data.get("findingId"):
            finding = Finding.objects.filter(
                organization=request.organization, pk=body.validated_data["findingId"]
            ).first()
            if finding is None:
                return failure("Finding not found.", status=404)
        run = run_assistant(
            organization=request.organization,
            user=request.user,
            question=body.validated_data["message"],
            finding=finding,
        )
        return success("Answer", run_payload(run), status=201)


@extend_schema(tags=["assistant"])
class AgentRunList(AssistantAccess, APIView):
    @extend_schema(summary="Recent assistant runs (yours; every run for Admins)", responses=OpenApiTypes.OBJECT)
    def get(self, request):
        runs = visible_runs(request)[:MAX_RUNS]
        return success(
            "Assistant runs",
            {
                "runs": [run_payload(run) for run in runs],
                "tools": [{"name": tool.name, "description": tool.description} for tool in TOOLS.values()],
            },
        )


@extend_schema(tags=["assistant"])
class AgentRunTrace(AssistantAccess, APIView):
    @extend_schema(
        summary="The workflow graph and every recorded step of one assistant run",
        responses={200: OpenApiTypes.OBJECT, 404: ApiError},
    )
    def get(self, request, run_id):
        run = visible_runs(request).filter(pk=run_id).first()
        if run is None:
            return failure("Run not found.", status=404)
        steps = list(run.steps.all())
        layout = graph_layout()
        visits = {}
        for step in steps:
            node = step.node if step.node != "tool" else ("retrieve" if step.tool == "search_policy_clauses" else "gather")
            entry = visits.setdefault(node, {"visits": 0, "status": "completed", "durationMs": 0})
            if step.node != "tool":
                entry["visits"] += 1
                entry["durationMs"] += step.duration_ms
            if step.status == "failed":
                entry["status"] = "failed"
        for node in layout["nodes"]:
            node.update(visits.get(node["id"], {"visits": 0, "status": "skipped", "durationMs": 0}))
            if node["id"] in ("__start__", "__end__"):
                node["status"] = "completed" if steps else "skipped"
        return success(
            "Trace",
            {
                "run": run_payload(run),
                "graph": layout,
                "steps": [
                    {
                        "position": step.position,
                        "node": step.node,
                        "tool": step.tool or None,
                        "arguments": step.arguments,
                        "status": step.status,
                        "output": step.output,
                        "error": step.error or None,
                        "durationMs": step.duration_ms,
                        "startedAt": step.started_at.isoformat(),
                    }
                    for step in steps
                ],
            },
        )
