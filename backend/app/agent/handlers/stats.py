"""The audit trail and the impact numbers.

Three things are written down about a conversation, and each has its own rule
for what may go in: the session's audit trail (masked words, capped in length),
the impact numbers (a form, a language, counts; nothing about the person) and
the per-box counters behind the "hardest boxes" view. They are together so the
rules for what is recorded are read in one place.
"""

from __future__ import annotations

import logging

from app.db.models import AuditEvent, SessionState

log = logging.getLogger(__name__)
from app.forms.pack import FormPack

# A session keeps at most this many audit events (about 150 turns).
AUDIT_MAX_EVENTS = 300
# Events that are never dropped: the consent, the final yes, a scam warning,
# and anything about sending the form somewhere.
_AUDIT_ALWAYS_KEPT = {"consent", "final_confirm", "scam_guard"}


def _audit_is_kept(kind: str) -> bool:
    return kind in _AUDIT_ALWAYS_KEPT or kind.startswith("delivery")


class StatsMixin:
    """What the engine records. Needs ``self.store``, ``self.now`` and ``self.today``."""

    def _field_stat(self, s: SessionState, pack: FormPack, field_id: str, **counters: int) -> None:
        """Count how one box of a reviewed form goes, for the "hardest boxes" view.

        Only a form's box and a count. An uploaded form is left out: its box
        ids come from the labels of a file a customer brought.
        """
        if pack.auto_mapped:
            return
        try:
            self.store.bump_field(pack.form_id, field_id, **counters)
        except Exception as exc:  # a counter must never cost a turn
            log.info("Field counter skipped: %s", type(exc).__name__)

    def _count(self, s: SessionState, kind: str) -> None:
        """Add one event to the impact numbers. Nothing about the person goes in.

        Only the form, the language, how many turns it took and how long. An
        uploaded form is counted as "uploaded": its id is never stored. A
        failure here must not cost the customer their turn.
        """
        try:
            form = "uploaded" if (s.form_id or "").startswith("up_") else (s.form_id or "")
            seconds = max(0, int((self.now() - s.created_at).total_seconds()))
            self.store.record_stat(
                kind,
                self.today(),
                form=form,
                language=str(s.language),
                turns=s.turns,
                seconds=seconds,
                voice_turns=s.voice_turns,
            )
        except Exception as exc:
            log.info("Impact counter skipped: %s", type(exc).__name__)

    def _audit(
        self,
        s: SessionState,
        kind: str,
        transcript: str | None = None,
        detail: dict[str, str] | None = None,
    ) -> None:
        s.audit.append(
            AuditEvent(at=self.now(), kind=kind, language=s.language, transcript=transcript, detail=detail or {})
        )
        # The whole session is written again on every turn, so the trail must
        # not grow without end. The oldest ordinary events go first. The record
        # of what the customer agreed to never goes.
        while len(s.audit) > AUDIT_MAX_EVENTS:
            oldest = next((i for i, e in enumerate(s.audit) if not _audit_is_kept(e.kind)), None)
            if oldest is None:
                break  # Only protected events are left.
            del s.audit[oldest]
