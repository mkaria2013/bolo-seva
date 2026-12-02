"""The packs built from uploads. They live in memory and expire.

A reviewed pack is a directory in the repository. An uploaded form must never
become one: it is one person's file, mapped by the scanner alone. So it lives
here, keyed by a random upload id, and is gone 12 hours after its last use
(the same life as a session) or when the store is full.

``PackRegistry.get`` asks this store for any form id that starts with
``up_``, which is how the engine, the filler and the API reach an upload
without knowing it is one.

Limit of this design: the store is per process. With sealed sessions
(serverless hosting) another copy of the app would not have the upload, so
the upload endpoint refuses there and says the full app is needed.
"""

from __future__ import annotations

import secrets
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field

from app.forms import filler, pack_builder
from app.forms.ingest import Proposal
from app.forms.models import LocalizedText
from app.forms.pack import FormPack

DEFAULT_TTL_S = 12 * 60 * 60
DEFAULT_MAX = 200

UPLOAD_TITLE = LocalizedText(en="Uploaded form", gu="અપલોડ કરેલું ફોર્મ", hi="अपलोड किया गया फॉर्म")


@dataclass
class Upload:
    upload_id: str
    pdf: bytes  # The sanitized bytes. The original is never kept.
    proposal: Proposal
    pack: FormPack
    last_used: float
    # Field id -> (x, y, w, h) for the review screen; filled on first use.
    boxes: dict[str, tuple[float, float, float, float] | None] | None = field(default=None)

    @property
    def form_id(self) -> str:
        return self.pack.form_id


def form_id_of(upload_id: str) -> str:
    return f"{pack_builder.UPLOAD_PREFIX}{upload_id}"


class EphemeralPacks:
    """Upload id -> pack, with a time limit and a size limit. Thread-safe."""

    def __init__(
        self,
        ttl_s: float = DEFAULT_TTL_S,
        max_items: int = DEFAULT_MAX,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.ttl_s = ttl_s
        self.max_items = max_items
        self._clock = clock
        self._lock = threading.Lock()
        self._items: OrderedDict[str, Upload] = OrderedDict()

    def __len__(self) -> int:
        with self._lock:
            self._purge()
            return len(self._items)

    # ------------------------------------------------------------ internals

    def _forget(self, upload: Upload) -> None:
        filler.forget_positions(upload.pack)

    def _purge(self) -> None:
        """Drop what expired, then the least recently used above the cap."""
        now = self._clock()
        for key in [k for k, u in self._items.items() if now - u.last_used > self.ttl_s]:
            self._forget(self._items.pop(key))
        while len(self._items) > self.max_items:
            _, oldest = self._items.popitem(last=False)
            self._forget(oldest)

    # --------------------------------------------------------------- public

    def add(self, pdf: bytes, proposal: Proposal) -> Upload:
        """Build the pack and keep it. Raises ``PackBuildError`` with nothing to fill."""
        upload_id = secrets.token_hex(8)
        pack = pack_builder.build_pack(proposal, pdf, form_id=form_id_of(upload_id), title=UPLOAD_TITLE)
        upload = Upload(upload_id, pdf, proposal, pack, self._clock())
        with self._lock:
            self._items[upload_id] = upload
            self._purge()
        return upload

    def get(self, upload_id: str) -> Upload | None:
        with self._lock:
            self._purge()
            upload = self._items.get(upload_id)
            if upload is None:
                return None
            upload.last_used = self._clock()
            self._items.move_to_end(upload_id)
            return upload

    def recent(self) -> list[Upload]:
        """Every live upload, most recently used first.

        For the curator's Form Studio only, which is guarded: an upload id is
        the key to one person's form, so no public endpoint lists them.
        """
        with self._lock:
            self._purge()
            return list(reversed(self._items.values()))

    def get_pack(self, form_id: str) -> FormPack | None:
        """The pack for an ``up_...`` form id, or None when it is gone."""
        if not form_id.startswith(pack_builder.UPLOAD_PREFIX):
            return None
        upload = self.get(form_id[len(pack_builder.UPLOAD_PREFIX) :])
        return upload.pack if upload else None

    def replace(self, upload_id: str, proposal: Proposal) -> Upload | None:
        """Rebuild the pack from a changed proposal (the review screen).

        The id and the PDF stay, so a session that already points at this form
        sees the new map on its next turn. Raises ``PackBuildError`` when the
        change leaves nothing to fill; the old pack then stays.
        """
        current = self.get(upload_id)
        if current is None:
            return None
        pack = pack_builder.build_pack(
            proposal, current.pdf, form_id=current.form_id, title=UPLOAD_TITLE
        )
        with self._lock:
            if upload_id not in self._items:
                return None
            self._forget(current)
            current.proposal, current.pack = proposal, pack
            return current

    def delete(self, upload_id: str) -> bool:
        with self._lock:
            upload = self._items.pop(upload_id, None)
        if upload is None:
            return False
        self._forget(upload)
        return True
