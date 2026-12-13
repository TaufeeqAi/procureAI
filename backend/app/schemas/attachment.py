from datetime import datetime
from typing import Literal

from app.schemas.common import CamelModel

UploadedVia = Literal["BUYER", "SUPPLIER"]


class Attachment(CamelModel):
    id: str
    file_name: str
    content_type: str
    size_bytes: int
    uploaded_via: UploadedVia
    created_at: datetime


class AttachmentList(CamelModel):
    uploads_enabled: bool
    max_upload_mb: int
    accepted: list[str]
    files: list[Attachment]


class AttachmentLink(CamelModel):
    """A short-lived download link."""

    url: str
    expires_at: datetime
