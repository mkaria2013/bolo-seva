"""D-2: send the finished form by WhatsApp or email.

No test reaches a real service. A recording provider stands in for the
channel, and a fake transport stands in for Meta, Evolution and SMTP.
"""

from __future__ import annotations

import base64
import io
import json
import smtplib

import pytest
from pypdf import PdfReader

from app.config import Settings
from app.forms.models import CapabilityName
from app.language.mobile import to_e164_digits
from app.notify.service import Notifier, mask_mobile
from app.providers.email.smtp import SmtpEmail
from app.providers.notify_base import SendResult, failed
from app.providers.whatsapp.evolution import EvolutionWhatsApp
from app.providers.whatsapp.meta import MetaWhatsApp
from app.validators.email import mask_email, validate_email

SPOKEN = ["હા", "રમેશભાઈ પટેલ", "હા", "17 એપ્રિલ 1991", "હા", "પુરુષ", "હા", "9876543210", "હા", "હા", "હા, ફોર્મ બનાવો"]


class RecordingWhatsApp:
    name = "recording"

    def __init__(self, results: list[SendResult] | None = None, is_ready: bool = True) -> None:
        self.sent: list[dict] = []
        self._results = list(results or [])
        self._ready = is_ready

    def ready(self) -> bool:
        return self._ready

    def send_document(self, to, pdf, filename, caption, language) -> SendResult:
        self.sent.append({"to": to, "pdf": pdf, "filename": filename, "caption": caption, "language": language})
        return self._results.pop(0) if self._results else SendResult(ok=True, provider=self.name, message_id="m1")

    def send_text(self, to, text) -> SendResult:
        return SendResult(ok=True, provider=self.name)


class RecordingEmail:
    name = "recording"

    def __init__(self) -> None:
        self.sent: list[dict] = []

    def ready(self) -> bool:
        return True

    def send_pdf(self, to, subject, body, pdf, filename) -> SendResult:
        self.sent.append({"to": to, "subject": subject, "body": body, "pdf": pdf, "filename": filename})
        return SendResult(ok=True, provider=self.name, message_id="e1")


def _finished(client) -> str:
    sid = client.post("/api/sessions", json={"language": "gu-IN"}).json()["session_id"]
    for text in SPOKEN:
        client.post(f"/api/sessions/{sid}/turn", json={"text": text, "source": "typed"})
    return sid


def _with(client, whatsapp=None, email=None, **settings) -> Notifier:
    notifier = Notifier(client.app.state.settings, whatsapp, email, sleep=lambda _s: None)
    client.app.state.notifier = notifier
    return notifier


# --- addresses ---------------------------------------------------------------------


def test_a_mobile_number_becomes_country_code_and_digits() -> None:
    assert to_e164_digits("98765 43210") == "919876543210"
    assert to_e164_digits("+91 98765-43210") == "919876543210"
    assert to_e164_digits("૯૮૭૬૫૪૩૨૧૦") == "919876543210"
    assert to_e164_digits("12345") is None
    assert to_e164_digits("1234567890") is None  # An Indian mobile starts 6 to 9.


@pytest.mark.parametrize("good", ["ramesh.patel@gmail.com", "R.Patel+bank@Example.CO.IN", "a@b.in"])
def test_real_addresses_pass(good: str) -> None:
    assert validate_email(good).ok
    assert validate_email(good).value == good.lower()


@pytest.mark.parametrize("bad", ["", "ramesh", "ramesh@", "@gmail.com", "ramesh@gmail", "ra mesh@gmail.com", "a..b@gmail.com"])
def test_doubtful_addresses_are_refused(bad: str) -> None:
    assert not validate_email(bad).ok


def test_addresses_are_masked() -> None:
    assert mask_mobile("919876543210") == "XXXXXXXX3210"
    assert mask_email("ramesh.patel@gmail.com") == "r***@gmail.com"


# --- with nothing set up --------------------------------------------------------------


def test_with_no_keys_no_channel_is_ready_and_a_send_says_so(client) -> None:
    sid = _finished(client)
    status = client.get(f"/api/sessions/{sid}/delivery").json()
    assert status["channels"] == {"whatsapp": False, "email": False}
    r = client.post(f"/api/sessions/{sid}/send", json={"channel": "whatsapp"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "channel_not_ready"
    assert client.post(f"/api/sessions/{sid}/render", json={}).status_code == 200  # The download still works.


# --- a WhatsApp send ---------------------------------------------------------------------


def test_the_form_goes_to_the_customers_own_number_protected(client) -> None:
    sid = _finished(client)
    wa = RecordingWhatsApp()
    _with(client, whatsapp=wa)
    r = client.post(f"/api/sessions/{sid}/send", json={"channel": "whatsapp"})
    body = r.json()
    assert r.status_code == 200 and body["ok"] is True
    assert body["masked_to"] == "XXXXXXXX3210" and "9876543210" not in r.text
    assert body["password_rule"] == "dob"

    sent = wa.sent[0]
    assert sent["to"] == "919876543210"
    assert sent["filename"].endswith(".pdf")
    reader = PdfReader(io.BytesIO(sent["pdf"]))
    assert reader.is_encrypted and reader.decrypt("17041991") != 0
    # The message explains the rule and never carries the password or a value.
    assert "જન્મ તારીખ" in sent["caption"] and "OTP" in sent["caption"]
    assert "1991" not in sent["caption"].replace("17041991", "") and "9876543210" not in sent["caption"]

    status = client.get(f"/api/sessions/{sid}/delivery").json()
    assert status["channels"]["whatsapp"] is True
    assert status["deliveries"] == [
        {"channel": "whatsapp", "masked_to": "XXXXXXXX3210", "ok": True, "code": None, "password_rule": "dob"}
    ]
    # The delivery record keeps the masked number only.
    records = client.app.state.engine.get(sid).deliveries
    assert all("9876543210" not in d.model_dump_json() for d in records)


def test_another_number_can_be_given(client) -> None:
    sid = _finished(client)
    wa = RecordingWhatsApp()
    _with(client, whatsapp=wa)
    r = client.post(f"/api/sessions/{sid}/send", json={"channel": "whatsapp", "to": "98250 12345"})
    assert r.status_code == 200 and r.json()["masked_to"] == "XXXXXXXX2345"
    assert wa.sent[0]["to"] == "919825012345"


def test_a_number_that_is_not_a_mobile_is_refused_before_any_send(client) -> None:
    sid = _finished(client)
    wa = RecordingWhatsApp()
    _with(client, whatsapp=wa)
    r = client.post(f"/api/sessions/{sid}/send", json={"channel": "whatsapp", "to": "12345"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "bad_address"
    assert wa.sent == []


def test_a_double_tap_sends_once(client) -> None:
    sid = _finished(client)
    wa = RecordingWhatsApp()
    _with(client, whatsapp=wa)
    headers = {"Idempotency-Key": "tap-1"}
    first = client.post(f"/api/sessions/{sid}/send", json={"channel": "whatsapp"}, headers=headers).json()
    second = client.post(f"/api/sessions/{sid}/send", json={"channel": "whatsapp"}, headers=headers).json()
    assert first["repeated"] is False and second["repeated"] is True and second["ok"] is True
    assert len(wa.sent) == 1


def test_a_send_before_the_final_yes_is_refused(client) -> None:
    sid = client.post("/api/sessions", json={"language": "gu-IN"}).json()["session_id"]
    wa = RecordingWhatsApp()
    _with(client, whatsapp=wa)
    r = client.post(f"/api/sessions/{sid}/send", json={"channel": "whatsapp", "to": "9876543210"})
    assert r.status_code == 409 and wa.sent == []
    assert client.post("/api/sessions/nope/send", json={"channel": "whatsapp"}).status_code == 404


def test_a_number_not_on_whatsapp_is_reported_and_recorded(client) -> None:
    sid = _finished(client)
    wa = RecordingWhatsApp([failed("recording", "not_on_whatsapp")])
    _with(client, whatsapp=wa)
    r = client.post(f"/api/sessions/{sid}/send", json={"channel": "whatsapp"})
    assert r.status_code == 502 and r.json()["error"]["code"] == "not_on_whatsapp"
    deliveries = client.get(f"/api/sessions/{sid}/delivery").json()["deliveries"]
    assert deliveries[0]["ok"] is False and deliveries[0]["code"] == "not_on_whatsapp"


def test_a_passing_failure_is_tried_once_more(client) -> None:
    sid = _finished(client)
    wa = RecordingWhatsApp([failed("recording", "network", retryable=True)])
    _with(client, whatsapp=wa)
    r = client.post(f"/api/sessions/{sid}/send", json={"channel": "whatsapp"})
    assert r.status_code == 200 and len(wa.sent) == 2


def test_a_send_is_counted_in_the_impact_numbers_and_the_audit(client) -> None:
    sid = _finished(client)
    _with(client, whatsapp=RecordingWhatsApp())
    client.post(f"/api/sessions/{sid}/send", json={"channel": "whatsapp"})
    kinds = [e.kind for e in client.app.state.engine.get(sid).audit]
    assert "delivery" in kinds
    assert any(row[1] == "delivery_whatsapp" for row in client.app.state.engine.store.stat_rows())


# --- an email send -----------------------------------------------------------------------


def test_the_form_goes_by_email_with_the_rule_in_the_body(client) -> None:
    sid = _finished(client)
    mail = RecordingEmail()
    _with(client, email=mail)
    r = client.post(f"/api/sessions/{sid}/send", json={"channel": "email", "to": "Ramesh.Patel@gmail.com"})
    assert r.status_code == 200 and r.json()["masked_to"] == "r***@gmail.com"
    sent = mail.sent[0]
    assert sent["to"] == "ramesh.patel@gmail.com"
    assert "બોલો સેવા" in sent["subject"]
    assert PdfReader(io.BytesIO(sent["pdf"])).is_encrypted
    assert "ramesh.patel@gmail.com" not in client.app.state.engine.get(sid).model_dump_json()


def test_email_needs_an_address_when_the_form_has_none(client) -> None:
    sid = _finished(client)
    mail = RecordingEmail()
    _with(client, email=mail)
    r = client.post(f"/api/sessions/{sid}/send", json={"channel": "email"})
    assert r.status_code == 422 and mail.sent == []


# --- the real providers, against a fake transport --------------------------------------------


def test_meta_uploads_the_file_then_sends_a_document() -> None:
    calls: list[tuple[str, dict, bytes]] = []

    def transport(url, headers, body, timeout):
        calls.append((url, headers, body))
        return (200, {"id": "MEDIA1"}) if url.endswith("/media") else (200, {"messages": [{"id": "wamid.1"}]})

    meta = MetaWhatsApp("TOKEN", "12345", api_version="v99.0", transport=transport)
    result = meta.send_document("919876543210", b"%PDF-1.7 x", "form.pdf", "caption", "gu-IN")
    assert result.ok and result.message_id == "wamid.1"
    assert calls[0][0] == "https://graph.facebook.com/v99.0/12345/media"
    assert calls[0][1]["Authorization"] == "Bearer TOKEN" and b"%PDF-1.7 x" in calls[0][2]
    message = json.loads(calls[1][2])
    assert message["to"] == "919876543210" and message["type"] == "document"
    assert message["document"] == {"id": "MEDIA1", "filename": "form.pdf", "caption": "caption"}


def test_meta_sends_a_template_when_one_is_named() -> None:
    sent: list[dict] = []

    def transport(url, headers, body, timeout):
        if url.endswith("/media"):
            return 200, {"id": "MEDIA1"}
        sent.append(json.loads(body))
        return 200, {"messages": [{"id": "wamid.2"}]}

    meta = MetaWhatsApp("TOKEN", "12345", template_name="bolo_seva_form_ready", transport=transport)
    assert meta.send_document("919876543210", b"%PDF", "form.pdf", "caption", "gu-IN").ok
    template = sent[0]["template"]
    assert sent[0]["type"] == "template" and template["name"] == "bolo_seva_form_ready"
    assert template["language"] == {"code": "gu"}
    assert template["components"][0]["parameters"][0]["document"]["id"] == "MEDIA1"


@pytest.mark.parametrize(
    ("code", "expected", "retry"),
    [(131026, "not_on_whatsapp", False), (131047, "outside_window", False), (132001, "template_missing", False),
     (190, "auth_failed", False), (130429, "rate_limited", True), (131053, "too_large", False), (99999, "unknown", False)],
)
def test_meta_error_codes_become_our_codes(code: int, expected: str, retry: bool) -> None:
    meta = MetaWhatsApp("TOKEN", "12345", transport=lambda *a: (400, {"error": {"code": code}}))
    result = meta.send_document("919876543210", b"%PDF", "form.pdf", "c", "gu-IN")
    assert (result.ok, result.code, result.retryable) == (False, expected, retry)


def test_meta_without_a_key_is_not_ready_and_a_dead_network_is_retryable() -> None:
    assert not MetaWhatsApp(None, None).ready()

    def dead(*args):
        raise OSError("no route")

    result = MetaWhatsApp("TOKEN", "12345", transport=dead).send_text("919876543210", "hi")
    assert (result.code, result.retryable) == ("network", True)


def test_evolution_posts_the_file_in_base64() -> None:
    calls: list[tuple[str, dict, dict]] = []

    def transport(url, headers, body, timeout):
        calls.append((url, headers, json.loads(body)))
        return 201, {"key": {"id": "EV1"}}

    evo = EvolutionWhatsApp("https://evo.example.org/", "KEY", "desk", transport=transport)
    result = evo.send_document("919876543210", b"%PDF-1.7 x", "form.pdf", "caption", "gu-IN")
    assert result.ok and result.message_id == "EV1"
    url, headers, payload = calls[0]
    assert url == "https://evo.example.org/message/sendMedia/desk" and headers["apikey"] == "KEY"
    assert payload["number"] == "919876543210" and payload["mediatype"] == "document"
    assert base64.b64decode(payload["media"]) == b"%PDF-1.7 x" and payload["fileName"] == "form.pdf"


def test_evolution_maps_refusals() -> None:
    def make(status: int):
        return EvolutionWhatsApp("https://e", "K", "i", transport=lambda *a: (status, {}))

    assert make(401).send_text("91", "x").code == "auth_failed"
    assert make(429).send_text("91", "x").retryable is True
    assert make(400).send_text("91", "x").code == "not_on_whatsapp"
    assert not EvolutionWhatsApp(None, None, None).ready()


class FakeSmtp:
    def __init__(self, fail: Exception | None = None) -> None:
        self.fail = fail
        self.messages: list = []
        self.logged_in: tuple | None = None

    def login(self, user, password) -> None:
        self.logged_in = (user, password)

    def send_message(self, message) -> dict:
        if self.fail:
            raise self.fail
        self.messages.append(message)
        return {}

    def quit(self) -> None:
        pass


def test_smtp_sends_one_message_with_the_pdf_attached() -> None:
    server = FakeSmtp()
    mail = SmtpEmail("smtp.example.org", 587, "user", "pass", "desk@example.org", connect=lambda *a: server)
    result = mail.send_pdf("ramesh@gmail.com", "બોલો સેવા: ફોર્મ", "ફાઇલ જોડેલી છે.", b"%PDF-1.7 x", "form.pdf")
    assert result.ok and server.logged_in == ("user", "pass")
    message = server.messages[0]
    assert message["To"] == "ramesh@gmail.com" and "desk@example.org" in message["From"]
    attachment = next(message.iter_attachments())
    assert attachment.get_filename() == "form.pdf" and attachment.get_content() == b"%PDF-1.7 x"
    assert "ફાઇલ જોડેલી છે." in message.get_body().get_content()


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (smtplib.SMTPAuthenticationError(535, b"no"), "auth_failed"),
        (smtplib.SMTPRecipientsRefused({"x@y.in": (550, b"no")}), "bad_address"),
        (smtplib.SMTPResponseException(552, b"too big"), "too_large"),
        (OSError("down"), "network"),
    ],
)
def test_smtp_failures_become_our_codes(error: Exception, code: str) -> None:
    mail = SmtpEmail("h", 587, None, None, "desk@example.org", connect=lambda *a: FakeSmtp(error))
    assert mail.send_pdf("ramesh@gmail.com", "s", "b", b"%PDF", "f.pdf").code == code


# --- settings and status ---------------------------------------------------------------------


def test_the_status_page_shows_which_channel_is_ready() -> None:
    from app.api.status import build_status
    from app.forms.pack import PackRegistry

    def ready(env: dict, cap: CapabilityName) -> bool:
        status = build_status(Settings.from_env(env), PackRegistry())
        return next(c for c in status.capabilities if c.capability is cap).active_provider is not None

    assert not ready({}, CapabilityName.WHATSAPP) and not ready({}, CapabilityName.EMAIL)
    evo = {"WHATSAPP_PROVIDER": "evolution", "EVOLUTION_API_URL": "https://e", "EVOLUTION_API_KEY": "k", "EVOLUTION_INSTANCE": "i"}
    assert ready(evo, CapabilityName.WHATSAPP)
    assert not ready({**evo, "EVOLUTION_API_KEY": ""}, CapabilityName.WHATSAPP)
    meta = {"WHATSAPP_PROVIDER": "meta", "META_WA_TOKEN": "t", "META_WA_PHONE_NUMBER_ID": "1"}
    assert ready(meta, CapabilityName.WHATSAPP)
    smtp = {"EMAIL_PROVIDER": "smtp", "SMTP_HOST": "smtp.example.org", "EMAIL_FROM": "desk@example.org"}
    assert ready(smtp, CapabilityName.EMAIL)
    assert not ready({**smtp, "EMAIL_FROM": ""}, CapabilityName.EMAIL)


def test_the_notifier_builds_its_providers_from_the_settings() -> None:
    none = Notifier(Settings.from_env({}))
    assert none.channels() == {"whatsapp": False, "email": False} and not none.any_ready()
    evo = Notifier(Settings.from_env({
        "WHATSAPP_PROVIDER": "evolution", "EVOLUTION_API_URL": "https://e", "EVOLUTION_API_KEY": "k",
        "EVOLUTION_INSTANCE": "i", "EMAIL_PROVIDER": "smtp", "SMTP_HOST": "h", "EMAIL_FROM": "a@b.in",
    }))
    assert evo.channels() == {"whatsapp": True, "email": True}
