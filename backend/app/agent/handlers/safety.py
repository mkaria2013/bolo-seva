"""The guards: cross-checks, the OTP guard, the Aadhaar numbers to hide.

These protect the customer and are not part of the questions. They are apart
from the answer handling so that a change to how a box is read cannot weaken
them by accident: an OTP is refused before it is kept anywhere, a full Aadhaar
number never leaves in a reply, and an answer that cannot agree with the
others is asked again now and not found at the download.
"""

from __future__ import annotations

from app.agent.handlers.common import _Turn
from app.agent.intents import looks_like_otp
from app.agent.strings import has, t
from app.db.models import SessionState
from app.forms import crosscheck
from app.forms.models import FieldDef, FieldType, FormUpdate, InputSource
from app.forms.pack import FormPack


class SafetyMixin:
    """The guards. Needs ``self._plan``, ``self._audit`` and ``self.today``."""

    @staticmethod
    def _aadhaar_numbers(s: SessionState, pack: FormPack | None) -> list[str]:
        """Every Aadhaar number this session holds, confirmed or still waiting for a yes."""
        if pack is None:
            return []
        ids = {f.id for f in pack.fieldmap.fields if f.type is FieldType.AADHAAR}
        found = [str(v) for k, v in s.values.items() if k in ids and v]
        if s.pending is not None and s.pending.field_id in ids and s.pending.value:
            found.append(str(s.pending.value))
        return found

    @staticmethod
    def _otp_like_answer(text: str, current: FieldDef | None) -> bool:
        """True when six bare digits arrive where six digits cannot be the answer.

        A PIN code, an amount, a date typed as digits and a free-text box can
        all be six digits. Anywhere else (a name, a mobile number, a yes-or-no
        question, the bank choice) six digits is most likely an OTP the
        customer was told to read out. It is refused, never stored.
        """
        if not looks_like_otp(text):
            return False
        six_digits_fit = {FieldType.PINCODE, FieldType.INR_AMOUNT, FieldType.DATE, FieldType.TEXT}
        return current is None or current.type not in six_digits_fit

    def _cross_say(self, s: SessionState, pack: FormPack, field_id: str, src: InputSource, turn: _Turn) -> None:
        """Right after a box is written: does it agree with the other answers?

        A warning is said once and the conversation goes on; the customer may
        be right. A blocker cannot be right, so the box is emptied and asked
        again now, while the customer is here, and not found at the download.
        """
        p = self._plan(s, pack)
        if p is None:
            return
        known = {**p.forced, **s.values}
        found = crosscheck.about(crosscheck.run(pack, known, service_id=p.service_id, today=self.today()), field_id)
        if not found:
            return
        finding = next((f for f in found if f.severity == "blocker"), found[0])
        key = f"cross_{finding.code}"
        if has(key):
            turn.say(t(key, s.language))
        self._audit(s, "cross_check", detail={"code": finding.code, "field_id": field_id})
        if finding.severity != "blocker":
            return
        s.values.pop(field_id, None)
        s.originals.pop(field_id, None)
        s.read_ok = [i for i in s.read_ok if i != field_id]
        if s.last_implicit == field_id:
            s.last_implicit = None
        turn.updates.append(FormUpdate(field_id=field_id, value=None, source=src))
