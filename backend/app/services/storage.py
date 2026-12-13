"""
Where uploaded files are kept. STORAGE_BACKEND (app/core/config.py) picks:

- "s3": any S3-compatible store, such as Cloudflare R2. Downloads are
  short-lived presigned URLs straight to the store.
- "local": a folder on this machine, for development. Downloads go through
  GET /api/v1/files/<signed token>, which this process signs and checks.
- "none": uploads are turned off.

Keys are made here (company/kind/random id + extension) and never contain
the uploaded file's name. Every download is sent as an attachment, never
shown inline, so an uploaded file can't run as a page on our domain.
"""

import asyncio
import base64
import functools
import hashlib
import hmac
import json
import secrets
import time
from pathlib import Path
from typing import Protocol
from urllib.parse import quote

from app.core.config import get_settings
from app.core.exceptions import AppError

DOWNLOAD_SECONDS = 300
# Signs local download links. Local storage is for development only, so a
# key made per process is enough: links from before a restart stop working.
_LOCAL_SIGNING_KEY = secrets.token_bytes(32)


class UploadsDisabled(AppError):
    status_code = 503
    code = "uploads_disabled"


def content_disposition(file_name: str) -> str:
    """`attachment`, with an ASCII fallback name and the real one (RFC 6266)."""
    fallback = "".join(c if c.isascii() and c.isprintable() and c not in '"\\' else "_" for c in file_name)
    return f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(file_name, safe='')}"


class Storage(Protocol):
    async def put(self, key: str, data: bytes, content_type: str) -> None: ...

    async def delete(self, key: str) -> None: ...

    def download_url(self, key: str, *, file_name: str, content_type: str, local_base: str) -> str: ...


class LocalStorage:
    def __init__(self, root: str):
        self.root = Path(root).resolve()

    def path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if self.root not in path.parents:
            raise ValueError("Storage key escapes the storage folder.")
        return path

    async def put(self, key: str, data: bytes, content_type: str) -> None:
        path = self.path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(path.write_bytes, data)

    async def delete(self, key: str) -> None:
        self.path(key).unlink(missing_ok=True)

    def download_url(self, key: str, *, file_name: str, content_type: str, local_base: str) -> str:
        return f"{local_base.rstrip('/')}/{sign_local(key, file_name, content_type)}"


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def sign_local(key: str, file_name: str, content_type: str, seconds: int = DOWNLOAD_SECONDS) -> str:
    payload = _b64(json.dumps({"k": key, "n": file_name, "t": content_type, "e": int(time.time()) + seconds}).encode())
    signature = _b64(hmac.new(_LOCAL_SIGNING_KEY, payload.encode(), hashlib.sha256).digest())
    return f"{payload}.{signature}"


def verify_local(token: str) -> dict | None:
    """The signed download's details, or None if altered or expired."""
    payload, _, signature = token.partition(".")
    if not payload or not signature:
        return None
    expected = _b64(hmac.new(_LOCAL_SIGNING_KEY, payload.encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(signature, expected):
        return None
    try:
        details = json.loads(_unb64(payload))
    except ValueError:
        return None
    if not isinstance(details, dict) or details.get("e", 0) < time.time():
        return None
    return details


class S3Storage:
    def __init__(self, endpoint_url: str, bucket: str, access_key_id: str, secret_access_key: str, region: str):
        import boto3
        from botocore.config import Config

        self.bucket = bucket
        self.client = boto3.client(
            "s3",
            endpoint_url=endpoint_url,
            aws_access_key_id=access_key_id,
            aws_secret_access_key=secret_access_key,
            region_name=region,
            config=Config(signature_version="s3v4", retries={"max_attempts": 3, "mode": "standard"}),
        )

    async def put(self, key: str, data: bytes, content_type: str) -> None:
        await asyncio.to_thread(
            self.client.put_object, Bucket=self.bucket, Key=key, Body=data, ContentType=content_type
        )

    async def delete(self, key: str) -> None:
        await asyncio.to_thread(self.client.delete_object, Bucket=self.bucket, Key=key)

    def download_url(self, key: str, *, file_name: str, content_type: str, local_base: str) -> str:
        return self.client.generate_presigned_url(
            "get_object",
            Params={
                "Bucket": self.bucket,
                "Key": key,
                "ResponseContentDisposition": content_disposition(file_name),
                "ResponseContentType": content_type,
            },
            ExpiresIn=DOWNLOAD_SECONDS,
        )


@functools.cache
def _s3(endpoint_url: str, bucket: str, access_key_id: str, secret_access_key: str, region: str) -> S3Storage:
    return S3Storage(endpoint_url, bucket, access_key_id, secret_access_key, region)


def uploads_enabled() -> bool:
    return get_settings().storage_mode != "none"


def get_storage() -> Storage:
    settings = get_settings()
    mode = settings.storage_mode
    if mode == "local":
        return LocalStorage(settings.storage_local_dir)
    if mode == "s3":
        return _s3(
            settings.s3_endpoint_url or "",
            settings.s3_bucket or "",
            settings.s3_access_key_id or "",
            settings.s3_secret_access_key or "",
            settings.s3_region,
        )
    raise UploadsDisabled("File uploads aren't set up on this server.")
