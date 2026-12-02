"""Voice activity detection: has the caller finished speaking?

On the desk the browser decides this (``frontend/src/lib/vad.ts``). A phone
has no browser, so the server listens instead. This is the same detector,
line for line, with the same tests (``tests/test_telephony.py``), so a caller
and a desk customer are given the same time to answer.

Pure logic, fed one loudness level (RMS, 0..1) at a time:

* Speech starts when the level stays above ``speech_level`` for ``speech_ms``.
* After speech, ``silence_ms`` below the level means done.
* No speech within ``no_speech_ms``, or ``max_ms`` in all, also means done.

The noise floor of the first quiet frames raises the level on a noisy line.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

WAITING = "waiting"
SPEAKING = "speaking"
DONE = "done"


@dataclass(frozen=True)
class VadOptions:
    speech_level: float = 0.02
    speech_ms: float = 150
    silence_ms: float = 1200
    no_speech_ms: float = 7000
    max_ms: float = 20000


class Vad:
    def __init__(self, options: VadOptions | None = None) -> None:
        self.options = options or VadOptions()
        self.spoke = False
        self.state = WAITING
        self._start = -1.0
        self._loud_since = -1.0
        self._quiet_since = -1.0
        self._floor = 0.0
        self._floor_frames = 0

    def feed(self, level: float, now: float) -> str:
        """Feed one level at time ``now`` (ms). Returns the state after it."""
        o = self.options
        if self.state == DONE:
            return self.state
        if self._start < 0:
            self._start = now
        # Only quiet frames teach the noise floor: a caller who speaks at once is not noise.
        if self._floor_frames < 5 and not self.spoke and level < o.speech_level * 4:
            self._floor = (self._floor * self._floor_frames + level) / (self._floor_frames + 1)
            self._floor_frames += 1
        threshold = max(o.speech_level, self._floor * 2.5)
        loud = level >= threshold
        if loud:
            self._quiet_since = -1.0
            if self._loud_since < 0:
                self._loud_since = now
            if not self.spoke and now - self._loud_since >= o.speech_ms:
                self.spoke = True
        else:
            self._loud_since = -1.0
            if self._quiet_since < 0:
                self._quiet_since = now
        if self.spoke:
            self.state = DONE if not loud and now - self._quiet_since >= o.silence_ms else SPEAKING
        elif now - self._start >= o.no_speech_ms:
            self.state = DONE
        if now - self._start >= o.max_ms:
            self.state = DONE
        return self.state

    @property
    def loud(self) -> bool:
        """True while the level is above the threshold: speech may be starting."""
        return self._loud_since >= 0


def rms(samples: Sequence[float]) -> float:
    """The RMS level of one block of samples."""
    return math.sqrt(sum(s * s for s in samples) / len(samples)) if len(samples) else 0.0
