"""Owner notifications for handoffs. Order: Twilio (WhatsApp/SMS) -> Telegram -> log.

The handoff is always written to the DB first (tools.handoff_to_human); this module only tells the owner.
It never raises: a failed channel falls through to the next, and the log fallback cannot fail the call.
Secrets (Twilio token, Telegram bot token) are never logged: Telegram puts its token in the URL, so
exceptions are reduced to their type name before logging.
"""
import logging
import re
from dataclasses import dataclass

import httpx

from backend.config import get_settings

log = logging.getLogger("hellodesk.notify")
TIMEOUT = httpx.Timeout(8.0, connect=4.0)

REASONS = {
    "caller_requested_human": "the caller asked for a person",
    "out_of_scope_medical": "the caller asked for medical advice",
    "out_of_scope_complaint": "the caller wants to make a complaint",
    "out_of_scope_billing": "the caller has a billing question or dispute",
    "frustration_detected": "the caller sounded frustrated",
    "low_confidence": "the assistant could not understand the request",
    "unclear_request": "the assistant could not understand the request",
    "slot_collection_failed": "the assistant could not get the booking details",
    "appointment_not_found": "no appointment matched the name and number given",
    "no_availability": "no free appointment slot could be found",
    "faq_no_answer": "the question was not covered by the clinic information",
    "tool_error": "a booking system error occurred",
    "agent_error": "the assistant hit an error",
    "model_predicted_handoff": "the assistant's trained model judged this call needs a person",
}
WANTS = {"book": "book an appointment", "reschedule": "reschedule an appointment", "cancel": "cancel an appointment",
         "faq": "ask a question", "handoff": "speak to the team"}


@dataclass
class HandoffInfo:
    reason: str
    name: str | None = None
    phone: str | None = None
    intent: str | None = None
    service: str | None = None


def _clean(text: str) -> str:
    """Single line, no control characters, bounded. Caller-supplied names are untrusted text."""
    return re.sub(r"[\x00-\x1f\x7f]+", " ", text).strip()[:80]


def build_summary(info: HandoffInfo) -> str:
    """Exactly three lines: who, what they wanted, why it was handed off."""
    who = _clean(info.name) if info.name else "unknown caller"
    if info.phone:
        who += f" ({_clean(info.phone)})"
    wants = WANTS.get(info.intent or "", "get help")
    if info.service and info.intent in ("book", "reschedule", "cancel"):
        wants += f" ({_clean(info.service)})"
    why = REASONS.get(info.reason, info.reason.replace("_", " "))
    return f"Who: {who}\nWanted: {wants}\nWhy handed off: {why}"


def configured_channels() -> dict[str, bool]:
    s = get_settings()
    return {"twilio": bool(s.twilio_account_sid and s.twilio_auth_token and s.twilio_from and s.owner_notify_to),
            "telegram": bool(s.telegram_bot_token and s.telegram_chat_id), "log": True}


async def _send_twilio(text: str, client: httpx.AsyncClient) -> None:
    s = get_settings()
    resp = await client.post(f"https://api.twilio.com/2010-04-01/Accounts/{s.twilio_account_sid}/Messages.json",
                             auth=(s.twilio_account_sid, s.twilio_auth_token),
                             data={"From": s.twilio_from, "To": s.owner_notify_to, "Body": text})
    if resp.status_code >= 300:
        raise RuntimeError(f"twilio http {resp.status_code}")


async def _send_telegram(text: str, client: httpx.AsyncClient) -> None:
    s = get_settings()
    # No parse_mode: the text includes caller-supplied words, so it must stay plain text.
    resp = await client.post(f"https://api.telegram.org/bot{s.telegram_bot_token}/sendMessage",
                             json={"chat_id": s.telegram_chat_id, "text": text, "disable_web_page_preview": True})
    if resp.status_code >= 300:
        raise RuntimeError(f"telegram http {resp.status_code}")


async def notify_owner(summary: str, handoff_id: int, client: httpx.AsyncClient | None = None) -> str:
    """Returns the channel that delivered it: twilio | telegram | log."""
    s = get_settings()
    text = f"Hellodesk handoff #{handoff_id}\n{summary}"
    if not s.mock_notify:
        channels = configured_channels()
        async with (client or httpx.AsyncClient(timeout=TIMEOUT)) as http:
            for name, send in (("twilio", _send_twilio), ("telegram", _send_telegram)):
                if not channels[name]:
                    continue
                try:
                    await send(text, http)
                    log.info("owner notified", extra={"channel": name, "handoff_id": handoff_id})
                    return name
                except Exception as exc:  # any failure: try the next channel
                    log.warning("notification channel failed", extra={"channel": name, "error": type(exc).__name__,
                                                                      "detail": str(exc)[:40] if isinstance(exc, RuntimeError) else ""})
    log.info("HANDOFF needs the owner (no external channel used)", extra={"handoff_id": handoff_id})
    return "log"
