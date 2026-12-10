"""One box: reading the answer, holding it for a yes, writing it.

The FILLING state. An answer is read by the box's type, checked in code, and
held as "pending" until the customer says yes (or, for a low-risk box in the
tiered mode, written at once and echoed). Everything that can happen between
the question and the written value is here: a value said with the "no", a
second value that rode along, a value offered from the PIN code, a name that
is spelled, "same as the current address", and an answer too long to print.

The order of the checks in ``_fill`` is the behaviour. Do not reorder them
without a conversation test that shows why.
"""

from __future__ import annotations

import re

from app.agent.assist import invents, only_words_of
from app.agent.confirm import confirmation_text, heard_choice, mask_value, options_text, spoken_value
from app.agent.extract import Extraction, _is_address_line, clean_name_text, extract
from app.agent.handlers.common import (
    OFFER_TYPING_AFTER,
    SPELL_AFTER_NOES,
    _is_person_name,
    _same_leader,
    _same_members,
    _same_source,
    _says_same,
    _Turn,
)
from app.agent.intents import is_change_word, skip_intent
from app.agent.multi import _INTRO as INTRO_WORDS
from app.agent.multi import split_extra
from app.agent.planner import Plan
from app.agent.readback import IMPLICIT, confirm_tier
from app.agent.state_machine import Step
from app.agent.strings import has, loc, t
from app.agent.yesno import YesNo, is_yes_or_no_word, read_yes_no
from app.db.models import Awaiting, PendingValue, QueuedAnswer, SessionState
from app.forms import filler, lookups
from app.forms.models import (
    CombPlacement,
    FieldDef,
    FieldType,
    FieldValue,
    FormUpdate,
    InputSource,
    Language,
    LinePlacement,
)
from app.forms.pack import FormPack
from app.language.digits import to_ascii_digits
from app.language.normalize import tokens
from app.language.spelling import letter_by_letter, spell, spoken_letters

# A value said again after its box was left (see ``_late_correction``): how far back to look,
# and which kinds can be told apart from an answer to the box now asked.
LATE_LOOK_BACK = 3
_LATE_CODES = frozenset({FieldType.IFSC, FieldType.PAN})
_LATE_NUMBERS = frozenset({FieldType.MOBILE_IN, FieldType.PINCODE, FieldType.DATE})
_WORD_BOXES = frozenset({FieldType.NAME, FieldType.ENUM, FieldType.BOOL})
# Words in a text box's id that say the box itself holds a number.
_NUMBER_BOX = frozenset(
    {"account", "acct", "number", "no", "num", "id", "code", "cheque", "ref", "reference", "folio", "customer", "card", "phone", "mobile", "tel", "fax", "pin", "pincode", "amount"}
)
_WHOLE = {
    FieldType.MOBILE_IN: re.compile(r"(?:\+?91)?[6-9]\d{9}"),
    FieldType.PINCODE: re.compile(r"[1-9]\d{5}"),
    FieldType.IFSC: re.compile(r"[A-Z]{4}0[A-Z0-9]{6}"),
    FieldType.PAN: re.compile(r"[A-Z]{5}\d{4}[A-Z]"),
}


MAX_SPOKEN_CHOICES = 5  # more choices than this are too many to say in one question
# A box for one part of a name: more than this many words in it is a sentence, not a name.
_ONE_PART_NAME = ("first_name", "last_name", "middle_name", "surname")
WORDS_IN_ONE_PART = 2
WORDS_IN_A_NAME = 4


_PHONE_ACKS = ("implicit_ack", "implicit_ack_ok", "implicit_ack_good")
_FIRST_NAME, _LAST_NAME = "first_name", "last_name"


def _first_and_last(f: FieldDef, text: str, upcoming: list[FieldDef]) -> tuple[str, list[tuple[str, str]]]:
    """ "રમેશ પટેલ" said for the first name, when the surname is the next question.

    Asked for a first name, most people give their whole name. Taken whole it
    prints "RAMESH PATEL" as the first name, and the surname is asked again.
    Exactly two words, and the surname box of the same person coming up: the
    first word answers this box and the second waits for the next. Each is
    still read back on its own. Three words are left alone: the middle one is
    a father's or a husband's name as often as it is a middle name.
    """
    if f.type is not FieldType.NAME or not f.id.endswith(_FIRST_NAME):
        return text, []
    last_id = f.id[: -len(_FIRST_NAME)] + _LAST_NAME
    if not any(g.id == last_id and g.type is FieldType.NAME for g in upcoming[:3]):
        return text, []
    words = clean_name_text(text).split()
    if len(words) != 2:
        return text, []
    return words[0], [(last_id, words[1])]


def _wordy_name(f: FieldDef, ex: Extraction) -> bool:
    """A name the rules accepted that has more words than its box is for."""
    if f.type is not FieldType.NAME or any(k in f.id for k in ("bank", "branch")):
        return False
    words = len(str(ex.original or ex.value).split())
    limit = WORDS_IN_ONE_PART if any(part in f.id for part in _ONE_PART_NAME) else WORDS_IN_A_NAME
    return words > limit


def _whole_answer_kind(text: str) -> FieldType | None:
    """The kind of value this answer is, when it is nothing but one mobile number, PIN code, IFSC code or PAN."""
    words = [w for w in tokens(to_ascii_digits(text)) if w not in INTRO_WORDS]
    compact = re.sub(r"[\s\-]", "", "".join(words)).upper()
    for kind, shape in _WHOLE.items():
        if shape.fullmatch(compact):
            return kind
    return None



# Boxes for one part of a name, where a spelled name is one word.
_ONE_WORD_NAMES = ("first_name", "middle_name", "last_name")

class AnswerMixin:
    """The FILLING state. Needs ``self._plan``, ``self.assist``, ``self.confirm_mode`` and ``self.today``."""

    def _hear_filling(
        self, s: SessionState, pack: FormPack | None, p: Plan | None, step: Step, text: str, src: InputSource, turn: _Turn
    ) -> None:
        """The FILLING state's answer. Without a form and an open box there is nothing to fill."""
        if pack is not None and step.field_id:
            self._fill(s, pack, step.field_id, text, src, turn)

    def _ask_field(self, s: SessionState, pack: FormPack | None, p: Plan | None, step: Step) -> str | None:
        """The FILLING state's question: the read-back of a held value, or the box's own question."""
        if pack is None or not step.field_id:
            return None
        lang = s.language
        f = pack.fieldmap.get(step.field_id)
        assert f is not None
        if s.pending is not None:
            parts = []
            if s.pending.warning and has(f"warn_{s.pending.warning}"):
                parts.append(t(f"warn_{s.pending.warning}", lang))
            if s.pending.derived:
                parts.append(t("confirm_derived", lang, label=loc(f.label, lang), value=str(s.pending.value)))
            elif s.pending.same:
                parts.append(t("confirm_same", lang, label=loc(f.label, lang), value=str(s.pending.value)))
            elif s.pending.spelled:
                spelled = str(s.pending.value)
                # "Z-A-V-E-R" is for the eye. On a call the letters are said by their names.
                letters = spoken_letters(spelled, lang.value) if s.channel == "phone" else ""
                parts.append(t("confirm_spelled", lang, letters=letters or letter_by_letter(spelled)))
            else:
                parts.append(confirmation_text(f, s.pending.value, lang, s.pending.original, heard_only=s.channel == "phone"))
            return " ".join(parts)
        if _same_leader(pack, f):
            return t("ask_same_as", lang, label=loc(f.label, lang))
        if f.type is FieldType.ENUM and 2 <= len(f.options or {}) <= MAX_SPOKEN_CHOICES:
            # The choices are part of the question. Before, they were said only after a
            # wrong answer, so the customer had to guess what the form allows.
            return t("ask_choice", lang, label=loc(f.label, lang), options=options_text(f, lang, heard_only=s.channel == "phone"))
        return t("ask_field", lang, label=loc(f.label, lang))

    def _fill(
        self, s: SessionState, pack: FormPack, field_id: str, text: str, src: InputSource, turn: _Turn
    ) -> None:
        f = pack.fieldmap.get(field_id)
        assert f is not None
        lang = s.language

        if s.pending is not None:
            yn = read_yes_no(text)
            if yn is YesNo.YES:
                # A block copied from the current address ("the same"): the caller agreed to
                # exactly that, and the current address has its own read-back.
                agreed = [field_id, *s.pending.copies] if s.pending.same else [field_id]
                self._commit(s)
                if s.channel == "phone":
                    # On a call every word costs the caller time. This value was read out
                    # on its own and agreed to: that was its read-back, and the read-back
                    # at the end of the section does not say it a second time.
                    s.read_ok.extend(i for i in agreed if i not in s.read_ok)
                self._cross_say(s, pack, field_id, src, turn)
                self._take_queued(s, pack, src, turn)
                return
            if yn is YesNo.NO:
                if s.pending.same:
                    # "Same as the current address?" No: the copies shown with it go too.
                    turn.updates.extend(FormUpdate(field_id=c, value=None, source=src) for c in s.pending.copies)
                # "ના, 9876543211": the no carries the right value. Use it, after the same checks.
                rest = " ".join(w for w in tokens(text) if not is_yes_or_no_word(w))
                again = extract(f, rest, values=s.values, today=self.today()) if rest else None
                if again is not None and again.ok and again.value != s.pending.value:
                    if self._too_long_for_form(pack, f, again.value, lang):
                        s.pending = None
                        turn.updates.append(FormUpdate(field_id=field_id, value=None, source=src))
                        turn.say(self._too_long_text(pack, f, lang))
                        return
                    self._hold(s, f, again.value, again.original, again.warning, src, turn)
                    return
                rejected = s.pending
                s.pending = None
                self._field_stat(s, pack, field_id, noes=1)
                s.pending_queue = []  # what came with a wrong answer is not trusted either
                if rejected.derived and field_id not in s.derive_declined:
                    s.derive_declined.append(field_id)  # refused once: ask it plainly, never offer again
                turn.updates.append(FormUpdate(field_id=field_id, value=None, source=src))
                if _is_person_name(f):
                    s.name_noes[field_id] = s.name_noes.get(field_id, 0) + 1
                    s.last_heard[field_id] = str(rejected.value)
                    if s.name_noes[field_id] >= SPELL_AFTER_NOES:
                        # Saying it again gives the same spelling: ask for it letter by letter.
                        s.awaiting = Awaiting.SPELLING
                        s.spelling_for = field_id
                        # A caller has no screen to type on: the phone's words do not offer one.
                        turn.say(t("spell_ask_phone" if s.channel == "phone" else "spell_ask", lang))
                        turn.ask = False  # the spelling request is the question
                        return
                turn.say(t("value_rejected", lang))
                return
            # Not yes or no: maybe the user just said the value again, corrected.
            ex = extract(f, text, values=s.values, today=self.today())
            if ex.ok and ex.value != s.pending.value:
                if self._too_long_for_form(pack, f, ex.value, lang):
                    # The same measure as a first answer: never hold what cannot print.
                    turn.say(self._too_long_text(pack, f, lang))
                    return
                self._hold(s, f, ex.value, ex.original, ex.warning, src, turn)
            else:
                turn.say(t("yes_no_unclear", lang))
            return

        if turn.last_implicit and turn.last_implicit != field_id:
            if self._implicit_reply(s, pack, f, turn.last_implicit, text, src, turn):
                return

        # "I don't have it" or "ask me later", said instead of the value. A yes-or-no
        # box and a choice take such words as their answer, so they are left alone.
        if f.type not in (FieldType.BOOL, FieldType.ENUM) and s.awaiting is not Awaiting.SPELLING:
            wish = skip_intent(text)
            if wish is not None:
                self._skip_box(s, pack, f, wish, src, turn)
                return

        if _same_leader(pack, f) and _says_same(text):
            self._hold_same(s, pack, f, src, turn)
            return

        if s.awaiting is Awaiting.SPELLING:
            if s.spelling_for != field_id:
                s.awaiting, s.spelling_for = Awaiting.NOTHING, None  # another box now
            else:
                self._spelled(s, pack, f, text, src, turn)
                return

        # A value for one of the next two boxes may ride along ("... Anand 388001").
        # It is kept only when the rest is still a good answer for this box.
        s.pending_queue = []
        extras: list[tuple[str, str]] = []
        p_now = self._plan(s, pack)
        if p_now is not None:
            order = p_now.required
            start_at = order.index(field_id) + 1 if field_id in order else 0
            upcoming = [
                g
                for i in order[start_at:]
                if s.values.get(i) in (None, "") and (g := pack.fieldmap.get(i)) is not None
            ]
            trimmed, extras = split_extra(text, f, upcoming)
            if extras and extract(f, trimmed, values=s.values, today=self.today()).ok:
                text = trimmed
            else:
                extras = []
        if not extras:
            text, extras = _first_and_last(f, text, upcoming if p_now is not None else [])
        s.pending_queue = [QueuedAnswer(field_id=i, text=words) for i, words in extras]

        if self._late_number_in_text(s, pack, f, text, src, turn):
            return

        ex = extract(f, text, values=s.values, today=self.today())
        guessed = False
        if not ex.ok and ex.error != "empty" and self.assist is not None:
            # The rules could not read it. The model may rewrite these words for this
            # one field; the rewrite passes the same checks, then the read-back "yes".
            plain = self.assist(f, text, lang)
            if plain and not invents(f, text, plain):
                again = extract(f, plain, values=s.values, today=self.today())
                if again.ok:
                    ex = again
                    guessed = True  # a rewrite is a guess: it always waits for a yes
        if ex.ok and self.assist is not None and _wordy_name(f, ex):
            # A sentence in a box for one name ("my father, his name, people call him Mahesh").
            # The rules took all of it. The model may pick the name out, and only out: every
            # word it gives must be one the customer said, so it cannot supply a name.
            picked = self.assist(f, text, lang)
            if picked and only_words_of(picked, text):
                again = extract(f, picked, values=s.values, today=self.today())
                if again.ok and again.value != ex.value:
                    ex = again
                    guessed = True
        self._field_stat(
            s, pack, field_id, attempts=1, typed=int(src is InputSource.TYPED), assisted=int(guessed), errors=int(not ex.ok)
        )
        if ex.ok and self._too_long_for_form(pack, f, ex.value, lang):
            # Ask now, not at the download: the same measure the PDF uses says it will not fit.
            s.retries[field_id] = s.retries.get(field_id, 0) + 1
            turn.say(self._too_long_text(pack, f, lang))
            if s.retries[field_id] >= OFFER_TYPING_AFTER:
                turn.say(t("offer_typing", lang))
            self._say_way_out(s, f, turn)
            return
        if ex.ok:
            self._accept(s, pack, f, ex, src, turn, guessed=guessed)
            self._take_queued(s, pack, src, turn)  # nothing happens while this box waits for its yes
            return
        if self._late_correction(s, pack, f, text, src, turn):
            return
        s.pending_queue = []
        s.retries[field_id] = s.retries.get(field_id, 0) + 1
        turn.say(self._error_text(f, ex.error or "invalid", lang, heard_only=s.channel == "phone"))
        if s.retries[field_id] >= OFFER_TYPING_AFTER:
            turn.say(t("offer_typing", lang))
        self._say_way_out(s, f, turn)

    def _late_correction(
        self, s: SessionState, pack: FormPack, asked: FieldDef, text: str, src: InputSource, turn: _Turn
    ) -> bool:
        """These words are no answer for the box asked, but are plainly a new value for a box just filled.

        After "this IFSC code does not look like the bank you named" people say the
        IFSC code again. By then the next box (the account number) is being asked, so
        the new code was refused as a bad account number and the old one stayed on the
        form. Kept narrow, like ``multi.split_extra``: only for one of the boxes filled
        just before, and only a value whose kind cannot be mistaken here:

        * a code of letters and digits (IFSC, PAN), whatever box is asked;
        * a mobile number, a PIN code or a date, only when the box asked takes
          words (a name, a choice, yes or no). Asked for a number, a wrong number
          is far more likely a slip of this answer than a correction of the last.

        The new value passes the same checks and is read back for a yes, like any correction.
        """
        p = self._plan(s, pack)
        if p is None or asked.id not in p.required:
            return False
        kinds = set(_LATE_CODES)
        if asked.type in _WORD_BOXES:
            kinds |= _LATE_NUMBERS
        kinds.discard(asked.type)
        return self._correct_earlier(s, pack, p, asked, kinds, text, src, turn)

    def _late_number_in_text(
        self, s: SessionState, pack: FormPack, asked: FieldDef, text: str, src: InputSource, turn: _Turn
    ) -> bool:
        """A mobile number or a PIN code said again while a line of free text is asked.

        A text box takes any words, so "380001" said after "this PIN code is not in
        the state you named" was written into the next address line, and the wrong
        PIN code stayed. When the whole answer is one such number or code, and a box
        of that kind was filled just before, it is a correction of that box. A text
        box that itself holds a number (an account, a reference) is left alone.
        """
        if asked.type is not FieldType.TEXT or _NUMBER_BOX & set(asked.id.split("_")):
            return False
        kind = _whole_answer_kind(text)
        p = self._plan(s, pack)
        if kind is None or p is None or asked.id not in p.required:
            return False
        return self._correct_earlier(s, pack, p, asked, {kind}, text, src, turn)

    def _correct_earlier(
        self, s: SessionState, pack: FormPack, p: Plan, asked: FieldDef, kinds: set[FieldType],
        text: str, src: InputSource, turn: _Turn,
    ) -> bool:  # fmt: skip
        at = p.required.index(asked.id)
        for field_id in reversed(p.required[max(0, at - LATE_LOOK_BACK) : at]):
            earlier = pack.fieldmap.get(field_id)
            if earlier is None or earlier.type not in kinds or s.values.get(field_id) in (None, ""):
                continue
            if self._correction_with_value(s, pack, field_id, text, src, turn):
                return True
        return False

    def _say_way_out(self, s: SessionState, f: FieldDef, turn: _Turn) -> None:
        """After the third failed try at one box, say how to leave it.

        Nobody should go round the same question for ever. "નથી" leaves the
        box to be written by hand at the bank (see ``_skip_box``). A choice or
        a yes-or-no box takes that word as its answer, so it is not offered there.
        """
        if f.type in (FieldType.BOOL, FieldType.ENUM):
            return
        if s.retries.get(f.id, 0) > OFFER_TYPING_AFTER:
            turn.say(t("skip_hint", s.language))

    # ------------------------------------------- confirmation by risk (F-1)

    def _offer_derived(self, s: SessionState, pack: FormPack, field_id: str, turn: _Turn) -> None:
        """Offer the city and state that the postal directory gives for the PIN code.

        Saying a town and a state, and having them written in English capitals,
        is where voice input goes wrong most. The PIN code already says both.
        The value is only offered: it waits for a yes like any answer, and a
        "no" asks the box plainly and never offers again.
        """
        f = pack.fieldmap.get(field_id)
        if f is None or not f.derive_from or field_id in s.derive_declined:
            return
        if s.values.get(field_id) not in (None, ""):
            return
        pin = s.values.get(f.derive_from)
        place = lookups.place_text(str(pin)) if pin else None
        if place is None or self._too_long_for_form(pack, f, place, s.language):
            return
        s.pending = PendingValue(field_id=field_id, value=place, derived=True)
        turn.updates.append(FormUpdate(field_id=field_id, value=place, source=InputSource.TYPED))

    def _take_queued(self, s: SessionState, pack: FormPack, src: InputSource, turn: _Turn) -> None:
        """Use the values that came along with the answer just settled (app.agent.multi).

        One at a time, and only while no box waits for a yes. Each passes the
        same checks as a spoken answer and is confirmed by its own tier: a
        mobile number is read back, a PIN code is echoed. A value that fails
        its check is dropped without a word; its box is simply asked as usual.
        """
        while s.pending_queue and s.pending is None:
            queued = s.pending_queue.pop(0)
            target = pack.fieldmap.get(queued.field_id)
            p = self._plan(s, pack)
            if target is None or p is None or queued.field_id not in p.required:
                continue
            if s.values.get(queued.field_id) not in (None, ""):
                continue
            ex = extract(target, queued.text, values=s.values, today=self.today())
            if not ex.ok or self._too_long_for_form(pack, target, ex.value, s.language):
                continue
            self._accept(s, pack, target, ex, src, turn, guessed=False)

    def _accept(
        self, s: SessionState, pack: FormPack, f: FieldDef, ex: Extraction, src: InputSource, turn: _Turn, *, guessed: bool
    ) -> None:
        """Take a checked answer: hold it for a yes, or write it at once and echo it."""
        self._hold(s, f, ex.value, ex.original, ex.warning, src, turn)
        if not self._may_skip_yes(s, pack, f, ex, guessed):
            return
        lang = s.language
        self._commit(s)
        s.last_implicit = f.id
        shown = spoken_value(f, ex.value, lang)
        if s.channel == "phone":
            shown = heard_choice(f, shown)
        if ex.original and ex.original != ex.value:
            # What will print, with the customer's own words. On a call both are the same
            # sounds said twice, so the caller hears their own words once.
            # On a call the words heard keep speech-to-text's full stop: "...સરદારનગર. . પિન કોડ".
            shown = ex.original.rstrip(" .।") if s.channel == "phone" else f"{shown} ({ex.original})"
        # The same words after every answer are tiring to hear twenty times on a call.
        ack = _PHONE_ACKS[len(s.values) % len(_PHONE_ACKS)] if s.channel == "phone" else "implicit_ack"
        turn.say(t(ack, lang, label=loc(f.label, lang), value=shown))
        if not s.implicit_hint_given:
            turn.say(t("implicit_hint", lang))
            s.implicit_hint_given = True
        self._cross_say(s, pack, f.id, src, turn)

    def _may_skip_yes(self, s: SessionState, pack: FormPack, f: FieldDef, ex: Extraction, guessed: bool) -> bool:
        """True when this answer is safe to write without waiting for a yes.

        Never for a guess (a rewrite by the model, a value with a warning such
        as a two-digit year), and never when the value changes what the form
        asks: a date of birth under 18 brings in a guardian, and that must be
        heard and agreed to before the plan moves.
        """
        if self.confirm_mode != "tiered" or guessed or ex.warning:
            return False
        if s.channel == "phone" and f.id == "email":
            return False  # heard, not seen: an address is read out and agreed to before it is written
        if confirm_tier(f) != IMPLICIT or s.service_id is None:
            return False
        before = self._plan(s, pack)
        after = self._plan(s, pack, {**s.values, f.id: ex.value})
        return before is not None and after is not None and (after.service_id, after.required, after.says) == (
            before.service_id,
            before.required,
            before.says,
        )

    def _implicit_reply(
        self, s: SessionState, pack: FormPack, f: FieldDef, last_id: str, text: str, src: InputSource, turn: _Turn
    ) -> bool:
        """The turn after a box was written without a yes. True when this handled the words.

        "ના" takes the box back and asks it again. "ના, 18 એપ્રિલ" replaces it.
        A bare "હા" only agrees with the echo, so the open question is asked
        again without an error. Anything else is the answer to the open question.
        """
        last = pack.fieldmap.get(last_id)
        words = tokens(text)
        if last is None or not words:
            return False
        # A yes-or-no box, or a choice with a "no" option, takes these words as its answer.
        answers_open = extract(f, text, values=s.values, today=self.today()).ok
        if all(is_yes_or_no_word(w) for w in words) and read_yes_no(text) is YesNo.YES:
            return not answers_open  # agreeing with the echo; the question comes again
        if not (read_yes_no(words[0]) is YesNo.NO or is_change_word(words[0])):
            return False
        rest = " ".join(w for w in words if not is_yes_or_no_word(w) and not is_change_word(w))
        if not rest:
            if answers_open:
                return False  # "no" answers the open question
            self._clear(s, pack, last_id, turn)
            return True
        again = extract(last, rest, values=s.values, today=self.today())
        if not again.ok or self._too_long_for_form(pack, last, again.value, s.language):
            return False  # not a new value for that box: it is the answer to this one
        turn.updates.append(FormUpdate(field_id=last_id, value=None, source=src))
        s.values.pop(last_id, None)
        if last_id in s.read_ok:
            s.read_ok.remove(last_id)
        self._accept(s, pack, last, again, src, turn, guessed=False)
        return True

    # ------------------------------------------------ "same as", and spelling

    def _hold_same(self, s: SessionState, pack: FormPack, f: FieldDef, src: InputSource, turn: _Turn) -> None:
        """ "એ જ": the block takes the current address's values, read back for a yes."""
        p = self._plan(s, pack)
        known = {**(p.forced if p else {}), **s.values}
        source = _same_source(f)
        if known.get(source) in (None, ""):
            turn.say(t("not_understood", s.language))  # nothing to copy yet: ask for it plainly
            return
        copies = {
            m.id: known[_same_source(m)]
            for m in _same_members(pack, f)
            if m.id != f.id and known.get(_same_source(m)) not in (None, "")
        }
        self._hold(s, f, known[source], None, None, src, turn)
        assert s.pending is not None
        s.pending.copies = copies
        s.pending.same = True
        # The screen shows the copied boxes too: the city and PIN of the permanent address
        # showed "—" while the form had them (website test, 10 December 2026).
        for member_id, value in copies.items():
            member = pack.fieldmap.get(member_id)
            shown = mask_value(member, value) if member is not None else value
            turn.updates.append(FormUpdate(field_id=member_id, value=shown, source=src))

    def _spelled(self, s: SessionState, pack: FormPack, f: FieldDef, text: str, src: InputSource, turn: _Turn) -> None:
        """A name spelled letter by letter, or typed in Latin letters: the same name
        checks as any answer, then a letter-by-letter read-back and the customer's yes."""
        lang = s.language
        latin = spell(text)
        # Speech-to-text joins the letters it heard and ends with a full stop: "બી ઓ આર એ ડી"
        # came back as "BORAD." on a voice test, and the stop made it "not a spelling".
        plain = text.strip().strip(".।,?!").strip()
        if latin is None and plain.replace(" ", "").isascii() and plain.replace(" ", "").isalpha():
            latin = " ".join(plain.upper().split())  # typed, or heard as one Latin word
            if s.channel == "phone" and plain.isupper() and f.id.endswith(_ONE_WORD_NAMES):
                # Letters said one by one, which speech-to-text grouped in its own way:
                # "એસ ડબલ્યુ એ પી એન આય એલ" came back as "SWAP NIL." on a voice test.
                latin = latin.replace(" ", "")
        if latin is None:
            turn.say(t("spell_again", lang))
            turn.ask = False  # not "say the first name": that is what failed
            return
        ex = extract(f, latin, values=s.values, today=self.today())
        if not ex.ok:
            turn.say(self._error_text(f, ex.error or "invalid", lang, heard_only=s.channel == "phone"))
            return
        if self._too_long_for_form(pack, f, ex.value, lang):
            turn.say(self._too_long_text(pack, f, lang))
            return
        self._hold(s, f, ex.value, None, ex.warning, src, turn)
        assert s.pending is not None
        s.pending.spelled = True

    # ------------------------------------------------------ held, then written

    def _hold(
        self,
        s: SessionState,
        f: FieldDef,
        value: FieldValue,
        original: str | None,
        warning: str | None,
        src: InputSource,
        turn: _Turn,
    ) -> None:
        s.pending = PendingValue(field_id=f.id, value=value, original=original, warning=warning)
        turn.updates.append(FormUpdate(field_id=f.id, value=mask_value(f, value), source=src))

    def _commit(self, s: SessionState) -> None:
        pending = s.pending
        assert pending is not None
        s.values[pending.field_id] = pending.value
        if pending.same:
            pack = self._pack(s)
            leader = pack.fieldmap.get(pending.field_id) if pack else None
            s.copied_from[pending.field_id] = _same_source(leader) if leader else ""
            for member_id, value in pending.copies.items():
                s.values[member_id] = value
                member = pack.fieldmap.get(member_id) if pack else None
                if member is not None:
                    s.copied_from[member_id] = _same_source(member)
            # The block that was copied together, by name. A correction clears
            # exactly these boxes; it never guesses the block from the ids.
            s.copy_groups[pending.field_id] = [pending.field_id, *pending.copies]
        else:
            s.copied_from.pop(pending.field_id, None)
            self._leave_copy_group(s, pending.field_id)  # answered on its own: no longer a copy
        if pending.original:
            s.originals[pending.field_id] = pending.original
        else:
            s.originals.pop(pending.field_id, None)
        s.retries.pop(pending.field_id, None)
        s.name_noes.pop(pending.field_id, None)
        s.last_heard.pop(pending.field_id, None)
        # It has a value now: it is neither waiting for later nor left empty.
        s.deferred = [i for i in s.deferred if i != pending.field_id]
        s.blank_by_choice = [i for i in s.blank_by_choice if i != pending.field_id]
        if s.spelling_for == pending.field_id:
            s.awaiting, s.spelling_for = Awaiting.NOTHING, None
        # A new value was never read back, whatever was accepted for this box before.
        changed = {pending.field_id, *pending.copies} if pending.same else {pending.field_id}
        s.read_ok = [i for i in s.read_ok if i not in changed]
        s.pending = None
        self._audit(s, "value_committed", detail={"field_id": pending.field_id})

    # ------------------------------------------- an answer that cannot be used

    @staticmethod
    def _too_long_for_form(pack: FormPack, f: FieldDef, value: FieldValue, lang: Language) -> bool:
        """True when the value cannot fit its box and continuation lines on the printed form."""
        if not isinstance(f.placement, (LinePlacement, CombPlacement)):
            return False
        text, issue = filler.format_value(f, value, lang)
        if issue is not None and issue.kind == "overflow":
            return True  # a name part longer than its section on the form
        return bool(text) and issue is None and filler.chain_overflows(pack, f, text)

    @staticmethod
    def _too_long_text(pack: FormPack, f: FieldDef, lang: Language) -> str:
        """Why the answer does not fit, with the real limit.

        A name printed in sections (first, middle, last) has a limit for each
        part. Quoting the total ("30 letters") sends the customer round in
        circles: "रमेश महेशभाई पटेल" is 23 letters and still does not fit,
        because the middle section holds 8.
        """
        layout = f.render.format or ""
        if layout.startswith("segments:"):
            sizes = [size for _, size in filler.parse_segments(layout)]
            if len(sizes) == 3:
                return t("err_too_long_parts", lang, first=sizes[0], middle=sizes[1], last=sizes[2])
        if _is_address_line(f):
            # "78 letters at most" means nothing to someone who does not read: say what to keep.
            return t("err_too_long_address", lang, max=filler.chain_capacity(pack, f))
        return t("err_too_long_box", lang, max=filler.chain_capacity(pack, f))

    def _error_text(self, f: FieldDef, error: str, lang: Language, *, heard_only: bool = False) -> str:
        if error == "yes_no":
            return t("yes_no_unclear", lang)
        key = f"err_{error}"
        if not has(key):
            return t("not_understood", lang)
        return t(key, lang, max=f.max_chars or 0, options=options_text(f, lang, heard_only=heard_only))
