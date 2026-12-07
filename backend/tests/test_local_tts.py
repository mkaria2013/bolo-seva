"""Tests for the small model that speaks in this process. No model, no network.

A stub stands in for the real one, so these run in CI with neither onnxruntime
nor the 91 MB of ONNX on disk. test_the_real_model_speaks_gujarati at the end
uses the real one, and skips when it is not unpacked.
"""

from __future__ import annotations

import io
import wave
from pathlib import Path

import pytest

from app.config import DEFAULT_CHAINS
from app.providers import tts
from app.providers.router import ClientSideFallback, ProviderError, ProviderRouter
from app.providers.tts import local as mod
from app.providers.tts.local import LocalTts, is_model, wav_bytes

GU = "gu-IN"
NOTHING_BAKED = "tests/nothing-is-baked-here"


@pytest.fixture(autouse=True)
def _forget() -> None:
    mod.forget_models()


def fake_model_dir(root: Path, language: str = GU) -> Path:
    """A directory that looks like an unpacked model, holding no model at all."""
    directory = root / language
    (directory / "indic_tiny_tts").mkdir(parents=True)
    (directory / "config.json").write_text("{}", encoding="utf-8")
    return directory


class StubModel:
    """Says the same half second whatever it is asked, and records the asking."""

    sample_rate = 24000

    def __init__(self, samples: list[float] | None = None) -> None:
        self.samples = [0.5, -0.5] * 6000 if samples is None else samples
        self.asked: list[tuple[str, str]] = []

    def synthesize(self, text: str, voice: str = "female") -> list[float]:
        self.asked.append((text, voice))
        return self.samples


def provider(root: Path, **env: str) -> LocalTts:
    return LocalTts({"TTS_LOCAL_MODEL_DIR": str(root), **env})


def install(language: str = GU, model: StubModel | None = None) -> StubModel:
    stub = model or StubModel()
    mod._models[language] = stub
    return stub


# --- packing the audio -----------------------------------------------------


def test_the_samples_become_a_playable_wav() -> None:
    audio = wav_bytes([0.0] * 2400, 24000)
    assert audio.startswith(b"RIFF")
    with wave.open(io.BytesIO(audio)) as handle:
        assert handle.getnchannels() == 1
        assert handle.getsampwidth() == 2
        assert handle.getframerate() == 24000
        assert handle.getnframes() == 2400


def test_a_sample_past_the_limit_is_clipped_not_wrapped() -> None:
    # Without the clip, 2.0 would overflow a signed short and come back negative.
    frames = wave.open(io.BytesIO(wav_bytes([2.0, -2.0], 24000))).readframes(2)
    assert frames == b"\xff\x7f\x01\x80"


def test_the_standard_library_path_packs_the_same_bytes() -> None:
    """The model brings NumPy; the fallback must agree with it to the byte."""
    samples = [0.0, 0.25, -0.25, 1.0, -1.0]
    pytest.importorskip("numpy")
    with_numpy = mod._pcm16(samples)
    import builtins

    real_import = builtins.__import__

    def no_numpy(name: str, *args: object, **kwargs: object):  # noqa: ANN202
        if name == "numpy":
            raise ModuleNotFoundError(name)
        return real_import(name, *args, **kwargs)

    builtins.__import__ = no_numpy
    try:
        without = mod._pcm16(samples)
    finally:
        builtins.__import__ = real_import
    assert with_numpy == without


# --- when it is available --------------------------------------------------


def test_no_model_on_disk_means_no_language(tmp_path: Path) -> None:
    assert provider(tmp_path).supports(GU) is False


def test_an_unpacked_model_supports_its_own_language_only(tmp_path: Path) -> None:
    fake_model_dir(tmp_path, GU)
    speaker = provider(tmp_path)
    assert speaker.supports(GU) is True
    assert speaker.supports("hi-IN") is False


def test_a_directory_with_no_model_in_it_is_not_a_model(tmp_path: Path) -> None:
    (tmp_path / GU).mkdir()
    assert is_model(tmp_path / GU) is False


def test_loading_something_that_is_not_a_model_is_a_provider_error(tmp_path: Path) -> None:
    with pytest.raises(ProviderError):
        mod.load_model(fake_model_dir(tmp_path))


# --- speaking --------------------------------------------------------------


def test_it_speaks_what_it_was_given(tmp_path: Path) -> None:
    fake_model_dir(tmp_path)
    stub = install()
    audio, mime, latency_ms = provider(tmp_path).synthesize("નમસ્તે.", GU)
    assert audio.startswith(b"RIFF")
    assert mime == "audio/wav"
    assert latency_ms >= 0
    assert stub.asked == [("નમસ્તે.", "female")]


def test_the_voice_can_be_chosen_and_nonsense_is_ignored(tmp_path: Path) -> None:
    fake_model_dir(tmp_path)
    stub = install()
    provider(tmp_path, TTS_LOCAL_VOICE="male").synthesize("એક", GU)
    provider(tmp_path, TTS_LOCAL_VOICE="whisper-ish").synthesize("બે", GU)
    assert [voice for _, voice in stub.asked] == ["male", "female"]


def test_silence_from_the_model_is_an_error_not_an_empty_reply(tmp_path: Path) -> None:
    fake_model_dir(tmp_path)
    install(model=StubModel(samples=[]))
    with pytest.raises(ProviderError):
        provider(tmp_path).synthesize("કંઈ", GU)


def test_speaking_writes_nothing_to_disk(tmp_path: Path) -> None:
    """A read-back holds a name and a mobile number. It must not land in a file."""
    fake_model_dir(tmp_path)
    install()
    before = {p for p in tmp_path.rglob("*")}
    provider(tmp_path).synthesize("રમેશ પટેલ, ૯૮૭૬૫૪૩૨૧૦. બરાબર?", GU)
    assert {p for p in tmp_path.rglob("*")} == before


def test_the_model_is_loaded_once_for_all_the_turns(tmp_path: Path) -> None:
    fake_model_dir(tmp_path)
    loads = []

    def counting_load(path: Path) -> StubModel:
        loads.append(path)
        return StubModel()

    original = mod.load_model
    mod.load_model = counting_load  # type: ignore[assignment]
    try:
        for _ in range(3):
            provider(tmp_path).synthesize("ફરી", GU)
    finally:
        mod.load_model = original  # type: ignore[assignment]
    assert len(loads) == 1


# --- loading it before anyone waits ----------------------------------------


def test_with_no_model_there_is_nothing_to_warm(tmp_path: Path) -> None:
    env = {"TTS_LOCAL_MODEL_DIR": str(tmp_path)}
    assert mod.ready_languages(env) == []
    assert mod.warm(env) == []
    assert mod._models == {}


def test_warming_loads_the_model_and_says_one_word(tmp_path: Path) -> None:
    fake_model_dir(tmp_path, GU)
    env = {"TTS_LOCAL_MODEL_DIR": str(tmp_path)}
    assert mod.ready_languages(env) == [GU]
    stub = StubModel()
    original = mod.load_model
    mod.load_model = lambda path: stub  # type: ignore[assignment]
    try:
        assert mod.warm(env) == [GU]
    finally:
        mod.load_model = original  # type: ignore[assignment]
    assert list(mod._models) == [GU]
    # One word, in that language, and nothing of anyone's.
    assert stub.asked == [(mod.WARM_WORD[GU], "female")]
    # And the turn that follows does not load it again.
    assert provider(tmp_path).synthesize("નમસ્તે.", GU)[0].startswith(b"RIFF")


def test_a_model_that_will_not_load_does_not_stop_the_app(tmp_path: Path) -> None:
    """Startup calls this. A broken download must cost the browser voice, not the app."""
    fake_model_dir(tmp_path, GU)
    original = mod.load_model

    def refuse(path: Path) -> StubModel:
        raise ProviderError("local tts: the model cannot be loaded (ImportError)")

    mod.load_model = refuse  # type: ignore[assignment]
    try:
        assert mod.warm({"TTS_LOCAL_MODEL_DIR": str(tmp_path)}) == []
    finally:
        mod.load_model = original  # type: ignore[assignment]
    assert mod._models == {}


# --- in the chain ----------------------------------------------------------


def test_it_speaks_when_nothing_is_baked_and_there_is_no_key(tmp_path: Path) -> None:
    fake_model_dir(tmp_path)
    install()
    router = ProviderRouter(
        {
            "HOSTED_SPEECH_URL": "off",
            "TTS_PREBAKE_DIR": NOTHING_BAKED,
            "TTS_LOCAL_MODEL_DIR": str(tmp_path),
        }
    )
    result = router.call("tts", GU, lambda p: p.synthesize("નમસ્તે.", GU))
    assert result.provider == "local"
    assert result.value[0].startswith(b"RIFF")


def test_with_no_model_the_browser_still_gets_the_work(tmp_path: Path) -> None:
    router = ProviderRouter(
        {
            "HOSTED_SPEECH_URL": "off",
            "TTS_PREBAKE_DIR": NOTHING_BAKED,
            "TTS_LOCAL_MODEL_DIR": str(tmp_path / "nowhere"),
        }
    )
    with pytest.raises(ClientSideFallback):
        router.call("tts", GU, lambda p: p.synthesize("નમસ્તે.", GU))


def test_the_chain_reads_from_disk_before_it_synthesises() -> None:
    chain = DEFAULT_CHAINS["tts"]
    assert chain.index("prebaked") < chain.index("local") < chain.index("browser")
    assert chain.index("sarvam") < chain.index("prebaked")


def test_it_needs_no_key() -> None:
    assert LocalTts({}).needs_key is False
    assert LocalTts({}).has_key() is True


def test_it_is_a_server_provider_not_a_browser_one() -> None:
    assert LocalTts({}).client_side is False
    assert tts is not None  # the package imports cleanly


# --- the real model, when it is here ---------------------------------------

REAL_MODEL = Path(__file__).resolve().parent.parent / "voice_model" / GU


REAL_ENV = {"TTS_LOCAL_MODEL_DIR": str(REAL_MODEL.parent)}
needs_model = pytest.mark.skipif(
    not is_model(REAL_MODEL),
    reason="no model unpacked; run prebake_voice.py --fetch-model",
)


def loaded() -> LocalTts:
    """The provider warmed as the running server warms it, at startup."""
    mod.forget_models()
    assert mod.warm(REAL_ENV) == [GU], "the real model did not load"
    return LocalTts(REAL_ENV)


@needs_model
def test_the_real_model_speaks_gujarati() -> None:
    """One read-back through the actual ONNX graphs, inside one turn."""
    audio, mime, latency_ms = loaded().synthesize("રમેશ પટેલ. બરાબર?", GU)
    with wave.open(io.BytesIO(audio)) as handle:
        seconds = handle.getnframes() / handle.getframerate()
    assert mime == "audio/wav"
    assert 0.5 < seconds < 15, f"{seconds:.2f}s of audio is not a short sentence"
    # The whole point of this provider: it fits inside a turn. Startup warms the
    # model, so what is measured here is the speaking, which is what a turn pays.
    assert latency_ms < 1500, f"{latency_ms} ms is past the filler threshold"


@needs_model
def test_the_longest_thing_it_ever_says_is_still_faster_than_saying_it() -> None:
    """An Aadhaar read-back: twelve digits, one at a time, the longest sentence there is.

    This one is near the filler threshold on a slow machine, so what is asserted
    is the property that holds everywhere: the model speaks faster than speech.
    """
    audio, _, latency_ms = loaded().synthesize("તમારો આધાર નંબર ૨૩૪૫ ૬૭૮૯ ૦૧૨૩ છે. બરાબર?", GU)
    with wave.open(io.BytesIO(audio)) as handle:
        seconds = handle.getnframes() / handle.getframerate()
    assert seconds > 5, f"{seconds:.2f}s is too short for twelve spoken digits"
    assert latency_ms / 1000 < seconds, f"{latency_ms} ms to say {seconds:.2f}s is slower than real time"


def test_the_setup_panel_says_where_the_voice_goes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mock_packs: Path
) -> None:
    """The panel must name the provider the router will actually use.

    It is where an operator reads whether the customer's voice leaves the
    machine, so "browser" while the model is speaking here would be a lie.
    """
    from app.api.status import build_status
    from app.config import Settings
    from app.forms.pack import load_all

    registry = load_all(mock_packs)
    monkeypatch.setenv("HOSTED_SPEECH_URL", "off")
    monkeypatch.setenv("TTS_PREBAKE_DIR", str(tmp_path / "nothing-baked"))
    monkeypatch.setenv("TTS_LOCAL_MODEL_DIR", str(tmp_path))

    def panel() -> str | None:
        caps = {c.capability.value: c for c in build_status(Settings.from_env({}), registry).capabilities}
        return caps["tts"].active_provider

    assert panel() == "browser"  # a fresh clone: no model, no baked audio
    fake_model_dir(tmp_path, GU)
    assert panel() == "local"
    # And it agrees with the router, which is the thing that decides.
    install()
    router = ProviderRouter(
        {
            "HOSTED_SPEECH_URL": "off",
            "TTS_PREBAKE_DIR": NOTHING_BAKED,
            "TTS_LOCAL_MODEL_DIR": str(tmp_path),
        }
    )
    resolved = router.resolve("tts", GU)
    assert resolved.provider is not None and resolved.provider.name == "local"
