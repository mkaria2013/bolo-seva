"""The render path and four fixes found by testing the two-pack backend on 30 Nov.

1. The bank choice understands the words of a bank's name ("ડેમો બેંક").
2. Free text in Gujarati or Hindi is stored in Latin capitals, like names.
3. Render and preflight with an unknown session give 404, not a crash.
4. The cover sheet never prints empty boxes for a value it cannot draw.
"""

from __future__ import annotations

import datetime as dt
import pytest
from fastapi.testclient import TestClient

from app.agent.extract import extract
from app.agent.orchestrator import ConversationEngine
from app.db.store import SessionStore
from app.forms import cover, fonts
from app.forms.models import AgentState, Language
from app.forms.pack import PACKS_DIR, load_all

TODAY = dt.date(2026, 11, 30)
DEMO = "mock_demo_form"
BOB = "bob_aof_individual"


@pytest.fixture
def two_banks() -> ConversationEngine:
    """Both real packs, so the agent asks which bank first."""
    return ConversationEngine(SessionStore(":memory:"), load_all(PACKS_DIR), today=lambda: TODAY)


def bank_after(engine: ConversationEngine, answer: str):
    sid = engine.create_session(None, None, None).session_id
    engine.run_turn(sid, "હા", None, "typed")  # consent
    reply = engine.run_turn(sid, answer, None, "typed")
    return engine.get(sid).form_id, reply.state


# ---- 1. Bank choice ---------------------------------------------------------


@pytest.mark.parametrize(
    ("answer", "form_id"),
    [
        ("બોલો સેવા ડેમો બેંક (કાલ્પનિક)", DEMO),  # the full name, as the agent offers it
        ("બોલો સેવા ડેમો બેંક", DEMO),  # without the word in brackets
        ("ડેમો બેંક", DEMO),
        ("Demo Bank", DEMO),
        ("बोलो सेवा डेमो बैंक", DEMO),
        ("બેંક ઓફ બરોડા", BOB),
        ("બરોડા", BOB),
        ("મારે બરોડા બેંકમાં ખાતું ખોલવું છે", BOB),  # a whole sentence
        ("Bank of Baroda", BOB),
    ],
)
def test_bank_is_understood_by_the_words_of_its_name(two_banks, answer, form_id):
    chosen, _ = bank_after(two_banks, answer)
    assert chosen == form_id


@pytest.mark.parametrize("answer", ["બેંક", "ડેમો કે બરોડા", "ખાતું ખોલવું છે"])
def test_bank_is_never_guessed(two_banks, answer):
    """A word in every bank's name, words of two banks, or no bank word: ask again."""
    chosen, state = bank_after(two_banks, answer)
    assert chosen is None
    assert state is AgentState.BANK_PICK


# ---- 2. Free text in Latin capitals -----------------------------------------


@pytest.fixture(scope="module")
def address_field():
    field = load_all(PACKS_DIR).get(BOB).fieldmap.get("address_line_1")
    assert field is not None
    return field


def test_gujarati_free_text_is_stored_in_latin_capitals(address_field):
    r = extract(address_field, "12 ગાંધી રોડ")
    assert r.ok
    assert r.value == "12 GANDHI ROD"
    assert r.original == "12 ગાંધી રોડ"  # kept for the read-back


def test_gujarati_digits_become_ascii_digits(address_field):
    assert extract(address_field, "ફ્લેટ ૫, શાંતિ નગર").value == "FLET 5, SHANTI NAGAR"


def test_hindi_free_text_is_stored_in_latin_capitals(address_field):
    r = extract(address_field, "राम मंदिर के पास")
    assert r.ok and r.value.isascii() and r.value == r.value.upper()


def test_read_back_shows_the_latin_form_and_the_customer_s_words(address_field):
    from app.agent.confirm import confirmation_text

    text = confirmation_text(address_field, "12 GANDHI ROD", Language.GU, "12 ગાંધી રોડ")
    assert "12 GANDHI ROD (12 ગાંધી રોડ)" in text
    assert "12 Gandhi Road (" not in confirmation_text(address_field, "12 Gandhi Road", Language.GU, None)


def test_english_free_text_is_kept_as_typed(address_field):
    r = extract(address_field, "  12   Gandhi Road ")
    assert r.value == "12 Gandhi Road"
    assert r.original is None


# ---- 3. Render: 404, 409, and a real PDF -------------------------------------


def test_render_with_an_unknown_session_is_404(client: TestClient):
    r = client.post("/api/sessions/no-such-session/render", json={})
    assert r.status_code == 404
    body = r.json()["error"]
    assert body["code"] == "not_found"
    assert "no-such-session" in body["message"]  # the session, not an unknown route


def test_preflight_with_an_unknown_session_is_404(client: TestClient):
    r = client.get("/api/sessions/no-such-session/render/preflight")
    assert r.status_code == 404
    body = r.json()["error"]
    assert body["code"] == "not_found"
    assert "no-such-session" in body["message"]  # the session, not an unknown route


def test_render_before_the_final_yes_is_409(client: TestClient):
    sid = client.post("/api/sessions", json={}).json()["session_id"]
    r = client.post(f"/api/sessions/{sid}/render", json={})
    assert r.status_code == 409
    assert "confirm" in r.json()["error"]["message"]


def test_render_after_the_final_yes_gives_the_pdf(client: TestClient):
    sid = client.post("/api/sessions", json={"language": "gu-IN"}).json()["session_id"]
    for text in ["હા", "રમેશભાઈ પટેલ", "હા", "17 એપ્રિલ 1991", "હા", "પુરુષ", "હા", "9876543210", "હા", "હા", "હા, ફોર્મ બનાવો"]:
        client.post(f"/api/sessions/{sid}/turn", json={"text": text, "source": "typed"})
    r = client.post(f"/api/sessions/{sid}/render", json={})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/pdf")
    assert 'filename="bolo-seva-mock_demo_form-' in r.headers["content-disposition"]
    assert r.content.startswith(b"%PDF")


# ---- 4. Cover sheet ----------------------------------------------------------


@pytest.fixture
def no_indic_font(monkeypatch: pytest.MonkeyPatch):
    """Like the Docker image: only Latin can be drawn."""
    monkeypatch.setattr(fonts, "can_draw", lambda text: fonts.script_of(text) == "latin")


def test_cover_prints_the_english_option_when_gujarati_cannot_be_drawn(no_indic_font):
    pack = load_all(PACKS_DIR).get(DEMO)
    data = cover.collect(pack, {"gender": "M", "full_name": "RAMESHBHAI PATEL"}, language=Language.GU, filled_ids=["full_name", "gender"])
    values = dict(data.rows)
    assert "MALE" in [v.upper() for v in values.values()]
    assert all(fonts.script_of(v) == "latin" for v in values.values()), values


def test_cover_pdf_builds_with_a_gujarati_session(no_indic_font):
    pack = load_all(PACKS_DIR).get(DEMO)
    data = cover.collect(pack, {"gender": "F", "full_name": "SITA PATEL"}, language=Language.GU, filled_ids=["full_name", "gender"])
    assert cover.build(data, today=TODAY).startswith(b"%PDF")


def test_values_path_is_unchanged_for_latin(no_indic_font):
    """A value already in Latin letters is printed as it is."""
    pack = load_all(PACKS_DIR).get(DEMO)
    data = cover.collect(pack, {"full_name": "RAMESHBHAI PATEL"}, language=Language.GU, filled_ids=["full_name"])
    assert "RAMESHBHAI PATEL" in dict(data.rows).values()

