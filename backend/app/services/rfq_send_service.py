"""
Sending RFQs to suppliers, and their private links.

Each supplier on an RFQ gets a link holding a random 32-byte token; only the
token's SHA-256 hash is stored (`RFQLink`), so a database leak can't be used
to quote as someone else. A link expires at the RFQ's deadline. Issuing a
new one (a reminder, or the buyer asking for it) revokes the old one.

Sending is one unsafe action guarded by the Idempotency-Key header: a
retried "Send" returns the RFQ already created instead of a second one.
The RFQ is committed before any email goes out, and a failed email never
undoes it: the buyer can always copy the link or share it on WhatsApp.
"""

import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.core.exceptions import ConflictError, InvalidInputError, NotFoundError
from app.models.communication import CommunicationMessage
from app.models.organization import Organization
from app.models.requisition import PRStatus
from app.models.rfq import RFQ, MessageSender, ResponseCompleteness, RFQLink, RFQRecipient, RFQRecipientStatus
from app.models.supplier import Supplier, SupplierApprovalStatus
from app.models.user import User
from app.schemas.rfq import ReminderResult, RFQCreate, RFQSendResult, SupplierLink
from app.services import numbering, requisition_service, rfq_service
from app.services.audit_service import record_audit
from app.services.email_service import EmailNotSent, email_enabled, rfq_email, send_email
from app.services.organization_service import hash_token

TOKEN_BYTES = 32
# A reissued link stays open at least this long, even past the deadline, so
# a late supplier can still quote when the buyer allows it.
REISSUED_LINK_MIN_DAYS = 3
MIN_LEAD = timedelta(hours=1)
MAX_LEAD = timedelta(days=90)
# Statuses from which an RFQ can go out: once ready, and while quotes come in.
SOURCEABLE = frozenset({PRStatus.READY_FOR_SOURCING, PRStatus.RFQ_IN_PROGRESS, PRStatus.RESPONSES_RECEIVED})
ANSWERED = frozenset({RFQRecipientStatus.RESPONDED, RFQRecipientStatus.DECLINED})


def _now() -> datetime:
    return datetime.now(UTC)


def link_url(token: str) -> str:
    """The supplier's page. The token goes in the fragment, which browsers
    never send to a server, so it stays out of request logs and Referer
    headers; the page passes it to the API in a header."""
    base = get_settings().public_frontend_url or ""
    return f"{base}/q#{token}"


def issue_link(recipient: RFQRecipient, expires_at: datetime, created_by_id: str | None) -> tuple[str, RFQLink]:
    """A new link for `recipient`, revoking any that still work."""
    now = _now()
    for existing in recipient.links:
        if existing.revoked_at is None:
            existing.revoked_at = now
    token = secrets.token_urlsafe(TOKEN_BYTES)
    link = RFQLink(token_hash=hash_token(token), expires_at=expires_at, created_by_id=created_by_id)
    recipient.links.append(link)
    return token, link


def _due_text(due: datetime) -> str:
    # Suppliers are in India; show the deadline in IST.
    ist = due.astimezone(UTC) + timedelta(hours=5, minutes=30)
    return ist.strftime("%d %b %Y, %I:%M %p IST").lstrip("0")


async def _load_suppliers(db: AsyncSession, ids: list[str]) -> dict[str, Supplier]:
    rows = (
        await db.execute(select(Supplier).where(Supplier.id.in_(ids)).options(selectinload(Supplier.contacts)))
    ).scalars()
    return {s.id: s for s in rows}


async def load_rfq(db: AsyncSession, rfq_number: str) -> RFQ:
    rfq = (
        await db.execute(
            select(RFQ)
            .where(RFQ.rfq_number == rfq_number)
            .options(
                selectinload(RFQ.requisition),
                selectinload(RFQ.recipients).selectinload(RFQRecipient.supplier),
                selectinload(RFQ.recipients).selectinload(RFQRecipient.contact),
                selectinload(RFQ.recipients).selectinload(RFQRecipient.links),
            )
        )
    ).scalar_one_or_none()
    if rfq is None:
        raise NotFoundError(f"RFQ {rfq_number} not found", code="rfq_not_found")
    return rfq


def _recipient(rfq: RFQ, supplier_id: str) -> RFQRecipient:
    recipient = next((r for r in rfq.recipients if r.supplier_id == supplier_id), None)
    if recipient is None:
        raise NotFoundError("That supplier isn't on this RFQ.", code="recipient_not_found")
    return recipient


def _email_for(
    recipient: RFQRecipient, *, rfq: RFQ, organization: Organization, actor: User | None, token: str, reminder: bool
):
    contact = recipient.contact
    pr = rfq.requisition
    return rfq_email(
        to=contact.email,
        contact_name=contact.name,
        buyer_company=organization.name,
        buyer_person=actor.name if actor else None,
        reply_to=actor.email if actor else None,
        rfq_number=rfq.rfq_number,
        material=rfq.material_name,
        quantity=pr.quantity,
        unit=pr.unit,
        due=_due_text(rfq.due_date),
        link=link_url(token),
        reminder=reminder,
    )


def _link_result(
    recipient: RFQRecipient, token: str, link: RFQLink, delivery: str, message: str | None
) -> SupplierLink:
    contact = recipient.contact
    return SupplierLink(
        supplier_id=recipient.supplier_id,
        supplier_name=recipient.supplier.name,
        contact_name=contact.name if contact else None,
        email=contact.email if contact else None,
        phone=contact.phone if contact else None,
        url=link_url(token),
        expires_at=link.expires_at,
        delivery=delivery,
        message=message,
    )


async def _deliver(
    recipient: RFQRecipient,
    *,
    rfq: RFQ,
    organization: Organization,
    actor: User | None,
    token: str,
    reminder: bool,
) -> tuple[str, str | None]:
    """Email the link if possible. Returns (delivery, message for the buyer)."""
    contact = recipient.contact
    if organization.is_demo:
        return "SHARE", "The demo doesn't send email. Copy the link and open it in a new tab to quote as the supplier."
    if contact is None or not contact.email:
        return "SHARE", "No email address for this supplier. Copy the link or share it on WhatsApp."
    if not email_enabled():
        return "SHARE", "Email isn't set up. Copy the link or share it on WhatsApp."
    try:
        message = _email_for(recipient, rfq=rfq, organization=organization, actor=actor, token=token, reminder=reminder)
        await send_email(message, organization_id=organization.id)
    except EmailNotSent as exc:
        recipient.delivery_status = "FAILED"
        recipient.delivery_error = exc.message[:300]
        return "EMAIL_FAILED", f"The email didn't go: {exc.message} Copy the link or share it on WhatsApp."
    recipient.delivery_channel = "EMAIL"
    recipient.delivery_status = "SENT"
    recipient.delivery_error = None
    return "EMAILED", f"Emailed to {contact.email}."


async def _replay(db: AsyncSession, idempotency_key: str, requisition_id: str) -> RFQSendResult | None:
    earlier = (await db.execute(select(RFQ).where(RFQ.idempotency_key == idempotency_key))).scalar_one_or_none()
    if earlier is None:
        return None
    if earlier.requisition_id != requisition_id:
        raise ConflictError(
            "This Idempotency-Key was already used for another requisition.", code="idempotency_key_reused"
        )
    detail = await rfq_service.get_rfq_detail(db, earlier.rfq_number)
    return RFQSendResult(rfq=detail, links=[], replayed=True)


async def create_and_send(
    db: AsyncSession,
    *,
    pr_number: str,
    data: RFQCreate,
    idempotency_key: str | None,
    organization: Organization,
    actor: User,
) -> tuple[RFQSendResult, bool]:
    """Create an RFQ for the requisition, issue each supplier's link and
    email those with an address. Returns (result, created)."""
    pr = await requisition_service.get_orm(db, pr_number)

    if idempotency_key:
        replay = await _replay(db, idempotency_key, pr.id)
        if replay is not None:
            return replay, False

    blockers = requisition_service.blocking_issues(pr)
    if blockers:
        raise ConflictError(f"{blockers[0]} Confirm it before sending the RFQ.", code="requirement_incomplete")
    if PRStatus(pr.status) not in SOURCEABLE:
        raise ConflictError(
            f"An RFQ can't be sent for a requisition that is {pr.status.replace('_', ' ').lower()}.",
            code="requisition_not_sourceable",
        )

    now = _now()
    if data.due_date < now + MIN_LEAD:
        raise InvalidInputError("Set the deadline at least an hour from now.", code="due_date_too_soon")
    if data.due_date > now + MAX_LEAD:
        raise InvalidInputError("Set the deadline within 90 days.", code="due_date_too_late")

    suppliers = await _load_suppliers(db, [r.supplier_id for r in data.recipients])
    chosen: list[tuple[Supplier, object]] = []
    for item in data.recipients:
        supplier = suppliers.get(item.supplier_id)
        if supplier is None:
            raise NotFoundError("A chosen supplier isn't in your list.", code="supplier_not_found")
        if supplier.approval_status != SupplierApprovalStatus.APPROVED:
            raise ConflictError(f"{supplier.name} isn't an approved supplier.", code="supplier_not_approved")
        contacts = sorted(supplier.contacts, key=lambda c: (not c.is_primary, c.created_at))
        if item.contact_id:
            contact = next((c for c in contacts if c.id == item.contact_id), None)
            if contact is None:
                raise NotFoundError(f"That contact isn't at {supplier.name}.", code="contact_not_found")
        else:
            contact = contacts[0] if contacts else None
        chosen.append((supplier, contact))

    notes = data.notes.strip() if data.notes and data.notes.strip() else pr.notes

    async def build(number: str) -> RFQ:
        rfq = RFQ(
            rfq_number=number,
            requisition_id=pr.id,
            material_name=pr.material_name,
            due_date=data.due_date,
            sourcing_event_id=pr.sourcing_event.id if pr.sourcing_event else None,
            notes=notes,
            created_by_id=actor.id,
            idempotency_key=idempotency_key,
        )
        rfq.requisition = pr
        rfq.recipients = []
        db.add(rfq)
        return rfq

    await db.refresh(pr, ["sourcing_event"])
    try:
        rfq = await numbering.insert_with_number(db, build, RFQ.rfq_number, numbering.year_prefix("RFQ"))
    except IntegrityError:
        # The same request, sent twice at once: the other one created it.
        if not idempotency_key:
            raise
        requisition_id = pr.id
        await db.rollback()
        replay = await _replay(db, idempotency_key, requisition_id)
        if replay is None:
            raise
        return replay, False

    issued: list[tuple[RFQRecipient, str, RFQLink]] = []
    for supplier, contact in chosen:
        recipient = RFQRecipient(
            supplier_id=supplier.id,
            status=RFQRecipientStatus.SENT,
            sent_at=now,
            reminders_sent=0,
            extracted_fields=[],
            completeness=ResponseCompleteness.AWAITING,
            contact_id=contact.id if contact else None,
            delivery_channel="LINK",
            delivery_status="NOT_SENT",
        )
        recipient.supplier = supplier
        recipient.contact = contact
        recipient.links = []
        recipient.messages = []
        rfq.recipients.append(recipient)
        token, link = issue_link(recipient, data.due_date, actor.id)
        issued.append((recipient, token, link))
        recipient.messages.append(
            CommunicationMessage(
                sender=MessageSender.BUYER,
                body=(
                    f"RFQ {rfq.rfq_number} sent: please quote {pr.quantity:,} {pr.unit} of {pr.material_name} "
                    f"by {_due_text(data.due_date)}."
                ),
                sent_at=now,
                requires_approval=False,
            )
        )

    if pr.status == PRStatus.READY_FOR_SOURCING:
        pr.status = PRStatus.RFQ_IN_PROGRESS
    await record_audit(
        db,
        organization_id=organization.id,
        actor_user_id=actor.id,
        action="rfq.sent",
        entity_type="rfq",
        entity_id=rfq.rfq_number,
        details={"requisition": pr.pr_number, "suppliers": [s.name for s, _ in chosen]},
    )
    await db.commit()

    links: list[SupplierLink] = []
    for recipient, token, link in issued:
        delivery, message = await _deliver(
            recipient, rfq=rfq, organization=organization, actor=actor, token=token, reminder=False
        )
        links.append(_link_result(recipient, token, link, delivery, message))
    await db.commit()

    return RFQSendResult(rfq=await rfq_service.get_rfq_detail(db, rfq.rfq_number), links=links), True


def _reissue_expiry(rfq: RFQ) -> datetime:
    return max(rfq.due_date, _now() + timedelta(days=REISSUED_LINK_MIN_DAYS))


async def new_link(
    db: AsyncSession, *, rfq_number: str, supplier_id: str, organization_id: str, actor_user_id: str
) -> SupplierLink:
    """A fresh link for one supplier, for the buyer to share; the previous
    link stops working."""
    rfq = await load_rfq(db, rfq_number)
    recipient = _recipient(rfq, supplier_id)
    token, link = issue_link(recipient, _reissue_expiry(rfq), actor_user_id)
    if recipient.delivery_channel != "EMAIL":
        recipient.delivery_channel = "LINK"
    await record_audit(
        db,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action="rfq.link_reissued",
        entity_type="rfq",
        entity_id=rfq.rfq_number,
        details={"supplier": recipient.supplier.name},
    )
    await db.commit()
    return _link_result(recipient, token, link, "SHARE", "The previous link no longer works.")


async def remind(
    db: AsyncSession,
    recipient: RFQRecipient,
    *,
    rfq: RFQ,
    organization: Organization,
    actor: User | None,
) -> SupplierLink:
    """Email `recipient` a reminder with a fresh link. Raises ConflictError
    when a reminder can't be emailed (the buyer can share a new link
    instead)."""
    if RFQRecipientStatus(recipient.status) in ANSWERED:
        raise ConflictError(f"{recipient.supplier.name} has already answered.", code="already_answered")
    if organization.is_demo:
        raise ConflictError("The demo doesn't send email. Share a new link instead.", code="reminder_unavailable")
    if recipient.contact is None or not recipient.contact.email:
        raise ConflictError(
            f"There's no email address for {recipient.supplier.name}. Share a new link instead.",
            code="reminder_needs_email",
        )
    if not email_enabled():
        raise ConflictError("Email isn't set up. Share a new link instead.", code="email_disabled")

    token, link = issue_link(recipient, _reissue_expiry(rfq), actor.id if actor else None)
    delivery, message = await _deliver(
        recipient, rfq=rfq, organization=organization, actor=actor, token=token, reminder=True
    )
    if delivery != "EMAILED" and actor is None:
        # An automatic reminder that didn't go: nobody would see the new
        # link, so keep the supplier's current one working instead.
        result = _link_result(recipient, token, link, delivery, message)
        await db.rollback()
        return result
    if delivery == "EMAILED":
        recipient.reminders_sent += 1
        recipient.last_reminded_at = _now()
    await record_audit(
        db,
        organization_id=organization.id,
        actor_user_id=actor.id if actor else None,
        action="rfq.reminder_sent" if delivery == "EMAILED" else "rfq.reminder_failed",
        entity_type="rfq",
        entity_id=rfq.rfq_number,
        details={"supplier": recipient.supplier.name, "automatic": actor is None},
    )
    await db.commit()
    return _link_result(recipient, token, link, delivery, message)


async def send_reminder(
    db: AsyncSession, *, rfq_number: str, supplier_id: str, organization: Organization, actor: User
) -> ReminderResult:
    rfq = await load_rfq(db, rfq_number)
    recipient = _recipient(rfq, supplier_id)
    link = await remind(db, recipient, rfq=rfq, organization=organization, actor=actor)
    detail = await rfq_service.get_rfq_detail(db, rfq_number)
    return ReminderResult(link=link, recipient=next(r for r in detail.recipients if r.supplier_id == supplier_id))


def recipients_needing_reminder(rfq: RFQ, now: datetime) -> list[RFQRecipient]:
    """Suppliers on `rfq` who haven't answered, with the deadline within two
    days, not reminded in the last day, and fewer than two reminders."""
    if not (now < rfq.due_date <= now + timedelta(days=2)):
        return []
    due: list[RFQRecipient] = []
    for recipient in rfq.recipients:
        if RFQRecipientStatus(recipient.status) in ANSWERED or recipient.reminders_sent >= 2:
            continue
        if recipient.last_reminded_at and recipient.last_reminded_at > now - timedelta(days=1):
            continue
        if recipient.contact is None or not recipient.contact.email:
            continue
        due.append(recipient)
    return due
