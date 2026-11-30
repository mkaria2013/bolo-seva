"""The model path (B6.1): help read one answer the rules could not read.

The design rule (work orders, B6.2): **the model never chooses the next field.**
The state machine picks the field. The model gets that one field and the
customer's words, and may only rewrite the words into a plain form ("17/04/1991",
"9876543210", "Farmer"). The rewrite then goes through the same rule
extractor and checks as a typed answer, and the customer still confirms it
in the read-back. A wrong rewrite can at worst be refused or said "no" to.

- No key, a provider failure or a timeout: None, and the rules' own error is spoken.
- Aadhaar and PAN numbers are never sent to a model.
- Nothing here logs the customer's words or the model's reply.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from app.agent.confirm import mask_text
from app.forms.models import FieldDef, FieldType, Language

log = logging.getLogger(__name__)

# (field, customer's words, language) -> plain rewrite, or None.
Assist = Callable[[FieldDef, str, Language], "str | None"]

NEVER_SENT = {FieldType.AADHAAR, FieldType.PAN}
MAX_REPLY = 120

_FORMAT: dict[FieldType, str] = {
    FieldType.DATE: "a date as DD/MM/YYYY",
    FieldType.MOBILE_IN: "a 10-digit Indian mobile number, digits only",
    FieldType.PINCODE: "a 6-digit Indian PIN code, digits only",
    FieldType.IFSC: "an 11-character IFSC code, capital letters and digits",
    FieldType.INR_AMOUNT: "an amount in rupees as plain digits, no commas (1.5 lakh = 150000)",
    FieldType.NAME: "the person's name only, without words like 'my name is'",
    FieldType.TEXT: "the answer only, in the customer's own words, without filler words",
    FieldType.BOOL: "YES or NO",
}


def prompt_for(field: FieldDef) -> str | None:
    """The system prompt for this one field, or None if the field is never sent."""
    if field.type is None or field.type in NEVER_SENT:
        return None
    if field.type is FieldType.ENUM:
        labels = "; ".join(label.en for label in (field.options or {}).values())
        if not labels:
            return None
        want = f"exactly one of these options, copied as written: {labels}"
    else:
        want = _FORMAT.get(field.type)
        if want is None:
            return None
    return (
        "You help a bank clerk read a customer's spoken answer for ONE form field. "
        f'The field is "{field.label.en}". The customer may speak Gujarati, Hindi or English, '
        "with spoken numbers and words like lakh, hazaar, ogaNiso. "
        f"Rewrite the answer as {want}. "
        "Reply with the value only, no other words. If the answer does not contain it, reply NONE. "
        "Never invent a value."
    )


def make_assist(router) -> Assist:  # noqa: ANN001 - ProviderRouter, imported lazily
    """An Assist that calls the router's llm lane (OpenAI, then Sarvam, then the rules)."""
    from app.providers.router import ProviderError

    def assist(field: FieldDef, text: str, language: Language) -> str | None:
        system = prompt_for(field)
        if system is None or not text.strip():
            return None

        def ask(provider):  # noqa: ANN001
            complete = getattr(provider, "complete", None)
            # An Aadhaar or PAN said inside another answer never reaches a model.
            return complete(system, mask_text(text.strip())[:400]) if complete else None  # "rules": no model

        try:
            reply = router.call("llm", language.value if hasattr(language, "value") else str(language), ask).value
        except ProviderError:
            return None
        except Exception:  # the model path must never break a turn
            log.warning("The model path failed; the rules answer.")
            return None
        if not reply:
            return None
        reply = reply.strip().strip('"').strip()
        if not reply or reply.upper() == "NONE" or len(reply) > MAX_REPLY or "\n" in reply:
            return None
        return reply

    return assist
