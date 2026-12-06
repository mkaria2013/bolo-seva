"""The conversation on a phone call.

Someone with a feature phone calls the Bolo Seva number, or gives it a missed
call and is called back. The same engine that runs the desk asks the same
questions; this module only changes how the words travel:

* the caller's sound is cut into answers by a voice-activity detector, turned
  into text, given to the engine, and the engine's words are spoken back;
* digits (Aadhaar, mobile, PIN code, account number, a date as DDMMYYYY) can
  be pressed on the keypad and ended with ``#``: a phone line carries 8 kHz
  sound, and speech-to-text mishears digits on it far more than at the desk.
  Keys reach the engine as typed text. ``1`` is yes and ``2`` is no;
* a key press stops the agent talking at once: a caller who knows the answer
  should not have to wait for the question to end. Speaking over the agent
  does the same when ``PHONE_BARGE_IN`` asks for it, which is off until a real
  line shows that it does not hear its own voice back;
* a question that has to be asked again is cut to its end, so a readback of
  six fields is not played twice over because one word was missed. Nothing is
  cut before consent is given, and a key menu is never cut;
* a caller the engine cannot place after two tries at "which bank / which
  service" gets a key menu;
* a call that drops can be continued: the caller is known by a hash of the
  number for 12 hours, never by the number;
* a call ends after ``PHONE_MAX_CALL_MINUTES``, with a warning before;
* at the end the form goes to the caller's own number by WhatsApp, behind a
  password. When that is not possible the caller is told so in plain words;
  nothing is promised that does not exist (no SMS, no later call).

The call is not recorded. Sound lives in memory for the length of one answer.
Nothing here logs a number, a sound, a transcript or a key press.

The class is not tied to a socket or a provider. It is fed PCM16 at 16 kHz and
key presses, and it hands back *jobs*: the slow part of a step (speech-to-text,
the engine, text-to-speech), which the socket runs in a thread while it keeps
reading the line. That is also what makes it testable without a telephone.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import logging
import threading
import time
from collections.abc import Callable
from typing import Any, Protocol

from app.agent.orchestrator import ConversationEngine, SessionNotFound
from app.agent.strings import loc, t
from app.agent.yesno import YesNo, read_yes_no
from app.forms.models import AgentState, FieldType, Language
from app.language.digits import localize_digits
from app.language.mobile import parse_mobile, to_e164_digits
from app.telephony import vad
from app.telephony.audio import RATE, level, pcm_to_wav, wav_to_pcm16

log = logging.getLogger(__name__)

MS_PER_BYTE = 1000.0 / (RATE * 2)
RESUME_HOURS = 12.0
WARN_BEFORE_END_S = 120.0
TAIL_MS = 300.0  # after our words end, before we listen: the line's own delay
PRE_ROLL_BYTES = int(400 / MS_PER_BYTE)  # sound kept from before the caller was heard to speak
MAX_ANSWER_BYTES = 30 * RATE * 2  # one answer is never longer than 30 seconds
KEY_PAUSE_MS = 5000.0  # digits typed and then nothing: taken as finished, for those who forget "#"
MAX_KEYS = 20
MAX_QUIET_TURNS = 3  # nobody there three times in a row: the call ends, it costs money
MAX_FAULTS = 3
MAX_SEND_TRIES = 2
SPEECH_PIECE_CHARS = 400  # text-to-speech providers limit one request
MENU_AFTER_MISSES = 2
# A repeat of more than this many sentences is a readback, not a question, and
# only its last two sentences are said again. Sentences, not characters: the
# same four sentences are about 160 characters in Gujarati and over 300 in
# English, so a character count means something different in each language.
RE_ASK_SENTENCES = 2

# Barge-in by voice: the caller talks over our words and we stop.
#
# A key press already stops us at once (see on_dtmf): a caller who knows the
# answer should not have to wait. Voice does not, unless it is asked for, and
# that is deliberate. A feature phone held on speakerphone hears our own voice
# through its own microphone, and a detector that takes that for an answer
# cuts us off in the middle of every question, which is worse than no
# barge-in at all. PHONE_BARGE_IN=on turns it on once a real line shows the
# echo is not there. The numbers below are what tells a talking caller from an
# echo: three times the loudness a first answer needs, held much longer.
BARGE_LEVEL = 0.06
BARGE_MS = 400.0
BARGE_AFTER_MS = 1200.0  # our opening words are heard out, so the question is understood
BARGE_KEEP_MS = 900.0  # sound kept while we decide, so the first syllable is not lost

# Sound on a phone line is quieter and noisier than a headset at the desk.
PHONE_VAD = vad.VadOptions(speech_level=0.02, speech_ms=150, silence_ms=1000, no_speech_ms=8000, max_ms=20000)

_KEYED_TYPES = {FieldType.AADHAAR, FieldType.MOBILE_IN, FieldType.PINCODE, FieldType.INR_AMOUNT}
_YES_NO_STATES = {AgentState.CONSENT, AgentState.FINAL_CONFIRM, AgentState.SECTION_READ_BACK}

Job = Callable[[], None]


# --- who is calling ----------------------------------------------------------------------


def caller_mobile(raw: str | None, country_code: str = "91") -> str | None:
    """The caller's number as country code and ten digits, or None.

    None for a hidden number, a landline and a number from another country:
    WhatsApp cannot be assumed there, so the caller is asked for a mobile.
    """
    digits = "".join(ch for ch in (raw or "") if ch.isdigit())
    if not digits:
        return None
    return to_e164_digits(digits, country_code)


def caller_hash(number: str) -> str:
    """What is kept about a caller: a hash. ``number`` is country code and digits."""
    return hashlib.sha256(f"phone:{number}".encode()).hexdigest()


# --- speech ------------------------------------------------------------------------------


class PhoneSpeech(Protocol):
    def ready(self, language: str) -> bool: ...

    def transcribe(self, pcm16_16k: bytes, language: str) -> str | None: ...

    def synthesize(self, text: str, language: str) -> bytes | None:
        """PCM16 mono at 16 kHz, or None when no voice is available."""
        ...


SPOKEN_KEPT = 24  # texts whose sound is kept; a long greeting is about 1 MB
_SPOKEN: dict[tuple[str, str], bytes] = {}


class RouterSpeech:
    """Speech through the application's provider chain.

    A call has no browser to fall back on: both directions need a server
    provider, and the voice must come back as WAV (Sarvam's default). A
    provider that answers MP3 cannot be played here.
    """

    def __init__(self, providers: Any) -> None:
        self._providers = providers

    def ready(self, language: str) -> bool:
        if self._providers is None:
            return False
        try:
            for capability in ("stt", "tts"):
                found = self._providers.resolve(capability, language).provider
                if found is None or getattr(found, "client_side", False):
                    return False
        except Exception:  # a broken chain setting: no phone, the desk still works
            return False
        return True

    def transcribe(self, pcm16_16k: bytes, language: str) -> str | None:
        wav = pcm_to_wav(pcm16_16k)
        try:
            result = self._providers.call("stt", language, lambda p: p.transcribe(wav, language))
        except Exception as exc:
            log.info("Phone answer not transcribed: %s", type(exc).__name__)
            return None
        text = result.value[0]
        return text.strip() if text and text.strip() else None

    def synthesize(self, text: str, language: str) -> bytes | None:
        """The same words are said on every call (the greeting, the questions): keep their sound.

        One slow answer from the speech provider must not end a call, so a failure is tried
        once more before the call gives up. Seen on the first live calls: an 8-second timeout
        on the greeting hung up on the caller.
        """
        key = (language, text)
        kept = _SPOKEN.get(key)
        if kept is not None:
            return kept
        result = None
        for attempt in (1, 2):
            try:
                result = self._providers.call("tts", language, lambda p: p.synthesize(text, language))
                break
            except Exception as exc:
                log.info("Phone words not spoken (try %d of 2): %s", attempt, type(exc).__name__)
                if attempt == 2:
                    return None
                self._forgive("tts")
        pcm = wav_to_pcm16(result.value[0]) if result is not None else None
        if pcm and len(_SPOKEN) < SPOKEN_KEPT:
            _SPOKEN[key] = pcm
        return pcm

    def _forgive(self, capability: str) -> None:
        """Lift the router's cooldown, so the second try reaches the provider again."""
        try:
            for name, _provider in self._providers.chain(capability):
                self._providers.mark_healthy(capability, name)
        except Exception:  # a router without these: the second try may still work
            pass


def _sentences(text: str) -> list[str]:
    """A text cut into sentences. The danda ends one in Gujarati, Hindi and Marathi."""
    out: list[str] = []
    current = ""
    for ch in text:
        current += ch
        if ch in ".?!।\n":
            if current.strip():
                out.append(current.strip())
            current = ""
    if current.strip():
        out.append(current.strip())
    return out


def _pieces(text: str, limit: int = SPEECH_PIECE_CHARS) -> list[str]:
    """Cut a long text at sentence ends, so each piece fits one speech request."""
    out: list[str] = []
    current = ""
    sentence = ""
    for ch in text:
        sentence += ch
        if ch in ".?!।\n" or len(sentence) >= limit:
            if current and len(current) + len(sentence) > limit:
                out.append(current.strip())
                current = ""
            current += sentence
            sentence = ""
    current += sentence
    if current.strip():
        out.append(current.strip())
    return out


# --- the missed-call callback ------------------------------------------------------------


class CallbackLimiter:
    """Who may be called back after a missed call.

    A callback costs money and a telephone number is easy to abuse: someone
    can make us ring a stranger, or ring us a hundred times. So each number is
    called back at most ``daily_limit`` times a day, and a number that gave
    more than ``max_calls`` missed calls in a day is not called back again
    that day at all.

    Kept in memory, by hash: a count and a day, nothing else. A restart
    forgets the counts, which errs towards one more callback, not towards
    keeping anything about a person.
    """

    def __init__(
        self,
        daily_limit: int = 3,
        max_calls: int = 5,
        now: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.timezone.utc),
    ) -> None:
        self.daily_limit = daily_limit
        self.max_calls = max_calls
        self._now = now
        self._lock = threading.Lock()
        self._rows: dict[str, list[Any]] = {}  # hash -> [day, missed calls, callbacks]

    def _day(self) -> dt.date:
        # The day turns at midnight in India, where the callers are.
        return (self._now() + dt.timedelta(hours=5, minutes=30)).date()

    def allow(self, key: str) -> bool:
        """Count one missed call from ``key``. True when it may be called back."""
        day = self._day()
        with self._lock:
            if len(self._rows) > 5000:  # other days' rows: forget them
                for stale in [k for k, row in self._rows.items() if row[0] != day]:
                    del self._rows[stale]
            row = self._rows.get(key)
            if row is None or row[0] != day:
                row = self._rows[key] = [day, 0, 0]
            row[1] += 1
            if row[1] > self.max_calls or row[2] >= self.daily_limit:
                return False
            row[2] += 1
            return True

    def refund(self, key: str) -> None:
        """A callback that was never placed does not use up the day's allowance."""
        with self._lock:
            row = self._rows.get(key)
            if row is not None and row[0] == self._day() and row[2] > 0:
                row[2] -= 1


# --- one call ----------------------------------------------------------------------------


class PhoneCall:
    """One phone call, from the first word to the last.

    ``send`` takes PCM16 at 16 kHz for the caller. ``caller`` is the caller's
    number (country code and digits) when it is a mobile, else None; it stays
    in this object's memory until the call ends and is used once, to send the
    form. ``key`` is its hash, under which the session can be found again.
    """

    def __init__(
        self,
        engine: ConversationEngine,
        notifier: Any,
        session_id: str,
        speech: PhoneSpeech,
        send: Callable[[bytes], None],
        *,
        caller: str | None = None,
        key: str | None = None,
        resume: bool = False,
        max_minutes: int = 20,
        clock: Callable[[], float] = time.monotonic,
        clear: Callable[[], None] | None = None,
        barge_in: bool = False,
    ) -> None:
        self.engine = engine
        self.notifier = notifier
        self.session_id = session_id
        self.caller = caller
        self.key = key
        self.over = False  # nothing more will be said; the socket closes after the last words
        self.busy = False  # a job is running
        self.stage = "resume" if resume else "talk"
        self.form_done = False
        self._speech = speech
        self._send = send
        self._clear = clear
        self._clock = clock
        self._started = clock()
        self._max_s = max(1, max_minutes) * 60.0
        self._max_minutes = max(1, max_minutes)
        self._warn_due = False
        self._warned = False
        self._ms = 0.0  # time on the line, counted from the sound that arrives
        self._listen_at = 0.0
        self._said_at = 0.0  # when our words began, to measure barge-in against
        self._barge_in = barge_in
        self._barge_since = -1.0
        self._vad = vad.Vad(PHONE_VAD)
        self._buffer = bytearray()
        self._keys = ""
        self._last_key_ms = 0.0
        self._prompt = ""
        self._menu: list[str] | None = None
        self._pick_state: AgentState | None = None
        self._pick_misses = 0
        self._expects_yes_no = True  # the first question is the consent
        self._quiet_turns = 0
        self._faults = 0
        self._send_tries = 0
        self._closing = ""  # the engine's last words about the made form; said after the send
        self._number: str | None = None  # a number typed for the form to go to; read back before use
        self._hints: dict[str, int] = {}
        try:
            self.language = engine.get(session_id).language
        except SessionNotFound:
            self.language = Language.GU
            self.over = True

    # ------------------------------------------------------------------ plumbing

    @property
    def linger_s(self) -> float:
        """How long our last words still need to be heard, in seconds."""
        return max(0.0, self._listen_at - self._ms) / 1000.0

    def _job(self, work: Callable[[], None]) -> Job:
        def run() -> None:
            self.busy = True
            try:
                work()
            except SessionNotFound:  # purged or deleted while the caller was on the line
                self.over = True
            except Exception as exc:  # a bug must not leave the caller in silence, or leak a value
                log.warning("Phone step failed: %s", type(exc).__name__)
                self._faults += 1
                if self._faults >= MAX_FAULTS:
                    self.over = True
                else:
                    try:
                        self._say(f"{t('not_understood', self.language)} {self._re_ask()}", remember=False)
                    except Exception:
                        self.over = True
            finally:
                self.busy = False

        return run

    def _listen_afresh(self) -> None:
        self._vad = vad.Vad(PHONE_VAD)
        self._buffer.clear()

    def _say(self, text: str, *, remember: bool = True) -> None:
        """Speak ``text`` to the caller. With no voice available the call cannot go on."""
        if remember:
            self._prompt = text
        if self._warn_due and not self._warned:
            self._warned = True
            text = f"{t('phone_time_warning', self.language)} {text}"
        sound = bytearray()
        for piece in _pieces(text):
            audio = self._speech.synthesize(piece, self.language.value)
            if audio is None:
                log.info("Phone call ended: no voice available.")
                self.over = True
                return
            sound += audio
        self._send(bytes(sound))
        self._said_at = self._ms
        self._listen_at = self._ms + len(sound) * MS_PER_BYTE + TAIL_MS
        self._barge_since = -1.0
        self._listen_afresh()

    def _re_ask(self) -> str:
        """The question again, without what the caller has already understood.

        A section readback runs to several sentences. Saying all of it a second
        time because one word was missed makes the caller sit through what they
        already heard, so only the end of it goes out: the question, and the
        sentence before it, because a question is often asked in two ("Is this
        right? Say yes, or press one.").

        A key menu is the exception. Its options are the question, and a caller
        who does not hear them again has nothing to press.
        """
        text = self._prompt.strip()
        parts = _sentences(text)
        if self._menu is not None or len(parts) <= RE_ASK_SENTENCES:
            return text
        # Nothing is shortened before consent is given. What the caller's
        # details are used for, and that nothing goes to the bank, is part of
        # that question however many times it has to be asked. The question is
        # put while the call is still at the greeting, so the state to look at
        # is consent itself, not which step the engine is on.
        try:
            if not self.engine.get(self.session_id).consent:
                return text
        except SessionNotFound:
            return text
        return " ".join(parts[-RE_ASK_SENTENCES:])

    def _end(self, text: str) -> None:
        self._say(text, remember=False)
        self.over = True

    def _spaced(self, digits: str) -> str:
        return " ".join(localize_digits(ch, self.language.value) for ch in digits)

    def _whatsapp_ready(self) -> bool:
        try:
            return self.notifier is not None and bool(self.notifier.channels().get("whatsapp"))
        except Exception:
            return False

    def _call_again(self) -> str:
        """Only said when it is true: a caller whose number we cannot see cannot be found again."""
        return t("phone_call_again", self.language) if self.key else ""

    # ------------------------------------------------------------------ the start

    def start(self) -> Job:
        """The first words: who we are, how long it takes, that nothing is recorded."""
        return self._job(self._greet_or_resume)

    def _greet_or_resume(self) -> None:
        if self.key:
            self.engine.store.set_channel_session(self.key, self.session_id)
        if self.stage == "resume":
            self._say(t("phone_resume_ask", self.language))
        else:
            self._greet()

    def _greet(self) -> None:
        state = self.engine.get(self.session_id)
        lang = self.language = state.language
        parts = [t("phone_intro", lang, minutes=self._max_minutes)]
        if not self._whatsapp_ready():
            # Said before the first question, not after ten minutes of answers.
            parts.append(t("phone_no_send_now", lang))
        parts.append(t("phone_keys", lang))
        # The engine's own consent question, with where the voice goes when it leaves this server.
        parts.append(self.engine._consent_text(lang))  # noqa: SLF001 - the same words as every channel
        self.stage = "talk"
        self._expects_yes_no = True
        self._say(" ".join(parts))

    def _restart(self) -> None:
        """The caller wants a new form: the old answers are erased, not kept beside the new ones."""
        self.engine.delete(self.session_id)
        fresh = self.engine.create_session(language=self.language, channel="phone")
        self.session_id = fresh.session_id
        if self.key:
            self.engine.store.set_channel_session(self.key, fresh.session_id)
        self._greet()

    def _continue(self) -> None:
        state = self.engine.get(self.session_id)
        self.stage = "talk"
        self._expects_yes_no = state.pending is not None or state.state in _YES_NO_STATES
        self._say(f"{t('phone_resume_go', self.language)} {state.last_agent_text or ''}".strip())

    # ------------------------------------------------------------------ sound in

    def tick(self, n_bytes: int) -> None:
        """Sound that arrived while we were busy: time passes, nothing is listened to."""
        self._ms += n_bytes * MS_PER_BYTE

    def on_audio(self, pcm16_16k: bytes) -> Job | None:
        """The caller's sound. Returns a job when a step is due, else None."""
        self._ms += len(pcm16_16k) * MS_PER_BYTE
        if self.over or self.busy:
            return None
        elapsed = self._clock() - self._started
        if elapsed >= self._max_s:
            return self._job(self._time_is_up)
        if not self._warned and elapsed >= self._max_s - WARN_BEFORE_END_S:
            self._warn_due = True
        if self._ms < self._listen_at:
            # Our own words are still playing. A caller talking over them is
            # only heard when barge-in is asked for, and only when they are
            # loud enough and long enough not to be an echo of those words.
            if self._barge_in and not self._keys:
                self._interrupting(pcm16_16k)
            return None
        if self._keys:
            # While digits are being pressed, line noise is not an answer.
            if self._ms - self._last_key_ms >= KEY_PAUSE_MS:
                keys, self._keys = self._keys, ""
                return self._job(lambda: self._keys_done(keys))
            return None
        state = self._vad.feed(level(pcm16_16k), self._ms)
        self._buffer += pcm16_16k
        if state == vad.WAITING and not self._vad.loud:
            del self._buffer[: max(0, len(self._buffer) - PRE_ROLL_BYTES)]
        elif len(self._buffer) > MAX_ANSWER_BYTES:
            del self._buffer[: len(self._buffer) - MAX_ANSWER_BYTES]
        if state != vad.DONE:
            return None
        sound, spoke = bytes(self._buffer), self._vad.spoke
        self._listen_afresh()
        return self._job(lambda: self._heard(sound)) if spoke else self._job(self._nobody)

    def _interrupting(self, pcm16_16k: bytes) -> None:
        """Stop talking if the caller is really speaking over us.

        Three things have to hold together, because getting this wrong makes
        the agent cut itself off: our opening words are out, the sound is far
        above the level a first answer needs, and it has held for long enough
        to be a word rather than a cough or a door. Until then the sound is
        kept anyway, so the syllable the caller has already started is not
        lost when we do stop.
        """
        if self._ms - self._said_at < BARGE_AFTER_MS:
            self._barge_since = -1.0
            self._buffer.clear()
            return
        self._buffer += pcm16_16k
        keep = int(BARGE_KEEP_MS / MS_PER_BYTE)
        if len(self._buffer) > keep:
            del self._buffer[: len(self._buffer) - keep]
        if level(pcm16_16k) < BARGE_LEVEL:
            self._barge_since = -1.0
            return
        if self._barge_since < 0:
            self._barge_since = self._ms
            return
        if self._ms - self._barge_since < BARGE_MS:
            return
        # The caller means it. Stop our words, drop what is still queued, and
        # listen from here with the sound already gathered.
        self._barge_since = -1.0
        self._listen_at = self._ms
        if self._clear is not None:
            self._clear()
        self._vad = vad.Vad(PHONE_VAD)
        self._vad.feed(level(pcm16_16k), self._ms)

    def _time_is_up(self) -> None:
        self._end(f"{t('phone_time_up', self.language)} {self._call_again()}".strip())

    def _nobody(self) -> None:
        self._quiet_turns += 1
        if self._quiet_turns >= MAX_QUIET_TURNS:
            self._end(f"{t('phone_bye_silent', self.language)} {self._call_again()}".strip())
        else:
            self._say(f"{t('phone_still_there', self.language)} {self._re_ask()}", remember=False)

    def _heard(self, sound: bytes) -> None:
        text = self._speech.transcribe(sound, self.language.value)
        if not text:
            self._quiet_turns += 1
            if self._quiet_turns >= MAX_QUIET_TURNS:
                self._end(f"{t('phone_bye_silent', self.language)} {self._call_again()}".strip())
            else:
                self._say(f"{t('phone_not_heard', self.language)} {self._re_ask()}", remember=False)
            return
        self._quiet_turns = 0
        self._spoken(text)

    def _spoken(self, text: str) -> None:
        """Words from the caller, wherever the call is."""
        if self.stage == "talk":
            self._turn(text, "voice")
        elif self.stage == "ask_mobile":
            if read_yes_no(text) is YesNo.NO:
                self._no_way_to_send()
            else:
                self._number_given(parse_mobile(text) or "")
        else:
            self._yes_no(read_yes_no(text))

    # ------------------------------------------------------------------ keys

    def on_dtmf(self, digit: str) -> Job | None:
        """One key. Returns a job when the key finishes something, else None."""
        if self.over or len(digit) != 1 or digit not in "0123456789*#":
            return None
        self._quiet_turns = 0
        if self._ms < self._listen_at:
            # A key during our words: the caller already knows the answer. Stop talking.
            self._listen_at = self._ms
            if self._clear is not None:
                self._clear()
        self._listen_afresh()  # the key's own tone is not speech
        self._last_key_ms = self._ms
        if self.stage in ("resume", "offer", "confirm_mobile"):
            if digit == "1":
                return self._job(lambda: self._yes_no(YesNo.YES))
            if digit == "2":
                return self._job(lambda: self._yes_no(YesNo.NO))
            return self._job(lambda: self._say(self._re_ask(), remember=False))
        if self._menu is not None:
            if digit.isdigit() and 1 <= int(digit) <= len(self._menu):
                name = self._menu[int(digit) - 1]
                return self._job(lambda: self._turn(name, "typed"))
            return self._job(lambda: self._say(self._re_ask(), remember=False))
        if digit == "*":
            self._keys = ""  # start the number again
            return None
        if digit == "#":
            if not self._keys:
                return None
            keys, self._keys = self._keys, ""
            return self._job(lambda: self._keys_done(keys))
        if self.stage == "talk" and not self._keys and self._expects_yes_no and digit in "12":
            word = t("yes" if digit == "1" else "no", self.language)
            return self._job(lambda: self._turn(word, "typed"))
        if len(self._keys) < MAX_KEYS:
            self._keys += digit
        return None

    def _keys_done(self, keys: str) -> None:
        if self.stage == "ask_mobile":
            self._number_given(parse_mobile(keys) or "")
        else:
            # To the engine these are typed digits: no speech-to-text guess is involved.
            self._turn(keys, "typed")

    # ------------------------------------------------------------------ the engine

    def _turn(self, text: str, source: str) -> None:
        reply = self.engine.run_turn(self.session_id, text[:2000], None, source)
        self.language = reply.language
        self._expects_yes_no = reply.needs_confirm or reply.state in _YES_NO_STATES
        self._menu = None
        if reply.state is AgentState.RENDER_PDF:
            self.form_done = True
            self._deliver(reply.agent_text)
            return
        picking = reply.state in (AgentState.BANK_PICK, AgentState.SERVICE_PICK)
        self._pick_misses = self._pick_misses + 1 if picking and reply.state is self._pick_state else 0
        self._pick_state = reply.state if picking else None
        if picking and self._pick_misses >= MENU_AFTER_MISSES:
            options = self._options(reply.state)
            if options:
                self._menu = options
                lines = [t("phone_menu_option", self.language, name=name, n=i + 1) for i, name in enumerate(options)]
                self._say(f"{t('phone_menu', self.language)} {' '.join(lines)}")
                return
        self._say(f"{reply.agent_text} {self._hint(reply)}".strip())

    def _options(self, state: AgentState) -> list[str]:
        """The engine's own choices for "which bank" or "which service", as names it will recognise."""
        try:
            if state is AgentState.BANK_PICK:
                packs = self.engine._banks().values()  # noqa: SLF001 - the engine's own list of choices
                names = [loc(group[0].source.bank.name, self.language) for group in packs]
            else:
                session = self.engine.get(self.session_id)
                choices = self.engine._service_choices(session).values()  # noqa: SLF001
                names = [loc(label, self.language) for _, _, label in choices]
        except Exception as exc:
            log.info("No key menu: %s", type(exc).__name__)
            return []
        return [name for name in names if name][:9]  # one key each

    def _hint(self, reply: Any) -> str:
        """"You can type this on the keypad", for a box of digits. Said twice a call, not every time."""
        if reply.needs_confirm or not reply.current_field or reply.state is not AgentState.FILLING:
            return ""
        try:
            session = self.engine.get(self.session_id)
            pack = self.engine.packs.get(session.form_id) if session.form_id else None
            field = pack.fieldmap.get(reply.current_field) if pack is not None else None
        except Exception:
            return ""
        if field is None:
            return ""
        if field.type is FieldType.DATE:
            key = "phone_type_date"
        elif field.type in _KEYED_TYPES or "account" in field.id:
            key = "phone_type_digits"
        else:
            return ""
        self._hints[key] = self._hints.get(key, 0) + 1
        return t(key, self.language) if self._hints[key] <= 2 else ""

    # ------------------------------------------------------------------ sending the form

    def _deliver(self, closing: str) -> None:
        """The form is made. Where does it go? Only to WhatsApp, only after the number is agreed.

        The question comes first and alone. The closing words (print it, sign it, what to
        carry) are long; said before the question, a caller takes them for the end of the
        call and hangs up, and the form is never sent. They are said after the send.
        """
        if not self._whatsapp_ready():
            self._end(f"{closing} {t('phone_cannot_send', self.language)} {t('phone_bye', self.language)}")
        elif self.caller:
            self.stage = "offer"
            self._closing = closing
            self._say(t("phone_offer_caller", self.language, digits=self._spaced(self.caller[-4:])))
        else:
            # A hidden number or a landline: we do not know where WhatsApp is.
            self.stage = "ask_mobile"
            self._closing = closing
            self._say(t("phone_ask_mobile", self.language))

    def _yes_no(self, answer: YesNo) -> None:
        stage = self.stage
        if answer is YesNo.UNCLEAR:
            self._say(self._re_ask(), remember=False)
        elif stage == "resume":
            if answer is YesNo.YES:
                self._continue()
            else:
                self._restart()
        elif stage == "offer":
            if answer is YesNo.YES and self.caller:
                self._send_form(self.caller[-10:])
            else:
                self.stage = "ask_mobile"
                self._say(t("phone_ask_mobile", self.language))
        elif stage == "confirm_mobile":
            if answer is YesNo.YES and self._number:
                self._send_form(self._number)
            else:
                self._number = None
                self.stage = "ask_mobile"
                self._say(t("phone_ask_mobile", self.language))

    def _number_given(self, number: str) -> None:
        """A number typed or said for the form: read back in full before it is used."""
        if to_e164_digits(number) is None:
            self._say(f"{t('phone_bad_mobile', self.language)} {t('phone_ask_mobile', self.language)}")
            return
        self._number = number
        self.stage = "confirm_mobile"
        self._say(t("phone_confirm_mobile", self.language, digits=self._spaced(number)))

    def _no_way_to_send(self) -> None:
        self._end(f"{t('phone_cannot_send', self.language)} {t('phone_bye', self.language)}")

    def _send_form(self, number: str) -> None:
        self._send_tries += 1
        self._number = None  # used once, not kept
        try:
            outcome = self.notifier.send(
                self.engine,
                self.engine.packs,
                self.session_id,
                "whatsapp",
                number,
                signing_key=self.engine.signing_key,
            )
        except Exception as exc:
            log.info("Form not sent from the call: %s", type(exc).__name__)
            outcome = None
        lang = self.language
        if outcome is not None and outcome.ok:
            rule = t(f"send_rule_{outcome.password_rule}", lang) if outcome.password_rule else ""
            sent = t("phone_sent", lang, digits=self._spaced(number[-4:]))
            self._end(f"{sent} {rule} {self._closing} {t('phone_bye', lang)}".replace("  ", " "))
        elif outcome is not None and outcome.code == "not_on_whatsapp" and self._send_tries < MAX_SEND_TRIES:
            self.stage = "ask_mobile"
            self._say(f"{t('phone_not_on_whatsapp', lang)} {t('phone_ask_mobile', lang)}")
        else:
            self._end(
                f"{t('phone_send_failed', lang)} {t('phone_cannot_send', lang)} {self._closing} {t('phone_bye', lang)}".replace("  ", " ")
            )

    # ------------------------------------------------------------------ the end

    def close(self) -> None:
        """The line is gone. Keep the way back to an unfinished form; forget a finished one."""
        self.over = True
        self._buffer.clear()
        self._keys = ""
        self._number = None
        if not self.key:
            return
        try:
            if self.form_done:
                self.engine.store.drop_channel_session(self.key)
            else:
                self.engine.store.set_channel_session(self.key, self.session_id)
        except Exception as exc:  # the store closing at shutdown must not raise into the socket
            log.info("Phone session link not updated: %s", type(exc).__name__)
