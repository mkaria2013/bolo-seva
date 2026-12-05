"""C1: the conversation inside a WhatsApp chat.

No test reaches WhatsApp. A recording provider stands in for the account, and
a fake transcoder and a fake speech-to-text stand in for ffmpeg and the model.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json

import pytest
from pypdf import PdfReader

from app.agent.strings import t
from app.api import whatsapp_webhook
from app.channels.whatsapp_bot import Incoming, WhatsAppBot, ffmpeg_to_wav, sender_hash
from app.config import Settings
from app.forms.models import Language
from app.main import create_app
from app.notify.service import Notifier
from app.providers.notify_base import SendResult

SENDER = "919876543210"
ANSWERS = ["હા", "રમેશભાઈ પટેલ", "હા", "17 એપ્રિલ 1991", "હા", "પુરુષ", "હા", "9876543210", "હા", "હા", "હા, ફોર્મ બનાવો"]


class Account:
    """A WhatsApp account that records what the bot sends."""

    name = "recording"

    def __init__(self) -> None:
        self.texts: list[tuple[str, str]] = []
        self.documents: list[dict] = []

    def ready(self) -> bool:
        return True

    def send_text(self, to, text) -> SendResult:
        self.texts.append((to, text))
        return SendResult(ok=True, provider=self.name)

    def send_document(self, to, pdf, filename, caption, language) -> SendResult:
        self.documents.append({"to": to, "pdf": pdf, "caption": caption})
        return SendResult(ok=True, provider=self.name)


@pytest.fixture
def chat(client):
    account = Account()
    notifier = Notifier(client.app.state.settings, account, None, sleep=lambda _s: None)
    client.app.state.notifier = notifier
    client.app.state.engine.notifier = notifier
    bot = WhatsAppBot(
        client.app.state.engine,
        notifier,
        transcode=lambda audio: b"RIFF" + audio,
        transcribe=lambda wav, language: wav[4:].decode("utf-8"),
    )
    client.app.state.whatsapp_bot = bot
    counter = iter(range(10_000))

    def send(text: str | None = None, *, audio: bytes | None = None, kind: str | None = None, sender: str = SENDER, message_id: str | None = None):
        kind = kind or ("audio" if audio is not None else "text")
        bot.handle(Incoming(message_id or f"m{next(counter)}", sender, kind, text=text or "", audio=audio))
        return account.texts[-1][1] if account.texts else ""

    return send, account, bot, client


# --- a whole conversation ------------------------------------------------------------------


def test_the_first_message_opens_the_chat_and_is_not_taken_as_an_answer(chat) -> None:
    send, account, bot, client = chat
    reply = send("નમસ્તે")
    assert t("consent_ask", Language.GU) in reply and t("wa_how_to", Language.GU) in reply
    session_id = client.app.state.engine.store.channel_session(sender_hash(SENDER))
    state = client.app.state.engine.get(session_id)
    assert state.channel == "whatsapp" and state.consent is False and state.turns == 0


def test_a_form_is_filled_in_the_chat_and_arrives_there_protected(chat) -> None:
    send, account, bot, client = chat
    send("નમસ્તે")
    for answer in ANSWERS:
        send(answer)
    assert len(account.documents) == 1
    document = account.documents[0]
    assert document["to"] == SENDER
    reader = PdfReader(io.BytesIO(document["pdf"]))
    assert reader.is_encrypted and reader.decrypt("17041991") != 0
    # After the file: how to open it. Never the password itself.
    assert account.texts[-1][1] == t("send_rule_dob", Language.GU)
    # The desk's "which number?" question is never asked in a chat.
    assert not any("WhatsApp પર મોકલું" in text for _, text in account.texts)


def test_every_reply_goes_to_the_number_that_wrote(chat) -> None:
    send, account, bot, client = chat
    send("નમસ્તે")
    send("હા")
    send("hello", sender="919825012345")
    assert {to for to, _ in account.texts} == {SENDER, "919825012345"}
    store = client.app.state.engine.store
    assert store.channel_session(sender_hash(SENDER)) != store.channel_session(sender_hash("919825012345"))


def test_the_number_itself_is_never_stored_as_the_key(chat) -> None:
    send, account, bot, client = chat
    send("નમસ્તે")
    rows = client.app.state.engine.store._db.execute("SELECT sender_hash FROM channel_sessions").fetchall()
    assert rows and all(SENDER not in row[0] for row in rows)


# --- voice notes ----------------------------------------------------------------------------


def test_a_voice_note_is_an_answer_like_any_other(chat) -> None:
    send, account, bot, client = chat
    send("નમસ્તે")
    send(audio="હા".encode("utf-8"))
    reply = send(audio="રમેશભાઈ પટેલ".encode("utf-8"))
    assert "RAMESHBHAI PATEL" in reply
    session_id = client.app.state.engine.store.channel_session(sender_hash(SENDER))
    assert client.app.state.engine.get(session_id).voice_turns == 2


def test_a_voice_note_that_cannot_be_heard_asks_for_typing(client) -> None:
    account = Account()
    notifier = Notifier(client.app.state.settings, account, None)
    bot = WhatsAppBot(client.app.state.engine, notifier, transcode=lambda audio: None, transcribe=lambda w, l: "x")
    bot.handle(Incoming("a", SENDER, "text", text="hi"))
    bot.handle(Incoming("b", SENDER, "audio", audio=b"ogg"))
    assert account.texts[-1][1] == t("wa_voice_unavailable", Language.GU)
    bot.handle(Incoming("c", SENDER, "audio", audio=None))  # The provider could not give us the file.
    assert account.texts[-1][1] == t("wa_voice_unavailable", Language.GU)


def test_without_ffmpeg_or_with_an_oversized_note_nothing_is_converted(monkeypatch) -> None:
    monkeypatch.setattr("app.channels.whatsapp_bot.shutil.which", lambda name: None)
    assert ffmpeg_to_wav(b"ogg") is None
    monkeypatch.setattr("app.channels.whatsapp_bot.shutil.which", lambda name: "ffmpeg")
    assert ffmpeg_to_wav(b"x" * (2 * 1024 * 1024 + 1)) is None
    assert ffmpeg_to_wav(b"") is None


def test_a_sticker_or_a_video_gets_a_polite_line(chat) -> None:
    send, account, bot, client = chat
    send("નમસ્તે")
    assert send(kind="other") == t("wa_text_or_voice_only", Language.GU)


# --- stop, delete, repeats --------------------------------------------------------------------


def test_delete_erases_the_session_and_the_link_to_the_number(chat) -> None:
    send, account, bot, client = chat
    send("નમસ્તે")
    send("હા")
    store = client.app.state.engine.store
    session_id = store.channel_session(sender_hash(SENDER))
    assert send("DELETE") == t("wa_deleted", Language.GU)
    assert store.channel_session(sender_hash(SENDER)) is None
    assert store.get(session_id) is None
    assert t("consent_ask", Language.GU) in send("નમસ્તે")  # A new chat starts from the beginning.


def test_stop_keeps_the_session_and_says_how_to_go_on(chat) -> None:
    send, account, bot, client = chat
    send("નમસ્તે")
    send("હા")
    assert send("STOP") == t("wa_stopped", Language.GU)
    assert "RAMESHBHAI" in send("રમેશભાઈ પટેલ")


def test_a_message_delivered_twice_is_handled_once(chat) -> None:
    send, account, bot, client = chat
    send("નમસ્તે")
    send("હા", message_id="same")
    count = len(account.texts)
    send("હા", message_id="same")
    assert len(account.texts) == count


def test_a_customer_who_returns_after_their_form_starts_a_new_one(chat) -> None:
    send, account, bot, client = chat
    send("નમસ્તે")
    for answer in ANSWERS:
        send(answer)
    first = client.app.state.engine.store.channel_session(sender_hash(SENDER))
    assert t("consent_ask", Language.GU) in send("નમસ્તે")
    assert client.app.state.engine.store.channel_session(sender_hash(SENDER)) != first


# --- the webhook doors ------------------------------------------------------------------------


def _app(**env):
    return create_app(settings=Settings.from_env(env))


def test_metas_handshake_needs_the_verify_token() -> None:
    from fastapi.testclient import TestClient

    with TestClient(_app(META_WA_VERIFY_TOKEN="open-sesame")) as client:
        ok = client.get("/api/whatsapp/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "open-sesame", "hub.challenge": "12345"})
        assert ok.status_code == 200 and ok.text == "12345"
        assert client.get("/api/whatsapp/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "wrong", "hub.challenge": "1"}).status_code == 403
    with TestClient(_app()) as client:  # No token configured: the door is shut.
        assert client.get("/api/whatsapp/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "", "hub.challenge": "1"}).status_code == 403


def _meta_body(text: str) -> bytes:
    return json.dumps(
        {"entry": [{"changes": [{"value": {"messages": [{"from": SENDER, "id": "wamid.1", "type": "text", "text": {"body": text}}]}}]}]}
    ).encode()


def test_metas_webhook_refuses_an_unsigned_or_wrongly_signed_call() -> None:
    from fastapi.testclient import TestClient

    body = _meta_body("hi")
    with TestClient(_app(META_WA_APP_SECRET="s3cret")) as client:
        assert client.post("/api/whatsapp/webhook", content=body).status_code == 401
        bad = {"X-Hub-Signature-256": "sha256=" + "0" * 64}
        assert client.post("/api/whatsapp/webhook", content=body, headers=bad).status_code == 401
    with TestClient(_app()) as client:  # No secret configured: never open.
        good = {"X-Hub-Signature-256": "sha256=" + hmac.new(b"", body, hashlib.sha256).hexdigest()}
        assert client.post("/api/whatsapp/webhook", content=body, headers=good).status_code == 401


def test_a_signed_meta_message_reaches_the_bot() -> None:
    from fastapi.testclient import TestClient

    body = _meta_body("નમસ્તે")
    signature = "sha256=" + hmac.new(b"s3cret", body, hashlib.sha256).hexdigest()
    with TestClient(_app(META_WA_APP_SECRET="s3cret")) as client:
        account = Account()
        notifier = Notifier(client.app.state.settings, account, None)
        client.app.state.notifier = notifier
        client.app.state.engine.notifier = notifier
        r = client.post("/api/whatsapp/webhook", content=body, headers={"X-Hub-Signature-256": signature})
        assert r.status_code == 200
        assert account.texts and account.texts[0][0] == SENDER


def test_meta_payloads_are_read_and_status_updates_ignored() -> None:
    payload = {
        "entry": [{"changes": [{"value": {
            "statuses": [{"id": "x", "status": "delivered"}],
            "messages": [
                {"from": SENDER, "id": "1", "type": "text", "text": {"body": "હા"}},
                {"from": SENDER, "id": "2", "type": "audio", "audio": {"id": "MEDIA9"}},
                {"from": SENDER, "id": "3", "type": "sticker"},
                {"from": "not-a-number", "id": "4", "type": "text", "text": {"body": "x"}},
            ],
        }}]}]
    }
    fetched: list[str] = []
    messages = whatsapp_webhook.meta_messages(payload, lambda media_id: fetched.append(media_id) or b"ogg")
    assert [(m.message_id, m.kind) for m in messages] == [("1", "text"), ("2", "audio"), ("3", "other")]
    assert messages[1].audio == b"ogg" and fetched == ["MEDIA9"]
    assert whatsapp_webhook.meta_messages({"entry": [{"changes": [{"value": {"statuses": [{}]}}]}]}) == []


def test_evolution_payloads_skip_our_own_messages_and_groups() -> None:
    def event(**key):
        base = {"remoteJid": f"{SENDER}@s.whatsapp.net", "fromMe": False, "id": "E1"}
        return {"event": "messages.upsert", "data": {"key": {**base, **key}, "message": {"conversation": "હા"}}}

    assert [m.text for m in whatsapp_webhook.evolution_messages(event())] == ["હા"]
    assert whatsapp_webhook.evolution_messages(event(fromMe=True)) == []  # Our own reply coming back.
    assert whatsapp_webhook.evolution_messages(event(remoteJid="12345-678@g.us")) == []
    assert whatsapp_webhook.evolution_messages({"event": "connection.update", "data": {}}) == []
    audio = {"event": "MESSAGES_UPSERT", "data": {"key": {"remoteJid": f"{SENDER}@s.whatsapp.net", "id": "E2"},
             "message": {"audioMessage": {}, "base64": base64.b64encode(b"ogg").decode()}}}
    message = whatsapp_webhook.evolution_messages(audio)[0]
    assert message.kind == "audio" and message.audio == b"ogg"


def test_evolutions_webhook_needs_its_secret() -> None:
    from fastapi.testclient import TestClient

    body = {"event": "messages.upsert", "data": {"key": {"remoteJid": f"{SENDER}@s.whatsapp.net", "id": "E1"}, "message": {"conversation": "hi"}}}
    with TestClient(_app(EVOLUTION_WEBHOOK_SECRET="k3y")) as client:
        assert client.post("/api/whatsapp/evolution", json=body).status_code == 401
        assert client.post("/api/whatsapp/evolution", json=body, headers={"X-Webhook-Secret": "nope"}).status_code == 401
        assert client.post("/api/whatsapp/evolution", json=body, headers={"X-Webhook-Secret": "k3y"}).status_code == 200
    with TestClient(_app()) as client:
        assert client.post("/api/whatsapp/evolution", json=body, headers={"X-Webhook-Secret": ""}).status_code == 401
