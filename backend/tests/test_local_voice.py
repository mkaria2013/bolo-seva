"""The voice that runs on this machine, and the text it is given to read.

The local voices know only the letters of their own language, so a digit, a
code or an English word has to be written out first (``app.language.speakable``).
The engine and the voice files are not there in CI: the provider must then say
it is not ready, so the chain moves on and nothing else changes.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.language.speakable import ENGLISH, PAUSE, digit_words, number_words, speakable
from app.providers.router import ProviderRouter
from app.providers.tts import local
from app.providers.tts.local import LocalTts


def _said(text: str, language: str) -> list[tuple[str, str]]:
    return [piece for piece in speakable(text, language) if piece[0] != PAUSE]


@pytest.mark.parametrize(
    ("n", "voice", "words"),
    [
        (5, "guj", "પાંચ"),
        (5000, "guj", "પાંચ હજાર"),
        (150000, "guj", "એક લાખ પચાસ હજાર"),
        (1991, "guj", "એક હજાર નવ સો એકાણું"),
        (150000, "hin", "एक लाख पचास हजार"),
        (2100, "mar", "दोन हजार शंभर"),
        (150000, "eng", "one lakh fifty thousand"),
        (21, "eng", "twenty one"),
        (25000000, "eng", "two crore fifty lakh"),
    ],
)
def test_a_number_is_said_as_india_counts(n: int, voice: str, words: str) -> None:
    assert number_words(n, voice) == words


def test_an_amount_is_a_number_and_a_pin_code_is_digits() -> None:
    assert _said("રકમ ₹૫,૦૦૦", "gu-IN") == [("guj", "રકમ પાંચ હજાર રૂપિયા")]
    assert _said("પિન 388001", "gu-IN") == [("guj", "પિન ત્રણ આઠ આઠ શૂન્ય શૂન્ય એક")]
    assert digit_words("0079", "eng") == "zero zero seven nine"
    # A date: the day and the month are numbers, also with a zero in front.
    assert _said("17/04/1991", "gu-IN") == [("guj", "સત્તર ચાર એક હજાર નવ સો એકાણું")]


def test_a_code_is_spelled_with_the_letter_names_of_the_language() -> None:
    assert _said("IFSC SBIN0005678", "gu-IN") == [("guj", "આઈ એફ એસ સી એસ બી આઈ એન શૂન્ય શૂન્ય શૂન્ય પાંચ છ સાત આઠ")]
    assert _said("PAN ABCPE1234F", "hi-IN") == [("hin", "पी ए एन ए बी सी पी ई एक दो तीन चार एफ")]
    assert _said("PIN", "en-IN") == [("eng", "pee eye en")]


def test_an_english_word_in_a_gujarati_sentence_goes_to_the_english_voice() -> None:
    assert _said("ફોર્મ WhatsApp પર મોકલું?", "gu-IN") == [("guj", "ફોર્મ"), (ENGLISH, "whatsapp"), ("guj", "પર મોકલું")]
    # A name printed in capitals is a word, not letters; two words stay together.
    assert _said("RAMESH PATEL (રમેશ પટેલ)", "gu-IN") == [(ENGLISH, "ramesh patel"), ("guj", "રમેશ પટેલ")]


def test_punctuation_becomes_a_pause_and_none_is_left_at_the_end() -> None:
    pieces = speakable("બરાબર? હા, કહો.", "gu-IN")
    assert [kind for kind, _ in pieces] == ["guj", PAUSE, "guj", PAUSE, "guj"]
    assert int(pieces[1][1]) > int(pieces[3][1])  # a sentence end is longer than a comma


def test_nothing_is_left_that_the_voice_would_skip() -> None:
    """After preparation a Gujarati piece holds no digit, no Latin letter and no rupee sign."""
    text = "તમારો IFSC કોડ SBIN0005678 છે. રકમ ₹1,50,000, પિન 388001, તારીખ 17/04/1991."
    for voice, words in _said(text, "gu-IN"):
        if voice == "guj":
            assert not any(ch.isdigit() or (ch.isascii() and ch.isalpha()) or ch == "₹" for ch in words), words


def test_with_no_voices_on_disk_the_provider_is_not_ready(tmp_path: Path) -> None:
    provider = LocalTts({"LOCAL_TTS_DIR": str(tmp_path)})
    assert provider.languages == ()
    assert not provider.has_key()
    assert not provider.supports("gu-IN")


def test_only_installed_voices_are_offered(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(local, "_engine_installed", lambda: True)
    for name in local.FILES:
        (tmp_path / "guj").mkdir(exist_ok=True)
        (tmp_path / "guj" / name).write_bytes(b"x")
    provider = LocalTts({"LOCAL_TTS_DIR": str(tmp_path)})
    assert provider.languages == ("gu-IN",)
    assert provider.supports("gu-IN") and not provider.supports("hi-IN")


def test_a_chain_that_names_the_local_voice_falls_through_when_it_is_missing(tmp_path: Path) -> None:
    """TTS_CHAIN=local,browser on a machine without the voices: the browser speaks, as before."""
    router = ProviderRouter({"TTS_CHAIN": "local,browser", "LOCAL_TTS_DIR": str(tmp_path)})
    assert router.resolve("tts", "gu-IN").provider.name == "browser"


def test_the_local_voice_speaks_when_it_is_installed() -> None:
    provider = LocalTts()
    if "gu-IN" not in provider.languages:
        pytest.skip("the local voice is not installed here")
    sound, mime, _ = provider.synthesize("નમસ્તે. રકમ ₹5,000.", "gu-IN")
    assert mime == "audio/wav" and sound[:4] == b"RIFF" and len(sound) > 20_000
