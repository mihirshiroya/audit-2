"""Load the YAML rule definitions and keep the versioned DetectionRule table in step with them."""

import hashlib
import json
from pathlib import Path

import yaml
from django.db import connection, transaction
from django.db.models import Max

from audits.events import record_event

from .models import DetectionRule, Severity

RULES_DIR = Path(__file__).resolve().parent / "rules"
REQUIRED = ("id", "name", "category", "severity", "policy_clause", "control_id", "requires_human_review")


class RuleDefinitionError(Exception):
    pass


class StaleRuleVersion(Exception):
    pass


def load_definitions(directory: Path = RULES_DIR) -> list[dict]:
    definitions = []
    for path in sorted(directory.glob("R-*.yaml")):
        raw = path.read_bytes()
        data = yaml.safe_load(raw) or {}
        missing = [key for key in REQUIRED if key not in data]
        if missing:
            raise RuleDefinitionError(f"{path.name} is missing {', '.join(missing)}")
        if data["severity"] not in Severity.values:
            raise RuleDefinitionError(f"{path.name} has an unknown severity {data['severity']!r}")
        if data["id"] != path.stem:
            raise RuleDefinitionError(f"{path.name} declares id {data['id']!r}")
        data.setdefault("enabled", True)
        data.setdefault("thresholds", {})
        data.setdefault("conditions", [])
        data.setdefault("description", "")
        data["policy_clause"] = str(data["policy_clause"])
        canonical = json.dumps(data, sort_keys=True, default=str).encode()
        data["_sha256"] = hashlib.sha256(canonical).hexdigest()
        definitions.append(data)
    return definitions


@transaction.atomic
def sync_rules(directory: Path = RULES_DIR, *, organization=None) -> dict[str, DetectionRule]:
    """Return the current version of every defined rule, creating a new version when a definition changed."""
    # Baselines and tenant versions share a version sequence for each rule code.
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(426030, 1)")
    current = {}
    for data in load_definitions(directory):
        versions = DetectionRule.objects.filter(code=data["id"])
        latest = versions.filter(organization=None).first()
        if latest and latest.source_sha256 == data["_sha256"]:
            current[data["id"]] = latest
            continue
        current[data["id"]] = DetectionRule.objects.create(
            code=data["id"],
            version=(versions.aggregate(top=Max("version"))["top"] or 0) + 1,
            name=data["name"],
            category=data["category"],
            description=str(data["description"]).strip(),
            severity=data["severity"],
            enabled=bool(data["enabled"]),
            thresholds=data["thresholds"],
            conditions=data["conditions"],
            policy_clause=data["policy_clause"],
            control_id=data["control_id"],
            requires_human_review=bool(data["requires_human_review"]),
            source_sha256=data["_sha256"],
        )
    if organization is not None:
        overrides = (
            DetectionRule.objects.filter(organization=organization, code__in=current)
            .order_by("code", "-version")
            .distinct("code")
        )
        for rule in overrides:
            if rule.source_sha256 == current[rule.code].source_sha256:
                current[rule.code] = rule
    return current


@transaction.atomic
def configure_rule(*, organization, actor, code, version, enabled, thresholds):
    rule = sync_rules(organization=organization).get(code)
    if rule is None:
        return None
    if rule.version != version:
        raise StaleRuleVersion("The rule changed. Reload the current version before editing.")
    if rule.enabled == enabled and rule.thresholds == thresholds:
        return rule
    version = DetectionRule.objects.filter(code=code).aggregate(top=Max("version"))["top"] + 1
    updated = DetectionRule.objects.create(
        organization=organization,
        code=code,
        version=version,
        name=rule.name,
        category=rule.category,
        description=rule.description,
        severity=rule.severity,
        enabled=enabled,
        thresholds=thresholds,
        conditions=rule.conditions,
        policy_clause=rule.policy_clause,
        control_id=rule.control_id,
        requires_human_review=rule.requires_human_review,
        source_sha256=rule.source_sha256,
    )
    record_event(
        organization=organization,
        actor=actor,
        action="rule.configured",
        entity_type="detection_rule",
        entity_id=updated.pk,
        entity_label=f"{code} {rule.name}",
        before={"version": rule.version, "enabled": rule.enabled, "thresholds": rule.thresholds},
        after={"version": updated.version, "enabled": enabled, "thresholds": thresholds},
    )
    return updated
