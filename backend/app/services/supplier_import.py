"""
Importing a supplier list from a CSV or Excel file.

Headers are matched loosely ("Supplier name", "GST No", "WhatsApp" all
work); only a name column is required. Rows for suppliers already in the
company's list are skipped, not updated. An import is all or nothing: if
any row has an error, nothing is created and every problem is reported, so
the buyer can fix the file and try again.
"""

import csv
import io
import re
from dataclasses import dataclass, field

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppError
from app.models.supplier import ContactSource
from app.models.supplier import Supplier as SupplierModel
from app.schemas.supplier import SupplierContactInput, SupplierCreate, SupplierImportResult, SupplierImportRow
from app.services import numbering
from app.services.audit_service import record_audit
from app.services.supplier_service import SUPPLIER_CODE_PREFIX, SUPPLIER_CODE_WIDTH, build_supplier

MAX_FILE_BYTES = 1_000_000
MAX_ROWS = 1000

# Normalised header (lower case, letters and digits only) -> field.
HEADERS = {
    "name": "name",
    "supplier": "name",
    "suppliername": "name",
    "vendor": "name",
    "vendorname": "name",
    "company": "name",
    "code": "code",
    "suppliercode": "code",
    "vendorcode": "code",
    "categories": "categories",
    "category": "categories",
    "gstin": "gstin",
    "gst": "gstin",
    "gstno": "gstin",
    "gstnumber": "gstin",
    "state": "state_code",
    "statecode": "state_code",
    "contact": "contact_name",
    "contactname": "contact_name",
    "contactperson": "contact_name",
    "email": "email",
    "contactemail": "email",
    "emailaddress": "email",
    "phone": "phone",
    "mobile": "phone",
    "whatsapp": "phone",
    "phonewhatsapp": "phone",
    "contactphone": "phone",
    "whatsappnumber": "phone",
}


class ImportFileError(AppError):
    status_code = 422


@dataclass
class _Row:
    number: int
    values: dict[str, str] = field(default_factory=dict)


def _normalise_header(header: object) -> str:
    return re.sub(r"[^a-z0-9]", "", str(header or "").lower())


def _cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)  # Excel stores phone numbers as numbers
    return str(value).strip()


def _read_rows(file_name: str, content: bytes) -> list[list[object]]:
    if len(content) > MAX_FILE_BYTES:
        raise ImportFileError("The file is larger than 1 MB. Split it into smaller files.", code="import_too_large")
    lower = file_name.lower()
    if lower.endswith(".xlsx"):
        from openpyxl import load_workbook

        try:
            workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        except Exception as exc:  # openpyxl raises many types for a bad file
            raise ImportFileError("This Excel file can't be read.", code="import_unreadable") from exc
        sheet = workbook.worksheets[0]
        rows = [list(row) for row in sheet.iter_rows(values_only=True)]
        workbook.close()
        return rows
    if lower.endswith(".csv"):
        for encoding in ("utf-8-sig", "cp1252"):
            try:
                text = content.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        else:
            raise ImportFileError("This CSV file's text encoding isn't supported.", code="import_unreadable")
        return list(csv.reader(io.StringIO(text)))
    raise ImportFileError("Upload a .csv or .xlsx file.", code="import_wrong_type")


def parse_rows(file_name: str, content: bytes) -> list[_Row]:
    raw = [row for row in _read_rows(file_name, content) if any(_cell(v) for v in row)]
    if not raw:
        raise ImportFileError("The file is empty.", code="import_empty")
    columns = {index: HEADERS.get(_normalise_header(header)) for index, header in enumerate(raw[0])}
    if "name" not in columns.values():
        raise ImportFileError(
            "The first row must be headers, including one called Name (or Supplier name).",
            code="import_no_name_column",
        )
    if len(raw) - 1 > MAX_ROWS:
        raise ImportFileError(f"Import up to {MAX_ROWS} suppliers at a time.", code="import_too_many_rows")
    rows = []
    for offset, values in enumerate(raw[1:], start=2):
        row = _Row(number=offset)
        for index, value in enumerate(values):
            name = columns.get(index)
            if name and name not in row.values:
                row.values[name] = _cell(value)
        rows.append(row)
    return rows


def _first_error(exc: ValidationError) -> str:
    error = exc.errors()[0]
    message = str(error.get("msg", "Invalid value"))
    return message.removeprefix("Value error, ")


def _to_create(row: _Row) -> SupplierCreate:
    values = row.values
    contact = None
    if values.get("email") or values.get("phone"):
        contact = SupplierContactInput(
            name=values.get("contact_name") or values.get("name") or "Sales",
            email=values.get("email") or None,
            phone=values.get("phone") or None,
            is_primary=True,
        )
    categories = [c for c in re.split(r"[;,]", values.get("categories", "")) if c.strip()]
    return SupplierCreate(
        name=values.get("name", ""),
        code=values.get("code") or None,
        categories=categories,
        gstin=values.get("gstin") or None,
        state_code=values.get("state_code") or None,
        contact=contact,
    )


async def import_suppliers(
    db: AsyncSession,
    *,
    file_name: str,
    content: bytes,
    apply: bool,
    organization_id: str,
    actor_user_id: str,
) -> SupplierImportResult:
    rows = parse_rows(file_name, content)
    existing = (await db.execute(select(SupplierModel.name, SupplierModel.code))).all()
    taken_names = {name.lower() for name, _ in existing}
    taken_codes = {code.upper() for _, code in existing}

    report: list[SupplierImportRow] = []
    to_create: list[SupplierCreate] = []
    for row in rows:
        name = row.values.get("name", "")
        try:
            data = _to_create(row)
        except ValidationError as exc:
            report.append(SupplierImportRow(row=row.number, name=name, status="error", message=_first_error(exc)))
            continue
        if data.name.lower() in taken_names or (data.code and data.code.upper() in taken_codes):
            report.append(
                SupplierImportRow(
                    row=row.number, name=data.name, status="skip", message="Already in your supplier list."
                )
            )
            continue
        taken_names.add(data.name.lower())
        if data.code:
            taken_codes.add(data.code.upper())
        to_create.append(data)
        report.append(SupplierImportRow(row=row.number, name=data.name, status="create"))

    errors = sum(1 for r in report if r.status == "error")
    applied = apply and errors == 0 and bool(to_create)
    if applied:
        prefix, width = SUPPLIER_CODE_PREFIX, SUPPLIER_CODE_WIDTH
        next_code = await numbering.next_number(db, SupplierModel.code, prefix, width)
        sequence = int(next_code[len(prefix) :])
        for data in to_create:
            code = data.code  # codes given in the file were checked above
            if code is None:
                code = f"{prefix}{sequence:0{width}d}"
                while code in taken_codes:
                    sequence += 1
                    code = f"{prefix}{sequence:0{width}d}"
                sequence += 1
                taken_codes.add(code)
            db.add(build_supplier(data, code, ContactSource.IMPORTED))
        await record_audit(
            db,
            organization_id=organization_id,
            actor_user_id=actor_user_id,
            action="suppliers.imported",
            entity_type="supplier",
            entity_id=None,
            details={"file": file_name[:200], "created": len(to_create)},
        )
        await db.commit()

    return SupplierImportResult(
        applied=applied,
        created=len(to_create) if applied else 0,
        skipped=sum(1 for r in report if r.status == "skip"),
        errors=errors,
        rows=report,
    )
