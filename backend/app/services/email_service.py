"""
Sending email: RFQs and reminders to suppliers.

EMAIL_PROVIDER picks how (app/core/config.py): Resend's HTTP API, the log
(for development), or not at all. Every company has a daily allowance
(EMAIL_DAILY_LIMIT_PER_COMPANY) so a new account can't use the service to
send spam, and the Demo Company never sends email: its links are only
shown on screen.
"""

import html
import logging
from dataclasses import dataclass
from email.utils import formataddr, parseaddr

import httpx

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.core.rate_limit import RateLimitedError, check_named_limit

logger = logging.getLogger(__name__)

RESEND_URL = "https://api.resend.com/emails"


class EmailNotSent(AppError):
    """An email that wasn't sent; the message says why, for the buyer."""

    status_code = 502
    code = "email_not_sent"


@dataclass(frozen=True)
class EmailMessage:
    to: str
    subject: str
    text: str
    html: str
    reply_to: str | None = None
    sender_name: str | None = None


def email_enabled() -> bool:
    return get_settings().email_mode != "none"


def _from_address(sender_name: str | None) -> str:
    """EMAIL_FROM's address, shown as "<company> via ProcurenixAI"."""
    settings = get_settings()
    name, address = parseaddr(settings.email_from or "")
    if sender_name:
        name = f"{sender_name} via {settings.app_name}"
    return formataddr((name, address)) if address else (settings.email_from or "")


async def _send_resend(message: EmailMessage) -> None:
    settings = get_settings()
    payload = {
        "from": _from_address(message.sender_name),
        "to": [message.to],
        "subject": message.subject,
        "text": message.text,
        "html": message.html,
    }
    if message.reply_to:
        payload["reply_to"] = message.reply_to
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.post(
                RESEND_URL, json=payload, headers={"Authorization": f"Bearer {settings.resend_api_key}"}
            )
    except httpx.HTTPError as exc:
        logger.warning("Email to supplier failed: %s", type(exc).__name__)
        raise EmailNotSent("The email service couldn't be reached.") from exc
    if response.status_code >= 300:
        logger.warning("Email to supplier refused by Resend: HTTP %s", response.status_code)
        raise EmailNotSent(f"The email service refused the message (HTTP {response.status_code}).")


async def send_email(message: EmailMessage, *, organization_id: str) -> None:
    """Send `message` for a company, within its daily allowance. Raises
    EmailNotSent if email is off, the allowance is used up, or the provider
    fails."""
    settings = get_settings()
    mode = settings.email_mode
    if mode == "none":
        raise EmailNotSent("Email isn't set up, so share the link yourself.", code="email_disabled")
    try:
        check_named_limit(
            "email_per_company",
            f"{settings.email_daily_limit_per_company}/day",
            f"org:{organization_id}",
            "Your company has sent today's maximum number of emails.",
        )
    except RateLimitedError as exc:
        raise EmailNotSent(exc.message, code="email_limit_reached") from exc
    if mode == "console":
        logger.info("Email (not sent, EMAIL_PROVIDER=console) to %s: %s\n%s", message.to, message.subject, message.text)
        return
    await _send_resend(message)


# ---------------------------------------------------------------------------
# Messages
# ---------------------------------------------------------------------------


def _html_page(paragraphs: list[str], link: str, button: str, footer: str) -> str:
    body = "".join(f'<p style="margin:0 0 12px">{html.escape(p).replace(chr(10), "<br>")}</p>' for p in paragraphs)
    return (
        '<div style="font-family:Arial,sans-serif;font-size:15px;line-height:1.5;color:#1f2933;max-width:560px">'
        f"{body}"
        f'<p style="margin:20px 0"><a href="{html.escape(link)}" '
        'style="background:#1d4ed8;color:#ffffff;padding:10px 18px;border-radius:6px;text-decoration:none;'
        f'display:inline-block">{html.escape(button)}</a></p>'
        f'<p style="margin:0;font-size:12px;color:#6b7280">{html.escape(footer)}</p>'
        "</div>"
    )


def rfq_email(
    *,
    to: str,
    contact_name: str | None,
    buyer_company: str,
    buyer_person: str | None,
    reply_to: str | None,
    rfq_number: str,
    material: str,
    quantity: int,
    unit: str,
    due: str,
    link: str,
    reminder: bool = False,
) -> EmailMessage:
    greeting = f"Dear {contact_name}," if contact_name else "Hello,"
    if reminder:
        subject = f"Reminder: quotation for {material} due {due} ({rfq_number})"
        opening = f"This is a reminder that {buyer_company}'s request for quotation {rfq_number} closes on {due}."
    else:
        subject = f"Request for quotation: {material} ({rfq_number})"
        opening = f"{buyer_company} invites your quotation for {quantity:,} {unit} of {material} ({rfq_number})."
    paragraphs = [
        greeting,
        opening,
        f"Please quote by {due} using the private link below. It works on a phone, and no account is needed.",
        f"Regards,\n{buyer_person or buyer_company}\n{buyer_company}",
    ]
    footer = (
        "This link is for you only; please don't forward it. "
        "Replying to this email reaches the buyer directly."
    )
    text = "\n\n".join([*paragraphs[:3], link, paragraphs[3], footer])
    return EmailMessage(
        to=to,
        subject=subject,
        text=text,
        html=_html_page(paragraphs, link, "Open the RFQ and quote", footer),
        reply_to=reply_to,
        sender_name=buyer_company,
    )
