"""The conversation inside a WhatsApp chat.

The customer writes or sends a voice note to the Bolo Seva number. The same
engine that runs the desk answers in the chat, question by question, and the
finished form arrives in the same chat as a password-protected PDF. No app,
no typing if they prefer to speak.

The customer writes first, so every reply falls inside WhatsApp's 24-hour
window and needs no template.

What this module adds to the engine is only transport:

* which session a number is in (by a hash of the number; the number itself is
  not stored),
* a voice note turned into text (transcode, then speech-to-text),
* the agent's words sent back as a message,
* the form sent when the conversation reaches its end,
* "STOP" and "DELETE".

One message at a time for each number, and a message that is delivered twice
is handled once. Nothing here logs a number or a message.
"""

from __future__ import annotations

import hashlib
import logging
import shutil
import subprocess
import threading
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.agent.orchestrator import ConversationEngine, SessionNotFound
from app.agent.strings import t
from app.forms.models import AgentState, Language
from app.language.normalize import tokens

log = logging.getLogger(__name__)

MAX_AUDIO_BYTES = 2 * 1024 * 1024  # about two minutes of a voice note
SEEN_IDS = 500  # how many message ids are remembered, to drop a second delivery
MAX_WAITING = 3  # messages from one number that may wait; more are answered "one at a time"

_STOP_WORDS = {"stop", "બંધ", "बंद", "रुको", "थांबा"}
_DELETE_WORDS = {"delete", "ડિલીટ", "डिलीट", "मिटाओ", "ભૂંસો", "पुसा"}


@dataclass(frozen=True)
class Incoming:
    """One message from a customer, already taken out of the provider's own format."""

    message_id: str
    sender: str  # the number in digits with its country code
    kind: str  # "text", "audio" or "other" (a sticker, a video, a location...)
    text: str = ""
    audio: bytes | None = None  # a voice note as it arrived (OGG/Opus)


# (audio as it arrived) -> 16 kHz mono WAV, or None when it cannot be converted here.
Transcode = Callable[[bytes], bytes | None]
# (WAV, language) -> the words, or None.
Transcribe = Callable[[bytes, str], str | None]


def ffmpeg_to_wav(audio: bytes) -> bytes | None:
    """Convert a voice note to 16 kHz mono WAV with ffmpeg. None when ffmpeg is not installed.

    Fixed arguments and pipes only: nothing from the message reaches the
    command line, and no file is written.
    """
    exe = shutil.which("ffmpeg")
    if exe is None or not audio or len(audio) > MAX_AUDIO_BYTES:
        return None
    try:
        done = subprocess.run(  # noqa: S603 - fixed arguments, input on stdin
            [exe, "-hide_banner", "-loglevel", "error", "-i", "pipe:0", "-ac", "1", "-ar", "16000", "-f", "wav", "pipe:1"],
            input=audio,
            capture_output=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 and done.stdout else None


def router_transcriber(providers: Any) -> Transcribe:
    """Speech-to-text through the application's provider chain."""

    def transcribe(wav: bytes, language: str) -> str | None:
        try:
            result = providers.call("stt", language, lambda p: p.transcribe(wav, language))
        except Exception as exc:  # no provider, or every provider failed
            log.info("Voice note not transcribed: %s", type(exc).__name__)
            return None
        text = result.value[0]
        return text.strip() if text and text.strip() else None

    return transcribe


def sender_hash(sender: str) -> str:
    return hashlib.sha256(f"whatsapp:{sender}".encode()).hexdigest()


class WhatsAppBot:
    def __init__(
        self,
        engine: ConversationEngine,
        notifier: Any,
        *,
        transcode: Transcode = ffmpeg_to_wav,
        transcribe: Transcribe | None = None,
        language: Language = Language.GU,
    ) -> None:
        self.engine = engine
        self.notifier = notifier
        self._transcode = transcode
        self._transcribe = transcribe
        self._language = language
        self._guard = threading.Lock()
        self._locks: dict[str, threading.Lock] = {}
        self._waiting: dict[str, int] = {}
        self._seen: OrderedDict[str, None] = OrderedDict()

    # ------------------------------------------------------------------ plumbing

    def _first_time(self, message_id: str) -> bool:
        """False for a message id we already handled: providers deliver twice when we are slow."""
        with self._guard:
            if message_id in self._seen:
                return False
            self._seen[message_id] = None
            while len(self._seen) > SEEN_IDS:
                self._seen.popitem(last=False)
            return True

    def _say(self, sender: str, text: str) -> None:
        provider = getattr(self.notifier, "whatsapp", None)
        if provider is None or not text:
            return
        result = provider.send_text(sender, text)
        if not result.ok:
            log.info("WhatsApp reply not sent: %s.", result.code)

    def _language_of(self, key: str) -> Language:
        session_id = self.engine.store.channel_session(key)
        if session_id:
            try:
                return self.engine.get(session_id).language
            except SessionNotFound:
                pass
        return self._language

    # ------------------------------------------------------------------ one message

    def handle(self, message: Incoming) -> None:
        """Handle one message. Safe to call from any thread; never raises."""
        if not message.sender or not self._first_time(message.message_id):
            return
        key = sender_hash(message.sender)
        with self._guard:
            lock = self._locks.setdefault(key, threading.Lock())
            waiting = self._waiting.get(key, 0)
            if waiting >= MAX_WAITING:
                too_many = True
            else:
                too_many = False
                self._waiting[key] = waiting + 1
        if too_many:
            self._say(message.sender, t("wa_one_at_a_time", self._language_of(key)))
            return
        try:
            with lock:  # one message at a time for a number, in the order they arrive
                self._handle(key, message)
        except Exception as exc:  # a bug must not kill the webhook worker or leak a value
            log.warning("WhatsApp message failed: %s", type(exc).__name__)
        finally:
            with self._guard:
                self._waiting[key] = max(0, self._waiting.get(key, 1) - 1)

    def _handle(self, key: str, message: Incoming) -> None:
        sender = message.sender
        words = set(tokens(message.text)) if message.kind == "text" else set()

        if words and words <= _DELETE_WORDS | {"my", "data", "મારો", "ડેટા"} and words & _DELETE_WORDS:
            language = self._language_of(key)
            session_id = self.engine.store.channel_session(key)
            if session_id:
                self.engine.delete(session_id)
            self.engine.store.drop_channel_session(key)
            self._say(sender, t("wa_deleted", language))
            return

        session_id = self.engine.store.channel_session(key)
        state = None
        if session_id:
            try:
                state = self.engine.get(session_id)
            except SessionNotFound:
                state = None
        if state is None or state.state is AgentState.RENDER_PDF:
            # A new customer, or one who comes back after their form was made.
            fresh = self.engine.create_session(language=self._language, channel="whatsapp")
            self.engine.store.set_channel_session(key, fresh.session_id)
            self._say(sender, f"{fresh.last_agent_text or ''}\n\n{t('wa_how_to', fresh.language)}")
            return  # Their first words open the chat; they are not an answer.
        self.engine.store.set_channel_session(key, state.session_id)  # keeps the chat alive

        if words and words <= _STOP_WORDS:
            self._say(sender, t("wa_stopped", state.language))
            return

        if message.kind == "text":
            text, source = message.text.strip(), "typed"
        elif message.kind == "audio":
            heard = self._hear(message.audio, state.language)
            if heard is None:
                self._say(sender, t("wa_voice_unavailable", state.language))
                return
            text, source = heard, "voice"
        else:
            self._say(sender, t("wa_text_or_voice_only", state.language))
            return
        if not text:
            return

        reply = self.engine.run_turn(state.session_id, text[:2000], None, source)
        self._say(sender, reply.agent_text)
        if reply.state is AgentState.RENDER_PDF:
            self._send_form(sender, state.session_id, reply.language)

    def _hear(self, audio: bytes | None, language: Language) -> str | None:
        """A voice note as words. None when this server cannot do it: the customer is asked to type."""
        if not audio or len(audio) > MAX_AUDIO_BYTES or self._transcribe is None:
            return None
        wav = self._transcode(audio)
        if wav is None:
            return None
        return self._transcribe(wav, language.value)

    def _send_form(self, sender: str, session_id: str, language: Language) -> None:
        """The form goes to the chat it was filled in. The number is the chat: no question asked."""
        try:
            outcome = self.notifier.send(
                self.engine,
                self.engine.packs,
                session_id,
                "whatsapp",
                sender[-10:],
                signing_key=self.engine.signing_key,
                idempotency_key=f"wa:{session_id}",
            )
        except Exception as exc:
            log.info("Form not sent in the chat: %s", type(exc).__name__)
            outcome = None
        if outcome is None or not outcome.ok:
            self._say(sender, t("deliver_failed", language))
            return
        if outcome.password_rule and not outcome.repeated:
            self._say(sender, t(f"send_rule_{outcome.password_rule}", language))
