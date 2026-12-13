"""File uploads: buyers' drawings and suppliers' quote documents (milestone 10, part 5)."""

from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.organization import AuditEvent, MemberRole, Organization
from app.models.sourcing import Attachment
from tests.api.test_rfq_links import B_OWNER, PORTAL, VIEWER, _quote, sent, supplier_client  # noqa: F401  (fixtures)
from tests.conftest import TEST_ORG_ID, add_person

PDF = b"%PDF-1.7\n1 0 obj << >> endobj\ntrailer << >>\n%%EOF\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


@pytest.fixture(autouse=True)
def local_storage(tmp_path: Path, monkeypatch) -> Path:
    monkeypatch.setattr(get_settings(), "storage_backend", "local")
    monkeypatch.setattr(get_settings(), "storage_local_dir", str(tmp_path))
    return tmp_path


async def _upload(client: AsyncClient, path: str, name: str, data: bytes, **kwargs):
    return await client.post(path, files={"file": (name, data, "application/octet-stream")}, **kwargs)


def _relative(url: str) -> str:
    return url.removeprefix("http://test")


async def test_a_buyer_attaches_a_drawing_and_downloads_it(
    client: AsyncClient, sent: dict, db_session: AsyncSession, local_storage: Path  # noqa: F811
):
    path = f"/api/v1/requisitions/{sent['pr']}/attachments"

    response = await _upload(client, path, "../../GC-1750 rev B.pdf", PDF)

    assert response.status_code == 201, response.text
    attachment = response.json()
    assert attachment["fileName"] == "GC-1750 rev B.pdf"  # no folders
    assert attachment["contentType"] == "application/pdf"
    assert attachment["sizeBytes"] == len(PDF)
    assert attachment["uploadedVia"] == "BUYER"
    listing = (await client.get(path)).json()
    assert listing["uploadsEnabled"] is True
    assert [f["id"] for f in listing["files"]] == [attachment["id"]]

    stored = (await db_session.execute(select(Attachment))).scalar_one()
    assert "GC-1750" not in stored.storage_key  # keys never carry the file name
    assert stored.storage_key.startswith(f"{TEST_ORG_ID}/requisition/")
    assert (local_storage / stored.storage_key).read_bytes() == PDF

    link = (await client.get(f"/api/v1/attachments/{attachment['id']}/download")).json()
    file = await client.get(_relative(link["url"]))
    assert file.status_code == 200
    assert file.content == PDF
    assert file.headers["content-disposition"].startswith("attachment;")
    assert file.headers["x-content-type-options"] == "nosniff"

    altered = _relative(link["url"])[:-2] + ("AA" if not link["url"].endswith("AA") else "BB")
    assert (await client.get(altered)).status_code == 410
    actions = (await db_session.execute(select(AuditEvent.action))).scalars().all()
    assert "attachment.uploaded" in actions


async def test_only_real_files_of_accepted_kinds_and_sizes_are_taken(
    client: AsyncClient, sent: dict, monkeypatch  # noqa: F811
):
    path = f"/api/v1/requisitions/{sent['pr']}/attachments"
    monkeypatch.setattr(get_settings(), "max_upload_mb", 1)

    cases = [
        (await _upload(client, path, "drawing.pdf", b"<html><script>alert(1)</script>"), 422, "file_type_not_allowed"),
        (await _upload(client, path, "photo.png", PDF), 422, "file_type_not_allowed"),
        (await _upload(client, path, "setup.exe", b"MZ\x90\x00"), 422, "file_type_not_allowed"),
        (await _upload(client, path, "page.html", b"<html></html>"), 422, "file_type_not_allowed"),
        (await _upload(client, path, "empty.pdf", b""), 422, "file_empty"),
        (await _upload(client, path, "huge.pdf", PDF + b"0" * (1024 * 1024)), 413, "file_too_large"),
    ]
    for response, status, code in cases:
        assert response.status_code == status, response.text
        assert response.json()["code"] == code

    assert (await _upload(client, path, "PHOTO.PNG", PNG)).status_code == 201


async def test_a_requisition_takes_at_most_ten_files(client: AsyncClient, sent: dict):  # noqa: F811
    path = f"/api/v1/requisitions/{sent['pr']}/attachments"
    for index in range(10):
        assert (await _upload(client, path, f"sheet-{index}.pdf", PDF)).status_code == 201

    response = await _upload(client, path, "one-more.pdf", PDF)

    assert response.status_code == 422
    assert response.json()["code"] == "too_many_files"


async def test_uploads_are_refused_when_storage_is_off(client: AsyncClient, sent: dict, monkeypatch):  # noqa: F811
    monkeypatch.setattr(get_settings(), "storage_backend", "none")
    path = f"/api/v1/requisitions/{sent['pr']}/attachments"

    response = await _upload(client, path, "drawing.pdf", PDF)

    assert response.status_code == 503
    assert response.json()["code"] == "uploads_disabled"
    assert (await client.get(path)).json()["uploadsEnabled"] is False


async def test_viewers_cant_upload_or_delete(client: AsyncClient, sent: dict, db_session: AsyncSession):  # noqa: F811
    await add_person(db_session, VIEWER, TEST_ORG_ID, MemberRole.VIEWER)
    path = f"/api/v1/requisitions/{sent['pr']}/attachments"
    uploaded = (await _upload(client, path, "drawing.pdf", PDF)).json()

    assert (await _upload(client, path, "drawing.pdf", PDF, headers=VIEWER.headers())).status_code == 403
    assert (await client.delete(f"/api/v1/attachments/{uploaded['id']}", headers=VIEWER.headers())).status_code == 403
    # Reading is fine.
    download = await client.get(f"/api/v1/attachments/{uploaded['id']}/download", headers=VIEWER.headers())
    assert download.status_code == 200


async def test_suppliers_get_the_drawing_and_attach_their_quotation(
    client: AsyncClient, supplier_client: AsyncClient, sent: dict, local_storage: Path  # noqa: F811
):
    shree, patel, _ = sent["suppliers"]
    drawing = (await _upload(client, f"/api/v1/requisitions/{sent['pr']}/attachments", "GC-1750.pdf", PDF)).json()
    headers = {"X-RFQ-Token": sent["tokens"][shree]}

    view = (await supplier_client.get(PORTAL, headers=headers)).json()
    assert view["uploadsEnabled"] is True
    assert [d["fileName"] for d in view["drawings"]] == ["GC-1750.pdf"]
    link = (await supplier_client.get(f"{PORTAL}/attachments/{drawing['id']}/download", headers=headers)).json()
    assert (await supplier_client.get(_relative(link["url"]))).content == PDF

    attached = await _upload(supplier_client, f"{PORTAL}/attachments", "Quotation QT-88.pdf", PDF, headers=headers)
    assert attached.status_code == 200, attached.text
    [own] = attached.json()["files"]
    assert own["uploadedVia"] == "SUPPLIER"

    # Another supplier's link can't reach it.
    other = {"X-RFQ-Token": sent["tokens"][patel]}
    assert (await supplier_client.get(f"{PORTAL}/attachments/{own['id']}/download", headers=other)).status_code == 404
    assert (await supplier_client.delete(f"{PORTAL}/attachments/{own['id']}", headers=other)).status_code == 404

    submitted = (await supplier_client.post(PORTAL, json=_quote(), headers=headers)).json()
    reference = submitted["submittedQuote"]["quoteReference"]
    files = (await client.get(f"/api/v1/quotes/{reference}/attachments")).json()["files"]
    assert [f["fileName"] for f in files] == ["Quotation QT-88.pdf"]

    late = await _upload(supplier_client, f"{PORTAL}/attachments", "late.pdf", PDF, headers=headers)
    assert late.status_code == 409
    assert late.json()["code"] == "quote_already_submitted"
    locked = await client.delete(f"/api/v1/attachments/{own['id']}")
    assert locked.status_code == 409
    assert locked.json()["code"] == "attachment_locked"


async def test_a_supplier_can_remove_a_file_before_sending(
    supplier_client: AsyncClient, sent: dict, local_storage: Path, db_session: AsyncSession  # noqa: F811
):
    headers = {"X-RFQ-Token": sent["tokens"][sent["suppliers"][0]]}
    [own] = (await _upload(supplier_client, f"{PORTAL}/attachments", "wrong.pdf", PDF, headers=headers)).json()["files"]
    key = (await db_session.execute(select(Attachment.storage_key))).scalar_one()

    response = await supplier_client.delete(f"{PORTAL}/attachments/{own['id']}", headers=headers)

    assert response.status_code == 200
    assert response.json()["files"] == []
    assert not (local_storage / key).exists()


async def test_files_stay_within_their_company(
    client: AsyncClient, sent: dict, session_factory  # noqa: F811
):
    uploaded = (await _upload(client, f"/api/v1/requisitions/{sent['pr']}/attachments", "d.pdf", PDF)).json()
    async with session_factory() as setup:
        setup.add(Organization(id="org-b", name="Company B"))
        await setup.flush()
        await add_person(setup, B_OWNER, "org-b", MemberRole.OWNER)
    b = B_OWNER.headers("org-b")

    assert (await client.get(f"/api/v1/attachments/{uploaded['id']}/download", headers=b)).status_code == 404
    assert (await client.delete(f"/api/v1/attachments/{uploaded['id']}", headers=b)).status_code == 404
    assert (await client.get(f"/api/v1/requisitions/{sent['pr']}/attachments", headers=b)).status_code == 404
