"""Places in English capitals are said in the session's own script; the screen keeps the capitals."""

from __future__ import annotations

from app.channels.phone import voice_pieces
from app.language.place_speech import for_speech


def test_a_city_and_state_are_said_in_gujarati() -> None:
    said = for_speech("પિન કોડ પ્રમાણે શહેર અને રાજ્ય: RAJKOT, GUJARAT. બરાબર?", "gu-IN")
    assert said == "પિન કોડ પ્રમાણે શહેર અને રાજ્ય: રાજકોટ, ગુજરાત. બરાબર?"
    assert for_speech("BHAVNAGAR, GUJARAT", "gu") == "ભાવનગર, ગુજરાત"


def test_hindi_and_marathi_get_devanagari_and_english_is_left_alone() -> None:
    assert for_speech("PUNE, MAHARASHTRA", "hi-IN") == "पुणे, महाराष्ट्र"
    assert for_speech("KOLHAPUR, MAHARASHTRA", "mr-IN") == "कोल्हापूर, महाराष्ट्र"
    assert for_speech("City: RAJKOT, GUJARAT", "en-IN") == "City: RAJKOT, GUJARAT"


def test_a_place_of_two_words_is_one_place() -> None:
    assert for_speech("KOLKATA, WEST BENGAL", "gu") == "KOLKATA, પશ્ચિમ બંગાળ"
    assert for_speech("SURENDRA NAGAR, GUJARAT", "gu") == "સુરેન્દ્રનગર, ગુજરાત"


def test_only_whole_words_in_capitals_change() -> None:
    assert for_speech("PRAKASH.PATEL@GMAIL.COM", "gu") == "PRAKASH.PATEL@GMAIL.COM"
    assert for_speech("IFSC: BARB0RAJKOT", "gu") == "IFSC: BARB0RAJKOT"
    assert for_speech("ROADWAYS", "gu") == "ROADWAYS"
    assert for_speech("PRAGNESH BIPINBHAI BORAD", "gu") == "PRAGNESH BIPINBHAI BORAD"
    assert for_speech("BANK OF BARODA", "gu") == "બેંક ઓફ બરોડા"


def test_every_pin_place_of_gujarat_and_maharashtra_is_said_in_gujarati() -> None:
    import json
    from pathlib import Path

    pins = json.loads((Path(__file__).resolve().parents[1] / "app" / "data" / "pincodes.json").read_text(encoding="utf-8"))["pins"]
    places = {p for district, state in pins.values() for p in (district, state) if p}
    wanted = {d for d, s in pins.values() if d and s in ("GUJARAT", "MAHARASHTRA")} | {s for _, s in pins.values() if s}
    for place in wanted & places:
        said = for_speech(place, "gu")
        assert not any("A" <= ch <= "Z" for ch in said), place


def test_a_call_says_the_city_in_gujarati() -> None:
    pieces = voice_pieces(None, "પિન કોડ પ્રમાણે શહેર અને રાજ્ય: RAJKOT, GUJARAT. બરાબર?", "gu-IN")
    said = " ".join(pieces)
    assert "રાજકોટ" in said and "ગુજરાત" in said and "RAJKOT" not in said and "Rajkot" not in said
