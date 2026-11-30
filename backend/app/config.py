"""Application settings, read from the environment.

Rules (docs/design-rules.md):

* Every variable is optional. The application starts with no ``.env`` file.
* A bad value never stops the application. It logs a warning and uses the default.
* A key value is a ``SecretStr``. It never shows in a repr, a log or an API response.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Mapping

from pydantic import BaseModel, ConfigDict, SecretStr

log = logging.getLogger(__name__)

# The last provider in each chain needs no key. If a chain from the
# environment does not end with it, we add it. This keeps the keyless start.
KEYLESS_TERMINAL: dict[str, str] = {
    "stt": "browser",
    "tts": "browser",
    "llm": "rules",
    "ocr": "fixture",
}

DEFAULT_CHAINS: dict[str, tuple[str, ...]] = {
    # "hosted" borrows the public Bolo Seva server's voice when this copy has no key
    # (app/providers/hosted.py), so a fresh clone still speaks with Sarvam.
    "stt": ("sarvam", "openai", "hosted", "browser"),
    "tts": ("sarvam", "openai", "hosted", "browser"),
    "llm": ("openai", "sarvam", "rules"),
    "ocr": ("openai", "fixture"),
}

ALL_LANGUAGES = ("gu-IN", "hi-IN", "en-IN")


class Settings(BaseModel):
    model_config = ConfigDict(frozen=True)

    app_env: str = "production"
    log_level: str = "INFO"
    public_base_url: str = "http://localhost:8080"

    primary_language: str = "gu-IN"
    allowed_languages: tuple[str, ...] = ALL_LANGUAGES

    stt_chain: tuple[str, ...] = DEFAULT_CHAINS["stt"]
    tts_chain: tuple[str, ...] = DEFAULT_CHAINS["tts"]
    llm_chain: tuple[str, ...] = DEFAULT_CHAINS["llm"]
    ocr_chain: tuple[str, ...] = DEFAULT_CHAINS["ocr"]

    form_live_fetch: bool = True
    form_fetch_timeout_ms: int = 2000

    product_facts_max_age_days: int = 30
    product_facts_hard_age_days: int = 90

    whatsapp_provider: str = "mock"
    email_provider: str = "mock"

    # Keys and secrets. None means "key not set".
    sarvam_api_key: SecretStr | None = None
    openai_api_key: SecretStr | None = None
    meta_wa_token: SecretStr | None = None
    meta_wa_phone_number_id: str | None = None
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_pass: SecretStr | None = None
    email_from: str | None = None

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> Settings:
        env = os.environ if environ is None else environ
        d = cls()  # the defaults

        def text(name: str, default: str | None) -> str | None:
            value = env.get(name, "").strip()
            return value or default

        def secret(name: str) -> SecretStr | None:
            value = env.get(name, "").strip()
            return SecretStr(value) if value else None

        def integer(name: str, default: int, minimum: int = 0) -> int:
            raw = env.get(name, "").strip()
            if not raw:
                return default
            try:
                value = int(raw)
            except ValueError:
                log.warning("%s=%r is not an integer. Using %d.", name, raw, default)
                return default
            if value < minimum:
                log.warning("%s=%d is below %d. Using %d.", name, value, minimum, default)
                return default
            return value

        def boolean(name: str, default: bool) -> bool:
            raw = env.get(name, "").strip().lower()
            if not raw:
                return default
            if raw in {"1", "true", "yes", "on"}:
                return True
            if raw in {"0", "false", "no", "off"}:
                return False
            log.warning("%s=%r is not a boolean. Using %s.", name, raw, default)
            return default

        def chain(capability: str) -> tuple[str, ...]:
            name = f"{capability.upper()}_CHAIN"
            raw = env.get(name, "").strip()
            if not raw:
                return DEFAULT_CHAINS[capability]
            items: list[str] = []
            for part in raw.split(","):
                item = part.strip().lower()
                if item and item not in items:
                    items.append(item)
            terminal = KEYLESS_TERMINAL[capability]
            if terminal in items:
                # Providers after the keyless one can never run. Drop them.
                items = items[: items.index(terminal) + 1]
            else:
                log.warning("%s has no keyless provider. Adding %r.", name, terminal)
                items.append(terminal)
            return tuple(items)

        def languages() -> tuple[str, ...]:
            raw = env.get("ALLOWED_LANGUAGES", "").strip()
            if not raw:
                return d.allowed_languages
            items = tuple(
                p.strip() for p in raw.split(",") if p.strip() in ALL_LANGUAGES
            )
            if not items:
                log.warning("ALLOWED_LANGUAGES=%r has no known language.", raw)
                return d.allowed_languages
            return items

        allowed = languages()
        primary = text("PRIMARY_LANGUAGE", d.primary_language) or d.primary_language
        if primary not in allowed:
            log.warning("PRIMARY_LANGUAGE=%r is not allowed. Using %r.", primary, allowed[0])
            primary = allowed[0]

        return cls(
            app_env=text("APP_ENV", d.app_env) or d.app_env,
            log_level=(text("LOG_LEVEL", d.log_level) or d.log_level).upper(),
            public_base_url=text("PUBLIC_BASE_URL", d.public_base_url)
            or d.public_base_url,
            primary_language=primary,
            allowed_languages=allowed,
            stt_chain=chain("stt"),
            tts_chain=chain("tts"),
            llm_chain=chain("llm"),
            ocr_chain=chain("ocr"),
            form_live_fetch=boolean("FORM_LIVE_FETCH", d.form_live_fetch),
            form_fetch_timeout_ms=integer(
                "FORM_FETCH_TIMEOUT_MS", d.form_fetch_timeout_ms, minimum=100
            ),
            product_facts_max_age_days=integer(
                "PRODUCT_FACTS_MAX_AGE_DAYS", d.product_facts_max_age_days, minimum=1
            ),
            product_facts_hard_age_days=integer(
                "PRODUCT_FACTS_HARD_AGE_DAYS", d.product_facts_hard_age_days, minimum=1
            ),
            whatsapp_provider=(text("WHATSAPP_PROVIDER", "mock") or "mock").lower(),
            email_provider=(text("EMAIL_PROVIDER", "mock") or "mock").lower(),
            sarvam_api_key=secret("SARVAM_API_KEY"),
            openai_api_key=secret("OPENAI_API_KEY"),
            meta_wa_token=secret("META_WA_TOKEN"),
            meta_wa_phone_number_id=text("META_WA_PHONE_NUMBER_ID", None),
            smtp_host=text("SMTP_HOST", None),
            smtp_port=integer("SMTP_PORT", d.smtp_port, minimum=1),
            smtp_user=text("SMTP_USER", None),
            smtp_pass=secret("SMTP_PASS"),
            email_from=text("EMAIL_FROM", None),
        )
