"""Browser speech-to-text stub.

The browser does the real work in the frontend. This class only reports
that the browser engine is available. It has no key. It makes no network call.
"""

from __future__ import annotations

from app.providers.router import LANGUAGES_WITH_MARATHI, ClientSideFallback
from app.providers.stt.base import SttProvider


class BrowserStt(SttProvider):
    name = "browser"
    key_env = None
    client_side = True
    # The browser is the last step for every language the app speaks, Marathi too.
    default_languages = LANGUAGES_WITH_MARATHI

    def transcribe(
        self, audio_bytes: bytes, language_hint: str
    ) -> tuple[str, str, int]:
        raise ClientSideFallback("stt", language_hint, [])
