"""Sending the finished form by WhatsApp or email (D-3).

After the final yes, and only at the desk, the customer is asked where the form
should go. The rule that keeps this safe is here in one place: a number or an
address is never used before it was read back and agreed to, and the full
address is forgotten as soon as it was used.
"""

from __future__ import annotations

import logging

from app.agent.handlers.common import _Turn

log = logging.getLogger(__name__)
from app.agent.planner import Plan
from app.agent.state_machine import Step
from app.agent.strings import t
from app.agent.yesno import YesNo, read_yes_no
from app.db.models import DeliveryRecord, SessionState
from app.forms.models import FieldType, InputSource
from app.forms.pack import FormPack
from app.language.digits import localize_digits
from app.language.email_speech import parse_spoken_email
from app.language.mobile import parse_mobile
from app.validators.mobile_in import validate_mobile


class DeliveryMixin:
    """The delivery question. Needs ``self.notifier``, ``self.packs`` and ``self.signing_key``."""

    def _hear_deliver(
        self, s: SessionState, pack: FormPack | None, p: Plan | None, step: Step, text: str, src: InputSource, turn: _Turn
    ) -> None:
        """The DELIVER state's answer. Without a form and a plan there is nothing to send."""
        if pack is not None and p is not None:
            self._deliver_answer(s, pack, p, text, turn)

    def _ask_deliver(self, s: SessionState, pack: FormPack | None, p: Plan | None, step: Step) -> str | None:
        """The DELIVER state's question, or None when there is no form to send."""
        if pack is not None and p is not None:
            return self._deliver_prompt(s, pack, p)
        return None

    def _channels_ready(self, s: SessionState) -> bool:
        """True when the customer should be asked where to send the form.

        Only at the desk. In a WhatsApp chat the form simply arrives in the
        chat it was filled in: asking "which number?" there would be absurd.
        """
        if s.channel != "web":
            return False
        try:
            return self.notifier is not None and self.notifier.any_ready()
        except Exception:  # a broken setting must not stop a conversation
            return False

    def _delivery_default(self, s: SessionState, pack: FormPack, p: Plan, channel: str) -> str | None:
        """The customer's own number or address from the form, when the form asked for one."""
        known = self._plan_values(s, p)
        for f in pack.fieldmap.fields:
            value = known.get(f.id)
            if not value:
                continue
            if channel == "whatsapp" and f.type is FieldType.MOBILE_IN:
                return str(value)
            if channel == "email" and "email" in f.id:
                return str(value)
        return None

    def _delivery_begin(self, s: SessionState, pack: FormPack, p: Plan) -> None:
        """Choose the channel and the first question. WhatsApp first: it is where people are."""
        if s.delivery_stage is not None:
            return
        ready = self.notifier.channels()
        if not ready.get("whatsapp") and not ready.get("email"):
            s.delivery_stage = "done"  # nothing can send after all: straight to the download
            return
        s.delivery_channel = "whatsapp" if ready.get("whatsapp") else "email"
        default = self._delivery_default(s, pack, p, s.delivery_channel)
        if default:
            # Their own number from the form: one yes is enough. For an email
            # address, read it back letter by letter first.
            s.delivery_to = default
            s.delivery_stage = "offer" if s.delivery_channel == "whatsapp" else "confirm_to"
        else:
            s.delivery_stage = "ask_to"

    def _deliver_prompt(self, s: SessionState, pack: FormPack, p: Plan) -> str:
        self._delivery_begin(s, pack, p)
        lang = s.language
        to = s.delivery_to or ""
        if s.delivery_stage == "offer":
            last4 = " ".join(localize_digits(ch, lang) for ch in to[-4:])
            return t("deliver_offer_whatsapp", lang, digits=last4)
        if s.delivery_stage == "confirm_to":
            if s.delivery_channel == "whatsapp":
                digits = " ".join(localize_digits(ch, lang) for ch in to)
                return t("deliver_confirm_mobile", lang, digits=digits)
            return t("deliver_confirm_email", lang, letters=" ".join(to))
        return t("deliver_ask_mobile" if s.delivery_channel == "whatsapp" else "deliver_ask_email", lang)

    def _deliver_answer(self, s: SessionState, pack: FormPack, p: Plan, text: str, turn: _Turn) -> None:
        """The customer's words about where the form goes. One address, read back, then sent."""
        self._delivery_begin(s, pack, p)
        lang = s.language
        whatsapp = s.delivery_channel == "whatsapp"
        yn = read_yes_no(text)
        given = parse_mobile(text) if whatsapp else parse_spoken_email(text)
        if whatsapp and given is not None and not validate_mobile(given).ok:
            given = None

        if given is not None and given != s.delivery_to:
            # Another number or address: never used without being read back first.
            s.delivery_to = given
            s.delivery_stage = "confirm_to"
            return
        if s.delivery_stage in ("offer", "confirm_to"):
            if yn is YesNo.YES or (given is not None and given == s.delivery_to):
                self._deliver_send(s, turn)
            elif yn is YesNo.NO:
                if s.delivery_stage == "confirm_to":
                    s.delivery_to = None
                    s.delivery_stage = "ask_to"  # that was not the right one: ask for it again
                else:
                    s.delivery_stage = "done"
                    turn.say(t("deliver_declined", lang))
            else:
                turn.say(t("yes_no_unclear", lang))
            return
        # "ask_to": waiting for a number or an address.
        if yn is YesNo.NO:
            s.delivery_stage = "done"
            turn.say(t("deliver_declined", lang))
            return
        turn.say(t("deliver_bad_mobile" if whatsapp else "deliver_bad_email", lang))
        turn.ask = False

    def _deliver_send(self, s: SessionState, turn: _Turn) -> None:
        lang = s.language
        channel = s.delivery_channel or "whatsapp"

        def note(record: DeliveryRecord) -> None:
            # We are inside the turn and hold the session: add the note to the copy that is saved.
            s.deliveries.append(record)
            self._audit(s, "delivery", detail={"channel": record.channel, "ok": str(record.ok), "code": record.code or ""})
            if record.ok:
                self._count(s, f"delivery_{record.channel}")

        try:
            outcome = self.notifier.send(
                self, self.packs, s.session_id, channel, s.delivery_to, signing_key=self.signing_key, on_record=note
            )
        except Exception as exc:  # the form is refused or the service is down: the download remains
            log.info("Delivery from the conversation failed: %s", type(exc).__name__)
            outcome = None
        s.delivery_to = None  # the full address is not kept once it was used
        s.delivery_stage = "done"
        if outcome is not None and outcome.ok:
            turn.say(t(f"deliver_sent_{channel}", lang))
            if outcome.password_rule:
                turn.say(t(f"send_rule_{outcome.password_rule}", lang))
        elif outcome is not None and outcome.code == "not_on_whatsapp":
            turn.say(t("deliver_not_on_whatsapp", lang))
        else:
            turn.say(t("deliver_failed", lang))
