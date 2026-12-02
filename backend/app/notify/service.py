"""Send the finished form by WhatsApp or email.

One service for every caller: the send button on the desk, the delivery
question in the conversation, the WhatsApp bot. Each of them hands over a
session and an address and gets back the same outcome.

The order is fixed:

1. Build the PDF, through the same checks as the download.
2. Check the address.
3. Encrypt the file. The password is the customer's date of birth or the last
   six digits of the number it goes to; the message says which, never the
   password itself. No password possible: nothing is sent.
4. The same send twice (a double tap) is done once.
5. Call the provider; try once more after a pause when it says that may help.
6. Note the attempt on the session, with the address masked.

Nothing here logs an address, a file name or a value.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.agent.orchestrator import ConversationEngine
from app.agent.strings import t
from app.config import Settings
from app.db.models import DeliveryRecord
from app.forms import protect, render
from app.forms.models import FieldType
from app.forms.pack import PackRegistry
from app.language.mobile import to_e164_digits
from app.providers.email.smtp import SmtpEmail
from app.providers.notify_base import EmailProvider, SendResult, WhatsAppProvider, failed
from app.providers.whatsapp.evolution import EvolutionWhatsApp
from app.providers.whatsapp.meta import MetaWhatsApp
from app.validators.email import mask_email, validate_email

log = logging.getLogger(__name__)

WHATSAPP = "whatsapp"
EMAIL = "email"
RETRY_AFTER_S = 2.0


@dataclass(frozen=True)
class DeliveryOutcome:
    ok: bool
    channel: str
    masked_to: str
    # Why it failed: a provider code, or "channel_not_ready", "bad_address", "no_password".
    code: str | None = None
    message_id: str | None = None
    password_rule: str | None = None
    repeated: bool = False  # this exact send was already done; nothing was sent again


def mask_mobile(digits: str) -> str:
    return "X" * max(len(digits) - 4, 0) + digits[-4:]


def whatsapp_from(settings: Settings) -> WhatsAppProvider | None:
    """The WhatsApp provider the settings name. None for "mock": nothing is sent."""
    timeout = float(settings.notify_timeout_s)
    if settings.whatsapp_provider == "meta":
        token = settings.meta_wa_token.get_secret_value() if settings.meta_wa_token else None
        return MetaWhatsApp(
            token,
            settings.meta_wa_phone_number_id,
            api_version=settings.meta_wa_api_version,
            template_name=settings.meta_wa_template_name,
            timeout=timeout,
        )
    if settings.whatsapp_provider == "evolution":
        key = settings.evolution_api_key.get_secret_value() if settings.evolution_api_key else None
        return EvolutionWhatsApp(settings.evolution_api_url, key, settings.evolution_instance, timeout=timeout)
    return None


def email_from(settings: Settings) -> EmailProvider | None:
    if settings.email_provider != "smtp":
        return None
    password = settings.smtp_pass.get_secret_value() if settings.smtp_pass else None
    return SmtpEmail(
        settings.smtp_host,
        settings.smtp_port,
        settings.smtp_user,
        password,
        settings.email_from,
        sender_name=settings.email_from_name,
        security=settings.smtp_security,
        timeout=float(settings.notify_timeout_s),
    )


class Notifier:
    def __init__(
        self,
        settings: Settings,
        whatsapp: WhatsAppProvider | None = None,
        email: EmailProvider | None = None,
        *,
        sleep: Callable[[float], None] = time.sleep,
        now: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.timezone.utc),
    ) -> None:
        self.settings = settings
        self.whatsapp = whatsapp if whatsapp is not None else whatsapp_from(settings)
        self.email = email if email is not None else email_from(settings)
        self._sleep = sleep
        self._now = now

    def channels(self) -> dict[str, bool]:
        """Which ways out work now. A channel with its key not set is False, never an error."""
        return {
            WHATSAPP: self.whatsapp is not None and self.whatsapp.ready(),
            EMAIL: self.email is not None and self.email.ready(),
        }

    def any_ready(self) -> bool:
        return any(self.channels().values())

    @staticmethod
    def default_address(pdf: render.RenderedPdf, channel: str) -> str | None:
        """The customer's own number or address from the form, when the form has one."""
        if pdf.pack is None:
            return None
        for field in pdf.pack.fieldmap.fields:
            value = pdf.values.get(field.id)
            if not value:
                continue
            if channel == WHATSAPP and field.type is FieldType.MOBILE_IN:
                return str(value)
            if channel == EMAIL and "email" in field.id:
                return str(value)
        return None

    def send(
        self,
        engine: ConversationEngine,
        registry: PackRegistry,
        session_id: str,
        channel: str,
        to: str | None = None,
        *,
        signing_key: Any = None,
        idempotency_key: str | None = None,
        on_record: Callable[[DeliveryRecord], None] | None = None,
    ) -> DeliveryOutcome:
        """Send the session's form. Raises ``render.RenderRefused`` when it may not be made.

        ``on_record`` takes the note of the attempt. The conversation passes
        one: it is in the middle of a turn, holds the session, and must add the
        note to the copy it will save. Every other caller leaves it out and the
        engine writes the note itself.
        """
        if channel not in (WHATSAPP, EMAIL):
            return DeliveryOutcome(False, channel, "", code="channel_not_ready")
        if not self.channels()[channel]:
            return DeliveryOutcome(False, channel, "", code="channel_not_ready")

        pdf = render.build_filled_pdf(engine, registry, self.settings, session_id, signing_key=signing_key)
        raw = to if to and to.strip() else self.default_address(pdf, channel)
        if not raw:
            return DeliveryOutcome(False, channel, "", code="bad_address")

        if channel == WHATSAPP:
            address = to_e164_digits(raw, self.settings.default_country_code)
            if address is None:
                return DeliveryOutcome(False, channel, "", code="bad_address")
            masked = mask_mobile(address)
        else:
            checked = validate_email(raw)
            if not checked.ok:
                return DeliveryOutcome(False, channel, "", code="bad_address")
            address = str(checked.value)
            masked = mask_email(address)

        data, rule = pdf.data, None
        if self.settings.delivery_pdf_password:
            form_mobile = self.default_address(pdf, WHATSAPP)
            secret = protect.delivery_password(
                pdf.pack, pdf.values, address if channel == WHATSAPP else form_mobile
            ) if pdf.pack is not None else None
            if secret is None:
                # An open file with an Aadhaar number in an inbox is worse than no file.
                return DeliveryOutcome(False, channel, masked, code="no_password")
            password, rule = secret
            data = protect.protect(pdf.data, password)

        key = idempotency_key or hashlib.sha256(f"{session_id}|{channel}|{address}".encode()).hexdigest()[:32]
        for earlier in engine.get(session_id).deliveries:
            if earlier.key == key and earlier.ok:
                return DeliveryOutcome(
                    True, channel, earlier.masked_to, code=earlier.code, password_rule=earlier.password_rule, repeated=True
                )

        language = pdf.language
        result = self._call(channel, address, data, pdf.filename, language.value, rule)
        if not result.ok and result.retryable:
            self._sleep(RETRY_AFTER_S)
            result = self._call(channel, address, data, pdf.filename, language.value, rule)

        record = DeliveryRecord(
            key=key,
            channel=channel,
            masked_to=masked,
            ok=result.ok,
            code=result.code,
            password_rule=rule,
            at=self._now(),
        )
        if on_record is not None:
            on_record(record)
        else:
            engine.record_delivery(session_id, record)
        log.info("Delivery by %s: %s.", channel, "sent" if result.ok else result.code)
        return DeliveryOutcome(
            result.ok, channel, masked, code=result.code, message_id=result.message_id, password_rule=rule
        )

    def _call(self, channel: str, address: str, data: bytes, filename: str, language: str, rule: str | None) -> SendResult:
        caption = t("send_caption", language, rule=t(f"send_rule_{rule or 'none'}", language)).replace("  ", " ")
        try:
            if channel == WHATSAPP and self.whatsapp is not None:
                return self.whatsapp.send_document(address, data, filename, caption, language)
            if channel == EMAIL and self.email is not None:
                return self.email.send_pdf(address, t("email_subject", language), caption, data, filename)
        except Exception as exc:  # a provider bug must come back as an outcome, not a 500
            log.warning("Delivery provider raised %s.", type(exc).__name__)
            return failed(channel, "unknown")
        return failed(channel, "unknown")
