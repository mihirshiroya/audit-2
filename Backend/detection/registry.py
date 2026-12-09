"""Load the YAML rule definitions and keep the versioned DetectionRule table in step with them."""

import hashlib
import json
from pathlib import Path

import yaml
from django.db import transaction

from .models import DetectionRule, Severity

RULES_DIR = Path(__file__).resolve().parent / "rules"
REQUIRED = ("id", "name", "category", "severity", "policy_clause", "control_id", "requires_human_review")


class RuleDefinitionError(Exception):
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
def sync_rules(directory: Path = RULES_DIR) -> dict[str, DetectionRule]:
    """Return the current version of every defined rule, creating a new version when a definition changed."""
    current = {}
    for data in load_definitions(directory):
        latest = DetectionRule.objects.select_for_update().filter(code=data["id"]).order_by("-version").first()
        if latest and latest.source_sha256 == data["_sha256"]:
            current[data["id"]] = latest
            continue
        current[data["id"]] = DetectionRule.objects.create(
            code=data["id"],
            version=(latest.version + 1) if latest else 1,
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
    return current
