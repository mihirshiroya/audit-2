from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from accounts.models import User
from accounts.permissions import ROLE_CAPABILITIES, Capability
from organizations.models import Department

from .models import AuditEngagement, AuditEvent
from .services import allowed_transitions

AUDITOR_ROLES = [role for role, granted in ROLE_CAPABILITIES.items() if Capability.RUN_AUDIT in granted]


class DepartmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Department
        fields = ["id", "code", "name"]


class PersonSerializer(serializers.ModelSerializer):
    firstName = serializers.CharField(source="first_name")
    lastName = serializers.CharField(source="last_name")

    class Meta:
        model = User
        fields = ["id", "email", "firstName", "lastName", "role"]


@extend_schema_field(serializers.ListField(child=serializers.ChoiceField(choices=AuditEngagement.Status.choices)))
class AllowedTransitionsField(serializers.Field):
    def __init__(self, **kwargs):
        super().__init__(source="status", read_only=True, **kwargs)

    def to_representation(self, value):
        return allowed_transitions(value)


class EngagementSerializer(serializers.ModelSerializer):
    department = DepartmentSerializer()
    periodStart = serializers.DateField(source="period_start")
    periodEnd = serializers.DateField(source="period_end")
    auditors = PersonSerializer(many=True)
    policyVersions = serializers.ListField(source="policy_versions", child=serializers.CharField())
    allowedTransitions = AllowedTransitionsField()
    createdBy = PersonSerializer(source="created_by", allow_null=True)
    createdAt = serializers.DateTimeField(source="created_at")
    updatedAt = serializers.DateTimeField(source="updated_at")

    class Meta:
        model = AuditEngagement
        fields = [
            "id",
            "name",
            "department",
            "process",
            "periodStart",
            "periodEnd",
            "objectives",
            "auditors",
            "policyVersions",
            "status",
            "allowedTransitions",
            "createdBy",
            "createdAt",
            "updatedAt",
        ]
        read_only_fields = fields


class EngagementWriteSerializer(serializers.Serializer):
    """Allowlist of writable engagement fields. Status only changes through the transition endpoint."""

    name = serializers.CharField(max_length=200)
    departmentId = serializers.UUIDField()
    process = serializers.CharField(max_length=120)
    periodStart = serializers.DateField()
    periodEnd = serializers.DateField()
    objectives = serializers.CharField(max_length=4000, allow_blank=True, required=False, default="")
    auditorIds = serializers.ListField(
        child=serializers.CharField(max_length=64), max_length=20, required=False, default=list
    )
    policyVersions = serializers.ListField(
        child=serializers.CharField(max_length=120), max_length=20, required=False, default=list
    )

    def validate(self, attrs):
        unknown = set(self.initial_data) - set(self.fields)
        if unknown:
            raise serializers.ValidationError({field: "This field cannot be set." for field in sorted(unknown)})

        organization = self.context["organization"]
        engagement = self.instance
        result = {}

        if "departmentId" in attrs:
            department = Department.objects.filter(organization=organization, pk=attrs["departmentId"]).first()
            if not department:
                raise serializers.ValidationError({"departmentId": "Choose a department in your organization."})
            result["department"] = department

        start = attrs.get("periodStart", engagement.period_start if engagement else None)
        end = attrs.get("periodEnd", engagement.period_end if engagement else None)
        if start and end and end < start:
            raise serializers.ValidationError({"periodEnd": "The period must end on or after its start date."})

        if "auditorIds" in attrs:
            ids = list(dict.fromkeys(attrs["auditorIds"]))
            auditors = list(
                User.objects.filter(
                    pk__in=ids, is_active=True, role__in=AUDITOR_ROLES, membership__organization=organization
                )
            )
            if len(auditors) != len(ids):
                message = "Every auditor must be an active Admin, Auditor or Risk Manager in your organization."
                raise serializers.ValidationError({"auditorIds": message})
            result["auditors"] = auditors

        if "policyVersions" in attrs:
            labels = [label.strip() for label in attrs["policyVersions"] if label.strip()]
            result["policy_versions"] = list(dict.fromkeys(labels))

        renames = {"name": "name", "process": "process", "periodStart": "period_start", "periodEnd": "period_end"}
        for source, target in renames.items():
            if source in attrs:
                result[target] = attrs[source].strip() if isinstance(attrs[source], str) else attrs[source]
        if "objectives" in attrs:
            result["objectives"] = attrs["objectives"].strip()

        for field in ("name", "process"):
            if field in result and not result[field]:
                raise serializers.ValidationError({field: "This field may not be blank."})
        return result


class TransitionSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=AuditEngagement.Status.choices)
    comment = serializers.CharField(max_length=1000, allow_blank=True, required=False, default="")


class ActorSnapshotSerializer(serializers.Serializer):
    id = serializers.CharField(source="actor_id")
    email = serializers.CharField(source="actor_email")
    name = serializers.CharField(source="actor_name")


class AuditEventSerializer(serializers.ModelSerializer):
    actor = ActorSnapshotSerializer(source="*", read_only=True)
    entityType = serializers.CharField(source="entity_type")
    entityId = serializers.CharField(source="entity_id")
    entityLabel = serializers.CharField(source="entity_label")
    createdAt = serializers.DateTimeField(source="created_at")

    class Meta:
        model = AuditEvent
        fields = [
            "id",
            "actor",
            "action",
            "entityType",
            "entityId",
            "entityLabel",
            "before",
            "after",
            "metadata",
            "createdAt",
        ]
        read_only_fields = fields
