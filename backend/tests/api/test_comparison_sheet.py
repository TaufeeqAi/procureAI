"""GST split, the comparison sheet and its Excel export, and reviewing
flagged quotes (milestone 10, part 3)."""

from io import BytesIO

import pytest
from httpx import AsyncClient
from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.organization import AuditEvent, MemberRole
from tests.api.test_rfq_links import PORTAL, VIEWER, _quote, sent, supplier_client  # noqa: F401  (fixtures)
from tests.conftest import TEST_ORG_ID, add_person

GUJARAT_GSTIN = "24AAPFU0939F1Z1"  # the requisition delivers to Gujarat (24)
MAHARASHTRA_GSTIN = "27AAPFU0939F1ZV"


@pytest.fixture
async def quoted(supplier_client: AsyncClient, sent: dict) -> dict:  # noqa: F811
    """Three quotes: one from within the delivery state, one from another
    state, and one with no GSTIN for a different quantity (sent for review)."""
    shree, patel, om = sent["suppliers"]
    submissions = {
        shree: _quote(unitPrice=4850, freight=1500, supplierGstin=GUJARAT_GSTIN),
        patel: _quote(unitPrice=4700, freight=2500, supplierGstin=MAHARASHTRA_GSTIN),
        om: _quote(
            unitPrice=4900, quantity=20, freight=0, supplierGstin=None, remarks='=HYPERLINK("http://x.test","Click")'
        ),
    }
    references = {}
    for supplier_id, body in submissions.items():
        response = await supplier_client.post(PORTAL, json=body, headers={"X-RFQ-Token": sent["tokens"][supplier_id]})
        assert response.status_code == 200, response.text
        references[supplier_id] = response.json()["submittedQuote"]["quoteReference"]
    return {**sent, "quotes": references}


async def test_quotes_show_the_gst_split(client: AsyncClient, quoted: dict):
    shree, patel, om = quoted["suppliers"]

    response = await client.get(f"/api/v1/requisitions/{quoted['pr']}/quotes")

    assert response.status_code == 200, response.text
    rows = {row["quote"]["supplierId"]: row for row in response.json()["rows"]}
    within = rows[shree]["landedCost"]
    # 25 × 4,850 + 1,500 freight = 1,22,750 taxable; 18% = 22,095.
    assert within["taxAmount"]["amount"] == 22095
    assert within["gstKind"] == "INTRA_STATE"
    assert within["cgst"]["amount"] == 11047.5
    assert within["sgst"]["amount"] == 11047.5
    assert within["igst"]["amount"] == 0
    between = rows[patel]["landedCost"]
    assert between["gstKind"] == "INTER_STATE"
    assert between["igst"]["amount"] == 21600
    assert between["cgst"]["amount"] == 0
    unknown = rows[om]["landedCost"]
    assert unknown["gstKind"] is None  # no GSTIN and no state on the supplier
    assert unknown["cgst"] is None
    assert all(row["hasHistory"] is False for row in rows.values())
    assert rows[om]["quote"]["validationStatus"] == "NEEDS_REVIEW"
    assert rows[om]["quote"]["canMarkReviewed"] is True
    assert {c["code"] for c in rows[om]["quote"]["checks"]} == {"quantity_differs", "gst_split_unknown"}
    assert rows[shree]["quote"]["submittedVia"] == "SUPPLIER_LINK"
    assert rows[shree]["quote"]["hsnCode"] == "848340"


async def test_the_comparison_sheet_ranks_quotes_side_by_side(client: AsyncClient, quoted: dict):
    shree, patel, om = quoted["suppliers"]

    response = await client.get(f"/api/v1/requisitions/{quoted['pr']}/comparison-sheet")

    assert response.status_code == 200, response.text
    sheet = response.json()
    assert sheet["buyerCompany"] == "Company A"
    assert sheet["rfqNumbers"] == [quoted["rfq"]]
    assert sheet["deliveryState"] == "Gujarat"
    assert sheet["scoreConfigVersion"] == "supplier-score.v2"
    # New suppliers score a neutral 50 on quality and delivery, so price
    # and terms decide: Patel is cheapest, then Shree, then Om.
    assert [row["supplierId"] for row in sheet["rows"]] == [patel, shree, om]
    assert [row["rank"] for row in sheet["rows"]] == [1, 2, 3]
    patel_row = sheet["rows"][0]
    assert patel_row["supplierState"] == "Maharashtra"
    assert patel_row["landedUnitCost"]["amount"] == 5664  # 1,41,600 for 25
    assert patel_row["lowestUnitCost"] is True
    assert [row["lowestUnitCost"] for row in sheet["rows"]] == [True, False, False]
    assert patel_row["lateByDays"] == 0  # 21 days' lead time, needed in 30
    assert patel_row["score"] == pytest.approx(75.0)
    assert any("no history" in note for note in sheet["notes"])
    assert any("needs review" in note for note in sheet["notes"])


async def test_the_comparison_sheet_exports_to_excel(client: AsyncClient, quoted: dict):
    response = await client.get(f"/api/v1/requisitions/{quoted['pr']}/comparison-sheet.xlsx")

    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("application/vnd.openxmlformats-officedocument")
    assert f'filename="{quoted["pr"]}-comparison.xlsx"' in response.headers["content-disposition"]
    sheet = load_workbook(BytesIO(response.content)).active
    labels = {sheet.cell(row=r, column=1).value: r for r in range(1, sheet.max_row + 1)}
    assert sheet["B2"].value == quoted["pr"]
    totals = [sheet.cell(row=labels["Total (incl. GST)"], column=c).value for c in (2, 3, 4)]
    assert totals == [141600, 144845, 115640]
    igst = [sheet.cell(row=labels["IGST"], column=c).value for c in (2, 3, 4)]
    assert igst == [21600, 0, "—"]
    # A supplier's text never becomes a live formula.
    remarks = sheet.cell(row=labels["Supplier's remarks"], column=4)
    assert remarks.value == '=HYPERLINK("http://x.test","Click")'
    assert remarks.data_type == "s"


async def test_a_flagged_quote_can_be_marked_reviewed(client: AsyncClient, quoted: dict, db_session: AsyncSession):
    reference = quoted["quotes"][quoted["suppliers"][2]]
    await add_person(db_session, VIEWER, TEST_ORG_ID, MemberRole.VIEWER)

    refused = await client.post(f"/api/v1/quotes/{reference}/review", json={}, headers=VIEWER.headers())
    response = await client.post(f"/api/v1/quotes/{reference}/review", json={"note": "Confirmed 20 by phone."})

    assert refused.status_code == 403
    assert response.status_code == 200, response.text
    quote = response.json()
    assert quote["validationStatus"] == "VALID"
    assert quote["reviewedAt"] is not None
    assert quote["canMarkReviewed"] is False
    audit = (
        await db_session.execute(select(AuditEvent).where(AuditEvent.action == "quote.reviewed"))
    ).scalar_one()
    assert audit.details["note"] == "Confirmed 20 by phone."

    again = await client.post(f"/api/v1/quotes/{reference}/review", json={})
    assert again.status_code == 409
    assert again.json()["code"] == "quote_not_in_review"


async def test_a_requisition_without_quotes_has_an_empty_sheet(client: AsyncClient, sent: dict):  # noqa: F811
    response = await client.get(f"/api/v1/requisitions/{sent['pr']}/comparison-sheet")

    assert response.status_code == 200
    assert response.json()["rows"] == []
