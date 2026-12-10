"""Changing an answer, skipping a box, leaving the form.

Every way the customer can undo or step round something: "that is wrong",
"which box?", "I don't have it", "ask me later", "another form". Each of them
has to leave the session consistent (a copy of a changed box is asked again,
a changed form is read back and sent anew), so the code that forgets things
is kept in one file, with ``_reset_form_progress`` as the one place that knows
everything a form owns.
"""

from __future__ import annotations

import re

from app.agent.extract import extract
from app.agent.handlers.common import _Turn
from app.agent.intents import IntentKind, is_change_word, match_field_by_label
from app.agent.planner import Plan
from app.agent.readback import open_part
from app.agent.readback import parts as read_back_parts
from app.agent.state_machine import Step
from app.agent.strings import loc, t
from app.agent.yesno import YesNo, is_yes_or_no_word, read_yes_no
from app.db.models import Awaiting, SessionState
from app.forms.models import AgentState, FieldDef, FieldType, FormUpdate, InputSource
from app.forms import lookups
from app.forms.pack import FormPack
from app.language.normalize import tokens

# Words that only frame a correction ("my ... is ..."), in the tokenizer's folded form.
_CORRECTION_FILLER = {
    w
    for phrase in ("my", "is", "it", "the", "not", "મારો", "મારી", "મારું", "છે", "નથી", "मेरा", "मेरी", "है", "नहीं", "माझा", "माझी", "माझे", "आहे", "नाही")
    for w in tokens(phrase)
}


# "Name" said alone is most often the person's own name.
_NAME_WORDS = {w for phrase in ("નામ", "नाम", "नाव", "name") for w in tokens(phrase)}
_EMAIL_WORDS = {w for phrase in ("ઈમેલ", "ઇમેલ", "ઈ-મેલ", "ईमेल", "इमेल", "email", "e-mail", "mail", "મેલ", "मेल") for w in tokens(phrase)}


class CorrectionMixin:
    """Corrections, skipped boxes and the change of form. Needs ``self._plan`` and ``self._correctable``."""

    # ---------------------------------------------------------- "which box?"

    def _hear_field_choice(
        self, s: SessionState, pack: FormPack, p: Plan | None, step: Step, text: str, turn: _Turn
    ) -> None:
        """The answer to "which box is wrong?": a box's name, or "all is right after all"."""
        lang = s.language
        if read_yes_no(text) is YesNo.YES:
            # "બધું બરાબર છે": nothing to change after all. Ask the open question again.
            s.awaiting = Awaiting.NOTHING
            return
        field_id, guesses = self._named_box(s, pack, p, step, text)
        if field_id is None and guesses:
            # The words fit a box only in part ("નામ", "સરનામું"): ask about the best one,
            # a yes or a no, instead of "which box?" again.
            self._guess_box(s, pack, guesses, turn)
            return
        if field_id is None:
            s.awaiting = Awaiting.FIELD_CHOICE
            # Not understood. "Which box?" again tells nobody what the boxes are called:
            # on a live call it was asked over and over. Say the names to choose from.
            turn.say(self._which_box(s, pack, p, step))
            turn.ask = False
            return
        s.awaiting = Awaiting.NOTHING
        self._clear(s, pack, field_id, turn)

    def _change_said(
        self, s: SessionState, pack: FormPack | None, p: Plan | None, step: Step, text: str, src: InputSource, turn: _Turn
    ) -> bool:
        """At the read-back or the last question, words that are not a yes or a no but name a box.

        "મોબાઇલ નંબર 9998887776 કરો" was answered "say yes or no". The box is
        opened, with the new value when one was said; words that fit a box only
        in part ask "do you want to change <box>?". False when no box fits.
        """
        if pack is None:
            return False
        field_id, guesses = self._named_box(s, pack, p, step, text)
        if field_id is not None:
            if not self._correction_with_value(s, pack, field_id, text, src, turn):
                self._clear(s, pack, field_id, turn)
            return True
        if guesses:
            self._guess_box(s, pack, guesses, turn)
            return True
        return False

    def _guess_box(self, s: SessionState, pack: FormPack, guesses: list[str], turn: _Turn) -> None:
        """ "Do you want to change <box>?" about the first guess. ``_hear_box_guess`` reads the answer."""
        s.awaiting = Awaiting.BOX_GUESS
        s.box_guesses = list(guesses)
        f = pack.fieldmap.get(guesses[0])
        turn.say(t("box_guess", s.language, name=(loc(f.label, s.language) if f else None) or guesses[0]))
        turn.ask = False

    def _hear_box_guess(
        self, s: SessionState, pack: FormPack, p: Plan | None, step: Step, text: str, turn: _Turn
    ) -> None:
        """The answer to "do you want to change <box>?": yes opens it, no asks about the next guess."""
        yn = read_yes_no(text)
        guesses = [g for g in s.box_guesses if pack.fieldmap.get(g) is not None]
        if yn is YesNo.YES and guesses:
            s.box_guesses = []
            s.awaiting = Awaiting.NOTHING
            self._clear(s, pack, guesses[0], turn)
            return
        if yn is YesNo.NO:
            rest = guesses[1:]
            if rest:
                self._guess_box(s, pack, rest, turn)
                return
            s.box_guesses = []
            s.awaiting = Awaiting.FIELD_CHOICE
            turn.say(self._which_box(s, pack, p, step))
            turn.ask = False
            return
        # Neither: the words may name another box ("no, the PIN code").
        s.box_guesses = []
        s.awaiting = Awaiting.FIELD_CHOICE
        self._hear_field_choice(s, pack, p, step, text, turn)

    def _named_box(
        self, s: SessionState, pack: FormPack, p: Plan | None, step: Step, text: str
    ) -> tuple[str | None, list[str]]:
        """The box a sentence names in full, or None with the boxes it fits in part, best first.

        "ના, સરનામું ખોટું છે" names the address: the words that only frame a
        correction ("no", "wrong", "is") are left out first. "નામ" fits the branch
        name and the customer's own name alike: each is asked about with a yes or no,
        not the first of them opened (the branch was changed to the customer's name,
        10 December 2026).
        """
        toks = [w for w in tokens(text) if not is_change_word(w) and not is_yes_or_no_word(w) and w not in _CORRECTION_FILLER]
        if not toks:
            return None, []
        correctable = self._correctable(s, pack, p)
        if step.state is AgentState.SECTION_READ_BACK and p is not None and s.channel != "phone":
            # The part just read out is where the mistake most likely is: look there first.
            part = open_part(read_back_parts(pack, p.required), s.read_ok)
            if part is not None:
                field_id, score = match_field_by_label(toks, [f for f in correctable if f.id in part[1]])
                if field_id is not None and score >= self.SURE:
                    return field_id, []
        field_id, score = match_field_by_label(toks, correctable)
        if field_id is not None and score >= self.SURE:
            return field_id, []
        # Part of a name, or a name several boxes share: only the boxes that have a value.
        # Not opened at once: they are the guesses for "do you want to change <box>?".
        filled = [f for f in correctable if s.values.get(f.id) not in (None, "")]
        scores = {f.id: match_field_by_label(toks, [f], loose=True)[1] for f in filled}
        if field_id is not None and field_id in scores:
            scores[field_id] += 1  # the one box the words fit best comes first
        # Equal fits: "મારું નામ" means a person's name before the branch's name; then the
        # shorter name first ("સરનામું" is more "નવું સરનામું" than "કયું સરનામું બદલવું છે").
        said_name = bool(_NAME_WORDS & set(toks))
        said_email = bool(_EMAIL_WORDS & set(toks))

        def is_email(f: FieldDef) -> bool:
            words = {w for label in (f.label.en, f.label.gu, f.label.hi, f.label.mr) if label for w in tokens(label)}
            return bool(_EMAIL_WORDS & words)

        ranked = sorted(
            (f for f in filled if scores[f.id]),
            key=lambda f: (
                -scores[f.id],
                not (said_name and f.type is FieldType.NAME),
                # "Address" alone is where one lives: the email address only when "email" is said.
                is_email(f) and not said_email,
                len(tokens(loc(f.label, s.language) or f.id)),
            ),
        )
        guesses: list[str] = []
        stems: set[str] = set()
        for f in ranked:
            # "નવું સરનામું" and "નવું સરનામું (લીટી ૨)" are one address: asked about once, by its first line.
            stem = re.sub(r"\(.*?\)|[0-9૦-૯०-९]", "", loc(f.label, s.language) or f.id).strip()
            if stem not in stems:
                stems.add(stem)
                guesses.append(f.id)
        return None, guesses[: self.NAMES_OFFERED]

    NAMES_OFFERED = 8
    # Opened at once: one box only, named by two of its words or more ("ઇન્કમ ટેક્સ").
    # One word ("પિન", "નામ") asks "do you want to change <box>?" first.
    SURE = 2

    def _which_box(self, s: SessionState, pack: FormPack, p: Plan | None, step: Step) -> str:
        """ "Which box?", with the names of the boxes that can be changed."""
        fields = [f for f in self._correctable(s, pack, p) if s.values.get(f.id) not in (None, "")]
        if step.state is AgentState.SECTION_READ_BACK and p is not None:
            if s.channel == "phone":
                just_read = [i for i in p.required if i not in s.read_ok][: self.NAMES_OFFERED]
            else:
                part = open_part(read_back_parts(pack, p.required), s.read_ok)
                just_read = part[1] if part else []
            first = [f for f in fields if f.id in just_read]
            fields = first + [f for f in fields if f.id not in just_read]
        names = [name for f in fields if (name := loc(f.label, s.language))]
        names = list(dict.fromkeys(names))[: self.NAMES_OFFERED]
        if not names:
            return t("correction_which", s.language)
        return t("correction_which_names", s.language, names=", ".join(names))

    # ------------------------------------------------------ the refused form

    def _hear_refused(
        self, s: SessionState, pack: FormPack | None, p: Plan | None, step: Step, text: str, src: InputSource, turn: _Turn
    ) -> None:
        """The EXPLAIN_REQUIREMENTS state's answer.

        The form was refused (a scheme's age limit). The only way on is to
        correct the answer that caused it: name the box, or say "no".
        """
        if pack is None:
            return
        lang = s.language
        answered = [f for f in self._correctable(s, pack, p) if s.values.get(f.id) not in (None, "")]
        field_id, _ = match_field_by_label(tokens(text), answered)
        wrong = read_yes_no(text) is YesNo.NO or any(is_change_word(w) for w in tokens(text))
        if field_id is None and wrong and len(answered) == 1:
            field_id = answered[0].id  # only one answer was given: that is the one
        if field_id is not None:
            self._clear(s, pack, field_id, turn)
        elif wrong:
            s.awaiting = Awaiting.FIELD_CHOICE
            turn.say(t("correction_which", lang))
            turn.ask = False

    def _ask_refused(self, s: SessionState, pack: FormPack | None, p: Plan | None, step: Step) -> str | None:
        """The EXPLAIN_REQUIREMENTS state's line: the plan refused the form (a scheme's age limit)."""
        return t("not_eligible_stop", s.language)

    # ------------------------------------------------------------ corrections

    def _correction_with_value(
        self, s: SessionState, pack: FormPack, field_id: str | None, text: str, src: InputSource, turn: _Turn
    ) -> bool:
        """A correction that already says the right value. True when it was used.

        Without this the engine heard "wrong, mobile number", emptied the box
        and asked again, although the customer had just said the number. The
        new value passes the same checks and is read back for a yes, like any
        answer; the old one is gone either way.
        """
        target = field_id or (s.pending.field_id if s.pending is not None else None)
        f = pack.fieldmap.get(target) if target else None
        if f is None or f.type in (FieldType.BOOL, FieldType.ENUM):
            return False
        label_words = {w for label in (f.label.en, f.label.gu, f.label.hi, f.label.mr) if label for w in tokens(label)}
        rest = " ".join(
            w
            for w in tokens(text)
            if not is_yes_or_no_word(w) and not is_change_word(w) and w not in label_words and w not in _CORRECTION_FILLER
        )
        if not rest:
            return False
        ex = extract(f, rest, values=s.values, today=self.today())
        if not ex.ok or self._too_long_for_form(pack, f, ex.value, s.language):
            return False
        quiet = _Turn()  # the box is emptied as in any correction, without the "let us take it again" line
        self._clear(s, pack, f.id, quiet)
        turn.updates.extend(quiet.updates)
        self._hold(s, f, ex.value, ex.original, ex.warning, src, turn)
        return True

    def _correct(
        self, s: SessionState, pack: FormPack, field_id: str | None, turn: _Turn,
        text: str = "", p: Plan | None = None, step: Step | None = None,
    ) -> None:
        if field_id is None and text and step is not None:
            # "ના, સરનામું ખોટું છે": the box is in the sentence, if not by its full name.
            self._hear_field_choice(s, pack, p, step, text, turn)
            return
        if field_id is None:
            s.awaiting = Awaiting.FIELD_CHOICE
            turn.say(t("correction_which", s.language))
            turn.ask = False
            return
        self._clear(s, pack, field_id, turn)

    @staticmethod
    def _leave_copy_group(s: SessionState, field_id: str) -> None:
        """Take one box out of the "same as" block it was copied with."""
        for leader in list(s.copy_groups):
            members = [m for m in s.copy_groups[leader] if m != field_id]
            if len(members) == len(s.copy_groups[leader]):
                continue
            if members:
                s.copy_groups[leader] = members
            else:
                del s.copy_groups[leader]

    def _clear(self, s: SessionState, pack: FormPack, field_id: str, turn: _Turn) -> None:
        """Forget one value, so the state machine asks for it again. Nothing else changes."""
        # The box is chosen: "which box?" is answered. Left open, every answer to the box's
        # own question was read as a box name, over and over (test of 10 December 2026).
        if s.awaiting is Awaiting.FIELD_CHOICE:
            s.awaiting = Awaiting.NOTHING
        # A city and state taken from the old PIN code would stay with the new one
        # (360311 changed to 364001 kept RAJKOT). Offered again from the new PIN instead;
        # a city the customer said in their own words is kept.
        old = s.values.get(field_id)
        for derived in pack.fieldmap.fields:
            if derived.derive_from != field_id or old in (None, ""):
                continue
            if s.values.get(derived.id) not in (None, "") and s.values.get(derived.id) == lookups.place_text(str(old)):
                s.values.pop(derived.id, None)
                s.originals.pop(derived.id, None)
                if derived.id in s.read_ok:
                    s.read_ok.remove(derived.id)
                turn.updates.append(FormUpdate(field_id=derived.id, value=None, source=InputSource.TYPED))
        # Named for a correction: it is asked now, even if it was left empty or put off before.
        s.blank_by_choice = [i for i in s.blank_by_choice if i != field_id]
        s.deferred = [i for i in s.deferred if i != field_id]
        s.values.pop(field_id, None)
        s.originals.pop(field_id, None)
        s.retries.pop(field_id, None)
        s.copied_from.pop(field_id, None)
        self._leave_copy_group(s, field_id)
        for copy_id in [c for c, source in s.copied_from.items() if source == field_id]:
            if copy_id not in s.copied_from:
                continue  # Already cleared with its block.
            # A copy of the box being changed: the block copied with it is asked again.
            # The block is the one recorded at the "same as" yes. Two blocks whose
            # ids start with the same word are still two blocks.
            leader = next((lead for lead, members in s.copy_groups.items() if copy_id in members), None)
            for member_id in s.copy_groups.pop(leader, [copy_id]) if leader else [copy_id]:
                s.values.pop(member_id, None)
                s.copied_from.pop(member_id, None)
                if member_id in s.read_ok:
                    s.read_ok.remove(member_id)
                turn.updates.append(FormUpdate(field_id=member_id, value=None, source=InputSource.TYPED))
        if s.pending is not None and s.pending.same:
            # A "same as" still waiting for its yes: the copies shown with it are not written.
            for copy_id in s.pending.copies:
                if s.values.get(copy_id) in (None, ""):
                    turn.updates.append(FormUpdate(field_id=copy_id, value=None, source=InputSource.TYPED))
        s.pending = None
        # Only this box leaves the accepted set: the other parts keep their yes.
        if field_id in s.read_ok:
            s.read_ok.remove(field_id)
        s.read_back_ok = False
        s.confirmed = False
        s.delivery_stage = s.delivery_channel = s.delivery_to = None  # a changed form is sent anew
        turn.updates.append(FormUpdate(field_id=field_id, value=None, source=InputSource.TYPED))
        f = pack.fieldmap.get(field_id)
        turn.say(t("correction_go", s.language, label=loc(f.label if f else None, s.language)))
        self._audit(s, "value_cleared", detail={"field_id": field_id})

    # ------------------------------------------------- "don't have", "later"

    def _skip_box(
        self, s: SessionState, pack: FormPack, f: FieldDef, wish: IntentKind, src: InputSource, turn: _Turn
    ) -> None:
        """The customer has no answer for this box now. Never leave them stuck on it.

        * A box they chose to add themselves is simply dropped again.
        * The first time, the box moves to the end: other boxes may jog the memory,
          and a helper may find the paper meanwhile.
        * Asked again at the end and still no answer, the box stays empty. The
          summary sheet names it, so it is written by hand at the bank. An honest
          gap is better than a guess, and better than a form that never prints.
        """
        lang = s.language
        label = loc(f.label, lang)
        if f.id in s.extra_fields:
            s.extra_fields.remove(f.id)
            turn.say(t("skip_optional", lang, label=label))
        elif f.id in s.deferred or (wish is IntentKind.DONT_HAVE and self._only_this_left(s, pack, f.id)):
            s.deferred = [i for i in s.deferred if i != f.id]
            if f.id not in s.blank_by_choice:
                s.blank_by_choice.append(f.id)
            turn.say(t("skip_left_blank", lang, label=label))
            self._audit(s, "box_left_blank", detail={"field_id": f.id})
        else:
            s.deferred.append(f.id)
            turn.say(t("skip_later", lang, label=label))
        s.retries.pop(f.id, None)

    def _only_this_left(self, s: SessionState, pack: FormPack, field_id: str) -> bool:
        """True when every other required box is filled: "later" would ask it again at once."""
        p = self._plan(s, pack)
        return p is not None and all(s.values.get(i) not in (None, "") for i in p.required if i != field_id)

    # -------------------------------------------------------- another form

    def _restart_choice(self, s: SessionState, turn: _Turn) -> None:
        """ "બેંક બદલો", "change form": back to the bank question. The answers were for
        the other form, so they go too; nothing of them can reach the new form."""
        s.bank_code = s.form_id = s.service_id = None
        self._reset_form_progress(s)
        self._audit(s, "form_restarted")
        turn.say(t("form_restarted", s.language))

    @staticmethod
    def _reset_form_progress(s: SessionState) -> None:
        """Forget everything that belonged to the form being left.

        One place, used by every path that changes the form. A field left out
        here leaks into the next form: the product question is skipped, an
        optional box is never offered, a "same as" copy points at a box that
        no longer exists. The consent, the language and the audit trail stay:
        they belong to the customer, not to a form.

        ``tests/test_engine_structure.py`` fails when ``SessionState`` gets a
        field that is neither reset here nor listed there as the customer's.
        """
        s.values.clear()
        s.originals.clear()
        s.retries.clear()
        s.name_noes.clear()
        s.last_heard.clear()
        s.copied_from.clear()
        s.copy_groups.clear()
        s.deferred.clear()
        s.blank_by_choice.clear()
        s.derive_declined.clear()
        s.forced_by_plan.clear()
        # The next form is a new form: when it is finished it is counted on its own.
        s.counted = False
        s.pending_queue = []
        s.extra_fields.clear()
        s.said.clear()
        s.read_ok.clear()
        s.asked.clear()
        s.pending = None
        s.awaiting = Awaiting.NOTHING
        s.box_guesses = []
        s.spelling_for = None
        s.last_implicit = None
        s.product_stage = None
        s.area = None
        s.optional_done = False
        s.explained = s.read_back_ok = s.confirmed = False
        s.delivery_stage = s.delivery_channel = s.delivery_to = None
