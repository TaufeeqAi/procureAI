"""
The supplier's quote page, reached by their private link without signing in.

A request carries the link's token (in the X-RFQ-Token header). The token
is hashed and looked up before any company is known, the one query here
that runs as the table owner, and its row says which company the link
belongs to. The session is then scoped to that company, so everything else
runs under row-level security like any signed-in request.

A link that was replaced, has expired, or belongs to a closed RFQ answers
410 with a message the supplier can act on; an unknown or altered token
answers 404. Each link allows one quote: a second submission is refused.
"""

import re
from datetime import UTC, datetime

from fastapi import UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.calculations.gst import check_quote, needs_review
from app.core.config import get_settings
from app.core.exceptions import ConflictError, GoneError, InvalidInputError, NotFoundError
from app.core.india import STATE_CODES
from app.core.tenancy import set_session_organization
from app.models.communication import CommunicationMessage
from app.models.notification import Notification, NotificationSeverity
from app.models.organization import Organization
from app.models.quote import Quote, QuoteSource, QuoteValidationStatus
from app.models.requisition import PRStatus
from app.models.rfq import RFQ, MessageSender, ResponseCompleteness, RFQLink, RFQRecipient, RFQRecipientStatus
from app.models.sourcing import Consent
from app.schemas.attachment import AttachmentLink
from app.schemas.common import Money
from app.schemas.rfq import (
    PrivacyNotice,
    SupplierDeclineInput,
    SupplierQuoteInput,
    SupplierRFQView,
    SupplierSubmittedQuote,
)
from app.services import attachment_service, numbering
from app.services.audit_service import record_audit
from app.services.organization_service import hash_token
from app.services.privacy import NOTICE_VERSION, supplier_notice
from app.services.storage import uploads_enabled

TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9_-]{43}$")
# Quotes are accepted while the buyer is still deciding.
OPEN_STATUSES = frozenset(
    {
        PRStatus.READY_FOR_SOURCING,
        PRStatus.RFQ_IN_PROGRESS,
        PRStatus.RESPONSES_RECEIVED,
        PRStatus.ANALYSIS_READY,
    }
)
INVALID_LINK = "This link isn't valid. Check that you opened the whole link from the buyer's message."


def _now() -> datetime:
    return datetime.now(UTC)


def _date(value: datetime) -> str:
    return value.strftime("%d %b %Y").lstrip("0")


async def _resolve(db: AsyncSession, token: str | None) -> tuple[RFQRecipient, Organization]:
    if not token or not TOKEN_PATTERN.match(token):
        raise NotFoundError(INVALID_LINK, code="link_invalid")
    # No company is known yet, so this lookup runs as the owner; it is
    # filtered by the token's hash alone.
    link = (await db.execute(select(RFQLink).where(RFQLink.token_hash == hash_token(token)))).scalar_one_or_none()
    if link is None:
        raise NotFoundError(INVALID_LINK, code="link_invalid")
    await set_session_organization(db, link.organization_id)

    if link.revoked_at is not None:
        raise GoneError(
            "This link has been replaced by a newer one. Use the most recent link the buyer sent you.",
            code="link_replaced",
        )
    if link.expires_at <= _now():
        raise GoneError(
            f"Quotes for this RFQ closed on {_date(link.expires_at)}. Contact the buyer if you still want to quote.",
            code="link_expired",
        )
    recipient = (
        await db.execute(
            select(RFQRecipient)
            .where(RFQRecipient.id == link.recipient_id)
            .options(
                selectinload(RFQRecipient.rfq).selectinload(RFQ.requisition),
                selectinload(RFQRecipient.supplier),
                selectinload(RFQRecipient.contact),
            )
        )
    ).scalar_one()
    organization = await db.get(Organization, link.organization_id)
    return recipient, organization


async def _submitted_quote(db: AsyncSession, recipient: RFQRecipient) -> Quote | None:
    return (
        await db.execute(select(Quote).where(Quote.rfq_recipient_id == recipient.id))
    ).scalar_one_or_none()


async def _view(
    db: AsyncSession, recipient: RFQRecipient, organization: Organization, quote: Quote | None
) -> SupplierRFQView:
    rfq = recipient.rfq
    pr = rfq.requisition
    status = RFQRecipientStatus(recipient.status)
    state = "SUBMITTED" if quote is not None else "DECLINED" if status == RFQRecipientStatus.DECLINED else "OPEN"
    submitted = None
    if quote is not None:
        submitted = SupplierSubmittedQuote(
            quote_reference=quote.quote_reference,
            unit_price=Money(currency=quote.unit_price_currency, amount=quote.unit_price_amount),
            quantity=quote.quantity,
            freight=Money(currency=quote.freight_currency, amount=quote.freight_amount),
            gst_rate_percent=quote.tax_rate_percent,
            hsn_code=quote.hsn_code,
            lead_time_days=quote.lead_time_days,
            payment_terms_days=quote.payment_terms_days,
            validity_days=quote.validity_days,
            remarks=quote.remarks,
            submitted_at=quote.received_at,
            submitted_by_name=quote.submitted_by_name,
        )
    return SupplierRFQView(
        buyer_company=organization.name,
        rfq_number=rfq.rfq_number,
        supplier_name=recipient.supplier.name,
        material_name=pr.material_name,
        part_code=pr.part_code,
        quantity=pr.quantity,
        unit=pr.unit,
        required_date=pr.required_date,
        delivery_state=STATE_CODES.get(pr.delivery_state_code or ""),
        drawing_reference=pr.drawing_reference if pr.drawing_required else None,
        notes=rfq.notes,
        due_date=rfq.due_date,
        state=state,
        submitted_quote=submitted,
        declined_reason=recipient.decline_reason,
        privacy_notice=PrivacyNotice(version=NOTICE_VERSION, text=supplier_notice(organization.name, rfq.rfq_number)),
        contact_name=recipient.contact.name if recipient.contact else None,
        uploads_enabled=uploads_enabled(),
        drawings=[attachment_service.to_schema(a) for a in await _drawings(db, recipient)],
        files=[
            attachment_service.to_schema(a)
            for a in await attachment_service.list_for(db, entity_type="rfq_recipient", entity_id=recipient.id)
        ],
        max_upload_mb=get_settings().max_upload_mb,
        accepted_files=attachment_service.ACCEPTED,
    )


async def _drawings(db: AsyncSession, recipient: RFQRecipient) -> list:
    rows = await attachment_service.list_for(db, entity_type="requisition", entity_id=recipient.rfq.requisition_id)
    return [a for a in rows if a.uploaded_via == "BUYER"]


async def view(db: AsyncSession, token: str | None, *, preview: bool = False) -> SupplierRFQView:
    """What the supplier sees. The first visit marks the RFQ as opened,
    unless it is the buyer previewing the page."""
    recipient, organization = await _resolve(db, token)
    quote = await _submitted_quote(db, recipient)
    if quote is None and RFQRecipientStatus(recipient.status) != RFQRecipientStatus.DECLINED:
        # Someone who answered can still see their answer once it closes.
        _ensure_open(recipient)
    if recipient.opened_at is None and not preview:
        recipient.opened_at = _now()
        if RFQRecipientStatus(recipient.status) in (RFQRecipientStatus.SENT, RFQRecipientStatus.DELIVERED):
            recipient.status = RFQRecipientStatus.OPENED
        await db.commit()
    return await _view(db, recipient, organization, quote)


def _ensure_open(recipient: RFQRecipient) -> None:
    pr = recipient.rfq.requisition
    if PRStatus(pr.status) not in OPEN_STATUSES:
        raise GoneError("The buyer has closed this RFQ, so it no longer takes quotes.", code="rfq_closed")


def _money(amount: float) -> str:
    return f"₹{amount:,.2f}".replace(".00", "")


async def submit_quote(db: AsyncSession, token: str | None, data: SupplierQuoteInput) -> SupplierRFQView:
    recipient, organization = await _resolve(db, token)
    _ensure_open(recipient)
    if await _submitted_quote(db, recipient) is not None:
        raise ConflictError(
            "A quote has already been submitted with this link. Contact the buyer to change it.",
            code="quote_already_submitted",
        )
    if RFQRecipientStatus(recipient.status) == RFQRecipientStatus.DECLINED:
        raise ConflictError(
            "You declined this RFQ. Contact the buyer if you'd like to quote after all.", code="rfq_declined"
        )
    if not data.accept_privacy_notice or data.notice_version != NOTICE_VERSION:
        raise InvalidInputError(
            "Please read and accept the privacy notice to send your quote.", code="consent_required"
        )

    rfq = recipient.rfq
    pr = rfq.requisition
    supplier = recipient.supplier
    now = _now()
    supplier_state = data.supplier_gstin[:2] if data.supplier_gstin else supplier.state_code
    checks = [
        c.as_dict()
        for c in check_quote(
            hsn_code=data.hsn_code,
            gst_rate=data.gst_rate_percent,
            quantity=data.quantity,
            requested_quantity=pr.quantity,
            unit=pr.unit,
            supplier_state=supplier_state,
            delivery_state=pr.delivery_state_code,
        )
    ]

    async def build(number: str) -> Quote:
        quote = Quote(
            quote_reference=number,
            requisition_id=pr.id,
            supplier_id=supplier.id,
            source_document_name="Quote form (supplier link)",
            unit_price_amount=data.unit_price,
            unit_price_currency="INR",
            quantity=data.quantity,
            freight_amount=data.freight,
            freight_currency="INR",
            tax_rate_percent=data.gst_rate_percent,
            lead_time_days=data.lead_time_days,
            payment_terms_days=data.payment_terms_days,
            validity_days=data.validity_days,
            extracted_fields=[
                {"field": "unitPrice", "label": "Unit price", "value": _money(data.unit_price), "confidence": 1.0},
                {"field": "quantity", "label": "Quantity", "value": f"{data.quantity:,}", "confidence": 1.0},
                {"field": "freight", "label": "Freight", "value": _money(data.freight), "confidence": 1.0},
                {"field": "gst", "label": "GST", "value": f"{data.gst_rate_percent:g}%", "confidence": 1.0},
                {"field": "leadTime", "label": "Lead time", "value": f"{data.lead_time_days} days", "confidence": 1.0},
                {
                    "field": "paymentTerms",
                    "label": "Payment",
                    "value": f"{data.payment_terms_days} days",
                    "confidence": 1.0,
                },
            ],
            conflicts=[],
            validation_status=(
                QuoteValidationStatus.NEEDS_REVIEW if needs_review(checks) else QuoteValidationStatus.VALID
            ),
            received_at=now,
            sourcing_event_id=rfq.sourcing_event_id,
            rfq_recipient_id=recipient.id,
            submitted_via=QuoteSource.SUPPLIER_LINK,
            submitted_by_name=data.contact_name,
            hsn_code=data.hsn_code,
            supplier_gstin=data.supplier_gstin,
            supplier_state_code=supplier_state,
            delivery_state_code=pr.delivery_state_code,
            remarks=data.remarks,
            checks=checks,
        )
        db.add(quote)
        return quote

    quote = await numbering.insert_with_number(db, build, Quote.quote_reference, numbering.year_prefix("QT"))

    recipient.status = RFQRecipientStatus.RESPONDED
    recipient.responded_at = now
    recipient.completeness = ResponseCompleteness.COMPLETE
    if pr.status == PRStatus.RFQ_IN_PROGRESS:
        pr.status = PRStatus.RESPONSES_RECEIVED

    db.add(
        Consent(
            rfq_recipient_id=recipient.id,
            subject_name=data.contact_name,
            subject_email=data.contact_email,
            purpose=f"Quotation for {rfq.rfq_number}",
            notice_version=NOTICE_VERSION,
            notice_text=supplier_notice(organization.name, rfq.rfq_number),
            accepted_at=now,
        )
    )
    summary = (
        f"Quote {quote.quote_reference} submitted online by {data.contact_name}: {_money(data.unit_price)} per "
        f"{pr.unit} for {data.quantity:,}, freight {_money(data.freight)}, GST {data.gst_rate_percent:g}%, "
        f"lead time {data.lead_time_days} days, payment {data.payment_terms_days} days."
    )
    if data.remarks:
        summary += f"\n\nSupplier's remarks: {data.remarks}"
    db.add(
        CommunicationMessage(
            recipient_id=recipient.id, sender=MessageSender.SUPPLIER, body=summary, sent_at=now, requires_approval=False
        )
    )
    db.add(
        Notification(
            severity=NotificationSeverity.INFORMATION,
            title=f"Quote from {supplier.name}",
            message=(
                f"{supplier.name} quoted {_money(data.unit_price)} per {pr.unit} "
                f"on {rfq.rfq_number} ({pr.pr_number})."
            ),
            entity_href=f"/requisitions/{pr.pr_number}/quotes",
            created_at=now,
            read=False,
        )
    )
    await record_audit(
        db,
        organization_id=organization.id,
        actor_user_id=None,
        action="quote.submitted",
        entity_type="quote",
        entity_id=quote.quote_reference,
        details={"rfq": rfq.rfq_number, "supplier": supplier.name, "by": data.contact_name},
    )
    await db.commit()
    return await _view(db, recipient, organization, quote)


async def decline(db: AsyncSession, token: str | None, data: SupplierDeclineInput) -> SupplierRFQView:
    recipient, organization = await _resolve(db, token)
    _ensure_open(recipient)
    if await _submitted_quote(db, recipient) is not None:
        raise ConflictError("You've already quoted. Contact the buyer to withdraw it.", code="quote_already_submitted")
    if RFQRecipientStatus(recipient.status) != RFQRecipientStatus.DECLINED:
        now = _now()
        recipient.status = RFQRecipientStatus.DECLINED
        recipient.declined_at = now
        recipient.decline_reason = data.reason.strip() if data.reason and data.reason.strip() else None
        db.add(
            Notification(
                severity=NotificationSeverity.INFORMATION,
                title=f"{recipient.supplier.name} declined",
                message=f"{recipient.supplier.name} won't quote on {recipient.rfq.rfq_number}.",
                entity_href=f"/rfqs/{recipient.rfq.rfq_number}",
                created_at=now,
                read=False,
            )
        )
        await record_audit(
            db,
            organization_id=organization.id,
            actor_user_id=None,
            action="rfq.declined",
            entity_type="rfq",
            entity_id=recipient.rfq.rfq_number,
            details={"supplier": recipient.supplier.name},
        )
        await db.commit()
    return await _view(db, recipient, organization, None)


def _ensure_can_attach(recipient: RFQRecipient, quote: Quote | None) -> None:
    _ensure_open(recipient)
    if quote is not None:
        raise ConflictError(
            "Your quote has been sent, so files can't be changed. Email anything else to the buyer.",
            code="quote_already_submitted",
        )
    if RFQRecipientStatus(recipient.status) == RFQRecipientStatus.DECLINED:
        raise ConflictError("You declined this RFQ.", code="rfq_declined")


async def upload_file(db: AsyncSession, token: str | None, file: UploadFile) -> SupplierRFQView:
    """Attach a document (a formal quotation, a datasheet) before sending the quote."""
    recipient, organization = await _resolve(db, token)
    _ensure_can_attach(recipient, await _submitted_quote(db, recipient))
    attachment = await attachment_service.store(
        db,
        file,
        organization_id=organization.id,
        entity_type="rfq_recipient",
        entity_id=recipient.id,
        limit=attachment_service.MAX_PER_SUPPLIER,
        uploaded_via="SUPPLIER",
        rfq_recipient_id=recipient.id,
    )
    await record_audit(
        db,
        organization_id=organization.id,
        actor_user_id=None,
        action="attachment.uploaded",
        entity_type="rfq",
        entity_id=recipient.rfq.rfq_number,
        details={"supplier": recipient.supplier.name, "file": attachment.file_name, "bytes": attachment.size_bytes},
    )
    await db.commit()
    return await _view(db, recipient, organization, None)


async def remove_file(db: AsyncSession, token: str | None, attachment_id: str) -> SupplierRFQView:
    recipient, organization = await _resolve(db, token)
    _ensure_can_attach(recipient, await _submitted_quote(db, recipient))
    attachment = await attachment_service.get(db, attachment_id)
    if attachment.entity_type != "rfq_recipient" or attachment.entity_id != recipient.id:
        raise NotFoundError("That file isn't here.", code="attachment_not_found")
    await attachment_service.remove(db, attachment)
    return await _view(db, recipient, organization, None)


async def file_link(db: AsyncSession, token: str | None, attachment_id: str, local_base: str) -> AttachmentLink:
    """The buyer's drawings for this RFQ, or the supplier's own uploads."""
    recipient, _organization = await _resolve(db, token)
    attachment = await attachment_service.get(db, attachment_id)
    own = attachment.entity_type == "rfq_recipient" and attachment.entity_id == recipient.id
    drawing = (
        attachment.entity_type == "requisition"
        and attachment.entity_id == recipient.rfq.requisition_id
        and attachment.uploaded_via == "BUYER"
    )
    if not (own or drawing):
        raise NotFoundError("That file isn't here.", code="attachment_not_found")
    return attachment_service.download_link(attachment, local_base)
