"""Consent, the read-back and the final yes.

The three places where the customer agrees to something, and the closing line
after it. What counts as agreement is the same idea in all three: a clear yes
is recorded in the audit trail, a no opens a way to change things, and anything
else is asked again. They are together so that rule is read once.
"""

from __future__ import annotations

import logging

from app.agent.confirm import display_value, heard_choice, mask_text

log = logging.getLogger(__name__)
from app.agent.handlers.common import _Turn
from app.agent.planner import Plan
from app.agent.readback import open_part
from app.agent.readback import parts as read_back_parts
from app.agent.state_machine import Step
from app.agent.strings import loc, t
from app.agent.yesno import YesNo, read_yes_no
from app.db.models import Awaiting, SessionState
from app.forms import filler
from app.forms.models import InputSource, Language
from app.forms.pack import FormPack


class ReviewMixin:
    """The CONSENT, SECTION_READ_BACK, FINAL_CONFIRM and RENDER_PDF states."""

    # ----------------------------------------------------------------- consent

    def _hear_consent(
        self, s: SessionState, pack: FormPack | None, p: Plan | None, step: Step, text: str, src: InputSource, turn: _Turn
    ) -> None:
        """The CONSENT state's answer. Only a clear yes is consent."""
        lang = s.language
        yn = read_yes_no(text)
        if yn is YesNo.YES:
            s.consent = True
            self._audit(s, "consent", transcript=mask_text(text))
        elif yn is YesNo.NO:
            turn.say(t("consent_declined", lang))
            turn.ask = False
        else:
            turn.say(t("yes_no_unclear", lang))

    def _ask_consent(self, s: SessionState, pack: FormPack | None, p: Plan | None, step: Step) -> str | None:
        """The CONSENT state's question."""
        return self._consent_text(s.language)

    def _consent_text(self, lang: Language) -> str:
        """The consent question, with where the voice goes when it leaves this machine."""
        if not self.hosted_speech:
            return t("consent_ask", lang)
        return f"{t('hosted_speech_note', lang)} {t('consent_ask', lang)}"

    # ----------------------------------------------------------- the read-back

    def _hear_read_back(
        self, s: SessionState, pack: FormPack | None, p: Plan | None, step: Step, text: str, src: InputSource, turn: _Turn
    ) -> None:
        """The SECTION_READ_BACK state's answer: yes to this part, or "which box is wrong?"."""
        lang = s.language
        yn = read_yes_no(text)
        if yn is YesNo.YES and pack is not None and p is not None:
            # The yes covers the part that was read out, and nothing else.
            part = open_part(read_back_parts(pack, p.required), s.read_ok)
            if s.channel == "phone":
                part = (0, self._heard_next(s, p))
            for field_id in part[1] if part else []:
                if field_id not in s.read_ok:
                    s.read_ok.append(field_id)
        elif yn is YesNo.NO and self._change_said(s, pack, p, step, text, src, turn):
            pass  # "ના, સરનામું ખોટું છે": the box was in the same sentence
        elif yn is YesNo.NO:
            s.awaiting = Awaiting.FIELD_CHOICE
            # A caller cannot see the boxes: the names are said with the question.
            named = s.channel == "phone" and pack is not None
            turn.say(self._which_box(s, pack, p, step) if named else t("correction_which", lang))
            turn.ask = False
        elif not self._change_said(s, pack, p, step, text, src, turn):
            turn.say(t("yes_no_unclear", lang))

    def _ask_read_back(self, s: SessionState, pack: FormPack | None, p: Plan | None, step: Step) -> str | None:
        """The SECTION_READ_BACK state's question: the open part, read out. None without a form."""
        if pack is None or p is None:
            return None
        lang = s.language
        all_parts = read_back_parts(pack, p.required)
        part = open_part(all_parts, s.read_ok)
        number, ids = part if part else (0, list(p.required))
        if s.channel == "phone":
            # What was read out alone and agreed to is not read out again (see _fill). The
            # rest is said a few values at a time with no "part 2 of 7": on a live call
            # seven parts and seven yeses took two minutes and forty seconds.
            items = "; ".join(
                f"{loc(f.label, lang)}: {heard_choice(f, display_value(f, s.values.get(f.id), lang))}"
                for fid in self._heard_next(s, p)
                if (f := pack.fieldmap.get(fid)) is not None
            )
            return t("read_back_phone", lang, items=items)
        items = "; ".join(
            f"{loc(f.label, lang)}: {display_value(f, s.values.get(f.id), lang)}"
            for fid in ids
            if (f := pack.fieldmap.get(fid)) is not None
        )
        if len(all_parts) <= 1:
            return t("read_back", lang, items=items)
        return t("read_back_part", lang, n=number + 1, total=len(all_parts), items=items)

    HEARD_AT_ONCE = 6  # values a listener can check in one go

    def _heard_next(self, s: SessionState, p: Plan) -> list[str]:
        """On a call: the next few boxes the caller has not yet agreed to."""
        left = [i for i in p.required if i not in s.read_ok]
        return left[: self.HEARD_AT_ONCE]

    # ----------------------------------------------------------- the final yes

    def _hear_final_confirm(
        self, s: SessionState, pack: FormPack | None, p: Plan | None, step: Step, text: str, src: InputSource, turn: _Turn
    ) -> None:
        """The FINAL_CONFIRM state's answer. The yes is recorded and the form counted once."""
        lang = s.language
        yn = read_yes_no(text)
        if yn is YesNo.YES:
            s.confirmed = True
            self._audit(s, "final_confirm", transcript=mask_text(text))
            if not s.counted:  # a correction and a second yes is still one form
                s.counted = True
                self._count(s, "form_completed")
        elif yn is YesNo.NO and self._change_said(s, pack, p, step, text, src, turn):
            pass  # "ના, નામ ખોટું છે": the box was in the same sentence
        elif yn is YesNo.NO:
            s.awaiting = Awaiting.FIELD_CHOICE
            turn.say(t("correction_which", lang))
            turn.ask = False
        elif not self._change_said(s, pack, p, step, text, src, turn):
            turn.say(t("yes_no_unclear", lang))

    def _ask_final_confirm(self, s: SessionState, pack: FormPack | None, p: Plan | None, step: Step) -> str | None:
        """The FINAL_CONFIRM state's question, with how many checks the form passed."""
        lang = s.language
        passed = self._checks_passed(s, pack, p)
        said = f"{t('checks_passed', lang, n=passed)} " if passed else ""
        return said + t("final_confirm", lang)

    def _checks_passed(self, s: SessionState, pack: FormPack | None, p: Plan | None) -> int:
        """How many bank-ready checks the form passes now; 0 when any fails.

        Said before the final yes, so the customer hears that the form was
        checked and not only written. A number is said only when nothing
        failed: "5 checks passed" must never sit next to a form that will be
        refused. A problem here must not break the turn, so it says nothing.
        """
        if pack is None or p is None:
            return 0
        try:
            from app.forms import preflight

            values = filler.apply_wrap(pack, filler.apply_derived(pack, self._plan_values(s, p)), s.language)
            report = preflight.run(
                pack,
                values,
                required_ids=p.required,
                confirmed=True,
                language=s.language,
                service_id=p.service_id,
                today=self.today(),
            )
            checks = preflight.checklist(report, pack, values, p.required, confirmed=True)
        except Exception as exc:
            log.info("Checklist skipped: %s", type(exc).__name__)
            return 0
        counted = [c for c in checks if c.id != "customer_confirmed"]
        if any(c.status == "fail" for c in counted):
            return 0
        return sum(1 for c in counted if c.status == "pass")

    # ------------------------------------------------------------- the closing

    def _ask_closing(self, s: SessionState, pack: FormPack | None, p: Plan | None, step: Step) -> str | None:
        """The RENDER_PDF state's line: the form is ready, and what to carry to the bank."""
        lang = s.language
        closing = t("confirmed", lang)
        service = pack.services.get(p.service_id) if pack is not None and p is not None else None
        if service is not None and service.documents:
            items = "; ".join(loc(doc, lang) for doc in service.documents)
            closing = f"{closing} {t('carry_documents', lang, items=items)}"
        return closing
