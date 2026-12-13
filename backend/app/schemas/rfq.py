import re
from datetime import date, datetime
from typing import Literal

from pydantic import Field, field_validator, model_validator

from app.core.india import normalize_email, normalize_gstin
from app.schemas.attachment import Attachment
from app.schemas.common import CamelModel, Money

RFQRecipientStatus = Literal[
    "SENT", "DELIVERED", "OPENED", "RESPONDED", "PARTIAL", "NO_RESPONSE", "ESCALATED", "DECLINED"
]
DeliveryChannel = Literal["EMAIL", "WHATSAPP", "LINK"]
MessageSender = Literal["BUYER", "SUPPLIER", "AI_DRAFT"]
ExtractedFieldStatus = Literal["MATCHED", "CONFLICT", "MISSING"]
ResponseCompleteness = Literal["COMPLETE", "PARTIAL", "AWAITING"]


class RFQRecipient(CamelModel):
    supplier_id: str
    supplier_name: str
    status: RFQRecipientStatus
    sent_at: datetime | None = None
    responded_at: datetime | None = None
    reminders_sent: int
    contact_name: str | None = None
    contact_email: str | None = None
    contact_phone: str | None = None
    # How the RFQ reached the supplier: EMAIL once an email went out, LINK
    # when the buyer shares the link themselves.
    delivery_channel: DeliveryChannel | None = None
    delivery_status: str | None = None
    delivery_error: str | None = None
    opened_at: datetime | None = None
    declined_at: datetime | None = None
    decline_reason: str | None = None
    last_reminded_at: datetime | None = None
    link_expires_at: datetime | None = None
    quote_reference: str | None = None


class RFQ(CamelModel):
    id: str
    rfq_number: str
    pr_id: str
    pr_number: str
    material_name: str
    due_date: datetime
    recipients: list[RFQRecipient]
    created_at: datetime
    notes: str | None = None


class RFQRecipientInput(CamelModel):
    supplier_id: str
    # Who at the supplier receives it; their primary contact when empty.
    contact_id: str | None = None


class RFQCreate(CamelModel):
    recipients: list[RFQRecipientInput] = Field(min_length=1, max_length=20)
    due_date: datetime
    # The buyer's message to suppliers; the requisition's notes when empty.
    notes: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def _distinct(self) -> "RFQCreate":
        ids = [r.supplier_id for r in self.recipients]
        if len(set(ids)) != len(ids):
            raise ValueError("Each supplier can appear only once.")
        if self.due_date.tzinfo is None:
            raise ValueError("Give the deadline with its time zone.")
        return self


LinkDelivery = Literal["EMAILED", "EMAIL_FAILED", "SHARE"]


class SupplierLink(CamelModel):
    """A supplier's private link, returned only when it is created: the
    server keeps just its hash."""

    supplier_id: str
    supplier_name: str
    contact_name: str | None = None
    email: str | None = None
    phone: str | None = None
    url: str
    expires_at: datetime
    # EMAILED: on its way. EMAIL_FAILED or SHARE: the buyer should send the
    # link themselves (copy it, or share it on WhatsApp).
    delivery: LinkDelivery
    message: str | None = None


class RFQSendResult(CamelModel):
    rfq: "RFQ"
    links: list[SupplierLink]
    # True when this repeats an earlier request with the same Idempotency-Key;
    # links aren't returned again.
    replayed: bool = False


class ReminderResult(CamelModel):
    link: SupplierLink
    recipient: RFQRecipient


# ---------------------------------------------------------------------------
# The supplier's side: their quote page, reached by link without signing in
# ---------------------------------------------------------------------------

SupplierRFQState = Literal["OPEN", "SUBMITTED", "DECLINED"]


class SupplierSubmittedQuote(CamelModel):
    quote_reference: str
    unit_price: Money
    quantity: int
    freight: Money
    gst_rate_percent: float
    hsn_code: str | None = None
    lead_time_days: int
    payment_terms_days: int
    validity_days: int
    remarks: str | None = None
    submitted_at: datetime
    submitted_by_name: str | None = None


class PrivacyNotice(CamelModel):
    version: str
    text: str


class SupplierRFQView(CamelModel):
    buyer_company: str
    rfq_number: str
    supplier_name: str
    material_name: str
    part_code: str | None = None
    quantity: int
    unit: str
    required_date: date
    delivery_state: str | None = None
    drawing_reference: str | None = None
    notes: str | None = None
    due_date: datetime
    state: SupplierRFQState
    submitted_quote: SupplierSubmittedQuote | None = None
    declined_reason: str | None = None
    privacy_notice: PrivacyNotice
    contact_name: str | None = None
    uploads_enabled: bool = False
    # The buyer's drawings and specifications for this requisition.
    drawings: list[Attachment] = []
    # What the supplier has attached to their quote.
    files: list[Attachment] = []
    max_upload_mb: int = 10
    accepted_files: list[str] = []


_HSN = re.compile(r"^\d{4}(\d{2}){0,2}$")


class SupplierQuoteInput(CamelModel):
    contact_name: str = Field(min_length=1, max_length=200)
    contact_email: str | None = None
    unit_price: float = Field(gt=0, le=1_000_000_000)
    quantity: int = Field(ge=1, le=10_000_000)
    freight: float = Field(default=0, ge=0, le=1_000_000_000)
    hsn_code: str
    gst_rate_percent: float = Field(ge=0, le=40)
    lead_time_days: int = Field(ge=0, le=730)
    payment_terms_days: int = Field(ge=0, le=365)
    validity_days: int = Field(ge=1, le=365)
    supplier_gstin: str | None = None
    remarks: str | None = Field(default=None, max_length=2000)
    accept_privacy_notice: bool
    notice_version: str

    @field_validator("contact_name", mode="before")
    @classmethod
    def _strip(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("contact_email")
    @classmethod
    def _email(cls, value: str | None) -> str | None:
        return normalize_email(value)

    @field_validator("hsn_code", mode="before")
    @classmethod
    def _hsn(cls, value: object) -> object:
        if isinstance(value, str):
            value = re.sub(r"\s", "", value)
            if not _HSN.match(value):
                raise ValueError("An HSN code is 4, 6 or 8 digits.")
        return value

    @field_validator("supplier_gstin")
    @classmethod
    def _gstin(cls, value: str | None) -> str | None:
        return normalize_gstin(value)

    @field_validator("remarks", mode="before")
    @classmethod
    def _remarks(cls, value: object) -> object:
        if isinstance(value, str):
            value = value.strip()
            return value or None
        return value


class SupplierDeclineInput(CamelModel):
    reason: str | None = Field(default=None, max_length=1000)


class CommunicationMessage(CamelModel):
    id: str
    sender: MessageSender
    body: str
    sent_at: datetime
    requires_approval: bool | None = None


class ExtractedResponseField(CamelModel):
    field: Literal["quantity", "unitPrice", "deliveryDate", "paymentTerms", "freightTerms"]
    label: str
    value: str
    status: ExtractedFieldStatus


class SupplierResponseThread(CamelModel):
    """Mirrors frontend/types/rfq.ts `SupplierResponseThread`. Backed by
    one `RFQRecipient` row (see app/models/rfq.py's docstring on why the
    recipient row doubles as the thread key)."""

    supplier_id: str
    supplier_name: str
    rfq_id: str
    messages: list[CommunicationMessage]
    extracted_fields: list[ExtractedResponseField]
    completeness: ResponseCompleteness
