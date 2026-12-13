"""The storage layer, without a network."""

from urllib.parse import parse_qs, urlsplit

import pytest

from app.services import storage
from app.services.storage import LocalStorage, S3Storage, content_disposition, sign_local, verify_local


def test_s3_downloads_are_presigned_and_sent_as_attachments():
    s3 = S3Storage("https://acct.r2.cloudflarestorage.com", "procurenix", "AKIDEXAMPLE", "secret-example", "auto")

    url = s3.download_url(
        "org-1/requisition/abc.pdf", file_name="Drawing.pdf", content_type="application/pdf", local_base=""
    )

    parts = urlsplit(url)
    query = parse_qs(parts.query)
    assert parts.netloc.endswith("r2.cloudflarestorage.com")
    assert "org-1/requisition/abc.pdf" in parts.path
    assert query["X-Amz-Algorithm"] == ["AWS4-HMAC-SHA256"]
    assert query["X-Amz-Expires"] == ["300"]
    assert "X-Amz-Signature" in query
    assert query["response-content-disposition"][0].startswith("attachment;")
    assert query["response-content-type"] == ["application/pdf"]


def test_local_links_are_signed_and_expire():
    token = sign_local("org-1/requisition/abc.pdf", "Drawing.pdf", "application/pdf")
    assert verify_local(token)["k"] == "org-1/requisition/abc.pdf"

    payload, signature = token.split(".")
    flipped = signature[:-1] + ("B" if signature[-1] == "A" else "A")
    assert verify_local(f"{payload}.{flipped}") is None
    assert verify_local(f"{payload}x.{signature}") is None
    assert verify_local("nonsense") is None

    expired = sign_local("k", "n", "t", seconds=-1)
    assert verify_local(expired) is None


def test_local_storage_keeps_keys_inside_its_folder(tmp_path):
    local = LocalStorage(str(tmp_path))

    assert local.path("org-1/requisition/a.pdf").is_relative_to(tmp_path)
    with pytest.raises(ValueError):
        local.path("../outside.pdf")


def test_download_names_survive_any_characters():
    header = content_disposition('Zeichnung "Ü" rev\\2.pdf')

    assert header.startswith('attachment; filename="Zeichnung ___ rev_2.pdf"')
    assert "filename*=UTF-8''Zeichnung%20%22%C3%9C%22%20rev%5C2.pdf" in header


def test_no_storage_means_uploads_are_off(monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "storage_backend", "none")

    assert storage.uploads_enabled() is False
    with pytest.raises(storage.UploadsDisabled):
        storage.get_storage()
