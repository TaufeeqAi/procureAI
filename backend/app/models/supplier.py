import enum
import uuid
from datetime import date, datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, utc_now
from app.models.organization import OrgScoped

if TYPE_CHECKING:
    from app.models.purchase_order import PurchaseOrder
    from app.models.quote import Quote
    from app.models.rfq import RFQRecipient
    from app.models.user import User



class SupplierApprovalStatus(enum.StrEnum):
    APPROVED = "APPROVED"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    SUSPENDED = "SUSPENDED"


class RiskLevel(enum.StrEnum):
    """Shared across Supplier, Delivery, and AI risk flags — one enum,
    defined once, imported everywhere it's used (mirrors
    frontend/types/common.ts `RiskLevel` being a single shared union
    rather than being redefined per domain object)."""

    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class Supplier(OrgScoped, Base):
    __tablename__ = "suppliers"
    __table_args__ = (UniqueConstraint("organization_id", "code", name="uq_suppliers_org_code"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    code: Mapped[str] = mapped_column(String(50), index=True)
    name: Mapped[str] = mapped_column(String(200))
    approval_status: Mapped[SupplierApprovalStatus] = mapped_column(Enum(SupplierApprovalStatus))
    risk_level: Mapped[RiskLevel] = mapped_column(Enum(RiskLevel))

    # A plain JSON list of strings (frontend `categories: string[]`) —
    # not normalized into a join table because nothing in this system
    # queries "all suppliers in category X" yet; see
    # docs/architecture/backend-contract-parity.md for the general rule
    # this follows.
    categories: Mapped[list[str]] = mapped_column(JSON, default=list)

    # For GST: the supplier's state decides CGST + SGST versus IGST. The
    # first two digits of a GSTIN are its state code.
    gstin: Mapped[str | None] = mapped_column(String(15), nullable=True)
    state_code: Mapped[str | None] = mapped_column(String(2), nullable=True)

    # SupplierPerformanceMetrics, flattened onto the supplier row rather
    # than a separate table — there is exactly one current performance
    # snapshot per supplier today (no history table yet), so a 1:1 table
    # would only add a join with no query this system performs.
    on_time_delivery_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    quality_acceptance_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    response_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    average_unit_price_amount: Mapped[float | None] = mapped_column(Float, nullable=True)
    average_unit_price_currency: Mapped[str | None] = mapped_column(String(3), nullable=True)
    total_purchases: Mapped[int] = mapped_column(Integer, default=0)
    sample_size_units: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sample_size_transactions: Mapped[int] = mapped_column(Integer, default=0)
    performance_measured_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # SupplierScoreBreakdown — deterministic truth-engine output. These
    # columns hold seeded values; live scores are computed by
    # app/calculations/supplier_score.py and are never AI-generated — see
    # docs/architecture/decisions/supplier-score.md.
    score_overall: Mapped[float | None] = mapped_column(Float, nullable=True)
    score_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    score_quality: Mapped[float | None] = mapped_column(Float, nullable=True)
    score_delivery: Mapped[float | None] = mapped_column(Float, nullable=True)
    score_commercial: Mapped[float | None] = mapped_column(Float, nullable=True)
    score_config_version: Mapped[str | None] = mapped_column(String(50), nullable=True)

    users: Mapped[list["User"]] = relationship(back_populates="supplier")
    quotes: Mapped[list["Quote"]] = relationship(back_populates="supplier")
    rfq_recipients: Mapped[list["RFQRecipient"]] = relationship(back_populates="supplier")
    purchase_orders: Mapped[list["PurchaseOrder"]] = relationship(back_populates="supplier")
    contacts: Mapped[list["SupplierContact"]] = relationship(
        back_populates="supplier",
        cascade="all, delete-orphan",
        order_by=lambda: (SupplierContact.is_primary.desc(), SupplierContact.created_at),
    )
    price_history: Mapped[list["SupplierPriceHistoryPoint"]] = relationship(
        back_populates="supplier", cascade="all, delete-orphan", order_by="SupplierPriceHistoryPoint.occurred_on"
    )
    transactions: Mapped[list["SupplierTransactionRecord"]] = relationship(
        back_populates="supplier", cascade="all, delete-orphan", order_by="SupplierTransactionRecord.occurred_on.desc()"
    )


class ContactSource(enum.StrEnum):
    """How the buyer came to have a contact's details, recorded for DPDP."""

    ADDED_BY_BUYER = "ADDED_BY_BUYER"
    IMPORTED = "IMPORTED"


class SupplierContact(OrgScoped, Base):
    """A person at a supplier whom the buyer sends RFQs to. These are the
    buyer company's own records: they are used only to send that company's
    RFQs and are never shared with other companies."""

    __tablename__ = "supplier_contacts"
    __table_args__ = (
        CheckConstraint("email IS NOT NULL OR phone IS NOT NULL", name="ck_supplier_contacts_email_or_phone"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    supplier_id: Mapped[str] = mapped_column(ForeignKey("suppliers.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    # WhatsApp-capable number, digits only, with country code (e.g. 919876543210).
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)
    obtained_via: Mapped[ContactSource] = mapped_column(Enum(ContactSource))
    obtained_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    supplier: Mapped["Supplier"] = relationship(back_populates="contacts")


class SupplierPriceHistoryPoint(OrgScoped, Base):
    """
    Mirrors the frontend's `SupplierPricePoint[]` — seeded as flat rows
    per supplier, the same way lib/mock/queries.ts hand-authored this data
    as a literal array rather than deriving it from purchase-order
    history. A real derivation from PurchaseOrder + POLineItem rows is a
    reasonable future enhancement; this table matches what the frontend
    already proved out, not more.
    """

    __tablename__ = "supplier_price_history"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    supplier_id: Mapped[str] = mapped_column(ForeignKey("suppliers.id"), index=True)
    occurred_on: Mapped[date] = mapped_column(Date)
    unit_price_amount: Mapped[float] = mapped_column(Float)
    unit_price_currency: Mapped[str] = mapped_column(String(3), default="INR")
    po_reference: Mapped[str] = mapped_column(String(30))

    supplier: Mapped["Supplier"] = relationship(back_populates="price_history")


class SupplierTransactionRecord(OrgScoped, Base):
    """Mirrors the frontend's `SupplierTransaction[]` — see
    SupplierPriceHistoryPoint's docstring for why this is a seeded flat
    table rather than a PO/delivery derivation."""

    __tablename__ = "supplier_transactions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    supplier_id: Mapped[str] = mapped_column(ForeignKey("suppliers.id"), index=True)
    po_reference: Mapped[str] = mapped_column(String(30))
    material_name: Mapped[str] = mapped_column(String(200))
    unit_price_amount: Mapped[float] = mapped_column(Float)
    unit_price_currency: Mapped[str] = mapped_column(String(3), default="INR")
    delivered_on_time: Mapped[bool] = mapped_column(Boolean)
    quality_accepted: Mapped[bool] = mapped_column(Boolean)
    occurred_on: Mapped[date] = mapped_column(Date)

    supplier: Mapped["Supplier"] = relationship(back_populates="transactions")
