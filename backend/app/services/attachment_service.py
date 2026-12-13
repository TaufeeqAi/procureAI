"""
Files attached to records: a buyer's drawings and specifications on a
requisition, and a supplier's quotation documents on their RFQ.

An upload is accepted only if its extension is on the list and its first
bytes match that kind of file; the stored content type comes from that
check, never from what the browser claimed. Names are cleaned before
they're kept, and only ever used as the download's file name.
"""

import re
import unicodedata
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import PurePath

from fastapi import UploadFile
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import AppError, InvalidInputError, NotFoundError
from app.models.sourcing import Attachment as AttachmentModel
from app.schemas.attachment import Attachment, AttachmentLink, AttachmentList
from app.services.storage import DOWNLOAD_SECONDS, get_storage, uploads_enabled

MAX_PER_REQUISITION = 10
MAX_PER_SUPPLIER = 5

_ZIP = re.compile(rb"PK\x03\x04")
# Extension → (stored content type, what the file must start with).
FILE_TYPES: dict[str, tuple[str, re.Pattern[bytes]]] = {
    ".pdf": ("application/pdf", re.compile(rb"%PDF-")),
    ".png": ("image/png", re.compile(rb"\x89PNG\r\n\x1a\n")),
    ".jpg": ("image/jpeg", re.compile(rb"\xff\xd8\xff")),
    ".jpeg": ("image/jpeg", re.compile(rb"\xff\xd8\xff")),
    ".xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", _ZIP),
    ".docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", _ZIP),
    # AutoCAD drawings start with their version, e.g. AC1032.
    ".dwg": ("application/acad", re.compile(rb"AC[0-9.]{4}")),
}
ACCEPTED = sorted(FILE_TYPES)


class FileTooLarge(AppError):
    status_code = 413
    code = "file_too_large"


def clean_file_name(name: str | None) -> str:
    """The base name only, without control characters, at most 200 long."""
    base = PurePath((name or "").replace("\\", "/")).name
    base = unicodedata.normalize("NFC", base)
    base = "".join(c for c in base if unicodedata.category(c)[0] != "C").strip().strip(".")
    base = re.sub(r"\s+", " ", base)
    if len(base) > 200:
        stem, dot, ext = base.rpartition(".")
        base = f"{stem[: 200 - len(ext) - 1]}.{ext}" if dot and len(ext) <= 10 else base[:200]
    return base or "file"


async def read_upload(file: UploadFile) -> tuple[bytes, str, str]:
    """(data, cleaned name, content type), or an error the person can act on."""
    settings = get_settings()
    limit = settings.max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise FileTooLarge(f"Files can be up to {settings.max_upload_mb} MB.")
    if not data:
        raise InvalidInputError("That file is empty.", code="file_empty")
    name = clean_file_name(file.filename)
    extension = PurePath(name).suffix.lower()
    kind = FILE_TYPES.get(extension)
    if kind is None:
        raise InvalidInputError(
            f"Upload a {', '.join(e.lstrip('.').upper() for e in ACCEPTED)} file.", code="file_type_not_allowed"
        )
    content_type, signature = kind
    if not signature.match(data):
        raise InvalidInputError(
            f"That file isn't a valid {extension.lstrip('.').upper()} file.", code="file_type_not_allowed"
        )
    return data, name, content_type


def to_schema(a: AttachmentModel) -> Attachment:
    return Attachment(
        id=a.id,
        file_name=a.file_name,
        content_type=a.content_type,
        size_bytes=a.size_bytes,
        uploaded_via=a.uploaded_via,
        created_at=a.created_at,
    )


def file_list(rows: list[AttachmentModel]) -> AttachmentList:
    return AttachmentList(
        uploads_enabled=uploads_enabled(),
        max_upload_mb=get_settings().max_upload_mb,
        accepted=ACCEPTED,
        files=[to_schema(a) for a in rows],
    )


async def list_for(db: AsyncSession, *, entity_type: str, entity_id: str) -> list[AttachmentModel]:
    return list(
        (
            await db.execute(
                select(AttachmentModel)
                .where(AttachmentModel.entity_type == entity_type, AttachmentModel.entity_id == entity_id)
                .order_by(AttachmentModel.created_at)
            )
        ).scalars()
    )


async def count_for(db: AsyncSession, *, entity_type: str, entity_id: str) -> int:
    return (
        await db.execute(
            select(func.count())
            .select_from(AttachmentModel)
            .where(AttachmentModel.entity_type == entity_type, AttachmentModel.entity_id == entity_id)
        )
    ).scalar_one()


async def store(
    db: AsyncSession,
    file: UploadFile,
    *,
    organization_id: str,
    entity_type: str,
    entity_id: str,
    limit: int,
    uploaded_via: str,
    uploaded_by_id: str | None = None,
    rfq_recipient_id: str | None = None,
) -> AttachmentModel:
    """Check, store and record one upload. The caller commits."""
    storage = get_storage()
    if await count_for(db, entity_type=entity_type, entity_id=entity_id) >= limit:
        raise InvalidInputError(f"Up to {limit} files can be attached here.", code="too_many_files")
    data, name, content_type = await read_upload(file)
    key = f"{organization_id}/{entity_type}/{uuid.uuid4().hex}{PurePath(name).suffix.lower()}"
    await storage.put(key, data, content_type)
    attachment = AttachmentModel(
        entity_type=entity_type,
        entity_id=entity_id,
        storage_key=key,
        file_name=name,
        content_type=content_type,
        size_bytes=len(data),
        uploaded_via=uploaded_via,
        uploaded_by_id=uploaded_by_id,
        rfq_recipient_id=rfq_recipient_id,
    )
    db.add(attachment)
    try:
        await db.flush()
    except Exception:
        await storage.delete(key)
        raise
    return attachment


async def get(db: AsyncSession, attachment_id: str) -> AttachmentModel:
    attachment = await db.get(AttachmentModel, attachment_id)
    if attachment is None:
        raise NotFoundError("That file isn't here.", code="attachment_not_found")
    return attachment


def download_link(attachment: AttachmentModel, local_base: str) -> AttachmentLink:
    url = get_storage().download_url(
        attachment.storage_key,
        file_name=attachment.file_name,
        content_type=attachment.content_type,
        local_base=local_base,
    )
    return AttachmentLink(url=url, expires_at=datetime.now(UTC) + timedelta(seconds=DOWNLOAD_SECONDS))


async def remove(db: AsyncSession, attachment: AttachmentModel) -> None:
    """Delete the record, then the file. The caller commits first if it
    must be sure the record is gone before the file."""
    key = attachment.storage_key
    await db.delete(attachment)
    await db.commit()
    try:
        await get_storage().delete(key)
    except Exception:  # noqa: BLE001 - an orphaned file is harmless; the record is gone
        pass
