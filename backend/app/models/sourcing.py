"""
The records that tie one purchase together, and the files and consents that
come with it.

A **sourcing event** is the parent of everything bought against one
requisition: its RFQs, the quotes that came back, the award, and later the
purchase order and deliveries. Outcome data (on-time delivery, quality,
savings) links back through this one id.
"""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, utc_now
from app.models.organization import OrgScoped

if TYPE_CHECKING:
    from app.models.requisition import Requisition


class SourcingEvent(OrgScoped, Base):
    __tablename__ = "sourcing_events"
    __table_args__ = (UniqueConstraint("requisition_id", name="uq_sourcing_events_requisition_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    requisition_id: Mapped[str] = mapped_column(ForeignKey("requisitions.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    awarded_supplier_id: Mapped[str | None] = mapped_column(ForeignKey("suppliers.id"), nullable=True)
    awarded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    requisition: Mapped["Requisition"] = relationship(back_populates="sourcing_event")


class Attachment(OrgScoped, Base):
    """A file attached to a record: a drawing on a requisition, or a
    supplier's quotation. The file itself is in object storage under
    `storage_key`, which never contains the uploaded file name."""

    __tablename__ = "attachments"
    __table_args__ = (Index("ix_attachments_entity", "entity_type", "entity_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    entity_type: Mapped[str] = mapped_column(String(30))  # requisition, quote
    entity_id: Mapped[str] = mapped_column(String(36))
    storage_key: Mapped[str] = mapped_column(String(300), unique=True)
    file_name: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(Integer)
    uploaded_via: Mapped[str] = mapped_column(String(20))  # BUYER, SUPPLIER
    uploaded_by_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    # Set for a supplier's upload, which may come before their quote exists.
    rfq_recipient_id: Mapped[str | None] = mapped_column(ForeignKey("rfq_recipients.id"), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class Consent(OrgScoped, Base):
    """Someone agreeing to a privacy notice, with the exact text they saw."""

    __tablename__ = "consents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    rfq_recipient_id: Mapped[str | None] = mapped_column(ForeignKey("rfq_recipients.id"), nullable=True, index=True)
    subject_name: Mapped[str] = mapped_column(String(200))
    subject_email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    purpose: Mapped[str] = mapped_column(String(300))
    notice_version: Mapped[str] = mapped_column(String(30))
    notice_text: Mapped[str] = mapped_column(Text)
    accepted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
