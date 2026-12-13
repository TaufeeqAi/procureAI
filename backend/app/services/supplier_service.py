from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ConflictError, NotFoundError
from app.models.supplier import ContactSource, RiskLevel
from app.models.supplier import Supplier as SupplierModel
from app.models.supplier import SupplierContact as SupplierContactModel
from app.schemas.common import Money
from app.schemas.supplier import (
    Supplier,
    SupplierContact,
    SupplierContactInput,
    SupplierContactUpdate,
    SupplierCreate,
    SupplierDetailData,
    SupplierPerformanceMetrics,
    SupplierPerformanceTrends,
    SupplierPricePoint,
    SupplierScoreBreakdown,
    SupplierTransaction,
    SupplierUpdate,
)
from app.services import numbering
from app.services.audit_service import record_audit
from app.services.intelligence_service import build_supplier_score

SUPPLIER_CODE_PREFIX = "SUP-"
SUPPLIER_CODE_WIDTH = 4


def _performance(s: SupplierModel) -> SupplierPerformanceMetrics | None:
    if s.on_time_delivery_rate is None:
        return None
    return SupplierPerformanceMetrics(
        on_time_delivery_rate=s.on_time_delivery_rate,
        quality_acceptance_rate=s.quality_acceptance_rate or 0,
        response_rate=s.response_rate or 0,
        average_unit_price=(
            Money(currency=s.average_unit_price_currency or "INR", amount=s.average_unit_price_amount)
            if s.average_unit_price_amount is not None
            else None
        ),
        total_purchases=s.total_purchases,
        sample_size_units=s.sample_size_units,
        sample_size_transactions=s.sample_size_transactions,
        measured_at=s.performance_measured_at,
    )


def _score_from_calculated(values: dict) -> SupplierScoreBreakdown:
    return SupplierScoreBreakdown(
        overall=values["overall"],
        price=values["price"],
        quality=values["quality"],
        delivery=values["delivery"],
        commercial=values["commercial"],
        config_version=values["config_version"],
    )


def contact_schema(c: SupplierContactModel) -> SupplierContact:
    return SupplierContact(
        id=c.id,
        name=c.name,
        email=c.email,
        phone=c.phone,
        is_primary=c.is_primary,
        obtained_via=c.obtained_via,
        obtained_at=c.obtained_at,
    )


def _contact_order(c: SupplierContactModel) -> tuple:
    """Primary first, then in the order they were added."""
    return (not c.is_primary, c.created_at or datetime.max.replace(tzinfo=UTC))


async def to_schema(db: AsyncSession, s: SupplierModel) -> Supplier:
    performance = _performance(s)
    score = None
    if performance is not None:
        score = _score_from_calculated(await build_supplier_score(db, s, payment_terms_days=None))
    return Supplier(
        id=s.id,
        code=s.code,
        name=s.name,
        approval_status=s.approval_status,
        risk_level=s.risk_level,
        categories=s.categories,
        performance=performance,
        score_breakdown=score,
        gstin=s.gstin,
        state_code=s.state_code,
        contacts=[contact_schema(c) for c in sorted(s.contacts, key=_contact_order)],
    )


async def list_suppliers(db: AsyncSession) -> list[Supplier]:
    result = await db.execute(
        select(SupplierModel)
        .options(selectinload(SupplierModel.price_history), selectinload(SupplierModel.contacts))
        .order_by(SupplierModel.name)
    )
    suppliers = result.scalars().all()
    return [await to_schema(db, s) for s in suppliers]


async def _get_orm_or_404(db: AsyncSession, code_or_id: str) -> SupplierModel:
    result = await db.execute(
        select(SupplierModel)
        .where((SupplierModel.code == code_or_id) | (SupplierModel.id == code_or_id))
        .options(
            selectinload(SupplierModel.price_history),
            selectinload(SupplierModel.transactions),
            selectinload(SupplierModel.contacts),
        )
    )
    supplier = result.scalar_one_or_none()
    if supplier is None:
        raise NotFoundError(f"Supplier {code_or_id} not found", code="supplier_not_found")
    return supplier


async def get_supplier_detail(db: AsyncSession, code_or_id: str) -> SupplierDetailData:
    s = await _get_orm_or_404(db, code_or_id)
    supplier = await to_schema(db, s)
    return SupplierDetailData(
        supplier=supplier,
        performance=supplier.performance,
        score_breakdown=supplier.score_breakdown,
        trends=SupplierPerformanceTrends(price="STABLE", delivery="STABLE", quality="STABLE"),
        price_history=[
            SupplierPricePoint(
                date=p.occurred_on,
                unit_price=Money(currency=p.unit_price_currency, amount=p.unit_price_amount),
                po_reference=p.po_reference,
            )
            for p in s.price_history
        ],
        recent_transactions=[
            SupplierTransaction(
                id=t.id,
                po_reference=t.po_reference,
                material_name=t.material_name,
                unit_price=Money(currency=t.unit_price_currency, amount=t.unit_price_amount),
                delivered_on_time=t.delivered_on_time,
                quality_accepted=t.quality_accepted,
                occurred_at=t.occurred_on,
            )
            for t in s.transactions
        ],
    )


# ---------------------------------------------------------------------------
# Changes
# ---------------------------------------------------------------------------


async def find_duplicate(db: AsyncSession, *, name: str | None, code: str | None, exclude_id: str | None = None):
    """A supplier in this company with the same code, or the same name
    ignoring case."""
    conditions = []
    if code:
        conditions.append(func.upper(SupplierModel.code) == code.upper())
    if name:
        conditions.append(func.lower(SupplierModel.name) == name.lower())
    if not conditions:
        return None
    query = select(SupplierModel).where(conditions[0] if len(conditions) == 1 else conditions[0] | conditions[1])
    if exclude_id:
        query = query.where(SupplierModel.id != exclude_id)
    return (await db.execute(query.limit(1))).scalar_one_or_none()


def _duplicate_error(existing: SupplierModel, name: str | None, code: str | None) -> ConflictError:
    if code and existing.code.upper() == code.upper():
        return ConflictError(f"{existing.name} already uses the code {existing.code}.", code="supplier_code_taken")
    return ConflictError(f"{existing.name} is already in your supplier list.", code="supplier_exists")


def new_contact(data: SupplierContactInput, source: ContactSource) -> SupplierContactModel:
    return SupplierContactModel(
        name=data.name,
        email=data.email,
        phone=data.phone,
        is_primary=data.is_primary,
        obtained_via=source,
    )


def _ensure_one_primary(supplier: SupplierModel, preferred: SupplierContactModel | None = None) -> None:
    """Exactly one primary contact when there are any: the preferred one if
    given, else the first."""
    contacts = list(supplier.contacts)
    if not contacts:
        return
    primary = preferred if preferred is not None and preferred.is_primary else None
    if primary is None:
        primary = next((c for c in contacts if c.is_primary), contacts[0])
    for c in contacts:
        c.is_primary = c is primary


def build_supplier(data: SupplierCreate, code: str, contact_source: ContactSource) -> SupplierModel:
    supplier = SupplierModel(
        code=code,
        name=data.name,
        approval_status=data.approval_status,
        # No history yet, so neither low nor high.
        risk_level=RiskLevel.MEDIUM,
        categories=data.categories or [],
        gstin=data.gstin,
        state_code=data.state_code,
        total_purchases=0,
        sample_size_transactions=0,
    )
    supplier.contacts = []
    if data.contact is not None:
        contact = new_contact(data.contact, contact_source)
        contact.is_primary = True
        supplier.contacts.append(contact)
    return supplier


async def create_supplier(
    db: AsyncSession, *, data: SupplierCreate, organization_id: str, actor_user_id: str
) -> Supplier:
    existing = await find_duplicate(db, name=data.name, code=data.code)
    if existing is not None:
        raise _duplicate_error(existing, data.name, data.code)

    async def build(code: str) -> SupplierModel:
        supplier = build_supplier(data, data.code or code, ContactSource.ADDED_BY_BUYER)
        db.add(supplier)
        return supplier

    supplier = await numbering.insert_with_number(
        db, build, SupplierModel.code, SUPPLIER_CODE_PREFIX, width=SUPPLIER_CODE_WIDTH
    )
    await record_audit(
        db,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action="supplier.created",
        entity_type="supplier",
        entity_id=supplier.code,
        details={"name": supplier.name},
    )
    await db.commit()
    return await to_schema(db, await _get_orm_or_404(db, supplier.id))


async def update_supplier(
    db: AsyncSession, *, code: str, data: SupplierUpdate, organization_id: str, actor_user_id: str
) -> Supplier:
    supplier = await _get_orm_or_404(db, code)
    fields = data.model_fields_set
    if "gstin" in fields and "state_code" not in fields and data.gstin:
        fields = fields | {"state_code"}
    new_name = data.name if "name" in fields else None
    new_code = data.code if "code" in fields else None
    existing = await find_duplicate(db, name=new_name, code=new_code, exclude_id=supplier.id)
    if existing is not None:
        raise _duplicate_error(existing, new_name, new_code)

    changed: list[str] = []
    for name in sorted(fields):
        value = getattr(data, name)
        if value is None and name in {"name", "code", "categories", "approval_status"}:
            continue
        if getattr(supplier, name) != value:
            setattr(supplier, name, value)
            changed.append(name)
    if changed:
        await record_audit(
            db,
            organization_id=organization_id,
            actor_user_id=actor_user_id,
            action="supplier.updated",
            entity_type="supplier",
            entity_id=supplier.code,
            details={"fields": changed},
        )
    await db.commit()
    return await to_schema(db, await _get_orm_or_404(db, supplier.id))


async def add_contact(
    db: AsyncSession, *, code: str, data: SupplierContactInput, organization_id: str, actor_user_id: str
) -> Supplier:
    supplier = await _get_orm_or_404(db, code)
    contact = new_contact(data, ContactSource.ADDED_BY_BUYER)
    supplier.contacts.append(contact)
    _ensure_one_primary(supplier, contact)
    await record_audit(
        db,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action="supplier_contact.added",
        entity_type="supplier",
        entity_id=supplier.code,
        details={"contact": data.name},
    )
    await db.commit()
    return await to_schema(db, await _get_orm_or_404(db, supplier.id))


def _contact_or_404(supplier: SupplierModel, contact_id: str) -> SupplierContactModel:
    contact = next((c for c in supplier.contacts if c.id == contact_id), None)
    if contact is None:
        raise NotFoundError("That contact isn't on this supplier.", code="contact_not_found")
    return contact


async def update_contact(
    db: AsyncSession,
    *,
    code: str,
    contact_id: str,
    data: SupplierContactUpdate,
    organization_id: str,
    actor_user_id: str,
) -> Supplier:
    supplier = await _get_orm_or_404(db, code)
    contact = _contact_or_404(supplier, contact_id)
    for name in data.model_fields_set:
        value = getattr(data, name)
        if value is None and name in {"name", "is_primary"}:
            continue
        setattr(contact, name, value)
    if not (contact.email or contact.phone):
        raise ConflictError("A contact needs an email address or a WhatsApp number.", code="contact_unreachable")
    _ensure_one_primary(supplier, contact)
    await record_audit(
        db,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action="supplier_contact.updated",
        entity_type="supplier",
        entity_id=supplier.code,
        details={"contact": contact.name, "fields": sorted(data.model_fields_set)},
    )
    await db.commit()
    return await to_schema(db, await _get_orm_or_404(db, supplier.id))


async def remove_contact(
    db: AsyncSession, *, code: str, contact_id: str, organization_id: str, actor_user_id: str
) -> Supplier:
    from app.models.rfq import RFQRecipient

    supplier = await _get_orm_or_404(db, code)
    contact = _contact_or_404(supplier, contact_id)
    # RFQs already sent keep their history; they just stop pointing here.
    for recipient in (await db.execute(select(RFQRecipient).where(RFQRecipient.contact_id == contact.id))).scalars():
        recipient.contact_id = None
    supplier.contacts.remove(contact)
    _ensure_one_primary(supplier)
    await record_audit(
        db,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action="supplier_contact.removed",
        entity_type="supplier",
        entity_id=supplier.code,
        details={"contact": contact.name},
    )
    await db.commit()
    return await to_schema(db, await _get_orm_or_404(db, supplier.id))
