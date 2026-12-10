"""Tests for the baked-audio voice. No key, no network, no model.

The audio here is a handful of silent frames written by the test itself: what
matters is the lookup, the miss, and what the miss does to the chain.
"""

from __future__ import annotations

import json
import sys
import wave
from pathlib import Path

import pytest

from app.agent.strings import S
from app.config import DEFAULT_CHAINS
from app.providers.router import (
    CLIENT_ERRORS,
    ClientSideFallback,
    ProviderHttpError,
    ProviderRouter,
)
from app.providers.tts.prebaked import (
    MANIFEST_NAME,
    MISS_STATUS,
    PrebakedTts,
    forget_manifests,
    line_key,
)

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import prebake_voice as bake  # noqa: E402

GU = "gu-IN"
LINE = "નમસ્તે, હું બોલો સેવા."


@pytest.fixture(autouse=True)
def _fresh_manifests() -> None:
    # The manifest cache is keyed by path and mtime; tmp_path reuses neither, but
    # a test that writes twice in the same nanosecond would otherwise see the old one.
    forget_manifests()


def write_wav(path: Path, seconds: float = 0.2) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(24000)
        handle.writeframes(b"\x00\x00" * int(24000 * seconds))


def make_cache(root: Path, lines: dict[str, str] | None = None, **manifest: object) -> Path:
    """A baked directory holding ``{text: language}``, by default the one greeting."""
    lines = {LINE: GU} if lines is None else lines
    entries: dict[str, dict[str, str]] = {}
    for text, language in lines.items():
        key = line_key(text, language)
        name = f"{language}/{key}.wav"
        write_wav(root / name)
        entries[key] = {"file": name, "language": language, "text": text}
    data = {"version": 1, "mime": "audio/wav", "lines": entries, **manifest}
    (root / MANIFEST_NAME).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return root


def provider(root: Path) -> PrebakedTts:
    return PrebakedTts({"TTS_PREBAKE_DIR": str(root)})


# --- the key ---------------------------------------------------------------


def test_key_ignores_whitespace() -> None:
    assert line_key("હા  કહો", GU) == line_key("  હા\n કહો  ", GU)


def test_key_normalises_unicode_form() -> None:
    # Both sides of the lookup go through NFC, so the same text written two ways
    # is one line. Gujarati rarely has a choice of form; a Latin label can.
    assert line_key("café", "en-IN") == line_key("café", "en-IN")


def test_key_separates_languages() -> None:
    assert line_key("yes", GU) != line_key("yes", "en-IN")


# --- hits and misses -------------------------------------------------------


def test_baked_line_is_served_from_disk(tmp_path: Path) -> None:
    audio, mime, latency_ms = provider(make_cache(tmp_path)).synthesize(LINE, GU)
    assert audio.startswith(b"RIFF")
    assert mime == "audio/wav"
    assert latency_ms >= 0


def test_whitespace_in_the_asked_text_still_hits(tmp_path: Path) -> None:
    audio, _, _ = provider(make_cache(tmp_path)).synthesize(f"  {LINE}\n", GU)
    assert audio.startswith(b"RIFF")


def test_a_line_that_was_never_baked_is_a_client_error(tmp_path: Path) -> None:
    with pytest.raises(ProviderHttpError) as caught:
        provider(make_cache(tmp_path)).synthesize("મહેશ પટેલ. બરાબર?", GU)
    assert caught.value.status == MISS_STATUS
    # The router never cools down a provider for one of these.
    assert MISS_STATUS in CLIENT_ERRORS


def test_a_promised_file_that_is_gone_is_a_miss_not_a_crash(tmp_path: Path) -> None:
    root = make_cache(tmp_path)
    next(iter((root / GU).glob("*.wav"))).unlink()
    with pytest.raises(ProviderHttpError) as caught:
        provider(root).synthesize(LINE, GU)
    assert caught.value.status == MISS_STATUS


def test_a_file_outside_the_cache_is_never_read(tmp_path: Path) -> None:
    secret = tmp_path / "secret.wav"
    write_wav(secret)
    root = tmp_path / "cache"
    root.mkdir()
    key = line_key(LINE, GU)
    (root / MANIFEST_NAME).write_text(
        json.dumps({"lines": {key: {"file": "../secret.wav", "language": GU}}}),
        encoding="utf-8",
    )
    with pytest.raises(ProviderHttpError):
        provider(root).synthesize(LINE, GU)


def test_a_broken_manifest_leaves_the_voice_alone(tmp_path: Path) -> None:
    (tmp_path / MANIFEST_NAME).write_text("{ not json", encoding="utf-8")
    assert provider(tmp_path).supports(GU) is False


# --- language support ------------------------------------------------------


def test_only_baked_languages_are_supported(tmp_path: Path) -> None:
    baked = provider(make_cache(tmp_path))
    assert baked.supports(GU) is True
    assert baked.supports("hi-IN") is False


def test_nothing_baked_means_no_language(tmp_path: Path) -> None:
    assert provider(tmp_path / "nowhere").supports(GU) is False


# --- in the chain ----------------------------------------------------------


def router_for(root: Path) -> ProviderRouter:
    return ProviderRouter(
        {"HOSTED_SPEECH_URL": "off", "TTS_CHAIN": "prebaked,browser", "TTS_PREBAKE_DIR": str(root)}
    )


def test_the_chain_serves_a_baked_line_with_no_key_at_all(tmp_path: Path) -> None:
    result = router_for(make_cache(tmp_path)).call(
        "tts", GU, lambda p: p.synthesize(LINE, GU)
    )
    assert result.provider == "prebaked"
    assert result.value[0].startswith(b"RIFF")


def test_an_unbaked_line_falls_through_to_the_browser(tmp_path: Path) -> None:
    router = router_for(make_cache(tmp_path))
    with pytest.raises(ClientSideFallback):
        router.call("tts", GU, lambda p: p.synthesize("કંઈ બીજું", GU))
    # One unbaked read-back must not switch the cache off for every prompt after it.
    assert router.is_healthy("tts", "prebaked") is True
    served = router.call("tts", GU, lambda p: p.synthesize(LINE, GU))
    assert served.provider == "prebaked"


def test_the_baked_voice_never_leaves_the_machine(tmp_path: Path) -> None:
    """Baking changes which provider speaks, never whether the audio travels.

    The browser engine keeps the voice off our servers by sending the text to
    whoever made the browser. This keeps it off both.
    """
    router = ProviderRouter({"TTS_PREBAKE_DIR": str(make_cache(tmp_path))})
    res = router.resolve("tts", GU)
    assert res.provider is not None and res.provider.name == "prebaked"
    assert not res.provider.needs_key
    # Everything that could have left the machine was stepped over first. Hosted
    # speech is not even in the chain until HOSTED_SPEECH_URL asks for it.
    assert [skip.provider for skip in res.skipped] == ["sarvam", "openai"]


def test_an_empty_cache_is_skipped_entirely(tmp_path: Path) -> None:
    with pytest.raises(ClientSideFallback):
        router_for(tmp_path).call("tts", GU, lambda p: p.synthesize(LINE, GU))


def test_prebaked_sits_under_the_keyed_providers_and_over_the_browser() -> None:
    chain = DEFAULT_CHAINS["tts"]
    assert chain.index("prebaked") > chain.index("sarvam")
    # Only "local", which shares its voice, comes between it and the browser.
    assert chain.index("prebaked") < chain.index("browser")


# --- what gets baked -------------------------------------------------------


def test_a_template_with_a_slot_is_never_baked() -> None:
    texts = {line.text for line in bake.fixed_lines([GU])}
    assert S["greeting"]["gu"] in texts
    # "{value}. બરાબર?" holds the customer's own words.
    assert not any("{" in text for text in texts)
    assert all("{" not in line.text for line in bake.collect([GU]))


def test_every_box_of_every_form_gets_a_question() -> None:
    questions = bake.field_questions([GU])
    assert len(questions) > 50
    assert any("પહેલું નામ" in line.text for line in questions)
    assert all(line.language == GU for line in questions)


def test_a_label_with_no_gujarati_is_counted_as_a_fallback(tmp_path: Path) -> None:
    # Every bundled pack has Marathi now, so a pack with an English-only box is made here.
    (tmp_path / "x").mkdir()
    (tmp_path / "x" / "fieldmap.json").write_text(
        json.dumps({"fields": [{"id": "a", "label": {"en": "Name", "mr": "नाव"}}, {"id": "b", "label": {"en": "Village"}}]}),
        encoding="utf-8",
    )
    marathi = {line.text: line.english_fallback for line in bake.field_questions(["mr-IN"], tmp_path)}
    assert marathi == {"नाव सांगा.": False, "Village सांगा.": True}


def test_every_bundled_box_is_asked_in_marathi() -> None:
    assert not [line.text for line in bake.field_questions(["mr-IN"]) if line.english_fallback]


def test_the_same_line_in_two_forms_is_baked_once() -> None:
    lines = bake.collect([GU])
    keys = [line.key for line in lines]
    assert len(keys) == len(set(keys))


def test_a_parenthesis_in_a_label_is_dropped_by_the_model_not_by_us() -> None:
    # "Address (line 2)" keeps its brackets in the text we hand over; the model
    # has no sound for them and says so. Nothing here should strip them first.
    questions = [line.text for line in bake.field_questions(["en-IN"])]
    assert any("(" in text for text in questions)


def test_the_estimate_grows_with_the_text() -> None:
    short = bake.collect([GU], questions=False)
    both = bake.collect([GU], questions=True)
    assert bake.estimate_bytes(both) > bake.estimate_bytes(short) > 0


# --- end to end, only on a machine that has baked ---------------------------

REAL_CACHE = Path(__file__).resolve().parent.parent / "voice_cache"


@pytest.mark.skipif(
    not (REAL_CACHE / MANIFEST_NAME).exists(),
    reason="nothing baked here; run scripts/prebake_voice.py",
)
def test_the_desk_endpoint_serves_the_baked_greeting(
    monkeypatch: pytest.MonkeyPatch, mock_packs: Path
) -> None:
    """The whole way through: POST /api/speech/tts with no key at all."""
    from fastapi.testclient import TestClient

    from app.config import Settings
    from app.main import create_app

    monkeypatch.setenv("TTS_PREBAKE_DIR", str(REAL_CACHE))
    forget_manifests()
    with TestClient(create_app(settings=Settings.from_env({}), packs_dir=mock_packs)) as client:
        answer = client.post(
            "/api/speech/tts", json={"text": S["greeting"]["gu"], "language": "gu-IN"}
        )
    assert answer.status_code == 200
    assert answer.headers["X-Provider"] == "prebaked"
    assert answer.headers["content-type"].startswith("audio/wav")
    assert answer.content.startswith(b"RIFF")


def test_the_setup_panel_says_the_baked_voice_is_the_one_speaking(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mock_packs: Path
) -> None:
    """Baked audio is keyless but installed, so the panel has to look at the disk."""
    from app.api.status import build_status
    from app.config import Settings
    from app.forms.pack import load_all

    registry = load_all(mock_packs)
    monkeypatch.setenv("HOSTED_SPEECH_URL", "off")
    monkeypatch.setenv("TTS_LOCAL_MODEL_DIR", str(tmp_path / "no-model"))
    monkeypatch.setenv("TTS_PREBAKE_DIR", str(tmp_path / "cache"))

    def panel() -> str | None:
        forget_manifests()
        caps = {c.capability.value: c for c in build_status(Settings.from_env({}), registry).capabilities}
        return caps["tts"].active_provider

    assert panel() == "browser"
    make_cache(tmp_path / "cache")
    assert panel() == "prebaked"
