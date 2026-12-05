"""Browser text-to-speech stub.

The browser speaks the text in the frontend. This class only reports that
the browser engine is available. It has no key. It makes no network call.
"""

from __future__ import annotations

from app.providers.router import LANGUAGES_WITH_MARATHI, ClientSideFallback
from app.providers.tts.base import TtsProvider


class BrowserTts(TtsProvider):
    name = "browser"
    key_env = None
    client_side = True
    # The browser is the last step for every language the app speaks, Marathi too.
    default_languages = LANGUAGES_WITH_MARATHI

    def synthesize(self, text: str, language: str) -> tuple[bytes, str, int]:
        raise ClientSideFallback("tts", language, [])
