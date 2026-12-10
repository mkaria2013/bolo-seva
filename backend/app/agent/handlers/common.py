"""What several parts of the engine share.

The turn being built (``_Turn``), the thresholds that more than one part reads,
and the "same as the current address" helpers, which the answer, the reply and
the correction all need. They are here, and not in ``app.agent.orchestrator``,
so that a handler module never has to import the orchestrator (that would be a
circle). The orchestrator re-exports every name, so old imports keep working.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.agent.yesno import YesNo, read_yes_no
from app.forms.models import AgentState, FieldDef, FieldType, FormUpdate
from app.forms.pack import FormPack
from app.language.normalize import phrase_in, tokens

YES_NO_STATES = {AgentState.CONSENT, AgentState.SECTION_READ_BACK, AgentState.FINAL_CONFIRM}
OFFER_TYPING_AFTER = 2  # failed answers for one field (B4.1 polishes this)

# After this many "no"s to a heard name, the agent asks for the spelling.
SPELL_AFTER_NOES = 2


def _is_person_name(f: FieldDef) -> bool:
    """A person's name box; a bank or branch name box is a NAME field too, but not spelled."""
    return f.type is FieldType.NAME and not any(k in f.id for k in ("bank", "branch"))


# ---- "same as the current address" ---------------------------------------------
# A box with render.format "same_as:<field>" can be copied from that field. The
# boxes of one block share the id prefix ("perm_", "comm_"); the first of them in
# the form is the one asked, and "same" there copies the whole block.
_SAME_WORDS = [tokens(p) for p in [
    "એ જ", "એજ", "તે જ", "સરખું", "સરખુ", "હાલનું જ", "એ જ સરનામું", "same", "same as above", "same as current",
    "same address", "वही", "वही पता", "समान", "same hai",
    "तोच", "तोच पत्ता", "तेच", "तसाच", "सारखाच", "सेम",
]]


# "એ જ" as speech-to-text writes it in English letters: "Age." on a voice test, which was
# then printed as the permanent address. Only as the whole answer: "old age home" is an address.
_SAME_HEARD_ALONE = [["age"], ["aj"], ["a", "j"], ["ej"], ["e", "j"], ["aye", "j"], ["ae", "j"]]


def _same_source(f: FieldDef) -> str:
    layout = f.render.format or ""
    return layout.split(":", 1)[1] if layout.startswith("same_as:") else ""


def _same_members(pack: FormPack, f: FieldDef) -> list[FieldDef]:
    prefix = f.id.split("_")[0]
    return [m for m in pack.fieldmap.fields if _same_source(m) and m.id.split("_")[0] == prefix]


def _same_leader(pack: FormPack | None, f: FieldDef | None) -> bool:
    if pack is None or f is None or not _same_source(f):
        return False
    members = _same_members(pack, f)
    return bool(members) and members[0].id == f.id


def _says_same(text: str) -> bool:
    """ "એ જ", "same as above", or a plain yes to "same as the current address?"."""
    toks = tokens(text)
    if not toks or len(toks) > 6:
        return False
    if toks in _SAME_HEARD_ALONE:
        return True
    return any(phrase_in(p, toks) for p in _SAME_WORDS) or read_yes_no(text) is YesNo.YES


class SessionNotFound(LookupError):
    """No session has this id."""


@dataclass
class _Turn:
    parts: list[str] = field(default_factory=list)
    updates: list[FormUpdate] = field(default_factory=list)
    ask: bool = True  # append the question for the next step
    repeat: bool = False
    # The box written without a yes on the turn before. A "no" now takes it back.
    last_implicit: str | None = None

    def say(self, text: str) -> None:
        if text:
            self.parts.append(text)
