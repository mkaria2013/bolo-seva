"""The account or scheme, explained before its form is filled.

When the bank's own facts exist for the chosen service, the customer hears
them first (minimum balance by where the branch is, the premium, the cover)
and decides: this one, or another. Which facts are spoken, and in what order,
is decided by the lists in this file, so a fact in doubt is left out in one
place.
"""

from __future__ import annotations

from app.agent.handlers.common import _Turn
from app.agent.planner import Plan
from app.agent.state_machine import Step
from app.agent.strings import loc, t
from app.agent.yesno import YesNo, read_yes_no
from app.db.models import SessionState
from app.forms.models import InputSource, Language, LocalizedText
from app.forms.pack import FormPack
from app.language.digits import localize_digits
from app.language.enum_match import match_enum
from app.language.normalize import tokens
from app.language.numbers import format_inr

# ---- where the branch is: the bank's minimum balance depends on it ---------------
AREAS = ("metro_urban", "semi_urban", "rural")
AREA_LABELS = {
    "metro_urban": LocalizedText(en="City or metro", gu="મોટું શહેર", hi="बड़ा शहर", mr="मोठे शहर"),
    "semi_urban": LocalizedText(en="Small town", gu="નાનું શહેર", hi="छोटा शहर", mr="छोटे शहर"),
    "rural": LocalizedText(en="Village", gu="ગામ", hi="गाँव", mr="गाव"),
}
AREA_SYNONYMS = {
    "metro_urban": ["મેટ્રો", "શહેર", "મોટું શહેર", "અમદાવાદ", "સુરત", "વડોદરા", "રાજકોટ", "metro", "city", "urban", "महानगर", "शहर", "बड़ा शहर", "मोठे शहर", "मुंबई", "पुणे", "नागपूर"],
    "semi_urban": ["નાનું શહેર", "તાલુકો", "કસ્બો", "semi urban", "semi-urban", "small town", "town", "कस्बा", "छोटा शहर", "तहसील", "छोटे शहर", "लहान शहर", "तालुका"],
    "rural": ["ગામ", "ગામડું", "ગામડે", "village", "rural", "गाँव", "गांव", "देहात", "गाव", "खेडे", "खेडेगाव", "ग्रामीण"],
}
_KNOW_NOT = {w for p in ["ખબર", "पता", "know", "sure", "माहीत", "माहित", "ठाऊक"] for w in tokens(p)}

# The facts of a product that are said before its form is filled, in this order.
# A fact whose source is in doubt is left out of this list on purpose (the
# PMJJBY lien period: the rules say 30 days, one page of the bank's form 45).
_SCHEME_FACTS = ("premium", "cover", "pension", "contribution")
_PRODUCT_FACTS_SPOKEN = (
    "eligibility", "interest_rate", "minimum_balance", "debit_card", "cheque_book", "limits", "documents",
    "other_accounts", "income_tax_payer", "premium", "cover", "pension", "contribution", "auto_debit",
)


class ProductMixin:
    """The EXPLAIN_PRODUCT state. Needs ``self._pack`` and ``self._reset_form_progress``."""

    def _hear_product(
        self, s: SessionState, pack: FormPack | None, p: Plan | None, step: Step, text: str, src: InputSource, turn: _Turn
    ) -> None:
        """The EXPLAIN_PRODUCT state's answer."""
        self._product_answer(s, text, turn)

    def _ask_product(self, s: SessionState, pack: FormPack | None, p: Plan | None, step: Step) -> str | None:
        """The EXPLAIN_PRODUCT state's question: the facts, then "this one?"."""
        return self._product_text(s, s.language)

    def _product(self, s: SessionState):  # noqa: ANN202 - ProductPack | None
        """The bank's facts for the chosen service: product id "<bank code>_<service id>"."""
        pack = self._pack(s)
        if pack is None or s.service_id is None:
            return None
        try:
            from app.products import facts

            found = facts.default_registry().get(f"{pack.source.bank.code.lower()}_{s.service_id}")
        except Exception:  # facts are an extra; never a reason to fail a turn
            return None
        return found if found is not None and found.bank_code == pack.source.bank.code else None

    def _start_product(self, s: SessionState) -> None:
        """When the service is known: explain the account first, if the bank's facts exist."""
        if s.product_stage is not None or s.service_id is None:
            return
        product = self._product(s)
        if product is None:
            s.product_stage = "done"
            return
        mb = product.fact("minimum_balance")
        tiers = {mb.value.get(k) for k in AREAS} if mb is not None and mb.value else set()
        s.product_stage = "area" if len(tiers - {None}) > 1 else "decide"

    def _product_answer(self, s: SessionState, text: str, turn: _Turn) -> None:
        lang = s.language
        if s.product_stage == "area":
            area = match_enum(text, AREA_LABELS, AREA_SYNONYMS)
            if area is None and not (_KNOW_NOT & set(tokens(text))):
                turn.say(t("not_understood", lang))
                return
            s.area = area  # None: "ખબર નથી", so every area's amount is said
            s.product_stage = "decide"
            return
        yn = read_yes_no(text)
        if yn is YesNo.YES:
            s.product_stage = "done"
            self._audit(s, "account_chosen", detail={"service": s.service_id or ""})
            # No extra line: the reply goes on with "the form is ready, N boxes" and the first question.
        elif yn is YesNo.NO:
            # Another account: back to the bank's services; nothing was filled yet.
            pack = self._pack(s)
            s.bank_code = pack.source.bank.code if pack else s.bank_code
            s.form_id = s.service_id = None
            # Nothing was asked yet; only that form's automatic values (country code 91) are here.
            self._reset_form_progress(s)
            turn.say(t("product_other", lang))
        else:
            turn.say(t("yes_no_unclear", lang))

    def _product_text(self, s: SessionState, lang: Language) -> str:
        product = self._product(s)
        if product is None:  # facts vanished: go on to the form
            s.product_stage = "done"
            return t("product_go", lang)
        if s.product_stage == "area":
            return t("product_area_ask", lang)
        code = lang.value.split("-")[0]
        parts = [loc(product.name, lang) + "."]
        for key in _PRODUCT_FACTS_SPOKEN:
            fact = product.fact(key)
            if fact is None:
                continue
            if key == "minimum_balance" and s.area and fact.value and fact.value.get(s.area):
                amount = localize_digits(format_inr(int(fact.value[s.area])), lang)
                parts.append(t("product_area_balance", lang, amount=amount))
                waived = (fact.value.get("waived_say") or {}).get(code)
                if waived:
                    parts.append(waived)
                continue
            parts.append(getattr(fact.say, code, None) or fact.say.en)
        as_of = loc(product.disclaimer, lang).replace("{as_of}", localize_digits(product.as_of.strftime("%d/%m/%Y"), lang))
        parts.append(as_of)
        # An insurance or a pension scheme is joined, not "opened".
        scheme = any(product.fact(k) is not None for k in _SCHEME_FACTS)
        parts.append(t("scheme_decide_ask" if scheme else "product_decide_ask", lang))
        return " ".join(parts)
