"""Provider router: ordered chains, key checks, language checks, cooldown.

Each capability has an ordered chain of providers. The chain comes from the
environment, for example ``STT_CHAIN=sarvam,openai,browser``.

Rules:

* A missing key is a normal state. It is never an error.
* No code in this module calls the network at import time.
* The router never logs a key, an audio blob or a transcript.
"""

from __future__ import annotations

import logging
import os
import threading
import json
import re
import time
import urllib.error
import urllib.request
import uuid
from abc import ABC
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass, field
from typing import Any, Generic, TypeVar

from app.forms.models import (
    CapabilityMode,
    CapabilityName,
    CapabilityStatus,
    ProviderReason,
    ProviderState,
)

log = logging.getLogger(__name__)

T = TypeVar("T")

# The last provider of each chain needs no key. The router adds it when the
# chain from the environment does not end with it. Same rule as config.py.
KEYLESS_TERMINAL: dict[str, str] = {
    "stt": "browser",
    "tts": "browser",
    "llm": "rules",
    "ocr": "fixture",
}

DEFAULT_CHAINS: dict[str, tuple[str, ...]] = {
    # "hosted" borrows the public Bolo Seva server's voice, and only when asked
    # (app/providers/hosted.py), so a fresh clone still speaks with Sarvam.
    # "prebaked" reads a fixed line that was spoken at build time off the disk;
    # "local" speaks anything else with a small model in this process. Neither
    # needs a key, and with no baked audio and no model on disk both support no
    # language and are skipped, so a fresh clone behaves as it always did.
    "stt": ("sarvam", "openai", "hosted", "browser"),
    "tts": ("sarvam", "openai", "hosted", "prebaked", "local", "browser"),
    "llm": ("openai", "sarvam", "rules"),
    "ocr": ("openai", "fixture"),
}

# The key variable of each keyed provider name.
KEY_ENV: dict[str, str] = {
    "sarvam": "SARVAM_API_KEY",
    "openai": "OPENAI_API_KEY",
    "gnani": "GNANI_API_KEY",
}

# Default language list. Override with <PROVIDER>_<CAPABILITY>_LANGUAGES.
DEFAULT_LANGUAGES: tuple[str, ...] = ("gu-IN", "hi-IN", "en-IN")
# Marathi was added later. A provider lists it only when it is known to serve
# Marathi (its own ``default_languages``); for any other provider the router
# skips to the next one in the chain, and the browser engine is the last.
LANGUAGES_WITH_MARATHI: tuple[str, ...] = (*DEFAULT_LANGUAGES, "mr-IN")

# Detail text for a skip with reason DISABLED.
DETAIL_UNHEALTHY = "cooldown"
DETAIL_LANGUAGE = "language_unsupported"

DEFAULT_COOLDOWN_S = 30.0
DEFAULT_TIMEOUT_S = 8.0
HTTP_USER_AGENT = "bolo-seva/1.0"


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class ProviderError(Exception):
    """Base class for router errors."""


class ProviderHttpError(ProviderError):
    """A provider answered with an HTTP error. The message holds the status only.

    ``code`` is the provider's own short error code ("insufficient_quota_error"),
    when its answer carried one, and ``retry_after`` the seconds it asked us to
    wait. Both are read by ``app.providers.keys`` to tell a key that ran out
    from a provider that is merely busy. Neither holds anything a user said.
    """

    def __init__(
        self, message: str, status: int | None = None, code: str | None = None, retry_after: float | None = None
    ) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.retry_after = retry_after


# The request itself was bad (an empty recording, a text too long): the provider is
# healthy, so one customer's bad input must not switch it off for everyone.
CLIENT_ERRORS = {400, 413, 415, 422}
# A model rewrite happens inside a turn the customer waits for: keep it short.
CAPABILITY_TIMEOUTS = {"llm": 4.0}


class ClientSideFallback(ProviderError):
    """Every server provider failed or is missing. The browser must do the work."""

    def __init__(self, capability: str, language: str, failures: list[str]) -> None:
        super().__init__(
            f"{capability}: no server provider served {language}. "
            "Use the browser speech engine."
        )
        self.capability = capability
        self.language = language
        self.failures = failures


class AllProvidersFailed(ProviderError):
    """Every provider in the chain failed or was skipped."""

    def __init__(self, capability: str, language: str, failures: list[str]) -> None:
        super().__init__(
            f"{capability}: all providers failed for {language}: "
            + ("; ".join(failures) or "none available")
        )
        self.capability = capability
        self.language = language
        self.failures = failures


# ---------------------------------------------------------------------------
# Provider base
# ---------------------------------------------------------------------------


def env_text(env: Mapping[str, str], name: str, default: str) -> str:
    """Read a text value. An empty value means the default."""
    value = env.get(name, "").strip()
    return value or default


def env_languages(
    env: Mapping[str, str], name: str, default: tuple[str, ...]
) -> tuple[str, ...]:
    """Read a comma list of BCP-47 tags. An empty value means the default."""
    raw = env.get(name, "").strip()
    items = tuple(p.strip() for p in raw.split(",") if p.strip())
    return items or default


def env_float(env: Mapping[str, str], name: str, default: float) -> float:
    """Read a positive number. A bad value logs a warning and gives the default."""
    raw = env.get(name, "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        log.warning("%s is not a number. Using %s.", name, default)
        return default
    if value <= 0:
        log.warning("%s must be positive. Using %s.", name, default)
        return default
    return value


class ProviderBase(ABC):
    """A provider declares its name, its key, its languages and its health.

    Health lives in the router, not here. The router keeps the cooldown.
    """

    capability: str = ""
    name: str = ""
    # The env variable that holds the key. None means: the provider needs no key.
    key_env: str | None = None
    # True when the browser does the work. The server never calls it.
    client_side: bool = False
    default_languages: tuple[str, ...] = DEFAULT_LANGUAGES

    def __init__(self, environ: Mapping[str, str] | None = None) -> None:
        self.env: Mapping[str, str] = os.environ if environ is None else environ

    def has_key(self) -> bool:
        """Return True when the provider can run: no key needed, or a key is set.

        One key in ``<NAME>_API_KEY`` or several in ``<NAME>_API_KEYS`` both count
        (see ``app.providers.keys``).
        """
        if self.key_env is None:
            return True
        from app.providers.keys import read_keys

        return bool(read_keys(self.env, self.key_env))

    def with_key(self, send: Callable[[str], T]) -> T:
        """Run ``send(key)``. When the provider refuses the key itself, try the next one.

        Every keyed call goes through here, so a second key takes over inside the
        same request when the first runs out of credits.
        """
        from app.providers.keys import pool_for, with_key

        assert self.key_env is not None
        return with_key(pool_for(self.env, self.key_env), send)

    @property
    def needs_key(self) -> bool:
        return self.key_env is not None

    @property
    def languages(self) -> tuple[str, ...]:
        var = f"{self.name}_{self.capability}_languages".upper()
        return env_languages(self.env, var, self.default_languages)

    def supports(self, language: str) -> bool:
        return language in self.languages

    def api_key(self) -> str:
        """Return the key in use now. Callers must never log it.

        With several keys this is the first that is not put aside. A caller that
        wants the next key tried on a refusal uses ``with_key`` instead.
        """
        if self.key_env is None:
            return ""
        from app.providers.keys import pool_for

        pool = pool_for(self.env, self.key_env)
        usable = pool.usable()
        return usable[0] if usable else (pool.keys[0] if pool.keys else "")


class PlaceholderProvider(ProviderBase):
    """A name in a chain that has no client in this lane (for example llm).

    It reports key state and language support. It has no client methods.
    A call to it fails, and the router moves to the next provider.
    """

    def __init__(
        self,
        capability: str,
        name: str,
        key_env: str | None,
        environ: Mapping[str, str] | None = None,
    ) -> None:
        super().__init__(environ)
        self.capability = capability
        self.name = name
        self.key_env = key_env


# ---------------------------------------------------------------------------
# Chain parsing
# ---------------------------------------------------------------------------


def parse_chain(
    raw: str | None, capability: str, default: tuple[str, ...] | None = None
) -> tuple[str, ...]:
    """Parse a chain such as "sarvam, openai, browser".

    Rules: lower case, no duplicates, nothing after the keyless provider,
    and the keyless provider is last. An empty value gives the default.
    """
    fallback = default if default is not None else DEFAULT_CHAINS[capability]
    items: list[str] = []
    for part in (raw or "").split(","):
        item = part.strip().lower()
        if item and item not in items:
            items.append(item)
    if not items:
        return fallback
    terminal = KEYLESS_TERMINAL[capability]
    if terminal in items:
        items = items[: items.index(terminal) + 1]
    else:
        items.append(terminal)
    return tuple(items)


# ---------------------------------------------------------------------------
# Results
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Skip:
    """Why the router skipped a provider."""

    provider: str
    reason: ProviderReason
    # For DISABLED: "cooldown" or "language_unsupported". Else empty.
    detail: str = ""


@dataclass
class Resolution:
    """The first usable provider, plus the skip reasons before it."""

    provider: ProviderBase | None
    skipped: list[Skip] = field(default_factory=list)


@dataclass
class CallResult(Generic[T]):
    value: T
    provider: str
    latency_ms: int
    # Failures of earlier providers in this call. The text holds no content.
    failures: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Router
# ---------------------------------------------------------------------------

ProviderFactory = Callable[[Mapping[str, str]], ProviderBase]


def default_registry() -> dict[tuple[str, str], ProviderFactory]:
    """Return the built-in providers. Imports are lazy to avoid import cycles."""
    from app.providers.hosted import HostedStt, HostedTts
    from app.providers.llm.openai import OpenAiLlm
    from app.providers.llm.sarvam import SarvamLlm
    from app.providers.stt.browser import BrowserStt
    from app.providers.stt.gnani import GnaniStt
    from app.providers.stt.mock import MockStt
    from app.providers.stt.openai import OpenAiStt
    from app.providers.stt.sarvam import SarvamStt
    from app.providers.tts.browser import BrowserTts
    from app.providers.tts.gnani import GnaniTts
    from app.providers.tts.local import LocalTts
    from app.providers.tts.mock import MockTts
    from app.providers.tts.openai import OpenAiTts
    from app.providers.tts.prebaked import PrebakedTts
    from app.providers.tts.sarvam import SarvamTts

    classes: list[type[ProviderBase]] = [
        SarvamStt,
        GnaniStt,
        OpenAiStt,
        HostedStt,
        BrowserStt,
        MockStt,
        SarvamTts,
        GnaniTts,
        OpenAiTts,
        HostedTts,
        PrebakedTts,
        LocalTts,
        BrowserTts,
        MockTts,
        OpenAiLlm,
        SarvamLlm,
    ]
    return {(c.capability, c.name): c for c in classes}


class ProviderRouter:
    """Resolve and call providers in chain order."""

    def __init__(
        self,
        environ: Mapping[str, str] | None = None,
        *,
        registry: dict[tuple[str, str], ProviderFactory] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.env: Mapping[str, str] = os.environ if environ is None else environ
        self._registry = default_registry() if registry is None else dict(registry)
        self._clock = clock
        # (capability, provider) -> time when the cooldown ends.
        self._unhealthy_until: dict[tuple[str, str], float] = {}
        # One pool per capability: a stuck model never queues speech behind it.
        self._executors: dict[str, ThreadPoolExecutor] = {}
        self.cooldown_s = env_float(self.env, "PROVIDER_COOLDOWN_S", DEFAULT_COOLDOWN_S)
        self.timeout_s = env_float(self.env, "PROVIDER_TIMEOUT_S", DEFAULT_TIMEOUT_S)

    # -- registry and chains ------------------------------------------------

    def register(self, capability: str, name: str, factory: ProviderFactory) -> None:
        """Add a provider. The llm and ocr lanes use this."""
        self._registry[(capability, name)] = factory

    def chain_names(self, capability: str) -> tuple[str, ...]:
        raw = self.env.get(f"{capability.upper()}_CHAIN", "")
        return parse_chain(raw, capability)

    def _build(self, capability: str, name: str) -> ProviderBase | None:
        factory = self._registry.get((capability, name))
        if factory is not None:
            return factory(self.env)
        if name == KEYLESS_TERMINAL.get(capability):
            return PlaceholderProvider(capability, name, None, self.env)
        if name in KEY_ENV:
            return PlaceholderProvider(capability, name, KEY_ENV[name], self.env)
        return None

    def chain(self, capability: str) -> list[tuple[str, ProviderBase | None]]:
        """Return (name, provider) for each chain entry. Unknown names give None."""
        built = [(n, self._build(capability, n)) for n in self.chain_names(capability)]
        # "hosted" switched off (HOSTED_SPEECH_URL=off, or this is the hosted server itself)
        # is not part of the chain at all, so the status shows exactly the offline chain.
        return [(n, p) for n, p in built if not (n == "hosted" and p is not None and not p.has_key())]

    # -- health -------------------------------------------------------------

    def is_healthy(self, capability: str, name: str) -> bool:
        until = self._unhealthy_until.get((capability, name))
        if until is None:
            return True
        if self._clock() >= until:
            del self._unhealthy_until[(capability, name)]
            return True
        return False

    def mark_unhealthy(self, capability: str, name: str) -> None:
        self._unhealthy_until[(capability, name)] = self._clock() + self.cooldown_s

    def mark_healthy(self, capability: str, name: str) -> None:
        self._unhealthy_until.pop((capability, name), None)

    # -- resolve ------------------------------------------------------------

    def resolve(self, capability: str, language: str) -> Resolution:
        """Return the first provider with a key, the language and good health."""
        skipped: list[Skip] = []
        for name, provider in self.chain(capability):
            if provider is None:
                skipped.append(Skip(name, ProviderReason.UNKNOWN_PROVIDER))
            elif not provider.has_key():
                skipped.append(Skip(name, ProviderReason.KEY_NOT_SET))
            elif not provider.supports(language):
                skipped.append(Skip(name, ProviderReason.DISABLED, DETAIL_LANGUAGE))
            elif not self.is_healthy(capability, name):
                skipped.append(Skip(name, ProviderReason.DISABLED, DETAIL_UNHEALTHY))
            else:
                return Resolution(provider, skipped)
        return Resolution(None, skipped)

    # -- call ---------------------------------------------------------------

    def _pool(self, capability: str = "any") -> ThreadPoolExecutor:
        pool = self._executors.get(capability)
        if pool is None:
            pool = self._executors[capability] = ThreadPoolExecutor(
                max_workers=8, thread_name_prefix=f"provider-{capability}"
            )
        return pool

    def timeout_for(self, capability: str) -> float:
        default = CAPABILITY_TIMEOUTS.get(capability, self.timeout_s)
        return env_float(self.env, f"{capability.upper()}_TIMEOUT_S", min(default, self.timeout_s))

    def call(
        self, capability: str, language: str, fn: Callable[[Any], T]
    ) -> CallResult[T]:
        """Try the providers in order. ``fn`` gets the provider object.

        On an exception or a timeout, the router marks the provider unhealthy
        for the cooldown and tries the next one. A client-side provider is
        never called. The router raises ClientSideFallback when it reaches one.
        """
        failures: list[str] = []
        for name, provider in self.chain(capability):
            if provider is None or not provider.has_key():
                continue
            if not provider.supports(language) or not self.is_healthy(capability, name):
                continue
            if provider.client_side:
                log.info("%s: server providers exhausted. Browser serves it.", capability)
                raise ClientSideFallback(capability, language, failures)
            started = time.perf_counter()
            began = threading.Event()

            def job(p=provider):  # noqa: ANN001, ANN202
                began.set()
                return fn(p)

            timeout = self.timeout_for(capability)
            try:
                value = self._pool(capability).submit(job).result(timeout=timeout)
            except FutureTimeout:
                failures.append(f"{name}: timeout")
                # Only a provider that was actually called and was slow goes to cooldown;
                # a job still waiting in the queue says nothing about the provider.
                if began.is_set():
                    self.mark_unhealthy(capability, name)
                log.warning("%s/%s timed out after %.1f s.", capability, name, timeout)
                continue
            except Exception as exc:  # noqa: BLE001 - any provider failure falls through
                failures.append(f"{name}: {type(exc).__name__}")
                if not (isinstance(exc, ProviderHttpError) and exc.status in CLIENT_ERRORS):
                    self.mark_unhealthy(capability, name)
                # A ProviderError message holds only the status ("HTTP 400"), never user content.
                detail = f" ({exc})" if isinstance(exc, ProviderError) else ""
                log.warning("%s/%s failed: %s%s.", capability, name, type(exc).__name__, detail)
                continue
            latency = int((time.perf_counter() - started) * 1000)
            log.info("%s served by %s in %d ms.", capability, name, latency)
            return CallResult(value, name, latency, failures)
        raise AllProvidersFailed(capability, language, failures)

    async def acall(
        self, capability: str, language: str, fn: Callable[[Any], T]
    ) -> CallResult[T]:
        """Run ``call`` in a thread, so the event loop stays free."""
        import asyncio

        return await asyncio.to_thread(self.call, capability, language, fn)

    # -- status -------------------------------------------------------------

    def provider_states(self, capability: str) -> list[ProviderState]:
        states: list[ProviderState] = []
        for name, provider in self.chain(capability):
            if provider is None:
                states.append(
                    ProviderState(
                        provider=name, ready=False, reason=ProviderReason.UNKNOWN_PROVIDER
                    )
                )
            elif not provider.needs_key:
                ready = self.is_healthy(capability, name)
                reason = ProviderReason.KEYLESS if ready else ProviderReason.DISABLED
                states.append(ProviderState(provider=name, ready=ready, reason=reason))
            elif not provider.has_key():
                states.append(
                    ProviderState(
                        provider=name, ready=False, reason=ProviderReason.KEY_NOT_SET
                    )
                )
            else:
                ready = self.is_healthy(capability, name)
                reason = ProviderReason.KEY_SET if ready else ProviderReason.DISABLED
                states.append(ProviderState(provider=name, ready=ready, reason=reason))
        return states

    def capability_status(self, capability: str) -> CapabilityStatus:
        """Build the CapabilityStatus for /api/status. It makes no network call."""
        states = self.provider_states(capability)
        active = next((s for s in states if s.ready), None)
        if active is None:
            mode = CapabilityMode.KEY_NOT_SET
        elif active.reason is ProviderReason.KEY_SET:
            mode = CapabilityMode.LOCAL_KEY
        else:
            mode = CapabilityMode.KEYLESS
        return CapabilityStatus(
            capability=CapabilityName(capability),
            active_provider=active.provider if active else None,
            mode=mode,
            chain=states,
        )


# ---------------------------------------------------------------------------
# HTTP helpers for the provider clients. Standard library only.
# ---------------------------------------------------------------------------


_ERROR_CODE = re.compile(r"[a-z0-9_.\-]{1,64}")


def _error_code(exc: urllib.error.HTTPError) -> str | None:
    """The provider's short error code from an error answer, and nothing else of it.

    The body of an error may echo what a user said, so it is never kept or
    logged. Only ``error.code`` is taken (or ``code``), and only when it looks
    like a code: a few lower-case words joined by underscores.
    """
    try:
        data = json.loads(exc.read(4096))
    except Exception:  # noqa: BLE001 - no body, not JSON, cut off: there is simply no code
        return None
    if not isinstance(data, dict):
        return None
    inner = data.get("error")
    code = inner.get("code") if isinstance(inner, dict) else data.get("code")
    return code if isinstance(code, str) and _ERROR_CODE.fullmatch(code) else None


def _retry_after(exc: urllib.error.HTTPError) -> float | None:
    try:
        return float(exc.headers.get("Retry-After", ""))
    except (TypeError, ValueError, AttributeError):
        return None


def http_post(
    url: str,
    body: bytes,
    headers: Mapping[str, str],
    timeout_s: float,
) -> tuple[bytes, str]:
    """POST bytes. Return (response body, content type).

    Raises ProviderHttpError on an HTTP error. The message holds only the status.
    The body of an error is dropped: it could echo user content.
    """
    request = urllib.request.Request(  # noqa: S310 - the URL comes from config
        url,
        data=body,
        headers={"User-Agent": HTTP_USER_AGENT, **headers},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout_s) as response:  # noqa: S310
            return response.read(), response.headers.get("Content-Type", "")
    except urllib.error.HTTPError as exc:
        raise ProviderHttpError(f"HTTP {exc.code}", exc.code, _error_code(exc), _retry_after(exc)) from None
    except urllib.error.URLError as exc:
        raise ProviderHttpError(f"network: {type(exc.reason).__name__}") from None


def encode_multipart(
    fields: Mapping[str, str], file_field: str, filename: str, content: bytes,
    content_type: str,
) -> tuple[bytes, str]:
    """Build a multipart/form-data body. Return (body, content-type header)."""
    boundary = uuid.uuid4().hex
    parts: list[bytes] = []
    for key, value in fields.items():
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n'
            f"{value}\r\n".encode()
        )
    parts.append(
        f'--{boundary}\r\nContent-Disposition: form-data; name="{file_field}"; '
        f'filename="{filename}"\r\nContent-Type: {content_type}\r\n\r\n'.encode()
        + content
        + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"
