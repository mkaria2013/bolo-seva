"""Several keys for one provider, used one after the other.

A provider's credits run out in the middle of a day, and from then on every
turn fell back to the browser's voice and the rules. With more than one key
the application carries on by itself:

    SARVAM_API_KEYS=first-key,second-key,third-key

The keys are used **one by one, in the order written**. The first is used for
everything until the provider refuses it; then the next takes over and the
same request is sent again, so the customer notices nothing. They are not
spread across requests: that would drain every account together and leave no
warning before all of them stop at once.

What a refusal means decides what happens to the key:

* out of credits, or not a valid key: the key is put aside for a long while
  (it is tried again later, in case the account was topped up);
* too many requests: the key rests for a minute and the next one is used;
* anything else (the provider's own fault, a bad request, a timeout) says
  nothing about the key, so no key is put aside and the error goes on to the
  router as before.

With every key put aside the provider fails at once, without a network call,
and the router moves to the next provider in the chain.

``<NAME>_API_KEY`` (one key) keeps working, alone or together with the list.
A key is never logged: a log line names it by its place in the list.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Mapping
from typing import TypeVar

from app.providers.router import ProviderHttpError

log = logging.getLogger(__name__)

T = TypeVar("T")

EXHAUSTED_S = 60 * 60.0  # out of credits: look again in an hour, in case it was topped up
INVALID_S = 6 * 60 * 60.0  # not a key the provider knows: little reason to ask again soon
RATE_LIMITED_S = 60.0  # too many requests in a minute
MAX_REST_S = 300.0  # a Retry-After longer than this is not believed

# Sarvam's error codes (docs.sarvam.ai, and the live API for the first). Other
# providers use the HTTP status alone, which the second table reads.
_BY_CODE: dict[str, tuple[str, float]] = {
    "invalid_api_key_error": ("invalid", INVALID_S),
    "insufficient_quota_error": ("out of credits", EXHAUSTED_S),
    "rate_limit_exceeded_error": ("rate limited", RATE_LIMITED_S),
}
# The provider's own model is saturated: another key meets the same queue.
_NOT_THE_KEY = {"model_rate_limit_exceeded_error"}
_BY_STATUS: dict[int, tuple[str, float]] = {
    401: ("invalid", INVALID_S),
    402: ("out of credits", EXHAUSTED_S),
    403: ("invalid", INVALID_S),
    429: ("rate limited", RATE_LIMITED_S),
}


def plural(key_env: str) -> str:
    """The name of the list variable: SARVAM_API_KEY -> SARVAM_API_KEYS."""
    return f"{key_env}S"


def read_keys(env: Mapping[str, str], key_env: str) -> tuple[str, ...]:
    """Every key configured for ``key_env``, in order, each once.

    The list variable comes first (it says the order on purpose); the single
    variable is added if it is not already in the list. Commas, spaces and new
    lines all separate keys, so a list pasted one per line works too.
    """
    raw = f"{env.get(plural(key_env), '')},{env.get(key_env, '')}"
    keys: list[str] = []
    for part in raw.replace("\n", ",").replace(" ", ",").split(","):
        key = part.strip().strip("\"'")
        if key and key not in keys:
            keys.append(key)
    return tuple(keys)


def verdict(exc: ProviderHttpError) -> tuple[str, float] | None:
    """(why, seconds to put the key aside), or None when the refusal is not about the key."""
    code = getattr(exc, "code", None)
    if code in _NOT_THE_KEY:
        return None
    found = _BY_CODE.get(code or "") or _BY_STATUS.get(exc.status or 0)
    if found is None:
        return None
    why, seconds = found
    if why == "rate limited":
        asked = getattr(exc, "retry_after", None)
        if asked is not None and 0 < asked <= MAX_REST_S:
            seconds = float(asked)
    return why, seconds


class KeyPool:
    """The keys of one provider, and which of them are put aside until when."""

    def __init__(self, name: str, keys: tuple[str, ...], clock: Callable[[], float] = time.monotonic) -> None:
        self.name = name
        self.keys = keys
        self._clock = clock
        self._aside: dict[str, tuple[float, str]] = {}  # key -> (until, why)
        self._lock = threading.Lock()

    def usable(self) -> list[str]:
        """The keys that may be tried now, in the order they were written."""
        now = self._clock()
        with self._lock:
            for key, (until, _) in list(self._aside.items()):
                if until <= now:
                    del self._aside[key]
            return [key for key in self.keys if key not in self._aside]

    def put_aside(self, key: str, why: str, seconds: float) -> None:
        with self._lock:
            first_time = key not in self._aside
            self._aside[key] = (self._clock() + seconds, why)
            left = len(self.keys) - len(self._aside)
        if first_time:
            log.warning(
                "%s key #%d of %d is %s; %d key(s) left.",
                self.name, self.keys.index(key) + 1, len(self.keys), why, left,
            )  # fmt: skip

    def counts(self) -> dict[str, int]:
        """How many keys there are and how many may be used now. Never a key."""
        return {"total": len(self.keys), "working": len(self.usable())}

    def reasons(self) -> list[str]:
        """Why each key that is put aside is put aside, by its place in the list."""
        self.usable()  # forget what has run out
        with self._lock:
            return [f"#{self.keys.index(key) + 1}: {why}" for key, (_, why) in self._aside.items()]


_pools: dict[tuple[str, tuple[str, ...]], KeyPool] = {}
_pools_lock = threading.Lock()


def pool_for(env: Mapping[str, str], key_env: str) -> KeyPool:
    """The one pool of this process for these keys. Providers are built per call; the pool is not."""
    keys = read_keys(env, key_env)
    with _pools_lock:
        pool = _pools.get((key_env, keys))
        if pool is None:
            pool = _pools[(key_env, keys)] = KeyPool(key_env.removesuffix("_API_KEY").lower(), keys)
        return pool


def forget_pools() -> None:
    """Drop every pool. For the tests, and after the keys are changed."""
    with _pools_lock:
        _pools.clear()


def with_key(pool: KeyPool, send: Callable[[str], T]) -> T:
    """Run ``send(key)`` with the first usable key; on a refusal of the key, with the next.

    ``send`` is called at most once for each key. An error that is not about
    the key is raised as it is, and so is the last key's refusal.
    """
    candidates = pool.usable()
    if not candidates:
        # No network call: the router moves on at once, and stays on the next provider
        # for its cooldown instead of asking a provider that will only refuse.
        raise ProviderHttpError("no working key", 402 if pool.keys else 401)
    last: ProviderHttpError | None = None
    for key in candidates:
        try:
            return send(key)
        except ProviderHttpError as exc:
            found = verdict(exc)
            if found is None:
                raise
            pool.put_aside(key, *found)
            last = exc
    assert last is not None
    raise last
