from rest_framework import serializers

from ml.services import score_for_finding

from .models import AuditRun, DetectionRule, Finding
from .review import available_actions, decision_payload


def _ref(obj, **fields):
    if obj is None:
        return None
    return {"id": str(obj.pk), **{key: getattr(obj, attr) for key, attr in fields.items()}}


def _person(user):
    if user is None:
        return None
    return {"id": str(user.pk), "name": f"{user.first_name} {user.last_name}".strip() or user.email}


def rule_payload(rule: DetectionRule) -> dict:
    return {
        "id": str(rule.pk),
        "code": rule.code,
        "version": rule.version,
        "name": rule.name,
        "category": rule.category,
        "description": rule.description,
        "severity": rule.severity,
        "enabled": rule.enabled,
        "thresholds": rule.thresholds,
        "conditions": rule.conditions,
        "policyClause": rule.policy_clause,
        "controlId": rule.control_id,
        "requiresHumanReview": rule.requires_human_review,
    }


class RunSerializer(serializers.Serializer):
    def to_representation(self, run: AuditRun):
        return {
            "id": str(run.pk),
            "number": run.number,
            "engagementId": str(run.engagement_id),
            "status": run.status,
            "progress": run.progress,
            "datasetVersion": {"id": str(run.dataset_version_id), "label": str(run.dataset_version)},
            "ruleVersions": run.rule_versions,
            "modelVersion": run.model_version,
            "summary": run.summary,
            "error": run.error,
            "startedBy": _person(run.started_by),
            "createdAt": run.created_at.isoformat(),
            "startedAt": run.started_at.isoformat() if run.started_at else None,
            "finishedAt": run.finished_at.isoformat() if run.finished_at else None,
        }


def run_detail(run: AuditRun) -> dict:
    body = RunSerializer(run).data
    body["executions"] = [
        {
            "rule": execution.rule.code,
            "ruleVersion": execution.rule.version,
            "name": execution.rule.name,
            "status": execution.status,
            "hits": execution.hits,
            "newFindings": execution.new_findings,
            "durationMs": execution.duration_ms,
            "error": execution.error,
        }
        for execution in run.executions.select_related("rule").order_by("rule__code")
    ]
    return body


class FindingRowSerializer(serializers.Serializer):
    def to_representation(self, finding: Finding):
        return {
            "id": str(finding.pk),
            "rule": {"code": finding.rule_code, "version": finding.rule.version, "name": finding.rule.name},
            "title": finding.title,
            "severity": finding.severity,
            "riskScore": finding.risk_score,
            "status": finding.status,
            "requiresHumanReview": finding.requires_human_review,
            "amount": str(finding.amount),
            "exposure": str(finding.exposure),
            "occurredOn": finding.occurred_on.isoformat() if finding.occurred_on else None,
            "department": _ref(finding.department, code="code", name="name"),
            "vendor": _ref(finding.vendor, code="code", name="name"),
            "engagement": _ref(finding.engagement, name="name"),
            "createdAt": finding.created_at.isoformat(),
            "updatedAt": finding.updated_at.isoformat(),
        }


def finding_detail(finding: Finding, user=None) -> dict:
    body = FindingRowSerializer(finding).data
    body.update(
        {
            "decisions": [decision_payload(item) for item in finding.decisions.order_by("created_at")],
            "availableActions": available_actions(finding, user) if user is not None else [],
            "summary": finding.summary,
            "rule": rule_payload(finding.rule),
            "thresholds": finding.thresholds,
            "fingerprint": finding.fingerprint,
            "reviewNote": finding.review_note,
            "reviewedBy": _person(finding.reviewed_by),
            "reviewedAt": finding.reviewed_at.isoformat() if finding.reviewed_at else None,
            "datasetVersion": {"id": str(finding.dataset_version_id), "label": str(finding.dataset_version)},
            "firstRun": {"id": str(finding.first_run_id), "number": finding.first_run.number},
            "lastRun": {"id": str(finding.last_run_id), "number": finding.last_run.number},
            "primaryTransactionId": str(finding.primary_transaction_id) if finding.primary_transaction_id else None,
            "mlScore": score_for_finding(finding),
            "evidence": [
                {
                    "id": str(item.pk),
                    "role": item.role,
                    "entityType": item.entity_type,
                    "entityCode": item.entity_code,
                    "transactionId": str(item.transaction_id) if item.transaction_id else None,
                    "label": item.label,
                    "amount": str(item.amount) if item.amount is not None else None,
                    "exposure": str(item.exposure),
                    "data": item.data,
                }
                for item in finding.evidence.order_by("position")
            ],
        }
    )
    return body


class StartRunSerializer(serializers.Serializer):
    datasetVersionId = serializers.UUIDField(required=False)


class FindingDecisionSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=["submit", "approve", "return"])
    outcome = serializers.ChoiceField(
        choices=[Finding.Status.CONFIRMED_EXCEPTION, Finding.Status.FALSE_POSITIVE, Finding.Status.ESCALATED],
        required=False,
    )
    comment = serializers.CharField(max_length=4000, allow_blank=True, required=False, default="")

    def validate(self, attrs):
        unknown = set(self.initial_data) - set(self.fields)
        if unknown:
            raise serializers.ValidationError({field: "This field cannot be set." for field in sorted(unknown)})
        if attrs["action"] != "submit" and "outcome" in attrs:
            raise serializers.ValidationError({"outcome": "Only a submission proposes an outcome."})
        return attrs


class FindingReviewSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=[Finding.Status.OPEN, Finding.Status.UNDER_REVIEW], required=False)
    reviewNote = serializers.CharField(max_length=4000, allow_blank=True, required=False)

    def validate(self, attrs):
        unknown = set(self.initial_data) - set(self.fields)
        if unknown:
            raise serializers.ValidationError({field: "This field cannot be set." for field in sorted(unknown)})
        if not attrs:
            raise serializers.ValidationError("Send a status or a review note.")
        return attrs
