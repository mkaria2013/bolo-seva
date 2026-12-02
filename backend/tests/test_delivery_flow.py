"""D-3: after the final yes, the agent asks where to send the form.

Only when a channel can send. With none, the conversation ends at the
download exactly as before.
"""

from __future__ import annotations

import io

import pytest
from pypdf import PdfReader

from app.agent.strings import t
from app.forms.models import Language
from app.language.email_speech import parse_spoken_email
from app.notify.service import Notifier
from app.providers.notify_base import SendResult, failed

ANSWERS = ["yes", "Ramesh Patel", "yes", "17/04/1991", "yes", "male", "yes", "9876543210", "yes", "yes", "yes, make the form"]


class RecordingWhatsApp:
    name = "recording"

    def __init__(self, results: list[SendResult] | None = None) -> None:
        self.sent: list[dict] = []
        self._results = list(results or [])

    def ready(self) -> bool:
        return True

    def send_document(self, to, pdf, filename, caption, language) -> SendResult:
        self.sent.append({"to": to, "pdf": pdf, "caption": caption})
        return self._results.pop(0) if self._results else SendResult(ok=True, provider=self.name)

    def send_text(self, to, text) -> SendResult:
        return SendResult(ok=True, provider=self.name)


class RecordingEmail:
    name = "recording"

    def __init__(self) -> None:
        self.sent: list[dict] = []

    def ready(self) -> bool:
        return True

    def send_pdf(self, to, subject, body, pdf, filename) -> SendResult:
        self.sent.append({"to": to, "pdf": pdf})
        return SendResult(ok=True, provider=self.name)


def _use(client, whatsapp=None, email=None) -> None:
    notifier = Notifier(client.app.state.settings, whatsapp, email, sleep=lambda _s: None)
    client.app.state.notifier = notifier
    client.app.state.engine.notifier = notifier


def _say(client, sid: str, text: str) -> dict:
    return client.post(f"/api/sessions/{sid}/turn", json={"text": text, "source": "typed"}).json()


def _to_the_final_yes(client) -> tuple[str, dict]:
    sid = client.post("/api/sessions", json={"language": "en-IN"}).json()["session_id"]
    body = {}
    for text in ANSWERS:
        body = _say(client, sid, text)
    return sid, body


# --- no channel: nothing changes ------------------------------------------------------


def test_with_no_channel_the_conversation_ends_at_the_download(client) -> None:
    sid, body = _to_the_final_yes(client)
    assert body["state"] == "RENDER_PDF"
    assert "WhatsApp" not in body["agent_text"]


# --- WhatsApp ----------------------------------------------------------------------------


def test_the_agent_offers_the_customers_own_number_and_sends_on_a_yes(client) -> None:
    wa = RecordingWhatsApp()
    _use(client, whatsapp=wa)
    sid, body = _to_the_final_yes(client)
    assert body["state"] == "DELIVER" and body["needs_confirm"] is True
    assert "3 2 1 0" in body["agent_text"]  # Only the last four digits are said.
    assert "9 8 7 6" not in body["agent_text"]

    body = _say(client, sid, "yes")
    assert body["state"] == "RENDER_PDF"
    assert t("deliver_sent_whatsapp", Language.EN) in body["agent_text"]
    assert t("send_rule_dob", Language.EN) in body["agent_text"]  # How the file opens.
    assert wa.sent[0]["to"] == "919876543210"
    reader = PdfReader(io.BytesIO(wa.sent[0]["pdf"]))
    assert reader.is_encrypted and reader.decrypt("17041991") != 0

    state = client.app.state.engine.get(sid)
    assert state.delivery_stage == "done" and state.delivery_to is None
    assert [d.masked_to for d in state.deliveries] == ["XXXXXXXX3210"]
    assert "delivery" in [e.kind for e in state.audit]


def test_no_means_no_send_and_the_download_remains(client) -> None:
    wa = RecordingWhatsApp()
    _use(client, whatsapp=wa)
    sid, _ = _to_the_final_yes(client)
    body = _say(client, sid, "no")
    assert body["state"] == "RENDER_PDF" and wa.sent == []
    assert t("deliver_declined", Language.EN) in body["agent_text"]
    assert client.post(f"/api/sessions/{sid}/render", json={}).status_code == 200


def test_another_number_is_read_back_digit_by_digit_before_it_is_used(client) -> None:
    wa = RecordingWhatsApp()
    _use(client, whatsapp=wa)
    sid, _ = _to_the_final_yes(client)
    body = _say(client, sid, "no, send it to 98250 12345")
    assert body["state"] == "DELIVER" and body["needs_confirm"] is True
    assert "9 8 2 5 0 1 2 3 4 5" in body["agent_text"]
    assert wa.sent == []  # Nothing goes out before the yes.
    body = _say(client, sid, "yes")
    assert wa.sent[0]["to"] == "919825012345"
    assert client.app.state.engine.get(sid).deliveries[0].masked_to == "XXXXXXXX2345"


def test_a_wrong_read_back_asks_for_the_number_again(client) -> None:
    wa = RecordingWhatsApp()
    _use(client, whatsapp=wa)
    sid, _ = _to_the_final_yes(client)
    _say(client, sid, "98250 12345")
    body = _say(client, sid, "no")
    assert body["state"] == "DELIVER" and body["needs_confirm"] is False
    assert t("deliver_ask_mobile", Language.EN) in body["agent_text"]
    body = _say(client, sid, "12345")  # Not a mobile number.
    assert t("deliver_bad_mobile", Language.EN) in body["agent_text"] and wa.sent == []
    _say(client, sid, "98250 12346")
    _say(client, sid, "yes")
    assert wa.sent[0]["to"] == "919825012346"


def test_a_number_not_on_whatsapp_is_said_plainly(client) -> None:
    wa = RecordingWhatsApp([failed("recording", "not_on_whatsapp")])
    _use(client, whatsapp=wa)
    sid, _ = _to_the_final_yes(client)
    body = _say(client, sid, "yes")
    assert body["state"] == "RENDER_PDF"
    assert t("deliver_not_on_whatsapp", Language.EN) in body["agent_text"]
    assert client.app.state.engine.get(sid).deliveries[0].ok is False


def test_a_correction_after_the_offer_sends_the_corrected_form_anew(client) -> None:
    wa = RecordingWhatsApp()
    _use(client, whatsapp=wa)
    sid, _ = _to_the_final_yes(client)
    _say(client, sid, "yes")
    assert len(wa.sent) == 1
    body = _say(client, sid, "the mobile number is wrong")
    assert body["current_field"] == "mobile"
    state = client.app.state.engine.get(sid)
    assert state.confirmed is False and state.delivery_stage is None
    for text in ["9825012345", "yes", "yes", "yes, make the form"]:
        body = _say(client, sid, text)
    assert body["state"] == "DELIVER" and "2 3 4 5" in body["agent_text"]


def test_the_field_order_is_the_same_with_a_channel_ready(client) -> None:
    def fields(with_channel: bool) -> list[str | None]:
        if with_channel:
            _use(client, whatsapp=RecordingWhatsApp())
        sid = client.post("/api/sessions", json={"language": "en-IN"}).json()["session_id"]
        return [_say(client, sid, text)["current_field"] for text in ANSWERS[:-1]]

    assert fields(False) == fields(True)


# --- email ---------------------------------------------------------------------------------


def test_email_is_asked_read_back_letter_by_letter_and_sent(client) -> None:
    mail = RecordingEmail()
    _use(client, email=mail)
    sid, body = _to_the_final_yes(client)
    assert body["state"] == "DELIVER" and body["needs_confirm"] is False
    assert t("deliver_ask_email", Language.EN) in body["agent_text"]
    body = _say(client, sid, "ramesh dot patel at the rate gmail dot com")
    assert body["needs_confirm"] is True
    assert "r a m e s h . p a t e l @ g m a i l . c o m" in body["agent_text"]
    body = _say(client, sid, "yes")
    assert mail.sent[0]["to"] == "ramesh.patel@gmail.com"
    assert t("deliver_sent_email", Language.EN) in body["agent_text"]
    assert "ramesh.patel@gmail.com" not in client.app.state.engine.get(sid).model_dump_json().split('"audit"')[0]


def test_an_address_that_cannot_be_understood_is_asked_to_be_typed(client) -> None:
    mail = RecordingEmail()
    _use(client, email=mail)
    sid, _ = _to_the_final_yes(client)
    body = _say(client, sid, "my son knows it")
    assert t("deliver_bad_email", Language.EN) in body["agent_text"] and mail.sent == []
    _say(client, sid, "Ramesh.Patel@Gmail.com")
    _say(client, sid, "yes")
    assert mail.sent[0]["to"] == "ramesh.patel@gmail.com"


# --- a spoken email address ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("said", "address"),
    [
        ("ramesh dot patel at the rate gmail dot com", "ramesh.patel@gmail.com"),
        ("ramesh patel at gmail dot com", "rameshpatel@gmail.com"),
        ("ramesh underscore 91 at yahoo dot in", "ramesh_91@yahoo.in"),
        ("r dash patel at the rate of outlook dot com", "r-patel@outlook.com"),
        ("Ramesh.Patel@Gmail.com", "ramesh.patel@gmail.com"),
        ("ramesh ડોટ patel એટ ધ રેટ જીમેલ ડોટ કોમ", "ramesh.patel@gmail.com"),
        ("ramesh डॉट patel एट द रेट जीमेल डॉट कॉम", "ramesh.patel@gmail.com"),
        ("sita at the rate યાહૂ ડોટ ઇન", "sita@yahoo.in"),
    ],
)
def test_spoken_addresses_are_understood(said: str, address: str) -> None:
    assert parse_spoken_email(said) == address


@pytest.mark.parametrize("said", ["", "hello there", "r at at b dot in", "ramesh at gmail", "at the rate gmail dot com"])
def test_words_that_are_not_an_address_give_none(said: str) -> None:
    assert parse_spoken_email(said) is None
