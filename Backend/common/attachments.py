"""Private evidence attachments shared by investigations and remediation.

Files are checked by extension, declared type, size and magic bytes, stored under PRIVATE_UPLOAD_ROOT with a
server-generated name, and only ever returned through an authorized download view as an attachment.
"""

import hashlib
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from django.conf import settings
from django.http import FileResponse

MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024
ZIP_MAGIC = b"PK\x03\x04"
ALLOWED = {
    ".pdf": ({"application/pdf"}, (b"%PDF-",)),
    ".png": ({"image/png"}, (b"\x89PNG\r\n\x1a\n",)),
    ".jpg": ({"image/jpeg"}, (b"\xff\xd8\xff",)),
    ".jpeg": ({"image/jpeg"}, (b"\xff\xd8\xff",)),
    ".txt": ({"text/plain"}, ()),
    ".csv": ({"text/csv", "application/csv", "text/plain", "application/vnd.ms-excel"}, ()),
    ".xlsx": ({"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}, (ZIP_MAGIC,)),
    ".docx": ({"application/vnd.openxmlformats-officedocument.wordprocessingml.document"}, (ZIP_MAGIC,)),
}
GENERIC_TYPES = {"application/octet-stream", ""}


class AttachmentError(Exception):
    pass


@dataclass
class StoredAttachment:
    original_name: str
    stored_path: str
    content_type: str
    size_bytes: int
    sha256: str


def store_attachment(upload, *, organization_id, area: str) -> StoredAttachment:
    name = Path(upload.name or "").name[:200]
    extension = Path(name).suffix.lower()
    if extension not in ALLOWED:
        raise AttachmentError(f"Unsupported file type. Allowed: {', '.join(sorted(ALLOWED))}.")
    types, magics = ALLOWED[extension]
    declared = (upload.content_type or "").split(";")[0].strip().lower()
    if declared not in types and declared not in GENERIC_TYPES:
        raise AttachmentError(f"The file's content type {declared[:60]} does not match {extension}.")
    if upload.size > MAX_ATTACHMENT_BYTES:
        raise AttachmentError("Attachments must be 10 MB or less.")
    raw = upload.read(MAX_ATTACHMENT_BYTES + 1)
    if len(raw) > MAX_ATTACHMENT_BYTES:
        raise AttachmentError("Attachments must be 10 MB or less.")
    if not raw:
        raise AttachmentError("The file is empty.")
    if magics and not any(raw.startswith(magic) for magic in magics):
        raise AttachmentError(f"The file content is not a valid {extension} file.")
    if not magics:
        if b"\x00" in raw:
            raise AttachmentError("Text attachments must not contain binary content.")
        try:
            raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise AttachmentError("Text attachments must be UTF-8 encoded.") from None
    relative = Path(str(organization_id)) / area / f"{uuid4().hex}{extension}"
    target = Path(settings.PRIVATE_UPLOAD_ROOT) / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(raw)
    return StoredAttachment(
        original_name=name or f"attachment{extension}",
        stored_path=str(relative),
        content_type=next(iter(sorted(types))),
        size_bytes=len(raw),
        sha256=hashlib.sha256(raw).hexdigest(),
    )


def attachment_response(stored_path: str, original_name: str, content_type: str) -> FileResponse:
    path = Path(settings.PRIVATE_UPLOAD_ROOT) / stored_path
    response = FileResponse(
        path.open("rb"),
        as_attachment=True,
        filename=original_name,
        content_type=content_type or "application/octet-stream",
    )
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, no-store"
    return response


def file_exists(stored_path: str) -> bool:
    return (Path(settings.PRIVATE_UPLOAD_ROOT) / stored_path).is_file()
