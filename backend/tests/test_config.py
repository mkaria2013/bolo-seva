"""Settings start with no environment, survive bad values, and hide secrets."""

from __future__ import annotations

from app.config import Settings


def test_empty_environment_gives_safe_defaults():
    s = Settings.from_env({})
    assert s.primary_language == "gu-IN"
    assert s.stt_chain == ("sarvam", "elevenlabs", "openai", "hosted", "browser")
    assert s.llm_chain[-1] == "rules"
    assert s.openai_api_key is None and s.sarvam_api_key is None


def test_blank_values_from_compose_count_as_unset():
    # docker-compose passes ${VAR:-} as an empty string.
    s = Settings.from_env({"OPENAI_API_KEY": "", "STT_CHAIN": "", "FORM_FETCH_TIMEOUT_MS": ""})
    assert s.openai_api_key is None
    assert s.form_fetch_timeout_ms == 2000


def test_bad_values_fall_back_instead_of_crashing():
    s = Settings.from_env({
        "FORM_FETCH_TIMEOUT_MS": "fast",
        "SMTP_PORT": "-1",
        "FORM_LIVE_FETCH": "maybe",
        "PRIMARY_LANGUAGE": "fr-FR",
        "ALLOWED_LANGUAGES": "xx",
    })
    assert s.form_fetch_timeout_ms == 2000
    assert s.smtp_port == 587
    assert s.form_live_fetch is True
    assert s.primary_language == "gu-IN"


def test_chain_always_ends_with_its_keyless_provider():
    s = Settings.from_env({"STT_CHAIN": "Sarvam, openai", "LLM_CHAIN": "rules,openai"})
    assert s.stt_chain == ("sarvam", "openai", "browser")
    # A provider after the keyless one can never run, so it is dropped.
    assert s.llm_chain == ("rules",)


def test_secret_never_shows_in_repr():
    # Not key-shaped on purpose: an "sk-..." literal trips the gitleaks hook.
    s = Settings.from_env({"OPENAI_API_KEY": "placeholder-openai-value"})
    assert "placeholder-openai-value" not in repr(s)
    assert s.openai_api_key.get_secret_value() == "placeholder-openai-value"


def test_voice_barge_in_is_off_unless_it_is_asked_for() -> None:
    """A phone on speakerphone hears the agent back, so this one opts in."""
    assert Settings.from_env({}).phone_barge_in is False
    assert Settings.from_env({"PHONE_BARGE_IN": "on"}).phone_barge_in is True
    assert Settings.from_env({"PHONE_BARGE_IN": "off"}).phone_barge_in is False
    assert Settings.from_env({"PHONE_BARGE_IN": "maybe"}).phone_barge_in is False
