from .models import AuditEvent


def changed_fields(before: dict, after: dict) -> tuple[dict, dict]:
    keys = [key for key in after if before.get(key) != after.get(key)]
    return {key: before.get(key) for key in keys}, {key: after[key] for key in keys}


def record_event(*, organization, actor, action, entity_type, entity_id, entity_label="", before, after, metadata=None):
    """The only write path for AuditEvent. Call it inside the transaction that makes the change."""
    name = f"{actor.first_name} {actor.last_name}".strip() if actor else ""
    return AuditEvent.objects.create(
        organization=organization,
        actor_id=actor.pk if actor else "",
        actor_email=actor.email if actor else "",
        actor_name=name,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id),
        entity_label=entity_label[:200],
        before=before,
        after=after,
        metadata=metadata or {},
    )
