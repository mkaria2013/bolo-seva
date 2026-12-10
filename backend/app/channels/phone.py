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
import re
import threading
import time
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any, Protocol

from app.agent.intents import _language_target  # the engine's own list of language names
from app.language.place_speech import for_speech
from app.agent.orchestrator import ConversationEngine, SessionNotFound
from app.agent.strings import loc, t
from app.agent.yesno import YesNo, read_yes_no
from app.forms.models import AgentState, FieldType, Language
from app.language.digits import localize_digits
from app.language.email_speech import HOSTS, join_address, parse_spoken_email, spoken_local_part, spoken_mail_host
from app.language.mobile import parse_mobile, to_e164_digits
from app.language.normalize import tokens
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
# How long each piece of a reply may be, in the order they are said: one
# sentence, then what can be made while a sentence plays, then full pieces.
#
# A live call showed the second piece must be short too: 160 characters took
# the provider 4.7 seconds to make while a two-second sentence played, and the
# caller heard "hello, I am Bolo Seva", a pause, and then the rest.
STREAM_PIECE_CHARS = (1, 1, 120, SPEECH_PIECE_CHARS)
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
#
# The first live call with it on showed the measure was too strict: the sound
# had to stay above the level for 400 ms without one quieter moment, and speech
# drops between syllables, so a caller who answered over the options was never
# heard. Now the loud moments are added up, and only a real gap starts the
# count again.
BARGE_LEVEL = 0.045
BARGE_MS = 240.0  # of loud sound in all
BARGE_GAP_MS = 300.0  # quiet for this long: whatever it was, it has stopped
BARGE_AFTER_MS = 1200.0  # our opening words are heard out, so the question is understood
BARGE_KEEP_MS = 900.0  # sound kept while we decide, so the first syllable is not lost

# Sound on a phone line is quieter and noisier than a headset at the desk.
PHONE_VAD = vad.VadOptions(speech_level=0.02, speech_ms=150, silence_ms=1000, no_speech_ms=8000, max_ms=20000)

# "Wait": the caller has gone to find a passbook. The line is held quietly, and
# the silence is not counted against them. A few times a call, not without end:
# a held line costs money every minute.
HOLD_VAD = vad.VadOptions(speech_level=0.02, speech_ms=150, silence_ms=1000, no_speech_ms=60000, max_ms=80000)
MAX_HOLDS = 3
# The caller's own mobile number is already known: it is the number they are
# calling from. In every form pack the applicant's own mobile is this box; a
# nominee's or a guardian's number is another box and is always asked.
OWN_MOBILE_FIELD = "mobile"
# An email address, whole, is the answer a call mishears most. Not understood once, it is
# asked for in two halves: the part before the "@", then the mail service by its name.
EMAIL_FIELD = "email"
EMAIL_HALVES_AFTER = 2  # times the box has been asked
MAX_EMAIL_HALVES = 2  # times a call tries it this way
WORDS_IN_GO_BACK = 3
# Longer than that it must also speak of a question ("પાછળનો સવાલ પાછો પૂછો", heard on a live
# call and not understood): "મંદિર પાછળ, સ્ટેશન રોડ" is an address, not a wish to go back.
WORDS_IN_GO_BACK_QUESTION = 7
_QUESTION_WORDS = (
    "સવાલ", "પ્રશ્ન", "જવાબ", "શું હતું", "બદલ", "સુધાર", "ભૂલ",
    "सवाल", "प्रश्न", "जवाब", "क्या था", "बदल", "सुधार", "गलती", "question", "answer", "change", "edit",
)
# "I want to change it", with no box named. A caller does not know the names of the boxes:
# while a value is being read back it means "no, not that"; otherwise, the answer before.
WORDS_IN_CHANGE = 4
_CHANGE_WORDS = (
    "બદલવું", "બદલવો", "બદલવી", "બદલો", "બદલી", "સુધારવું", "સુધારવો", "સુધારવી", "સુધારો", "ભૂલ થઈ", "ખોટું બોલાયું", "ખોટું લખાયું",
    "बदलना", "बदलो", "सुधारना", "गलती हो गई", "बदलायचे", "change", "edit", "correct it", "mistake",
)
# "Say it again": the question is said again. Heard as "ફરીથી બોલો" and written into a box.
WORDS_IN_REPEAT = 4
_REPEAT_WORDS = (
    "ફરીથી બોલો", "ફરી બોલો", "ફરીથી કહો", "ફરી કહો", "ફરીથી", "પાછું બોલો", "પાછું કહો", "ફરી એક વાર", "શું કહ્યું",
    "રિપીટ", "રીપીટ", "રિપિટ", "બીજી વાર", "સંભળાયું નહીં", "સંભળાતું નથી", "रिपीट", "सुनाई नहीं",
    "फिर से बोलो", "फिर से बोलिए", "फिर से", "दोबारा", "क्या कहा", "पुन्हा सांगा", "पुन्हा", "repeat", "say again", "once more",
)
_BACK_WORDS = (
    "પાછા", "પાછો", "પાછી", "પાછળ", "પાછું", "પાછલો", "પાછલા", "પાછલું", "આગળનો સવાલ", "પહેલાનો સવાલ",
    "પહેલાનું", "પહેલાંનું", "પહેલાનો", "પહેલાંનો", "આની પહેલા", "આની પહેલાં", "એની પહેલા", "આગળનું", "આગળનો",
    "पीछे", "वापस", "पिछला", "पिछले", "इससे पहले", "पहले वाला",
    "मागे", "परत", "मागचा",
    "go back", "back", "previous",
)
# "Three questions left": said once, near the end, on a form long enough to tire.
LEFT_SAID_FROM = 3
LEFT_SAID_ON_FORMS_OF = 6
WORDS_IN_A_LANGUAGE_NAME = 2  # "હિન્દી", "हिंदी में"
WORDS_IN_A_WAIT = 5  # "એક મિનિટ ઊભા રહો" is a request; a long sentence with "minute" in it is an answer
_WAIT_WORDS = (
    "એક મિનિટ", "એક મિનીટ", "બે મિનિટ", "થોભો", "ઊભા રહો", "ઉભા રહો", "રાહ જુઓ", "રાહ જોવો", "જરા રોકાવ", "રોકાઓ",
    "एक मिनट", "दो मिनट", "रुको", "रुकिए", "रुकिये", "ठहरो", "ठहरिए", "एक सेकंड",
    "एक मिनिट", "थांबा", "थांब",
    "one minute", "a minute", "one second", "wait", "hold on", "just a moment",
)
_READY_WORDS = (
    "મળી ગયું", "મળી ગઈ", "મળી ગયો", "તૈયાર", "બોલો", "આવી ગયો", "આવી ગઈ",
    "मिल गया", "मिल गई", "तैयार", "बोलिए", "बोलो", "आ गया", "आ गई",
    "मिळाले", "मिळाला", "मिळाली", "तयार", "बोला",
    "found it", "got it", "ready", "i am back", "i'm back", "go ahead",
)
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


class FixedVoice:
    """The sound of the sentences that are the same on every call, made once and kept.

    "અટક કહો.", "સરસ.", "કૃપા કરીને હા કે ના કહો.": the copy deck's lines with no
    slot and the question of every box. None of them holds a caller's words, so
    their sound may stay on disk. A sentence with a name or a number in it is
    never registered here and is made anew each time, as before.

    Measured on live calls: the voice service took 2 to 8 seconds for a
    sentence, and the caller waited that long after every answer.

    Off until ``configure`` gives it a directory: with none, a call speaks
    exactly as it did before this class existed.
    """

    def __init__(self) -> None:
        self._dir: Path | None = None
        self._identity = ""
        self._texts: set[tuple[str, str]] = set()
        self._lock = threading.Lock()

    def configure(self, directory: Path | None, identity: str) -> None:
        """``identity``: what the sound depends on besides the words (the voice chosen)."""
        with self._lock:
            self._texts.clear()
            self._identity = identity
            self._dir = None
            if directory is None:
                return
            try:
                directory.mkdir(parents=True, exist_ok=True)
                probe = directory / ".write"
                probe.write_bytes(b"")
                probe.unlink()
                self._dir = directory
            except OSError as exc:
                log.info("Phone voice is not kept on disk: %s", type(exc).__name__)

    @property
    def on(self) -> bool:
        return self._dir is not None

    def register(self, language: str, sentences: Iterable[str]) -> None:
        if self._dir is None:
            return
        with self._lock:
            self._texts.update((language, text) for text in sentences if text)

    def has(self, language: str, text: str) -> bool:
        return (language, text) in self._texts

    def pending(self, language: str) -> list[str]:
        """Registered sentences whose sound is not made yet."""
        with self._lock:
            texts = sorted(text for lang, text in self._texts if lang == language)
        return [text for text in texts if not self._path(language, text).exists()]

    def _path(self, language: str, text: str) -> Path:
        assert self._dir is not None
        digest = hashlib.sha256(f"{self._identity}\n{language}\n{text}".encode()).hexdigest()
        return self._dir / f"{digest[:32]}.pcm"

    def load(self, language: str, text: str) -> bytes | None:
        if self._dir is None or not self.has(language, text):
            return None
        try:
            sound = self._path(language, text).read_bytes()
        except OSError:
            return None
        return sound or None

    def store(self, language: str, text: str, sound: bytes) -> None:
        if self._dir is None or not sound or not self.has(language, text):
            return
        path = self._path(language, text)
        try:
            part = path.with_suffix(".part")
            part.write_bytes(sound)
            part.replace(path)  # whole or not at all: a call never plays half a sentence
        except OSError as exc:
            log.info("Phone voice not kept: %s", type(exc).__name__)


FIXED = FixedVoice()
# When a call last spoke. Sound made ahead of time waits for the line to be quiet: the voice
# service takes one request a second, and a caller must not wait behind a warm-up.
_live_at = 0.0


def live_recently(seconds: float) -> bool:
    return time.monotonic() - _live_at < seconds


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
        kept = _SPOKEN.get(key) or FIXED.load(language, text)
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
        if pcm and FIXED.has(language, text):
            # Kept only in the voice asked for: a line the backup voice spoke once
            # must not be the one every later call hears.
            if result is not None and result.provider == self._first("tts"):
                FIXED.store(language, text, pcm)
        elif pcm and len(_SPOKEN) < SPOKEN_KEPT:
            _SPOKEN[key] = pcm
        return pcm

    def fixed(self, language: str, text: str) -> bool:
        """True for a sentence that is the same on every call (see ``FixedVoice``)."""
        return FIXED.has(language, text)

    def _first(self, capability: str) -> str | None:
        try:
            return self._providers.chain(capability)[0][0]
        except Exception:
            return None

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


_DIGITS = re.compile(r"[0-9૦-૯०-९]")
_CAPITALS = re.compile(r"(?<![A-Za-z0-9])[A-Z]{5,}(?![A-Za-z0-9])")


def _for_voice(text: str) -> str:
    """Words written in capitals, as a voice can say them: "RAJKOT, GUJARAT" -> "Rajkot, Gujarat".

    The form prints capitals. A voice reads a word in capitals letter by
    letter ("આર એ જે કોટ" on a live call). A code with digits is left as it is.
    """
    return _CAPITALS.sub(lambda m: m.group(0).capitalize(), text)


def _cut(text: str) -> list[str]:
    """A text as its sentences, each short enough for one speech request."""
    return [part for whole in _sentences(text) for part in _pieces(whole)]


def voice_pieces(speech: Any, text: str, language: str) -> list[str]:
    """A reply as the pieces whose sound is made, in order, as a voice says them.

    A sentence that is the same on every call stands alone, so its kept sound
    can be played. The sentences between them are cut as before
    (``_stream_pieces``). A voice with no kept sentences gets exactly the old cut.
    Places in capitals are said in the caller's script ("RAJKOT" -> "રાજકોટ").
    """
    text = for_speech(text, language)
    fixed = getattr(speech, "fixed", None)
    if fixed is None or not FIXED.on:
        return [_for_voice(piece) for piece in _stream_pieces(text)]
    out: list[str] = []
    run: list[str] = []

    def flush() -> None:
        if run:
            out.extend(_for_voice(piece) for piece in _stream_pieces(" ".join(run)))
            run.clear()

    for sentence in _cut(text):
        said = _for_voice(sentence)
        if fixed(language, said):
            flush()
            out.append(said)
        else:
            run.append(sentence)
    flush()
    return out


def fixed_sentences(packs: Any, lang: Language) -> list[str]:
    """Every sentence a call may say that holds nobody's words.

    The copy deck's lines with no slot, and the question of every box of every
    form, worded as the engine words it on a call. A line with a slot
    ("{value}. બરાબર?") is filled with the caller's own answer: never here.
    """
    from app.agent.confirm import options_text
    from app.agent.handlers.answer import MAX_SPOKEN_CHOICES
    from app.agent.handlers.common import _same_leader
    from app.agent.strings import S, lang_key

    texts: list[str] = []
    for key in sorted(S):
        entry = S[key]
        own = entry.get(lang_key(lang))
        template = own if own is not None else entry.get("en", "")  # t() falls back to English too
        # "સરસ. {label}: {value}." A sentence of a template that has no slot is as fixed as a
        # line with none: "સરસ." is the first thing heard after most answers.
        texts.extend(sentence for sentence in _cut(template) if "{" not in sentence and "}" not in sentence)
    for pack in list(getattr(packs, "packs", {}).values()):
        for f in pack.fieldmap.fields:
            label = loc(f.label, lang)
            if not label:
                continue
            texts.append(t("ask_field", lang, label=label))
            if _same_leader(pack, f):
                texts.append(t("ask_same_as", lang, label=label))
            if f.type is FieldType.ENUM and 2 <= len(f.options or {}) <= MAX_SPOKEN_CHOICES:
                texts.append(t("ask_choice", lang, label=label, options=options_text(f, lang, heard_only=True)))
    seen: dict[str, None] = {}
    for text in texts:
        for sentence in _cut(text):
            said = _for_voice(sentence)
            if any(ch.isalnum() for ch in said):
                seen.setdefault(said, None)
    return list(seen)


def _stream_pieces(text: str) -> list[str]:
    """A reply cut for speaking as it is made: a short piece first, longer ones after.

    The caller hears nothing until the first piece is made, so that is one
    sentence. While it plays there is time to make the next, which may be
    longer, and so on: each piece is made while the one before it is heard.
    """
    out: list[str] = []
    current = ""
    for sentence in (part for whole in _sentences(text) for part in _pieces(whole)):
        limit = STREAM_PIECE_CHARS[min(len(out), len(STREAM_PIECE_CHARS) - 1)]
        if current and len(current) + 1 + len(sentence) > limit:
            out.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        out.append(current)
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


def greeting_text(engine: Any, lang: Language, *, can_send: bool, talk_over: bool, minutes: int) -> str:
    """The first words of a call. The same for every caller, so their sound can be made before one rings."""
    parts = [t("phone_intro", lang, minutes=minutes)]
    if lang is Language.GU:
        # The call opens in Gujarati. Someone who does not follow it has to hear, at once
        # and in a word they know, how to be spoken to in their own language.
        parts.append(t("phone_other_language", lang))
    if not can_send:
        # Said before the first question, not after ten minutes of answers.
        parts.append(t("phone_no_send_now", lang))
    # The keys are named here and nowhere else: a caller who wants them knows, and one who
    # would rather talk is not told about buttons again at every number.
    parts.append(t("phone_keys", lang))
    if talk_over:
        parts.append(t("phone_talk_over", lang))
    parts.append(t("phone_back_hint", lang))
    # The engine's own consent question, with where the voice goes when it leaves this server.
    parts.append(engine._consent_text(lang))  # noqa: SLF001 - the same words as every channel
    return " ".join(parts)


def make_ready(speech: PhoneSpeech, text: str, language: str) -> int:
    """Make the sound of ``text`` now, piece by piece as a call would say it. Returns the pieces made.

    The speech provider keeps what it has made (``RouterSpeech``), so a call
    that says these words plays them at once, with no pause between pieces.
    """
    made = 0
    for piece in voice_pieces(speech, text, language):
        if speech.synthesize(piece, language) is None:
            break
        made += 1
    return made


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
        trace: bool = False,
    ) -> None:
        self._trace = trace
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
        self._barge_loud = 0.0  # loud sound heard over our words, in ms
        self._barge_quiet = 0.0  # the quiet since the last of it
        self._peak = 0.0  # the loudest sound over our words: logged, to set the level from real calls
        self._lock = threading.RLock()  # the job's thread speaks; the socket's thread hears
        self._speaking = False  # our words are going out while the rest of them is still being made
        self._cut = False  # the caller spoke over our words: say no more of them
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
        self._own_offered = False  # "write this same number?" is asked once
        self._own_question = ""  # the engine's question for the mobile box, if they say no
        self._left_said = False
        self._state: Any = None  # where the engine is, as of its last reply
        self._email_asked = 0  # times in a row the engine has asked for the email address
        self._email_halves = 0  # times this call has asked for it in two halves
        self._email_local: str | None = None  # the part before the "@", until the second half is heard
        self._email_misses = 0
        self._asked: list[str] = []  # the boxes asked, in order: "go back" means the one before
        self._holds = 0  # times the caller has asked us to wait
        self._holding = False  # waiting quietly for the caller to come back
        self._held = False  # the answer now being heard is the first after a wait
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
        self._vad = vad.Vad(HOLD_VAD if self._holding else PHONE_VAD)
        self._buffer.clear()

    def _say(self, text: str, *, remember: bool = True) -> None:
        """Speak ``text`` to the caller. With no voice available the call cannot go on."""
        if remember:
            self._prompt = text
        self._note("said", text)
        if self._warn_due and not self._warned:
            self._warned = True
            text = f"{t('phone_time_warning', self.language)} {text}"
        # Each piece goes out as soon as it is made. Making all of a long reply
        # first left the caller in silence for as long as that took: 17 seconds
        # on a live call. The first piece is one sentence, so it is the quickest.
        if self._barge_in and self._peak > 0 and not self._cut:
            log.info("Phone: loudest sound over our last words %.3f, not taken as the caller.", self._peak)
        self._cut = False
        self._barge_loud = self._barge_quiet = self._peak = 0.0
        end = -1.0
        global _live_at
        for piece in voice_pieces(self._speech, text, self.language.value):
            if not any(ch.isalnum() for ch in piece):
                # Only a "?" or a dash: there is nothing to say. Both voice services refuse
                # such a piece, and on a live call that ended the call.
                continue
            _live_at = time.monotonic()
            audio = self._speech.synthesize(piece, self.language.value)
            if audio is None:
                log.info("Phone call ended: no voice available.")
                self.over = True
                self._speaking = False
                return
            with self._lock:
                if self._cut:  # the caller spoke over what was already said: the rest is not wanted
                    break
                self._send(audio)
                now = self._ms
                if end < 0:
                    self._said_at = now
                    self._listen_afresh()
                    self._speaking = True
                # A piece that was made late starts when it arrives, not when the last one ended.
                end = max(end, now) + len(audio) * MS_PER_BYTE
                self._listen_at = end + TAIL_MS
        with self._lock:
            self._speaking = False
            if not self._cut:
                self._barge_loud = self._barge_quiet = 0.0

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
        self.stage = "talk"
        self._expects_yes_no = True
        self._say(
            greeting_text(
                self.engine, lang, can_send=self._whatsapp_ready(), talk_over=self._barge_in, minutes=self._max_minutes
            )
        )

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

    def hush(self) -> None:
        """A key pressed while a reply is still being made: say no more of it."""
        with self._lock:
            if self._speaking and not self._cut:
                self._cut = True
                self._listen_at = self._ms
                if self._clear is not None:
                    self._clear()

    def overheard(self, pcm16_16k: bytes) -> None:
        """The caller's sound while a job runs.

        Before our words begin there is nothing to answer yet, so it only
        counts as time. Once the first piece of a reply is out, the rest is
        still being made in the job, and the caller may already be answering:
        with barge-in on they are heard here, as they are in ``on_audio``.
        """
        with self._lock:
            self._ms += len(pcm16_16k) * MS_PER_BYTE
            if self.over or not self._barge_in or self._keys:
                return
            if self._cut:
                # Already speaking over us: keep gathering the answer until the job ends.
                self._buffer += pcm16_16k
                if len(self._buffer) > MAX_ANSWER_BYTES:
                    del self._buffer[: len(self._buffer) - MAX_ANSWER_BYTES]
                self._vad.feed(level(pcm16_16k), self._ms)
            elif self._speaking:
                self._interrupting(pcm16_16k)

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
                with self._lock:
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
            self._barge_loud = self._barge_quiet = 0.0
            self._buffer.clear()
            return
        self._buffer += pcm16_16k
        keep = int(BARGE_KEEP_MS / MS_PER_BYTE)
        if len(self._buffer) > keep:
            del self._buffer[: len(self._buffer) - keep]
        loud, lasted = level(pcm16_16k), len(pcm16_16k) * MS_PER_BYTE
        self._peak = max(self._peak, loud)
        if loud < BARGE_LEVEL:
            self._barge_quiet += lasted
            if self._barge_quiet >= BARGE_GAP_MS:
                self._barge_loud = 0.0
            return
        self._barge_quiet = 0.0
        self._barge_loud += lasted
        if self._barge_loud < BARGE_MS:
            return
        # A level and nothing else: no word of what was said is ever logged.
        log.info("Phone: the caller spoke over our words (level %.3f).", self._peak)
        # The caller means it. Stop our words, drop what is still queued, and
        # listen from here with the sound already gathered.
        self._barge_loud = self._barge_quiet = 0.0
        self._cut = True
        self._listen_at = self._ms
        if self._clear is not None:
            self._clear()
        self._vad = vad.Vad(PHONE_VAD)
        self._vad.spoke = True  # held loud for BARGE_MS already: this is speech, not a wait for it
        self._vad.feed(level(pcm16_16k), self._ms)

    def _time_is_up(self) -> None:
        self._end(f"{t('phone_time_up', self.language)} {self._call_again()}".strip())

    def _nobody(self) -> None:
        self._holding = False
        self._quiet_turns += 1
        if self._quiet_turns >= MAX_QUIET_TURNS:
            self._end(f"{t('phone_bye_silent', self.language)} {self._call_again()}".strip())
        else:
            self._say(f"{t('phone_still_there', self.language)} {self._re_ask()}", remember=False)

    def _note(self, what: str, text: str) -> None:
        """One line of the call for whoever is finding a fault. Only with PHONE_TRACE on.

        Off by default: these are a caller's words. Every digit is hidden, so no
        mobile, account or Aadhaar number is written; a name or an address is.
        """
        if self._trace:
            shown = _DIGITS.sub("#", " ".join(text.split()))[:300]
            log.info("Phone trace %s %s [stage=%s over_our_words=%s]: %s", self.session_id[:6], what, self.stage, self._cut, shown)

    def _heard(self, sound: bytes) -> None:
        self._held, self._holding = self._holding, False
        text = self._speech.transcribe(sound, self.language.value)
        self._note("heard", text or "(nothing)")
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
        if self._asks_to_wait(text):
            self._holds += 1
            self._holding = True
            self._say(t("phone_holding", self.language), remember=False)
        elif self._prompt and self._asks_again(text):
            self._say(self._prompt, remember=False)
        elif self._held and not self._expects_yes_no and self.stage == "talk" and self._is_back(text):
            # "Found it" is not the account number. Ask again, now that they are listening.
            self._say(self._re_ask(), remember=False)
        elif self.stage == "talk":
            wanted = self._language_asked(text)
            if wanted is not None:
                # Before anything is agreed to: say the greeting again, in the language they asked for.
                self.engine.set_language(self.session_id, wanted)
                self._greet()
                return
            self._turn(self._back_to(text) or text, "voice")
        elif self.stage in ("email_name", "email_host"):
            self._email_half(text)
        elif self.stage == "own_number" and parse_mobile(text):
            # They answered with a number instead of yes or no: that is the number.
            self.stage = "talk"
            self._turn(text, "voice")
        elif self.stage == "ask_mobile":
            if read_yes_no(text) is YesNo.NO:
                self._no_way_to_send()
            else:
                self._number_given(parse_mobile(text) or "")
        else:
            self._yes_no(read_yes_no(text))

    def _language_asked(self, text: str) -> Language | None:
        """A language named on its own, before consent: "હિન્દી", "हिंदी में", "English"."""
        said = tokens(text)
        if not said or len(said) > WORDS_IN_A_LANGUAGE_NAME:
            return None
        wanted = _language_target(said)
        if wanted is None or wanted is self.language:
            return None
        try:
            if self.engine.get(self.session_id).consent:
                return None  # later, a language is changed the engine's way ("हिंदी में बोलो")
        except SessionNotFound:
            return None
        return wanted

    def _back_to(self, text: str) -> str | None:
        """ "Go back": the engine's own words for changing the box that was answered last.

        The engine changes a box that is named ("જન્મ તારીખ બદલો"). A caller
        does not know the form's names for its boxes; they know they want the
        last one again. So "back" is turned into that request here.
        """
        said = " ".join(tokens(text))
        count = len(said.split())
        if not said or count > WORDS_IN_GO_BACK_QUESTION:
            return None
        back = any(words in said for words in _BACK_WORDS) or ("પહેલો" in said and "સવાલ" in said)
        if not back and count <= WORDS_IN_CHANGE and any(" ".join(tokens(w)) in said for w in _CHANGE_WORDS):
            if self._expects_yes_no:
                return t("no", self.language)  # "change it", to a value just read out: not that one
            back = True  # no box named: the one answered last
        if len(self._asked) < 2:
            return None
        if not back or (count > WORDS_IN_GO_BACK and not any(word in said for word in _QUESTION_WORDS)):
            return None
        try:
            session = self.engine.get(self.session_id)
            pack = self.engine.packs.get(session.form_id) if session.form_id else None
            field = pack.fieldmap.get(self._asked[-2]) if pack is not None else None
        except Exception:
            return None
        if field is None:
            return None
        return f"{loc(field.label, self.language)} {t('phone_change_word', self.language)}"

    def _asks_again(self, text: str) -> bool:
        """ "Say it again", and nothing else."""
        said = " ".join(tokens(text))
        if not said or len(said.split()) > WORDS_IN_REPEAT:
            return False
        return any(" ".join(tokens(words)) in said for words in _REPEAT_WORDS)

    def _asks_to_wait(self, text: str) -> bool:
        """"One minute": short, and nothing but the request."""
        if self._holds >= MAX_HOLDS:
            return False
        said = " ".join(text.lower().replace(",", " ").replace(".", " ").replace("!", " ").split())
        if not said or len(said.split()) > WORDS_IN_A_WAIT:
            return False
        return any(words in said for words in _WAIT_WORDS)

    @staticmethod
    def _is_back(text: str) -> bool:
        said = " ".join(text.lower().replace(",", " ").replace(".", " ").replace("!", " ").split())
        if len(said.split()) > WORDS_IN_A_WAIT:
            return False
        return read_yes_no(text) is YesNo.YES or any(words in said for words in _READY_WORDS)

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
        if self.stage == "own_number" and digit not in "12":
            # Not yes or no: they are typing another number. That is the answer to the form's question.
            self.stage = "talk"
            self._expects_yes_no = False
        if self.stage in ("resume", "offer", "confirm_mobile", "own_number", "email_name", "email_host"):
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
        if self._state is AgentState.FINAL_CONFIRM and read_yes_no(text) is YesNo.YES:
            # Making the form takes seconds. In silence a caller says yes again, and again.
            self._say(t("phone_making", self.language), remember=False)
        self._after(self.engine.run_turn(self.session_id, text[:2000], None, source))

    def _after(self, reply: Any) -> None:
        """Say the engine's reply, in the way a phone call needs it said."""
        self.language = reply.language
        if reply.current_field and reply.current_field not in self._asked[-1:]:
            self._asked.append(reply.current_field)
        self._expects_yes_no = reply.needs_confirm or reply.state in _YES_NO_STATES
        self._state = reply.state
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
        if self._email_in_halves(reply) or self._offer_own_number(reply):
            return
        said = f"{self._with_what_is_left(reply)} {self._hint(reply)}".strip()
        shorter = self._shorter_repeat(said)
        if shorter is None:
            self._say(said)
        else:
            self._say(shorter, remember=False)  # the whole question stays the one to repeat

    def _shorter_repeat(self, said: str) -> str | None:
        """The engine's "please say yes or no", then its whole question again: only the end of it.

        On a voice test the account's explanation (about ninety seconds of speech)
        was said again in full after every unclear answer. The phone's own re-ask
        already says only the question; the engine's repeat now does the same.
        """
        before = self._prompt.strip()
        if not before or not said.endswith(before) or said == before:
            return None
        if len(_sentences(before)) <= RE_ASK_SENTENCES:
            return None
        head = said[: -len(before)].strip()
        return f"{head} {self._re_ask()}".strip()

    def _email_in_halves(self, reply: Any) -> bool:
        """The engine asks for the email again: the whole address was not understood. Ask for half."""
        asking = reply.state is AgentState.FILLING and reply.current_field == EMAIL_FIELD
        if not asking:
            self._email_asked = 0
            return False
        if reply.needs_confirm:
            return False  # an address is being read back: that is the engine's question
        self._email_asked += 1
        if self._email_asked < EMAIL_HALVES_AFTER or self._email_halves >= MAX_EMAIL_HALVES:
            return False
        self._email_halves += 1
        self._email_misses = 0
        self._email_local = None
        self.stage = "email_name"
        self._say(t("phone_email_name", self.language))
        return True

    def _email_half(self, text: str) -> None:
        """One half of an address, or the whole of it after all."""
        whole = parse_spoken_email(text)
        if whole:
            self._email_done(whole)
            return
        if self.stage == "email_name":
            local = spoken_local_part(text)
            if local:
                self._email_local = local
                self._email_misses = 0
                self.stage = "email_host"
                self._say(t("phone_email_host", self.language))
                return
            question = "phone_email_name"
        else:
            host = HOSTS["gmail"] if read_yes_no(text) is YesNo.YES else spoken_mail_host(text)
            address = join_address(self._email_local or "", host) if host else None
            if address:
                self._email_done(address)
                return
            question = "phone_email_host"
        self._email_misses += 1
        if self._email_misses >= 2:
            # Twice not understood this way too. Back to the engine, which offers to leave it for later.
            self._email_local = None
            self.stage = "talk"
            self._turn(text, "voice")
            return
        self._say(f"{t('phone_email_again', self.language)} {t(question, self.language)}")

    def _email_done(self, address: str) -> None:
        self._email_local = None
        self.stage = "talk"
        self._turn(address, "voice")  # the engine checks it and reads it back, as it does any answer

    def _offer_own_number(self, reply: Any) -> bool:
        """The form asks for the caller's mobile, and we know the number they are calling from.

        Ten digits said or typed, then read back one by one, is the longest
        step of a call. One question does it: "this same number?".
        """
        if self._own_offered or not self.caller or reply.needs_confirm:
            return False
        if reply.state is not AgentState.FILLING or reply.current_field != OWN_MOBILE_FIELD:
            return False
        number = self.caller[-10:]
        if to_e164_digits(number) is None:
            return False
        self._own_offered = True
        said = _sentences(reply.agent_text)
        self._own_question = said[-1] if said else reply.agent_text
        self.stage = "own_number"
        offer = t("phone_own_number", self.language, digits=self._spaced(number[-4:]))
        self._say(f"{' '.join(said[:-1])} {offer}".strip())
        return True

    def _own_number_answer(self, answer: YesNo) -> None:
        self.stage = "talk"
        if answer is not YesNo.YES or not self.caller:
            self._expects_yes_no = False
            self._say(self._own_question)
            return
        reply = self.engine.run_turn(self.session_id, self.caller[-10:], None, "typed")
        if reply.needs_confirm and reply.current_field == OWN_MOBILE_FIELD:
            # The engine reads a mobile number back digit by digit and waits for a yes.
            # The caller has just said yes to this very number: that is the yes.
            reply = self.engine.run_turn(self.session_id, t("yes", self.language), None, "typed")
        self._after(reply)

    def _with_what_is_left(self, reply: Any) -> str:
        """The reply, with "three questions left" before its question, once, near the end."""
        text = reply.agent_text
        progress = getattr(reply, "progress", None)
        if self._left_said or progress is None or reply.needs_confirm or reply.state is not AgentState.FILLING:
            return text
        left = progress.required - progress.filled
        if progress.required < LEFT_SAID_ON_FORMS_OF or not 2 <= left <= LEFT_SAID_FROM:
            return text
        self._left_said = True
        said = _sentences(text)
        note = t(f"phone_left_{left}", self.language)
        return " ".join([*said[:-1], note, *said[-1:]])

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
        """How a date is typed on the keypad. Said once a call."""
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
        # That digits can be typed was said in the greeting. A date is the one
        # thing the greeting cannot cover: eight digits, in an order that has to
        # be told. It is said once, the first time a date is asked for.
        if field.type is not FieldType.DATE:
            return ""
        key = "phone_type_date"
        self._hints[key] = self._hints.get(key, 0) + 1
        return t(key, self.language) if self._hints[key] <= 1 else ""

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
        elif stage == "own_number":
            self._own_number_answer(answer)
        elif stage == "email_host" and answer is YesNo.YES:
            self._email_half(t("yes", self.language))  # key 1: it is Gmail
        elif stage in ("email_name", "email_host"):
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
        self._say(t("phone_sending", self.language), remember=False)  # the send took 15 silent seconds on a live call
        if self.over:
            return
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
        self._email_local = None
        if not self.key:
            return
        try:
            if self.form_done:
                self.engine.store.drop_channel_session(self.key)
            else:
                self.engine.store.set_channel_session(self.key, self.session_id)
        except Exception as exc:  # the store closing at shutdown must not raise into the socket
            log.info("Phone session link not updated: %s", type(exc).__name__)
