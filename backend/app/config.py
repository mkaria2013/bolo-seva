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
    # "hosted" borrows the public Bolo Seva server's voice (app/providers/hosted.py).
    # It stands aside unless HOSTED_SPEECH_URL asks for it, so a fresh clone keeps
    # the customer's voice on its own machine and falls to the browser engine.
    # "prebaked" speaks a fixed line from audio baked at build time by
    # scripts/prebake_voice.py, and "local" speaks everything else with a small
    # model in this process. Both sit under the keyed providers on purpose: that
    # voice is not theirs, and a chain that mixes the two changes voice
    # mid-conversation. The two do share a voice with each other. With nothing
    # baked and no model unpacked, each serves no language and is skipped.
    "stt": ("sarvam", "openai", "hosted", "browser"),
    "tts": ("sarvam", "openai", "hosted", "prebaked", "local", "browser"),
    "llm": ("openai", "sarvam", "rules"),
    "ocr": ("openai", "fixture"),
}

ALL_LANGUAGES = ("gu-IN", "hi-IN", "en-IN", "mr-IN")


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
    # Signs the Branch Verify QR (base64 Ed25519 private key). None: the public demo key.
    verify_signing_key: SecretStr | None = None
    meta_wa_token: SecretStr | None = None
    meta_wa_phone_number_id: str | None = None
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_pass: SecretStr | None = None
    email_from: str | None = None
    email_from_name: str = "Bolo Seva"
    smtp_security: str = "starttls"  # starttls | ssl | none
    # WhatsApp through Meta's Cloud API (the official way).
    meta_wa_api_version: str = "v21.0"
    meta_wa_template_name: str | None = None
    # WhatsApp through an Evolution API server (unofficial; for a demo).
    evolution_api_url: str | None = None
    evolution_api_key: SecretStr | None = None
    evolution_instance: str | None = None
    # The WhatsApp bot: messages that arrive. Each secret proves a webhook call is genuine.
    meta_wa_app_secret: SecretStr | None = None  # signs Meta's webhook calls
    meta_wa_verify_token: SecretStr | None = None  # the handshake when the webhook is registered
    evolution_webhook_secret: SecretStr | None = None
    # A PDF sent off the device is password-protected. False only for a test bench.
    delivery_pdf_password: bool = True
    notify_timeout_s: int = 25
    default_country_code: str = "91"
    # The phone channel (app/channels/phone.py). "mock": no telephone number, the channel is off.
    telephony_provider: str = "mock"  # exotel | mock
    # Proves a telephony webhook call is genuine. Not set: every such call is refused.
    telephony_webhook_secret: SecretStr | None = None
    exotel_api_key: str | None = None
    exotel_api_token: SecretStr | None = None
    exotel_account_sid: str | None = None
    exotel_caller_id: str | None = None  # the Exotel number a callback is placed from
    exotel_app_id: str | None = None  # the call flow a callback is put into
    exotel_api_host: str = "api.exotel.com"
    phone_max_call_minutes: int = 20
    phone_callback_daily_limit: int = 3  # callbacks to one number in a day
    # A caller who speaks over the agent stops it. Off by default: a phone on
    # speakerphone hears the agent through its own microphone, and that echo
    # makes the agent cut itself off mid-question. Turn it on once a real line
    # shows the echo is not there. A key press always interrupts, settings or not.
    phone_barge_in: bool = False
    # Form Studio writes a pack into the source tree. In production it needs this token.
    studio_token: SecretStr | None = None
    # UIDAI's certificate for the Aadhaar Secure QR (a .cer file). None: every QR is "not verified".
    aadhaar_qr_cert_path: str | None = None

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

        def first_key(key_env: str) -> SecretStr | None:
            """The key in use first: the single variable, or the head of its list (X_API_KEYS)."""
            from app.providers.keys import read_keys

            keys = read_keys(env, key_env)
            return SecretStr(keys[0]) if keys else None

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
            # Several keys (SARVAM_API_KEYS=a,b,c) count as "a key is set" too; the
            # providers take them one after the other (app/providers/keys.py).
            sarvam_api_key=first_key("SARVAM_API_KEY"),
            openai_api_key=first_key("OPENAI_API_KEY"),
            verify_signing_key=secret("VERIFY_SIGNING_KEY"),
            meta_wa_token=secret("META_WA_TOKEN"),
            meta_wa_phone_number_id=text("META_WA_PHONE_NUMBER_ID", None),
            smtp_host=text("SMTP_HOST", None),
            smtp_port=integer("SMTP_PORT", d.smtp_port, minimum=1),
            smtp_user=text("SMTP_USER", None),
            smtp_pass=secret("SMTP_PASS"),
            email_from=text("EMAIL_FROM", None),
            email_from_name=text("EMAIL_FROM_NAME", d.email_from_name) or d.email_from_name,
            smtp_security=(text("SMTP_SECURITY", d.smtp_security) or d.smtp_security).lower(),
            meta_wa_api_version=text("META_WA_API_VERSION", d.meta_wa_api_version) or d.meta_wa_api_version,
            meta_wa_template_name=text("META_WA_TEMPLATE_NAME", None),
            evolution_api_url=text("EVOLUTION_API_URL", None),
            evolution_api_key=secret("EVOLUTION_API_KEY"),
            evolution_instance=text("EVOLUTION_INSTANCE", None),
            meta_wa_app_secret=secret("META_WA_APP_SECRET"),
            meta_wa_verify_token=secret("META_WA_VERIFY_TOKEN"),
            evolution_webhook_secret=secret("EVOLUTION_WEBHOOK_SECRET"),
            delivery_pdf_password=boolean("DELIVERY_PDF_PASSWORD", d.delivery_pdf_password),
            notify_timeout_s=integer("NOTIFY_TIMEOUT_S", d.notify_timeout_s, minimum=1),
            default_country_code=text("DEFAULT_COUNTRY_CODE", d.default_country_code) or d.default_country_code,
            telephony_provider=(text("TELEPHONY_PROVIDER", d.telephony_provider) or d.telephony_provider).lower(),
            telephony_webhook_secret=secret("TELEPHONY_WEBHOOK_SECRET"),
            exotel_api_key=text("EXOTEL_API_KEY", None),
            exotel_api_token=secret("EXOTEL_API_TOKEN"),
            exotel_account_sid=text("EXOTEL_ACCOUNT_SID", None),
            exotel_caller_id=text("EXOTEL_CALLER_ID", None),
            exotel_app_id=text("EXOTEL_APP_ID", None),
            exotel_api_host=text("EXOTEL_API_HOST", d.exotel_api_host) or d.exotel_api_host,
            phone_max_call_minutes=integer("PHONE_MAX_CALL_MINUTES", d.phone_max_call_minutes, minimum=1),
            phone_barge_in=boolean("PHONE_BARGE_IN", d.phone_barge_in),
            phone_callback_daily_limit=integer(
                "PHONE_CALLBACK_DAILY_LIMIT", d.phone_callback_daily_limit, minimum=0
            ),
            studio_token=secret("STUDIO_TOKEN"),
            aadhaar_qr_cert_path=text("AADHAAR_QR_CERT_PATH", None),
        )
