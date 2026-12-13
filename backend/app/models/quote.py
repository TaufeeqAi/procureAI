import enum
import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import JSON, DateTime, Enum, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, utc_now
from app.models.organization import OrgScoped

if TYPE_CHECKING:
    from app.models.requisition import Requisition
    from app.models.supplier import Supplier



class QuoteValidationStatus(enum.StrEnum):
    VALID = "VALID"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    INVALID = "INVALID"


class QuoteSource(enum.StrEnum):
    DOCUMENT = "DOCUMENT"  # read from a quotation document
    SUPPLIER_LINK = "SUPPLIER_LINK"  # typed in by the supplier on their RFQ link


class Quote(OrgScoped, Base):
    __tablename__ = "quotes"
    __table_args__ = (UniqueConstraint("organization_id", "quote_reference", name="uq_quotes_org_quote_reference"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    quote_reference: Mapped[str] = mapped_column(String(30), index=True)
    requisition_id: Mapped[str] = mapped_column(ForeignKey("requisitions.id"), index=True)
    supplier_id: Mapped[str] = mapped_column(ForeignKey("suppliers.id"), index=True)

    source_document_name: Mapped[str] = mapped_column(String(255))
    unit_price_amount: Mapped[float] = mapped_column(Float)
    unit_price_currency: Mapped[str] = mapped_column(String(3), default="INR")
    quantity: Mapped[int] = mapped_column(Integer)
    freight_amount: Mapped[float] = mapped_column(Float)
    freight_currency: Mapped[str] = mapped_column(String(3), default="INR")
    tax_rate_percent: Mapped[float] = mapped_column(Float)
    lead_time_days: Mapped[int] = mapped_column(Integer)
    payment_terms_days: Mapped[int] = mapped_column(Integer)
    validity_days: Mapped[int] = mapped_column(Integer)

    # ExtractedQuoteField[] and QuoteFieldConflict[] — see the JSON-column
    # rationale in models/supplier.py.
    extracted_fields: Mapped[list[dict]] = mapped_column(JSON, default=list)
    conflicts: Mapped[list[dict]] = mapped_column(JSON, default=list)

    validation_status: Mapped[QuoteValidationStatus] = mapped_column(
        Enum(QuoteValidationStatus), default=QuoteValidationStatus.NEEDS_REVIEW
    )
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    sourcing_event_id: Mapped[str | None] = mapped_column(ForeignKey("sourcing_events.id"), nullable=True, index=True)
    rfq_recipient_id: Mapped[str | None] = mapped_column(ForeignKey("rfq_recipients.id"), nullable=True)
    submitted_via: Mapped[QuoteSource] = mapped_column(Enum(QuoteSource), default=QuoteSource.DOCUMENT)
    submitted_by_name: Mapped[str | None] = mapped_column(String(200), nullable=True)

    # GST. `tax_rate_percent` above is the GST rate; these decide whether it
    # splits into CGST + SGST (same state) or is charged as IGST.
    hsn_code: Mapped[str | None] = mapped_column(String(8), nullable=True)
    supplier_gstin: Mapped[str | None] = mapped_column(String(15), nullable=True)
    supplier_state_code: Mapped[str | None] = mapped_column(String(2), nullable=True)
    delivery_state_code: Mapped[str | None] = mapped_column(String(2), nullable=True)

    # Written by the supplier. Passed to the AI only as marked, untrusted data.
    remarks: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Problems found when the quote came in (e.g. an unusual GST rate for
    # its HSN code), as [{"code", "message"}]. Any check sends the quote to
    # NEEDS_REVIEW until a buyer marks it reviewed.
    checks: Mapped[list[dict]] = mapped_column(JSON, default=list)
    reviewed_by_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Landed cost is deliberately NOT stored here — it is always computed
    # on read by app/calculations/pricing.py from the fields above, the
    # same rule the frontend enforces with lib/utils/pricing.ts. Storing a
    # derived total invites the exact drift bug documented in
    # docs/architecture/roadmap.md's project history.

    requisition: Mapped["Requisition"] = relationship(back_populates="quotes")
    supplier: Mapped["Supplier"] = relationship(back_populates="quotes")
