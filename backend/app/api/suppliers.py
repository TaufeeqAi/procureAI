from typing import Annotated

from fastapi import APIRouter, File, Query, UploadFile, status

from app.api.deps import DbSession, Sourcing
from app.schemas.supplier import (
    Supplier,
    SupplierContactInput,
    SupplierContactUpdate,
    SupplierCreate,
    SupplierDetailData,
    SupplierImportResult,
    SupplierUpdate,
)
from app.services import supplier_import, supplier_service

router = APIRouter(prefix="/suppliers", tags=["suppliers"])


@router.get("", response_model=list[Supplier], response_model_by_alias=True)
async def list_suppliers(db: DbSession) -> list[Supplier]:
    return await supplier_service.list_suppliers(db)


@router.post(
    "",
    response_model=Supplier,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
    summary="Add a supplier",
    responses={409: {"description": "Same name or code as an existing supplier."}},
)
async def create_supplier(data: SupplierCreate, db: DbSession, ctx: Sourcing) -> Supplier:
    """Without a code, the next SUP-<sequence> is used. The state comes from
    the GSTIN when one is given."""
    return await supplier_service.create_supplier(
        db, data=data, organization_id=ctx.organization_id, actor_user_id=ctx.user.id
    )


@router.post(
    "/import",
    response_model=SupplierImportResult,
    response_model_by_alias=True,
    summary="Import suppliers from a CSV or Excel file",
)
async def import_suppliers(
    db: DbSession,
    ctx: Sourcing,
    file: Annotated[UploadFile, File()],
    dry_run: Annotated[bool, Query(alias="dryRun")] = True,
) -> SupplierImportResult:
    """Headers: Name (required), Code, Categories (separated by ; or ,),
    GSTIN, State code, Contact name, Email, Phone. With `dryRun` (the
    default) nothing is saved; the result says what would happen to each
    row. Without it, suppliers are created only if no row has an error."""
    content = await file.read(supplier_import.MAX_FILE_BYTES + 1)
    return await supplier_import.import_suppliers(
        db,
        file_name=file.filename or "",
        content=content,
        apply=not dry_run,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
    )


@router.get("/{code}", response_model=SupplierDetailData, response_model_by_alias=True)
async def get_supplier_detail(code: str, db: DbSession) -> SupplierDetailData:
    return await supplier_service.get_supplier_detail(db, code)


@router.patch("/{code}", response_model=Supplier, response_model_by_alias=True, summary="Edit a supplier")
async def update_supplier(code: str, data: SupplierUpdate, db: DbSession, ctx: Sourcing) -> Supplier:
    return await supplier_service.update_supplier(
        db, code=code, data=data, organization_id=ctx.organization_id, actor_user_id=ctx.user.id
    )


@router.post(
    "/{code}/contacts",
    response_model=Supplier,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
    summary="Add a contact to a supplier",
)
async def add_contact(code: str, data: SupplierContactInput, db: DbSession, ctx: Sourcing) -> Supplier:
    return await supplier_service.add_contact(
        db, code=code, data=data, organization_id=ctx.organization_id, actor_user_id=ctx.user.id
    )


@router.patch(
    "/{code}/contacts/{contact_id}", response_model=Supplier, response_model_by_alias=True, summary="Edit a contact"
)
async def update_contact(
    code: str, contact_id: str, data: SupplierContactUpdate, db: DbSession, ctx: Sourcing
) -> Supplier:
    return await supplier_service.update_contact(
        db,
        code=code,
        contact_id=contact_id,
        data=data,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
    )


@router.delete(
    "/{code}/contacts/{contact_id}", response_model=Supplier, response_model_by_alias=True, summary="Remove a contact"
)
async def remove_contact(code: str, contact_id: str, db: DbSession, ctx: Sourcing) -> Supplier:
    return await supplier_service.remove_contact(
        db, code=code, contact_id=contact_id, organization_id=ctx.organization_id, actor_user_id=ctx.user.id
    )
