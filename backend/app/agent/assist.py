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
import re
from collections.abc import Callable

from app.agent.confirm import mask_text
from app.forms.models import FieldDef, FieldType, Language
from app.language.digits import to_ascii_digits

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


# Boxes where every sign matters and none may be supplied by a model: a code or a number
# of a fixed length, and a free-text box that holds an account number.
EXACT = {FieldType.IFSC, FieldType.MOBILE_IN, FieldType.PINCODE}
_ACCOUNT_MARKS = ("account", "a_c", "acct")
_ONLY_A_NUMBER = re.compile(r"[\d\s/.,:+\-]+")


def typed_number(text: str) -> bool:
    """Only digits and separators: a number that was typed or keyed in.

    When the rules refuse such an answer it is simply wrong (five digits for a
    mobile number, 45/13/1991 for a date). There are no words in it for a model
    to understand, so a model can only turn it into a different number.
    """
    plain = to_ascii_digits(text).strip()
    return any(ch.isdigit() for ch in plain) and _ONLY_A_NUMBER.fullmatch(plain) is not None


def _says_a_number(text: str) -> bool:
    from app.language.normalize import tokens
    from app.language.numbers import is_multiplier, word_value

    plain = to_ascii_digits(text)
    return any(ch.isdigit() for ch in plain) or any(word_value(w) is not None or is_multiplier(w) for w in tokens(plain))


def invents(field: FieldDef, heard: str, rewrite: str) -> bool:
    """True when the model's rewrite holds something the customer never said.

    Seen with a live model: "HDFC123" came back as "HDFC0001234", and
    "HDFC1001234" as "HDFC0001234": a valid-looking IFSC code made up from a
    wrong one, then read back to a customer who may well say yes. The same
    happens with an account number, an amount out of "abc", and an impossible
    date turned into a possible one.

    * A typed number the rules refused is never rewritten, in any box.
    * An amount needs a number in the customer's words, as digits or as words.
    * In a code or number box (IFSC, mobile, PIN code, account number) the model
      may drop filler words and turn spoken letters and digits into signs,
      nothing more: every letter and digit of the rewrite must be among those
      the rules' own reader finds in the customer's words.
    """
    if typed_number(heard):
        return True
    if field.type is FieldType.INR_AMOUNT:
        return not _says_a_number(heard)
    account = field.type is FieldType.TEXT and any(mark in field.id for mark in _ACCOUNT_MARKS)
    if field.type not in EXACT and not account:
        return False
    from collections import Counter

    from app.language.codes import read_code

    said = Counter(ch for ch in read_code(heard) if ch.isalnum())
    given = Counter(ch for ch in rewrite.upper() if ch.isascii() and ch.isalnum())
    return any(count > said[ch] for ch, count in given.items())


def only_words_of(rewrite: str, heard: str) -> bool:
    """True when every word of the model's rewrite is a word the customer said.

    For a name picked out of a sentence: the model may leave words out, never
    put one in. "મહેશભાઈ" from "મારા પિતા મહેશભાઈ છે" passes; a name the
    customer did not say does not.
    """
    from app.language.normalize import tokens

    said = set(tokens(heard))
    words = tokens(rewrite)
    return bool(words) and all(word in said for word in words)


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
