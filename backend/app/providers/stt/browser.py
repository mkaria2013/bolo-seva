"""Browser speech-to-text stub.

The browser does the real work in the frontend. This class only reports
that the browser engine is available. It has no key. It makes no network call.
"""

from __future__ import annotations

from app.providers.router import ClientSideFallback
from app.providers.stt.base import SttProvider


class BrowserStt(SttProvider):
    name = "browser"
    key_env = None
    client_side = True

    def transcribe(
        self, audio_bytes: bytes, language_hint: str
    ) -> tuple[str, str, int]:
        raise ClientSideFallback("stt", language_hint, [])
