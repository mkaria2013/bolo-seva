"""Models for a product facts pack (docs/design-rules.md).

A product pack is one JSON file in ``backend/app/product_packs/``.
It holds dated facts about one bank product. A person reads the bank page
and writes each fact. A model never produces a number.

A fact that we do not have is not in ``facts``. Its key is in ``absent``.
The agent then says that it does not know. It never guesses.
"""

from __future__ import annotations

import datetime as dt
from enum import StrEnum
from typing import Any, Literal

from pydantic import Field, model_validator

from app.forms.models import Contract, LocalizedText

KEY_PATTERN = r"^[a-z][a-z0-9_]*$"
PRODUCT_ID_PATTERN = r"^[a-z][a-z0-9_]*$"
URL_PATTERN = r"^https://\S+$"
# The form field that holds the debit card choice.
DEBIT_CARD_FORM_FIELD = "debit_card_variant"


class Confidence(StrEnum):
    """How far we trust a fact. Only OFFICIAL_PAGE is spoken without a hedge."""

    OFFICIAL_PAGE = "official_page"
    UNCONFIRMED_OFFICIAL_PAGE = "unconfirmed_official_page"
    THIRD_PARTY = "third_party"


class SayText(Contract):
    """A short spoken sentence in Gujarati, Hindi and English. The date is inside it.

    Marathi (``mr``) is optional: it was added later and only some packs have
    it. Where it is missing the agent says the English sentence.
    """

    gu: str = Field(min_length=1)
    hi: str = Field(min_length=1)
    en: str = Field(min_length=1)
    mr: str | None = Field(default=None, min_length=1)


class CardVariant(Contract):
    """One debit card variant. Fees are before GST. A missing number is None."""

    code: str = Field(pattern=r"^[A-Z][A-Z0-9_]*$")
    label: LocalizedText
    issuance_inr: int | None = Field(default=None, ge=0)
    amc_inr: int | None = Field(default=None, ge=0)
    gst_extra: bool = True
    atm_daily_max_inr: int | None = Field(default=None, ge=0)
    note: LocalizedText | None = None
    say: SayText
    # The form filler ticks the box ``form_value`` in the field ``form_field``.
    form_field: Literal["debit_card_variant"] = DEBIT_CARD_FORM_FIELD
    form_value: str = Field(min_length=1)


class Fact(Contract):
    """One dated fact. It has a ``value`` or a list of ``variants``."""

    key: str = Field(pattern=KEY_PATTERN)
    value: dict[str, Any] | None = None
    variants: list[CardVariant] | None = None
    say: SayText
    source_url: str = Field(pattern=URL_PATTERN)
    as_of: dt.date
    confidence: Confidence
    verified: bool = False

    @model_validator(mode="after")
    def _value_or_variants(self) -> Fact:
        if (self.value is None) == (self.variants is None):
            raise ValueError(f"{self.key}: give a value or variants, not both")
        if self.variants is not None:
            if not self.variants:
                raise ValueError(f"{self.key}: variants must not be empty")
            codes = [v.code for v in self.variants]
            if len(codes) != len(set(codes)):
                raise ValueError(f"{self.key}: duplicate variant codes")
        return self


class ProductPack(Contract):
    """The whole pack for one product."""

    product_id: str = Field(pattern=PRODUCT_ID_PATTERN)
    bank_code: str = Field(pattern=r"^[A-Z]{4}$")
    name: LocalizedText
    as_of: dt.date
    official_pages: list[str] = Field(min_length=1)
    verified: bool = False
    facts: list[Fact] = Field(min_length=1)
    # Keys of facts that we do not have. The agent says "I do not know".
    absent: list[str] = Field(default_factory=list)
    alternatives: list[str] = Field(default_factory=list)
    # The text has an ``{as_of}`` placeholder for the spoken date.
    disclaimer: SayText

    @model_validator(mode="after")
    def _consistent(self) -> ProductPack:
        keys = [f.key for f in self.facts]
        dupes = sorted({k for k in keys if keys.count(k) > 1})
        if dupes:
            raise ValueError(f"duplicate fact keys: {dupes}")
        both = sorted(set(keys) & set(self.absent))
        if both:
            raise ValueError(f"keys both present and absent: {both}")
        if self.product_id in self.alternatives:
            raise ValueError("a product is not its own alternative")
        for url in self.official_pages:
            if not url.startswith("https://"):
                raise ValueError(f"official page must use https: {url}")
        return self

    def fact(self, key: str) -> Fact | None:
        """Return the fact for a key, or None. An absent key gives None."""
        return next((f for f in self.facts if f.key == key), None)
