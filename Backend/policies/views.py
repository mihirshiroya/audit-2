from uuid import UUID

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from accounts.permissions import Capability, HasCapability
from accounts.responses import failure, success
from common.schema import ApiError
from organizations.scope import InOrganization

from .models import Policy, PolicyClause, PolicyVersion
from .retrieval import keyword_search
from .services import PolicyUploadError, create_policy_version, read_upload, source_type_for


def version_payload(version: PolicyVersion, clause_count: int | None = None) -> dict:
    return {
        "id": str(version.pk),
        "number": version.number,
        "label": version.label,
        "effectiveFrom": version.effective_from.isoformat(),
        "effectiveTo": version.effective_to.isoformat() if version.effective_to else None,
        "sourceName": version.source_name,
        "sourceType": version.source_type,
        "sizeBytes": version.size_bytes,
        "pageCount": version.page_count,
        "chunking": version.chunking,
        "clauseCount": clause_count if clause_count is not None else version.clauses.count(),
        "createdAt": version.created_at.isoformat(),
    }


def clause_payload(clause: PolicyClause) -> dict:
    return {
        "id": str(clause.pk),
        "clauseId": clause.clause_id,
        "title": clause.title,
        "section": clause.section,
        "page": clause.page,
        "text": clause.text,
    }


def policy_payload(policy: Policy) -> dict:
    versions = sorted(policy.versions.all(), key=lambda version: -version.number)
    return {
        "id": str(policy.pk),
        "title": policy.title,
        "createdAt": policy.created_at.isoformat(),
        "versions": [version_payload(version, len(version.clauses.all())) for version in versions],
    }


class PolicyUploadSerializer(serializers.Serializer):
    file = serializers.FileField()
    title = serializers.CharField(max_length=200, required=False, allow_blank=True)
    policyId = serializers.UUIDField(required=False)
    label = serializers.CharField(max_length=40, required=False, allow_blank=True)
    effectiveFrom = serializers.DateField()
    effectiveTo = serializers.DateField(required=False, allow_null=True)

    def validate(self, attrs):
        if not attrs.get("policyId") and not (attrs.get("title") or "").strip():
            raise serializers.ValidationError({"title": "Give the policy a title."})
        if attrs.get("effectiveTo") and attrs["effectiveTo"] < attrs["effectiveFrom"]:
            raise serializers.ValidationError({"effectiveTo": "Must be on or after the effective-from date."})
        return attrs


@extend_schema(tags=["policies"])
class PolicyListCreate(APIView):
    parser_classes = [MultiPartParser]

    def get_permissions(self):
        capability = Capability.UPLOAD_DATA if self.request.method == "POST" else Capability.INVESTIGATE
        return [IsAuthenticated(), HasCapability(capability)(), InOrganization()]

    @extend_schema(summary="List policies and their versions", responses=OpenApiTypes.OBJECT)
    def get(self, request):
        policies = Policy.objects.filter(organization=request.organization).prefetch_related("versions__clauses")
        return success("Policies", [policy_payload(policy) for policy in policies])

    @extend_schema(
        summary="Upload a TXT, PDF or DOCX policy as a new version",
        request={"multipart/form-data": PolicyUploadSerializer},
        responses={201: OpenApiTypes.OBJECT, 400: ApiError, 404: ApiError},
    )
    def post(self, request):
        body = PolicyUploadSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        data = body.validated_data
        policy = None
        if data.get("policyId"):
            policy = Policy.objects.filter(organization=request.organization, pk=data["policyId"]).first()
            if policy is None:
                return failure("Policy not found.", status=404)
        upload = data["file"]
        try:
            source_type = source_type_for(upload)
            version = create_policy_version(
                organization=request.organization,
                actor=request.user,
                title=policy.title if policy else data["title"].strip(),
                label=(data.get("label") or "").strip(),
                effective_from=data["effectiveFrom"],
                effective_to=data.get("effectiveTo"),
                source_name=upload.name or f"policy.{source_type}",
                source_type=source_type,
                raw=read_upload(upload),
                policy=policy,
            )
        except PolicyUploadError as error:
            return failure(str(error), status=400, errors={"file": str(error)})
        return success("Policy version uploaded", policy_payload(version.policy), status=201)


@extend_schema(tags=["policies"])
class PolicyClauses(APIView):
    permission_classes = [IsAuthenticated, HasCapability(Capability.INVESTIGATE), InOrganization]

    @extend_schema(
        summary="Clauses of a policy version (the newest version by default)",
        parameters=[OpenApiParameter("version", OpenApiTypes.UUID), OpenApiParameter("search", OpenApiTypes.STR)],
        responses={200: OpenApiTypes.OBJECT, 404: ApiError},
    )
    def get(self, request, policy_id):
        policy = Policy.objects.filter(organization=request.organization, pk=policy_id).first()
        if policy is None:
            return failure("Policy not found.", status=404)
        versions = policy.versions.order_by("-number")
        requested = request.query_params.get("version")
        if requested:
            try:
                version = versions.filter(pk=UUID(requested)).first()
            except ValueError:
                version = None
        else:
            version = versions.first()
        if version is None:
            return failure("Policy version not found.", status=404)
        clauses = list(version.clauses.order_by("position"))
        search = request.query_params.get("search", "").strip()[:200]
        if search:
            needle = search.lower()
            direct = [c for c in clauses if needle in c.clause_id.lower() or needle in c.text.lower()]
            ranked = [hit.clause for hit in keyword_search(clauses, search, exclude={c.pk for c in direct}, limit=20)]
            clauses = direct + ranked
        return success(
            "Policy clauses",
            {
                "policy": {"id": str(policy.pk), "title": policy.title},
                "version": version_payload(version),
                "clauses": [clause_payload(clause) for clause in clauses],
            },
        )
