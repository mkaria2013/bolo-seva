"""GET /api/health and GET /api/status.

The status comes from the configuration, and from the disk where a provider is
installed rather than configured. It tells which provider each capability will
try first. It calls no provider and loads no model. The provider router adds the
live health data later.

A key value never goes into the response. Only "key set" or "key not set".
"""

from __future__ import annotations

import os

from fastapi import APIRouter, Request

from app import APP_NAME, __version__
from app.config import Settings
from app.forms.models import (
    CapabilityMode,
    CapabilityName,
    CapabilityStatus,
    FormPackStatus,
    HealthResponse,
    ProviderReason,
    ProviderState,
    StatusResponse,
)
from app.forms.pack import PackRegistry
from app.providers.hosted import hosted_url

router = APIRouter(tags=["status"])

# Providers that need no key, for each capability.
KEYLESS_PROVIDERS: dict[CapabilityName, set[str]] = {
    CapabilityName.STT: {"browser", "mock"},
    CapabilityName.TTS: {"browser", "mock"},
    CapabilityName.LLM: {"rules"},
    CapabilityName.OCR: {"fixture"},
}


# Keyless too, but installed rather than configured: each is there only when a
# build or a script put its files on the disk, so the panel has to look.
INSTALLED_PROVIDERS: dict[CapabilityName, set[str]] = {CapabilityName.TTS: {"prebaked", "local"}}


def _installed(name: str) -> bool:
    """Does this provider have anything to serve? A look at the disk, not a load.

    The answer decides what the Setup panel says about where the voice goes, so
    it must be the same answer the router gets when it resolves the chain.
    """
    if name == "prebaked":
        from app.providers.tts.prebaked import PrebakedTts

        speaker = PrebakedTts()
    else:
        from app.providers.tts.local import LocalTts

        speaker = LocalTts()
    return any(speaker.supports(language) for language in speaker.languages)


def _key_state(settings: Settings, provider: str) -> ProviderReason | None:
    """Return the key state of a keyed provider, or None for an unknown provider."""
    keys = {"sarvam": settings.sarvam_api_key, "openai": settings.openai_api_key}
    if provider in keys:
        return ProviderReason.KEY_SET if keys[provider] else ProviderReason.KEY_NOT_SET
    # A keyed provider the settings do not name (Gnani): its key variable says.
    from app.providers.keys import read_keys
    from app.providers.router import KEY_ENV

    if provider in KEY_ENV:
        return ProviderReason.KEY_SET if read_keys(os.environ, KEY_ENV[provider]) else ProviderReason.KEY_NOT_SET
    return None


def _provider(settings: Settings, cap: CapabilityName, name: str) -> ProviderState:
    if name == "hosted":
        # The public Bolo Seva server's voice, borrowed when this copy has no key.
        return ProviderState(provider=name, ready=True, reason=ProviderReason.KEYLESS)
    if name in KEYLESS_PROVIDERS[cap]:
        return ProviderState(provider=name, ready=True, reason=ProviderReason.KEYLESS)
    if name in INSTALLED_PROVIDERS.get(cap, ()):
        ready = _installed(name)
        return ProviderState(
            provider=name,
            ready=ready,
            reason=ProviderReason.KEYLESS if ready else ProviderReason.DISABLED,
        )
    reason = _key_state(settings, name)
    if reason is None:
        return ProviderState(
            provider=name, ready=False, reason=ProviderReason.UNKNOWN_PROVIDER
        )
    return ProviderState(
        provider=name, ready=reason is ProviderReason.KEY_SET, reason=reason
    )


def _from_chain(states: list[ProviderState], cap: CapabilityName) -> CapabilityStatus:
    active = next((s for s in states if s.ready), None)
    if active is None:
        mode = CapabilityMode.KEY_NOT_SET
    elif active.reason is ProviderReason.KEY_SET:
        mode = CapabilityMode.LOCAL_KEY
    else:
        mode = CapabilityMode.KEYLESS
    return CapabilityStatus(
        capability=cap,
        active_provider=active.provider if active else None,
        mode=mode,
        chain=states,
    )


def _notify(cap: CapabilityName, provider: str, ready: bool) -> CapabilityStatus:
    """WhatsApp and email have no keyless fallback. "mock" means: not sent."""
    if provider == "mock":
        state = ProviderState(provider="mock", ready=False, reason=ProviderReason.DISABLED)
    elif ready:
        state = ProviderState(provider=provider, ready=True, reason=ProviderReason.KEY_SET)
    else:
        state = ProviderState(
            provider=provider, ready=False, reason=ProviderReason.KEY_NOT_SET
        )
    return CapabilityStatus(
        capability=cap,
        active_provider=provider if state.ready else None,
        mode=CapabilityMode.LOCAL_KEY if state.ready else CapabilityMode.KEY_NOT_SET,
        chain=[state],
    )


def build_status(settings: Settings, registry: PackRegistry, router=None) -> StatusResponse:  # noqa: ANN001
    """``router``: the live ProviderRouter, if any. A keyed provider it has put in its
    cooldown after failures is reported as not ready, so the desk uses the browser
    meanwhile instead of being told the provider is fine."""
    caps: list[CapabilityStatus] = []

    # The live fetch (task A4.1, forms/source.py) does not exist yet. Until it
    # does, report only the bundled copy, even when FORM_LIVE_FETCH is true.
    form_chain = [ProviderState(provider="bundled", ready=True, reason=ProviderReason.KEYLESS)]
    caps.append(_from_chain(form_chain, CapabilityName.FORM_SOURCE))

    caps.append(
        _from_chain(
            [ProviderState(provider="bundled", ready=True, reason=ProviderReason.KEYLESS)],
            CapabilityName.PRODUCT_FACTS,
        )
    )

    chains = {
        CapabilityName.STT: settings.stt_chain,
        CapabilityName.TTS: settings.tts_chain,
        CapabilityName.LLM: settings.llm_chain,
        CapabilityName.OCR: settings.ocr_chain,
    }
    for cap, chain in chains.items():
        # "hosted" switched off (HOSTED_SPEECH_URL=off, or this is the hosted server) is not in the chain.
        states = [_provider(settings, cap, n) for n in chain if n != "hosted" or hosted_url(os.environ)]
        if router is not None:
            states = [
                ProviderState(provider=st.provider, ready=False, reason=ProviderReason.DISABLED)
                if st.ready and (st.reason is ProviderReason.KEY_SET or st.provider == "hosted") and not router.is_healthy(cap.value, st.provider)
                else st
                for st in states
            ]
        caps.append(_from_chain(states, cap))

    wa = settings.whatsapp_provider
    caps.append(
        _notify(
            CapabilityName.WHATSAPP,
            wa,
            (wa == "meta" and bool(settings.meta_wa_token) and bool(settings.meta_wa_phone_number_id))
            or (
                wa == "evolution"
                and bool(settings.evolution_api_url)
                and bool(settings.evolution_api_key)
                and bool(settings.evolution_instance)
            ),
        )
    )
    em = settings.email_provider
    caps.append(
        _notify(CapabilityName.EMAIL, em, em == "smtp" and bool(settings.smtp_host) and bool(settings.email_from))
    )

    return StatusResponse(
        app=APP_NAME,
        version=__version__,
        keyless=all(c.mode is not CapabilityMode.LOCAL_KEY for c in caps),
        capabilities=caps,
        form_packs=FormPackStatus(
            loaded=sorted(registry.packs), errors=list(registry.errors)
        ),
    )


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Liveness. It answers when the process can serve a request."""
    return HealthResponse()


@router.get("/keys", summary="How many keys each provider has, and how many work now")
def keys(request: Request) -> dict[str, dict[str, object]]:
    """Counts only, never a key: {"sarvam": {"total": 3, "working": 2, "put_aside": ["#1: out of credits"]}}.

    With several keys (SARVAM_API_KEYS) they are used one after the other; this is
    where an operator sees that one has run out before the last one does.
    """
    from app.providers.keys import pool_for
    from app.providers.router import KEY_ENV

    providers = getattr(request.app.state, "providers", None)
    env = getattr(providers, "env", os.environ)
    found: dict[str, dict[str, object]] = {}
    for name, key_env in KEY_ENV.items():
        pool = pool_for(env, key_env)
        found[name] = {**pool.counts(), "put_aside": pool.reasons()}
    return found


@router.get("/status", response_model=StatusResponse)
def status(request: Request) -> StatusResponse:
    return build_status(request.app.state.settings, request.app.state.packs, getattr(request.app.state, "providers", None))
