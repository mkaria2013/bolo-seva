"""Tests for the product facts packs. They run offline."""

from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

import pytest

from app.forms.models import Language
from app.products import facts
from app.products.facts import (
    PACKS_DIR,
    compare,
    card_variants,
    get_fact,
    headline_facts,
    load_all,
    load_pack,
    staleness,
)
from app.products.models import ProductPack

REGULAR = "sbin_savings_regular"
JAN_DHAN = "sbin_bsbda_jan_dhan"
MINOR = "sbin_savings_minor"
ALL_IDS = (REGULAR, JAN_DHAN, MINOR)
AS_OF = dt.date(2026, 11, 28)

DATE_TEXT = {"gu": "૨૮ નવેમ્બર ૨૦૨૬", "hi": "२८ नवंबर २०२६", "en": "28 November 2026"}
RANKING_WORDS = (
    "better", "best", "worse", "worst", "recommend", "winner", "score",
    "rank", "superior", "cheaper", "should choose", "top pick",
)


@pytest.fixture(scope="module")
def registry() -> facts.ProductRegistry:
    return load_all()


def _all_say_texts(pack: ProductPack) -> list[tuple[str, str, str]]:
    out: list[tuple[str, str, str]] = []
    for fact in pack.facts:
        for lang in ("gu", "hi", "en"):
            out.append((fact.key, lang, getattr(fact.say, lang)))
        for variant in fact.variants or []:
            for lang in ("gu", "hi", "en"):
                out.append((variant.code, lang, getattr(variant.say, lang)))
    return out


# --- schema -----------------------------------------------------------------


def test_all_packs_load_without_error(registry: facts.ProductRegistry) -> None:
    assert registry.errors == []
    # SBI's three, and Bank of Baroda's two (bob Advantage, bob Champ), added 30 Nov from its own pages.
    assert set(registry.packs) == set(ALL_IDS) | {"barb_savings_regular", "barb_savings_minor_guardian"}


@pytest.mark.parametrize("product_id", ALL_IDS)
def test_every_fact_is_dated_and_unverified(
    registry: facts.ProductRegistry, product_id: str
) -> None:
    pack = registry.packs[product_id]
    assert pack.as_of == AS_OF
    assert pack.verified is False
    for fact in pack.facts:
        assert fact.as_of == AS_OF
        assert fact.verified is False
        assert fact.source_url.startswith("https://sbi.co.in/")


@pytest.mark.parametrize("product_id", ALL_IDS)
def test_say_texts_have_date_and_are_short(
    registry: facts.ProductRegistry, product_id: str
) -> None:
    for name, lang, text in _all_say_texts(registry.packs[product_id]):
        assert DATE_TEXT[lang] in text, (name, lang)
        assert len(text.split()) <= 15, (name, lang, text)


def test_alternatives_exist(registry: facts.ProductRegistry) -> None:
    for pack in registry.packs.values():
        for alt in pack.alternatives:
            assert alt in registry.packs


def test_regular_figures(registry: facts.ProductRegistry) -> None:
    interest = get_fact(REGULAR, "interest_rate", registry)
    assert interest is not None and interest.value is not None
    assert interest.value["rate_pa"] == 2.5
    assert interest.confidence == "unconfirmed_official_page"
    minimum = get_fact(REGULAR, "minimum_balance", registry)
    assert minimum is not None and minimum.value is not None
    assert minimum.value["required"] is False
    assert minimum.confidence == "third_party"
    by_code = {v.code: v for v in card_variants(REGULAR, registry)}
    assert set(by_code) == {"GLOBAL", "GOLD", "PLATINUM", "MASTERCARD_WORLD", "MY_CARD"}
    assert (by_code["GLOBAL"].issuance_inr, by_code["GLOBAL"].amc_inr) == (0, 125)
    assert by_code["PLATINUM"].atm_daily_max_inr == 100000
    assert by_code["MASTERCARD_WORLD"].issuance_inr is None
    assert by_code["MY_CARD"].atm_daily_max_inr is None
    assert all(v.gst_extra for v in by_code.values())


def test_bad_pack_is_rejected(tmp_path: Path) -> None:
    data = json.loads((PACKS_DIR / f"{REGULAR}.json").read_text(encoding="utf-8"))
    data["facts"][0]["surprise"] = 1
    bad = tmp_path / f"{REGULAR}.json"
    bad.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(facts.ProductPackError):
        load_pack(bad)
    assert len(load_all(tmp_path).errors) == 1


def test_key_cannot_be_present_and_absent() -> None:
    data = json.loads((PACKS_DIR / f"{REGULAR}.json").read_text(encoding="utf-8"))
    data["absent"].append("interest_rate")
    with pytest.raises(ValueError):
        ProductPack.model_validate(data)


# --- missing facts ----------------------------------------------------------


def test_missing_fact_returns_none(registry: facts.ProductRegistry) -> None:
    assert get_fact(REGULAR, "closure", registry) is None  # absent
    assert get_fact(REGULAR, "no_such_key", registry) is None
    assert get_fact("no_such_product", "interest_rate", registry) is None
    assert get_fact(MINOR, "interest_rate", registry) is None  # absent


def test_default_registry_works() -> None:
    assert get_fact(REGULAR, "interest_rate") is not None


# --- staleness --------------------------------------------------------------


@pytest.mark.parametrize(
    ("days", "expected"),
    [(0, "fresh"), (29, "fresh"), (30, "fresh"), (31, "stale"), (90, "stale"),
     (91, "expired")],
)
def test_staleness_by_age(
    registry: facts.ProductRegistry,
    monkeypatch: pytest.MonkeyPatch,
    days: int,
    expected: str,
) -> None:
    monkeypatch.delenv("PRODUCT_FACTS_MAX_AGE_DAYS", raising=False)
    monkeypatch.delenv("PRODUCT_FACTS_HARD_AGE_DAYS", raising=False)
    pack = registry.packs[REGULAR]
    assert staleness(pack, AS_OF + dt.timedelta(days=days)) == expected


def test_staleness_reads_env(
    registry: facts.ProductRegistry, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PRODUCT_FACTS_MAX_AGE_DAYS", "5")
    monkeypatch.setenv("PRODUCT_FACTS_HARD_AGE_DAYS", "10")
    pack = registry.packs[REGULAR]
    assert staleness(pack, AS_OF + dt.timedelta(days=6)) == "stale"
    assert staleness(pack, AS_OF + dt.timedelta(days=11)) == "expired"


def test_bad_env_falls_back_to_default(
    registry: facts.ProductRegistry, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PRODUCT_FACTS_MAX_AGE_DAYS", "many")
    pack = registry.packs[REGULAR]
    assert staleness(pack, AS_OF + dt.timedelta(days=29)) == "fresh"


# --- headline facts ---------------------------------------------------------


@pytest.mark.parametrize("lang", ["gu", "hi", "en", Language.GU, "gu-IN"])
def test_headline_has_exactly_three(registry: facts.ProductRegistry, lang: str) -> None:
    entries = headline_facts(REGULAR, lang, registry, today=AS_OF)
    assert [e.key for e in entries] == ["interest_rate", "minimum_balance", "debit_card"]
    assert all(e.known for e in entries)
    assert "૨.૫૦" in entries[0].say or lang in ("hi", "en")


def test_headline_hedges_and_cautions(registry: facts.ProductRegistry) -> None:
    fresh = headline_facts(REGULAR, "en", registry, today=AS_OF)
    assert fresh[0].hedge is not None  # unconfirmed interest rate
    assert fresh[2].hedge is None  # official card page
    assert all(e.caution is None for e in fresh)
    stale = headline_facts(REGULAR, "en", registry, today=AS_OF + dt.timedelta(days=45))
    assert all(e.caution and e.may_drive_choice for e in stale)
    expired = headline_facts(REGULAR, "en", registry, today=AS_OF + dt.timedelta(days=120))
    assert all(e.caution and not e.may_drive_choice for e in expired)


def test_headline_marks_absent_facts_unknown(registry: facts.ProductRegistry) -> None:
    entries = headline_facts(MINOR, "en", registry, today=AS_OF)
    assert len(entries) == 3
    assert all(not e.known and e.fact is None for e in entries)
    assert all(e.say == facts.UNKNOWN_SAY["en"] for e in entries)


# --- card variants ----------------------------------------------------------


def test_card_variants_map_to_form(registry: facts.ProductRegistry) -> None:
    variants = card_variants(REGULAR, registry)
    assert {v.form_field for v in variants} == {"debit_card_variant"}
    assert {v.form_value for v in variants} == {v.code for v in variants}
    assert [v.code for v in card_variants(JAN_DHAN, registry)] == ["RUPAY"]
    assert card_variants(MINOR, registry) == []
    assert card_variants("no_such_product", registry) == []


# --- compare ----------------------------------------------------------------


@pytest.mark.parametrize("lang", ["gu", "hi", "en"])
@pytest.mark.parametrize(
    ("a", "b"), [(REGULAR, JAN_DHAN), (REGULAR, MINOR), (JAN_DHAN, MINOR)]
)
def test_compare_is_neutral(
    registry: facts.ProductRegistry, a: str, b: str, lang: str
) -> None:
    result = compare(a, b, lang, registry)
    assert result is not None
    assert result.refusal == facts.REFUSAL[lang]
    assert result.rows
    body = json.dumps(
        result.model_dump(mode="json", exclude={"refusal", "refusal_all"}),
        ensure_ascii=False,
    ).lower()
    for word in RANKING_WORDS:
        assert not re.search(rf"\b{re.escape(word)}\b", body), word
    # No field in the result names a rank, a score or a pick.
    assert not ({"rank", "score", "winner", "recommended"} & set(result.model_dump()))
    for row in result.rows:
        assert not ({"rank", "score", "winner"} & set(row.model_dump()))


def test_compare_refusal_in_every_language() -> None:
    assert set(facts.REFUSAL) == {"gu", "hi", "en"}
    assert facts.REFUSAL["en"] == "I cannot say which is better; I can give you the facts."


def test_compare_marks_unknown_and_rejects_bad_product(
    registry: facts.ProductRegistry,
) -> None:
    result = compare(REGULAR, MINOR, "en", registry)
    assert result is not None
    interest = next(r for r in result.rows if r.key == "interest_rate")
    assert interest.a.known and not interest.b.known
    assert interest.b.say == facts.UNKNOWN_SAY["en"]
    assert compare(REGULAR, "no_such_product", "en", registry) is None


# --- date text --------------------------------------------------------------


def test_spoken_date() -> None:
    assert facts.spoken_date(AS_OF, "gu") == DATE_TEXT["gu"]
    assert facts.spoken_date(AS_OF, "hi") == DATE_TEXT["hi"]
    assert facts.spoken_date(AS_OF, "en") == DATE_TEXT["en"]


def test_disclaimer_has_date(registry: facts.ProductRegistry) -> None:
    pack = registry.packs[REGULAR]
    for lang in ("gu", "hi", "en"):
        text = facts.disclaimer(pack, lang)
        assert DATE_TEXT[lang] in text
        assert "{as_of}" not in text
