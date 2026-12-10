"""Store uploaded policy documents privately and record each new version as clauses."""

import hashlib
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.db.models import Max

from audits.events import record_event

from .models import Policy, PolicyClause, PolicyVersion
from .parsing import ParseError, parse_document
from .retrieval import index_clauses

MAX_POLICY_BYTES = 5 * 1024 * 1024
EXTENSIONS = {".txt": "txt", ".pdf": "pdf", ".docx": "docx"}
CONTENT_TYPES = {
    "txt": {"text/plain", "application/octet-stream", ""},
    "pdf": {"application/pdf", "application/octet-stream", ""},
    "docx": {
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/octet-stream",
        "application/zip",
        "",
    },
}


class PolicyUploadError(Exception):
    pass


def source_type_for(upload) -> str:
    source_type = EXTENSIONS.get(Path(upload.name or "").suffix.lower())
    if source_type is None:
        raise PolicyUploadError("Upload a .txt, .pdf or .docx policy.")
    content_type = (upload.content_type or "").split(";")[0].strip().lower()
    if content_type not in CONTENT_TYPES[source_type]:
        raise PolicyUploadError(f"Content type {content_type} does not match a .{source_type} file.")
    return source_type


def read_upload(upload) -> bytes:
    if upload.size > MAX_POLICY_BYTES:
        raise PolicyUploadError(f"Policies must be {MAX_POLICY_BYTES // (1024 * 1024)} MB or less.")
    raw = upload.read(MAX_POLICY_BYTES + 1)
    if len(raw) > MAX_POLICY_BYTES:
        raise PolicyUploadError(f"Policies must be {MAX_POLICY_BYTES // (1024 * 1024)} MB or less.")
    return raw


def create_policy_version(
    *,
    organization,
    actor,
    title: str,
    label: str,
    effective_from,
    effective_to=None,
    source_name: str,
    source_type: str,
    raw: bytes,
    policy: Policy | None = None,
) -> PolicyVersion:
    try:
        document = parse_document(raw, source_type)
    except ParseError as error:
        raise PolicyUploadError(str(error)) from None

    with transaction.atomic():
        if policy is None:
            policy, _ = Policy.objects.get_or_create(
                organization=organization, title=title, defaults={"created_by": actor}
            )
        policy = Policy.objects.select_for_update().get(pk=policy.pk)
        number = (policy.versions.aggregate(top=Max("number"))["top"] or 0) + 1
        version = PolicyVersion.objects.create(
            policy=policy,
            number=number,
            label=label or str(number),
            effective_from=effective_from,
            effective_to=effective_to,
            source_name=source_name[:255],
            source_type=source_type,
            stored_path="",
            sha256=hashlib.sha256(raw).hexdigest(),
            size_bytes=len(raw),
            page_count=document.page_count,
            chunking=document.chunking,
            uploaded_by=actor,
        )
        relative = Path(str(organization.pk)) / "policies" / f"{version.pk}.{source_type}"
        target = Path(settings.PRIVATE_UPLOAD_ROOT) / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
        version.stored_path = str(relative)
        version.save(update_fields=["stored_path"])

        PolicyClause.objects.bulk_create(
            PolicyClause(
                version=version,
                clause_id=clause.clause_id,
                title=clause.title[:200],
                section=clause.section[:200],
                page=clause.page,
                text=clause.text,
                position=position,
            )
            for position, clause in enumerate(document.clauses)
        )
        index_clauses(version.clauses.all())
        record_event(
            organization=organization,
            actor=actor,
            action="policy.version_uploaded",
            entity_type="policy_version",
            entity_id=version.pk,
            entity_label=f"{policy.title} v{version.label}",
            before={},
            after={
                "label": version.label,
                "effectiveFrom": version.effective_from.isoformat(),
                "effectiveTo": version.effective_to.isoformat() if version.effective_to else None,
                "clauses": len(document.clauses),
                "chunking": document.chunking,
                "sha256": version.sha256,
            },
        )
    return version
