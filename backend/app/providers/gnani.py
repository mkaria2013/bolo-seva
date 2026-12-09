"""Gnani (Vachana): the calls its speech-to-text and text-to-speech share.

Gnani's plans below Enterprise allow one request a second for a key, and its
answer to a second one is 429 "only 1 active request is allowed at a time".
A turn of ours is two requests close together (hear the customer, speak the
reply), so without care every other turn would be refused. Two things here:

* requests are sent one at a time, a little over a second apart;
* a 429 is tried again after a short wait before it is given up on. Given up
  on at once, it would put the only key aside for a minute
  (app/providers/keys.py) and send the customer to the browser's voice.

Checked with live calls on 9 December 2026: Gujarati, Hindi and English both
ways, 264 calls with no error. Against Sarvam on the same sentences it heard
mobile numbers, amounts and names as well, and dates worse: a year said in
Gujarati words ("ઓગણીસસો એકાણું", 1991) came back as 1949. So it sits behind
Sarvam in a chain, not in front of it, unless a copy is set up to try it.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Mapping

from app.providers.router import ProviderHttpError, env_float, env_text, http_post

KEY_ENV = "GNANI_API_KEY"
DEFAULT_BASE_URL = "https://api.vachana.ai"
LANGUAGES = ("gu-IN", "hi-IN", "en-IN", "mr-IN")
MIN_GAP_S = 1.1  # one request a second, with a margin
BUSY_TRIES = 3
BUSY_WAIT_S = 1.2

_lock = threading.Lock()
_last_sent = [0.0]


def base_url(env: Mapping[str, str]) -> str:
    return env_text(env, "GNANI_BASE_URL", DEFAULT_BASE_URL).rstrip("/")


def send(env: Mapping[str, str], url: str, body: bytes, headers: Mapping[str, str]) -> tuple[bytes, str]:
    """POST to Gnani, one request at a time and no faster than it allows."""
    timeout = env_float(env, "PROVIDER_HTTP_TIMEOUT_S", 30.0)
    gap = env_float(env, "GNANI_MIN_GAP_S", MIN_GAP_S)
    with _lock:
        for attempt in range(BUSY_TRIES):
            wait = gap - (time.monotonic() - _last_sent[0])
            if wait > 0:
                time.sleep(wait)
            try:
                return http_post(url, body, headers, timeout)
            except ProviderHttpError as exc:
                if exc.status != 429 or attempt + 1 == BUSY_TRIES:
                    raise
                time.sleep(BUSY_WAIT_S)
            finally:
                _last_sent[0] = time.monotonic()
    raise ProviderHttpError("HTTP 429", 429)  # not reached: the loop returns or raises
