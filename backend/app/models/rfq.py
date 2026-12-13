import enum
import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import JSON, DateTime, Enum, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, utc_now
from app.models.organization import OrgScoped

if TYPE_CHECKING:
    from app.models.communication import CommunicationMessage
    from app.models.requisition import Requisition
    from app.models.supplier import Supplier, SupplierContact



class RFQRecipientStatus(enum.StrEnum):
    SENT = "SENT"
    DELIVERED = "DELIVERED"
    OPENED = "OPENED"
    RESPONDED = "RESPONDED"
    PARTIAL = "PARTIAL"
    NO_RESPONSE = "NO_RESPONSE"
    ESCALATED = "ESCALATED"
    DECLINED = "DECLINED"


class MessageSender(enum.StrEnum):
    BUYER = "BUYER"
    SUPPLIER = "SUPPLIER"
    AI_DRAFT = "AI_DRAFT"


class ResponseCompleteness(enum.StrEnum):
    COMPLETE = "COMPLETE"
    PARTIAL = "PARTIAL"
    AWAITING = "AWAITING"


class RFQ(OrgScoped, Base):
    __tablename__ = "rfqs"
    __table_args__ = (
        UniqueConstraint("organization_id", "rfq_number", name="uq_rfqs_org_rfq_number"),
        UniqueConstraint("organization_id", "idempotency_key", name="uq_rfqs_org_idempotency_key"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    rfq_number: Mapped[str] = mapped_column(String(30), index=True)
    requisition_id: Mapped[str] = mapped_column(ForeignKey("requisitions.id"), index=True)
    material_name: Mapped[str] = mapped_column(String(200))
    due_date: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    sourcing_event_id: Mapped[str | None] = mapped_column(ForeignKey("sourcing_events.id"), nullable=True, index=True)
    # The buyer's message to suppliers, shown on the quote page.
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    # From the client's Idempotency-Key header, so a retried "Send" can't
    # create a second RFQ.
    idempotency_key: Mapped[str | None] = mapped_column(String(100), nullable=True)

    requisition: Mapped["Requisition"] = relationship(back_populates="rfqs")
    recipients: Mapped[list["RFQRecipient"]] = relationship(
        back_populates="rfq", cascade="all, delete-orphan", order_by="RFQRecipient.id"
    )


class RFQRecipient(OrgScoped, Base):
    """
    One row per (RFQ, supplier) pair. This doubles as the frontend's
    `SupplierResponseThread` grouping key — deliberately, rather than
    introducing a separate "thread" table, since a thread's identity *is*
    exactly "this supplier, responding to this RFQ." Extraction fields and
    completeness live here rather than on a child table for the same
    reason the JSON columns exist elsewhere: nothing queries into
    individual extracted fields via SQL today.
    """

    __tablename__ = "rfq_recipients"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    rfq_id: Mapped[str] = mapped_column(ForeignKey("rfqs.id"), index=True)
    supplier_id: Mapped[str] = mapped_column(ForeignKey("suppliers.id"), index=True)

    status: Mapped[RFQRecipientStatus] = mapped_column(Enum(RFQRecipientStatus), default=RFQRecipientStatus.SENT)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reminders_sent: Mapped[int] = mapped_column(Integer, default=0)

    extracted_fields: Mapped[list[dict]] = mapped_column(JSON, default=list)
    completeness: Mapped[ResponseCompleteness] = mapped_column(
        Enum(ResponseCompleteness), default=ResponseCompleteness.AWAITING
    )

    # Who the RFQ went to, and how.
    contact_id: Mapped[str | None] = mapped_column(ForeignKey("supplier_contacts.id"), nullable=True)
    delivery_channel: Mapped[str | None] = mapped_column(String(20), nullable=True)  # EMAIL, WHATSAPP, LINK
    delivery_status: Mapped[str | None] = mapped_column(String(20), nullable=True)  # SENT, FAILED, NOT_SENT
    delivery_error: Mapped[str | None] = mapped_column(String(300), nullable=True)
    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    declined_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decline_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_reminded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    rfq: Mapped["RFQ"] = relationship(back_populates="recipients")
    supplier: Mapped["Supplier"] = relationship(back_populates="rfq_recipients")
    contact: Mapped["SupplierContact | None"] = relationship()
    links: Mapped[list["RFQLink"]] = relationship(
        back_populates="recipient", cascade="all, delete-orphan", order_by="RFQLink.created_at"
    )
    messages: Mapped[list["CommunicationMessage"]] = relationship(
        back_populates="recipient", cascade="all, delete-orphan", order_by="CommunicationMessage.sent_at"
    )


class RFQLink(OrgScoped, Base):
    """A supplier's private link to one RFQ. The link holds a random token;
    only its SHA-256 hash is stored. Issuing a new link (a reminder, or the
    buyer asking for one) revokes the previous one, so at most one link per
    supplier works at a time."""

    __tablename__ = "rfq_links"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    recipient_id: Mapped[str] = mapped_column(ForeignKey("rfq_recipients.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)

    recipient: Mapped["RFQRecipient"] = relationship(back_populates="links")
