"""Load and query the product facts packs (docs/design-rules.md).

The module reads JSON files. It makes no network call. It never guesses.
A missing fact gives None, so the agent can say that it does not know.

Settings come from the environment:

- ``PRODUCT_FACTS_MAX_AGE_DAYS``: older facts are "stale". Default 30.
- ``PRODUCT_FACTS_HARD_AGE_DAYS``: older facts are "expired". Default 90.
"""

from __future__ import annotations

import datetime as dt

from app.clock import today as india_today
import json
import logging
import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from pydantic import ValidationError

from app.forms.models import Contract, Language, PackError
from app.products.models import CardVariant, Confidence, Fact, ProductPack

log = logging.getLogger(__name__)

PACKS_DIR = Path(__file__).resolve().parent.parent / "product_packs"

DEFAULT_MAX_AGE_DAYS = 30
DEFAULT_HARD_AGE_DAYS = 90

Staleness = Literal["fresh", "stale", "expired"]
LangArg = Language | str

# The three facts for the EXPLAIN_PRODUCT state, in speaking order.
HEADLINE_KEYS: tuple[str, ...] = ("interest_rate", "minimum_balance", "debit_card")

# The row order of a comparison table.
COMPARE_KEYS: tuple[str, ...] = (
    "interest_rate",
    "minimum_balance",
    "debit_card",
    "cheque_book",
    "passbook",
    "digital",
    "nomination",
    "eligibility",
    "operation",
    "international_card",
    "closure",
)

KEY_LABELS: dict[str, dict[str, str]] = {
    "interest_rate": {"gu": "વ્યાજ", "hi": "ब्याज", "en": "Interest"},
    "minimum_balance": {
        "gu": "ઓછામાં ઓછી રકમ",
        "hi": "न्यूनतम बैलेंस",
        "en": "Minimum balance",
    },
    "debit_card": {"gu": "ડેબિટ કાર્ડ", "hi": "डेबिट कार्ड", "en": "Debit card"},
    "cheque_book": {"gu": "ચેકબુક", "hi": "चेकबुक", "en": "Cheque book"},
    "passbook": {"gu": "પાસબુક", "hi": "पासबुक", "en": "Passbook"},
    "digital": {"gu": "ડિજિટલ બેંકિંગ", "hi": "डिजिटल बैंकिंग", "en": "Digital banking"},
    "nomination": {"gu": "નોમિનેશન", "hi": "नामांकन", "en": "Nomination"},
    "eligibility": {"gu": "ઉંમર", "hi": "उम्र", "en": "Eligibility"},
    "operation": {"gu": "ખાતું ચલાવવું", "hi": "खाता चलाना", "en": "Who operates"},
    "international_card": {
        "gu": "આંતરરાષ્ટ્રીય કાર્ડ",
        "hi": "अंतरराष्ट्रीय कार्ड",
        "en": "International card",
    },
    "closure": {"gu": "ખાતું બંધ કરવું", "hi": "खाता बंद करना", "en": "Closure"},
}

# Said when a fact is not in the pack.
UNKNOWN_SAY: dict[str, str] = {
    "gu": "આ માહિતી મારી પાસે નથી, બેંકમાં પૂછી લેવું.",
    "hi": "यह जानकारी मेरे पास नहीं है, बैंक में पूछ लीजिए।",
    "en": "I do not have this information. Please ask at the bank.",
}

# Said in a comparison. The agent never ranks products.
REFUSAL: dict[str, str] = {
    "gu": "કયું સારું એ હું ન કહી શકું, માહિતી આપી શકું.",
    "hi": "कौन सा बेहतर है, यह मैं नहीं बता सकता; मैं जानकारी दे सकता हूँ।",
    "en": "I cannot say which is better; I can give you the facts.",
}

# A hedge for a fact that the bank page did not confirm.
HEDGES: dict[Confidence, dict[str, str]] = {
    Confidence.UNCONFIRMED_OFFICIAL_PAGE: {
        "gu": "આ માહિતી હજી બેંકના પેજ પર પુષ્ટ થઈ નથી.",
        "hi": "यह जानकारी अभी बैंक के पेज पर पुष्ट नहीं हुई है।",
        "en": "This is not yet confirmed on the bank page.",
    },
    Confidence.THIRD_PARTY: {
        "gu": "આ માહિતી બેંક સિવાયના સ્ત્રોતની છે.",
        "hi": "यह जानकारी बैंक के अलावा दूसरे स्रोत की है।",
        "en": "This comes from a source other than the bank.",
    },
}

CAUTIONS: dict[str, dict[str, str]] = {
    "stale": {
        "gu": "શરતો બદલાઈ હોઈ શકે છે.",
        "hi": "शर्तें बदल चुकी हो सकती हैं।",
        "en": "The terms may have changed.",
    },
    "expired": {
        "gu": "માહિતી ઘણી જૂની છે, તેના આધારે નિર્ણય ન લેવો.",
        "hi": "जानकारी बहुत पुरानी है, इसके आधार पर फ़ैसला न लें।",
        "en": "This information is very old. Do not decide from it.",
    },
}

_MONTHS: dict[str, tuple[str, ...]] = {
    "gu": (
        "જાન્યુઆરી", "ફેબ્રુઆરી", "માર્ચ", "એપ્રિલ", "મે", "જૂન",
        "જુલાઈ", "ઑગસ્ટ", "સપ્ટેમ્બર", "ઑક્ટોબર", "નવેમ્બર", "ડિસેમ્બર",
    ),
    "hi": (
        "जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून",
        "जुलाई", "अगस्त", "सितंबर", "अक्तूबर", "नवंबर", "दिसंबर",
    ),
    "en": (
        "January", "February", "March", "April", "May", "June",
        "July", "August", "September", "October", "November", "December",
    ),
}
_DIGITS: dict[str, str] = {
    "gu": "૦૧૨૩૪૫૬૭૮૯",
    "hi": "०१२३४५६७८९",
    "en": "0123456789",
}


class ProductPackError(Exception):
    """A product pack file is bad."""


# ---------------------------------------------------------------------------
# Result models
# ---------------------------------------------------------------------------


class HeadlineEntry(Contract):
    """One of the three headline facts. ``known`` is False when the fact is absent."""

    key: str
    known: bool
    say: str
    fact: Fact | None = None
    confidence: Confidence | None = None
    # A hedge for a fact that the bank page did not confirm.
    hedge: str | None = None
    # A caution when the pack is stale or expired.
    caution: str | None = None
    # False when the pack is expired. The fact must not drive a choice.
    may_drive_choice: bool = True


class CompareCell(Contract):
    known: bool
    say: str
    confidence: Confidence | None = None


class CompareRow(Contract):
    key: str
    label: str
    a: CompareCell
    b: CompareCell


class Comparison(Contract):
    """A neutral side-by-side table. It has no rank, no score and no pick."""

    product_a: str
    product_b: str
    language: str
    rows: list[CompareRow]
    # The agent says this line with the table.
    refusal: str
    refusal_all: dict[str, str]
    disclaimer_a: str
    disclaimer_b: str


# ---------------------------------------------------------------------------
# Registry and loading
# ---------------------------------------------------------------------------


@dataclass
class ProductRegistry:
    packs: dict[str, ProductPack] = field(default_factory=dict)
    errors: list[PackError] = field(default_factory=list)

    def get(self, product_id: str) -> ProductPack | None:
        return self.packs.get(product_id)


def load_pack(path: Path) -> ProductPack:
    """Read one pack file. Raise ProductPackError when the file is bad."""
    try:
        data: Any = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ProductPackError(f"{path.name}: invalid JSON at line {exc.lineno}") from exc
    try:
        pack = ProductPack.model_validate(data)
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(p) for p in first["loc"]) or "<root>"
        raise ProductPackError(
            f"{path.name}: {where}: {first['msg']} ({exc.error_count()} error(s))"
        ) from exc
    if path.stem != pack.product_id:
        raise ProductPackError(
            f"{path.name}: the file name must match product_id {pack.product_id!r}"
        )
    return pack


def _check_alternatives(registry: ProductRegistry) -> None:
    """Log an alternative that names no loaded pack. This is not fatal."""
    for pack in registry.packs.values():
        for alt in pack.alternatives:
            if alt not in registry.packs:
                log.warning("Product %s lists unknown alternative %s.", pack.product_id, alt)


def load_all(packs_dir: Path = PACKS_DIR) -> ProductRegistry:
    """Load every ``*.json`` pack. A bad pack is skipped and reported."""
    registry = ProductRegistry()
    if not packs_dir.is_dir():
        log.warning("Product pack directory %s does not exist.", packs_dir)
        return registry
    for path in sorted(packs_dir.glob("*.json")):
        if path.name.startswith((".", "_")):
            continue
        try:
            pack = load_pack(path)
        except ProductPackError as exc:
            log.error("Product pack %s skipped: %s", path.name, exc)
            registry.errors.append(PackError(pack=path.stem, error=str(exc)))
            continue
        if pack.product_id in registry.packs:
            msg = f"product_id {pack.product_id!r} is used twice"
            registry.errors.append(PackError(pack=path.stem, error=msg))
            continue
        registry.packs[pack.product_id] = pack
        log.info("Product pack %s loaded: %d fact(s).", pack.product_id, len(pack.facts))
    _check_alternatives(registry)
    return registry


# Facts about Government schemes a bank enrols people in (insurance, pension):
# the same format, in their own folder next to this module.
SCHEME_PACKS_DIR = Path(__file__).resolve().parent / "scheme_packs"


@lru_cache(maxsize=1)
def default_registry() -> ProductRegistry:
    """Return the registry for the bundled packs: bank accounts and schemes. The result is cached."""
    registry = load_all()
    if SCHEME_PACKS_DIR.is_dir():
        schemes = load_all(SCHEME_PACKS_DIR)
        for product_id, pack in schemes.packs.items():
            registry.packs.setdefault(product_id, pack)
        registry.errors.extend(schemes.errors)
    return registry


def reload_default_registry() -> ProductRegistry:
    """Clear the cache and load the bundled packs again."""
    default_registry.cache_clear()
    return default_registry()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def lang_code(lang: LangArg) -> str:
    """Return "gu", "hi" or "en". An unknown language gives "en"."""
    short = str(lang).split("-")[0].lower()
    return short if short in ("gu", "hi", "en") else "en"


def spoken_date(day: dt.date, lang: LangArg) -> str:
    """Return a date for speech, for example "२८ नवंबर २०२६"."""
    code = lang_code(lang)
    digits = _DIGITS[code]
    number = "".join(digits[int(c)] for c in f"{day.day}")
    year = "".join(digits[int(c)] for c in f"{day.year}")
    return f"{number} {_MONTHS[code][day.month - 1]} {year}"


def _int_env(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        log.warning("%s is not a number. The default %d applies.", name, default)
        return default
    return value if value > 0 else default


def _pack_of(product_id: str, registry: ProductRegistry | None) -> ProductPack | None:
    return (registry or default_registry()).get(product_id)


def _say(texts: dict[str, str], lang: LangArg) -> str:
    return texts[lang_code(lang)]


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def get_fact(
    product_id: str, key: str, registry: ProductRegistry | None = None
) -> Fact | None:
    """Return the fact, or None. A missing or absent fact gives None. Never a guess."""
    pack = _pack_of(product_id, registry)
    return pack.fact(key) if pack else None


def staleness(pack: ProductPack, today: dt.date | None = None) -> Staleness:
    """Return "fresh", "stale" or "expired" from the age of the pack.

    "Stale" means older than PRODUCT_FACTS_MAX_AGE_DAYS (default 30).
    "Expired" means older than PRODUCT_FACTS_HARD_AGE_DAYS (default 90).
    """
    max_age = _int_env("PRODUCT_FACTS_MAX_AGE_DAYS", DEFAULT_MAX_AGE_DAYS)
    hard_age = max(_int_env("PRODUCT_FACTS_HARD_AGE_DAYS", DEFAULT_HARD_AGE_DAYS), max_age)
    age = ((today or india_today()) - pack.as_of).days
    if age > hard_age:
        return "expired"
    if age > max_age:
        return "stale"
    return "fresh"


def disclaimer(pack: ProductPack, lang: LangArg) -> str:
    """Return the pack disclaimer, with the spoken date filled in."""
    text = getattr(pack.disclaimer, lang_code(lang))
    return text.replace("{as_of}", spoken_date(pack.as_of, lang))


def headline_facts(
    product_id: str,
    lang: LangArg,
    registry: ProductRegistry | None = None,
    today: dt.date | None = None,
) -> list[HeadlineEntry]:
    """Return exactly three entries: interest, minimum balance, debit card.

    An absent fact gives an entry with ``known`` False and the "I do not know" line.
    An unknown product gives the same three unknown entries.
    """
    code = lang_code(lang)
    pack = _pack_of(product_id, registry)
    state: Staleness = staleness(pack, today) if pack else "fresh"
    entries: list[HeadlineEntry] = []
    for key in HEADLINE_KEYS:
        fact = pack.fact(key) if pack else None
        if fact is None:
            entries.append(HeadlineEntry(key=key, known=False, say=UNKNOWN_SAY[code]))
            continue
        hedge = HEDGES.get(fact.confidence)
        caution = CAUTIONS.get(state)
        entries.append(
            HeadlineEntry(
                key=key,
                known=True,
                say=getattr(fact.say, code),
                fact=fact,
                confidence=fact.confidence,
                hedge=hedge[code] if hedge else None,
                caution=caution[code] if caution else None,
                may_drive_choice=state != "expired",
            )
        )
    return entries


def card_variants(
    product_id: str, registry: ProductRegistry | None = None
) -> list[CardVariant]:
    """Return the debit card variants. Each has ``form_field`` and ``form_value``.

    The form filler ticks the box ``form_value`` in the field ``form_field``.
    A product with no card fact gives an empty list.
    """
    fact = get_fact(product_id, "debit_card", registry)
    return list(fact.variants or []) if fact else []


def _cell(pack: ProductPack, key: str, code: str) -> CompareCell:
    fact = pack.fact(key)
    if fact is None:
        return CompareCell(known=False, say=UNKNOWN_SAY[code])
    return CompareCell(known=True, say=getattr(fact.say, code), confidence=fact.confidence)


def compare(
    product_a: str,
    product_b: str,
    lang: LangArg,
    registry: ProductRegistry | None = None,
) -> Comparison | None:
    """Return a neutral side-by-side fact table, or None for an unknown product.

    The table never ranks, scores or recommends. It always carries the refusal line.
    """
    code = lang_code(lang)
    pack_a = _pack_of(product_a, registry)
    pack_b = _pack_of(product_b, registry)
    if pack_a is None or pack_b is None:
        return None
    rows = [
        CompareRow(
            key=key,
            label=KEY_LABELS[key][code],
            a=_cell(pack_a, key, code),
            b=_cell(pack_b, key, code),
        )
        for key in COMPARE_KEYS
        if pack_a.fact(key) is not None or pack_b.fact(key) is not None
    ]
    return Comparison(
        product_a=product_a,
        product_b=product_b,
        language=code,
        rows=rows,
        refusal=REFUSAL[code],
        refusal_all=dict(REFUSAL),
        disclaimer_a=disclaimer(pack_a, code),
        disclaimer_b=disclaimer(pack_b, code),
    )
