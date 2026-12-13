"""
Downloads of locally stored files (STORAGE_BACKEND=local, development
only). The signed token in the path is the credential: it names one file
and expires after five minutes. With S3-compatible storage, downloads go
straight to the store instead and this route answers 404.
"""

import asyncio

from fastapi import APIRouter, Response

from app.core.config import get_settings
from app.core.exceptions import GoneError, NotFoundError
from app.services.storage import LocalStorage, content_disposition, verify_local

router = APIRouter(prefix="/files", tags=["files"], include_in_schema=False)


@router.get("/{token}", name="download_local_file")
async def download_local_file(token: str) -> Response:
    settings = get_settings()
    if settings.storage_mode != "local":
        raise NotFoundError("Not found.", code="not_found")
    details = verify_local(token)
    if details is None:
        raise GoneError("This download link has expired. Go back and download the file again.", code="link_expired")
    path = LocalStorage(settings.storage_local_dir).path(details["k"])
    if not path.is_file():
        raise NotFoundError("That file isn't here any more.", code="attachment_not_found")
    return Response(
        content=await asyncio.to_thread(path.read_bytes),
        media_type=details["t"],
        headers={
            "Content-Disposition": content_disposition(details["n"]),
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )
