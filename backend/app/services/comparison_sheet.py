"""
The comparison sheet (a "comparative statement"): every quote on a
requisition side by side, with the GST split and landed cost, ranked by
the deterministic supplier score. Shown as a print-ready page and
exported as an Excel file.
"""

from datetime import UTC, date, datetime, timedelta
from io import BytesIO

from openpyxl import Workbook
from openpyxl.cell import Cell
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.calculations.supplier_score import SUPPLIER_SCORE_CONFIG
from app.core.india import STATE_CODES
from app.models.organization import Organization
from app.models.rfq import RFQ
from app.models.supplier import Supplier
from app.schemas.common import Money
from app.schemas.quote import ComparisonSheet, ComparisonSheetRow
from app.services import quote_service, requisition_service


def _state(code: str | None) -> str | None:
    return STATE_CODES.get(code or "") or None


def _weights_note() -> str:
    weights = SUPPLIER_SCORE_CONFIG["weights"]
    parts = ", ".join(f"{name} {round(weight * 100)}%" for name, weight in weights.items())
    return f"Ranked by the supplier score ({parts})."


async def build_sheet(db: AsyncSession, pr_number: str, organization_id: str) -> ComparisonSheet:
    pr = await requisition_service.get_orm(db, pr_number)
    comparison = await quote_service.get_quote_comparison(db, pr_number)
    rows = comparison.rows if comparison else []

    supplier_ids = [row.quote.supplier_id for row in rows]
    suppliers = {
        s.id: s for s in (await db.execute(select(Supplier).where(Supplier.id.in_(supplier_ids)))).scalars()
    }
    rfq_numbers = list(
        (
            await db.execute(select(RFQ.rfq_number).where(RFQ.requisition_id == pr.id).order_by(RFQ.created_at))
        ).scalars()
    )
    organization = await db.get(Organization, organization_id)

    def unit_cost(row) -> float:
        return round(row.landed_cost.total.amount / row.quote.quantity, 2) if row.quote.quantity else 0

    lowest = min((unit_cost(row) for row in rows), default=None)
    sheet_rows: list[ComparisonSheetRow] = []
    for rank, row in enumerate(rows, start=1):
        quote = row.quote
        supplier = suppliers[quote.supplier_id]
        received = quote.received_at.date()
        expected = received + timedelta(days=quote.lead_time_days)
        total = row.landed_cost.total
        sheet_rows.append(
            ComparisonSheetRow(
                rank=rank,
                supplier_id=supplier.id,
                supplier_code=supplier.code,
                supplier_name=supplier.name,
                supplier_gstin=quote.supplier_gstin or supplier.gstin,
                supplier_state=_state(quote.supplier_state_code or supplier.state_code),
                quote=quote,
                landed_cost=row.landed_cost,
                landed_unit_cost=Money(currency=total.currency, amount=unit_cost(row)),
                expected_delivery=expected,
                late_by_days=max(0, (expected - pr.required_date).days),
                valid_until=received + timedelta(days=quote.validity_days),
                score=row.deterministic_score,
                has_history=row.has_history,
                risk_level=row.risk_level,
                lowest_unit_cost=lowest is not None and unit_cost(row) == lowest,
            )
        )

    notes = [_weights_note()]
    if any(not r.has_history for r in sheet_rows):
        notes.append("Suppliers marked “no history” have no past orders yet: they score 50 on quality and delivery.")
    if any(r.landed_cost.gst_kind is None for r in sheet_rows):
        notes.append("Where the supplier's state isn't known, GST is shown as one total, not CGST + SGST or IGST.")
    if any(r.quote.validation_status != "VALID" for r in sheet_rows):
        notes.append("Quotes marked “needs review” must be checked before they can be approved.")
    notes.append("Expected delivery is the quote date plus the quoted lead time.")

    return ComparisonSheet(
        buyer_company=organization.name if organization else "",
        pr_number=pr.pr_number,
        material_name=pr.material_name,
        part_code=pr.part_code,
        quantity=pr.quantity,
        unit=pr.unit,
        required_date=pr.required_date,
        delivery_state=_state(pr.delivery_state_code),
        rfq_numbers=rfq_numbers,
        rows=sheet_rows,
        score_config_version=SUPPLIER_SCORE_CONFIG["version"],
        notes=notes,
        generated_at=datetime.now(UTC),
    )


# ---------------------------------------------------------------------------
# Excel
# ---------------------------------------------------------------------------

MONEY_FORMAT = '"₹"#,##0.00'
BOLD = Font(bold=True)
HEADER_FILL = PatternFill("solid", fgColor="E8ECF2")
BEST_FILL = PatternFill("solid", fgColor="E3F4EA")


def _put(cell: Cell, value: object, number_format: str | None = None) -> None:
    """Write a value. Text is always stored as text: openpyxl would turn a
    string starting with "=" (say, in a supplier's remarks) into a live
    formula."""
    cell.value = value
    if isinstance(value, str):
        cell.data_type = "s"
    if number_format:
        cell.number_format = number_format


def _ist(value: datetime) -> str:
    return (value.astimezone(UTC) + timedelta(hours=5, minutes=30)).strftime("%d %b %Y %H:%M IST")


def _day(value: date) -> str:
    return value.strftime("%d %b %Y")


def _money_or_blank(value: Money | None) -> float | None:
    return value.amount if value is not None else None


def export_xlsx(sheet: ComparisonSheet) -> bytes:
    workbook = Workbook()
    ws = workbook.active
    ws.title = "Comparison"

    header = [
        ("Comparison sheet", sheet.buyer_company),
        ("Requisition", sheet.pr_number),
        ("RFQ", ", ".join(sheet.rfq_numbers) or "—"),
        ("Material", f"{sheet.material_name}{f' ({sheet.part_code})' if sheet.part_code else ''}"),
        ("Quantity", f"{sheet.quantity:,} {sheet.unit}"),
        ("Required by", _day(sheet.required_date)),
        ("Deliver to", sheet.delivery_state or "—"),
        ("Generated", _ist(sheet.generated_at)),
    ]
    for row_index, (label, value) in enumerate(header, start=1):
        _put(ws.cell(row=row_index, column=1), label)
        ws.cell(row=row_index, column=1).font = BOLD
        _put(ws.cell(row=row_index, column=2), value)

    top = len(header) + 2
    _put(ws.cell(row=top, column=1), "Supplier")
    ws.cell(row=top, column=1).font = BOLD
    ws.cell(row=top, column=1).fill = HEADER_FILL
    for column, row in enumerate(sheet.rows, start=2):
        cell = ws.cell(row=top, column=column)
        _put(cell, f"{row.rank}. {row.supplier_name}")
        cell.font = BOLD
        cell.fill = HEADER_FILL
        cell.alignment = Alignment(wrap_text=True, vertical="top")

    def gst_part(row: ComparisonSheetRow, part: str) -> float | str | None:
        cost = row.landed_cost
        if cost.gst_kind is None:
            return "—"
        return _money_or_blank(getattr(cost, part))

    lines: list[tuple[str, object, str | None]] = [
        ("Supplier code", lambda r: r.supplier_code, None),
        ("GSTIN", lambda r: r.supplier_gstin or "—", None),
        ("Supplier's state", lambda r: r.supplier_state or "—", None),
        ("Quote reference", lambda r: r.quote.quote_reference, None),
        ("Received", lambda r: _ist(r.quote.received_at), None),
        ("Received by", lambda r: "Quote form" if r.quote.submitted_via == "SUPPLIER_LINK" else "Document", None),
        ("HSN code", lambda r: r.quote.hsn_code or "—", None),
        ("Unit price", lambda r: r.quote.unit_price.amount, MONEY_FORMAT),
        ("Quantity quoted", lambda r: r.quote.quantity, "#,##0"),
        ("Basic value", lambda r: r.landed_cost.subtotal.amount, MONEY_FORMAT),
        ("Freight", lambda r: r.landed_cost.freight.amount, MONEY_FORMAT),
        ("Taxable value", lambda r: r.landed_cost.subtotal.amount + r.landed_cost.freight.amount, MONEY_FORMAT),
        ("GST rate", lambda r: r.landed_cost.tax_rate_percent / 100, "0.##%"),
        ("CGST", lambda r: gst_part(r, "cgst"), MONEY_FORMAT),
        ("SGST", lambda r: gst_part(r, "sgst"), MONEY_FORMAT),
        ("IGST", lambda r: gst_part(r, "igst"), MONEY_FORMAT),
        ("Total GST", lambda r: r.landed_cost.tax_amount.amount, MONEY_FORMAT),
        ("Total (incl. GST)", lambda r: r.landed_cost.total.amount, MONEY_FORMAT),
        ("Landed cost per unit", lambda r: r.landed_unit_cost.amount, MONEY_FORMAT),
        ("Lead time (days)", lambda r: r.quote.lead_time_days, None),
        ("Expected delivery", lambda r: _day(r.expected_delivery), None),
        ("Late by (days)", lambda r: r.late_by_days, None),
        ("Payment terms (days)", lambda r: r.quote.payment_terms_days, None),
        ("Valid until", lambda r: _day(r.valid_until), None),
        ("Score (out of 100)", lambda r: round(r.score, 1), "0.0"),
        ("History", lambda r: "Yes" if r.has_history else "No history", None),
        ("Risk", lambda r: str(r.risk_level).title(), None),
        ("Status", lambda r: "Valid" if r.quote.validation_status == "VALID" else "Needs review", None),
        ("Checks", lambda r: "\n".join(c.message for c in r.quote.checks) or "—", None),
        ("Supplier's remarks", lambda r: r.quote.remarks or "—", None),
    ]
    for offset, (label, value_of, number_format) in enumerate(lines, start=1):
        row_index = top + offset
        _put(ws.cell(row=row_index, column=1), label)
        ws.cell(row=row_index, column=1).font = BOLD
        for column, row in enumerate(sheet.rows, start=2):
            cell = ws.cell(row=row_index, column=column)
            value = value_of(row)
            _put(cell, value, number_format if not isinstance(value, str) else None)
            cell.alignment = Alignment(wrap_text=True, vertical="top")
            if label == "Landed cost per unit" and row.lowest_unit_cost:
                cell.fill = BEST_FILL
                cell.font = BOLD

    notes_top = top + len(lines) + 2
    _put(ws.cell(row=notes_top, column=1), "Notes")
    ws.cell(row=notes_top, column=1).font = BOLD
    for offset, note in enumerate([*sheet.notes, f"Score version: {sheet.score_config_version}."], start=1):
        _put(ws.cell(row=notes_top + offset, column=1), note)

    ws.column_dimensions["A"].width = 24
    for column in range(2, len(sheet.rows) + 2):
        ws.column_dimensions[get_column_letter(column)].width = 28
    ws.freeze_panes = ws.cell(row=top + 1, column=2)
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.sheet_properties.pageSetUpPr.fitToPage = True

    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()
