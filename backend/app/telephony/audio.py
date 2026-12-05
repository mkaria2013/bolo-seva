"""Sound on a phone line: G.711 mu-law, 8 kHz, and how to get to 16 kHz PCM and back.

Python 3.13 removed ``audioop``. Adding a package for forty lines of
arithmetic is not worth a dependency, so the two things the phone channel
needs are written here with the standard library only:

* mu-law <-> 16-bit linear PCM (ITU-T G.711), by table;
* a linear resampler that keeps its place between frames. A call arrives in
  20 ms pieces; converting each piece on its own would click at every joint
  and lose or gain a sample each time.

All PCM here is 16-bit signed, little-endian, mono.
"""

from __future__ import annotations

import io
import math
import sys
import wave
from array import array

RATE = 16_000  # what speech-to-text and the engine side work in
_BIAS = 0x84
_CLIP = 32_635


# --- mu-law (G.711) -------------------------------------------------------------------


def _decode_one(code: int) -> int:
    """One mu-law byte -> one 16-bit sample, as G.711 defines it."""
    code = ~code & 0xFF
    magnitude = (((code & 0x0F) << 3) + _BIAS) << ((code >> 4) & 0x07)
    magnitude -= _BIAS
    return -magnitude if code & 0x80 else magnitude


def _encode_one(sample: int) -> int:
    """One 16-bit sample -> one mu-law byte."""
    sign = 0x80 if sample < 0 else 0
    magnitude = min(-sample if sample < 0 else sample, _CLIP) + _BIAS
    exponent, mask = 7, 0x4000
    while exponent > 0 and not magnitude & mask:
        exponent -= 1
        mask >>= 1
    mantissa = (magnitude >> (exponent + 3)) & 0x0F
    return ~(sign | (exponent << 4) | mantissa) & 0xFF


_DECODE = [_decode_one(code) for code in range(256)]
# Indexed by sample + 32768. Built once: 64 KB, and encoding becomes a lookup.
_ENCODE = bytes(_encode_one(sample) for sample in range(-32_768, 32_768))


def _samples(pcm: bytes) -> array:
    """PCM bytes as an array of samples. A stray odd byte at the end is dropped."""
    out = array("h")
    out.frombytes(pcm[: len(pcm) - (len(pcm) % 2)])
    if sys.byteorder == "big":
        out.byteswap()
    return out


def _pcm(samples: array) -> bytes:
    if sys.byteorder == "big":
        samples = array("h", samples)
        samples.byteswap()
    return samples.tobytes()


def ulaw_to_pcm16(data: bytes) -> bytes:
    """Mu-law bytes -> PCM16. One byte in, two bytes out."""
    return _pcm(array("h", [_DECODE[code] for code in data]))


def pcm16_to_ulaw(pcm: bytes) -> bytes:
    """PCM16 -> mu-law bytes. Two bytes in, one byte out."""
    return bytes(_ENCODE[sample + 32_768] for sample in _samples(pcm))


# --- resampling -----------------------------------------------------------------------


class Resampler:
    """Change the sample rate of a stream that arrives in pieces.

    Linear interpolation between neighbouring samples. The position inside the
    input is kept as a whole number of ``1/dst`` steps, so no rounding error
    builds up over a twenty-minute call, and the last sample of each piece is
    kept so the first output of the next piece is interpolated across the joint.

    Going down in rate, sound above half the new rate would fold back as noise.
    A three-tap smoothing (1-2-1) runs first in that direction; it costs one
    sample of delay and is enough for speech on a phone line.
    """

    def __init__(self, src_rate: int, dst_rate: int) -> None:
        if src_rate <= 0 or dst_rate <= 0:
            raise ValueError("A sample rate must be positive.")
        divisor = math.gcd(src_rate, dst_rate)
        self._src = src_rate // divisor
        self._dst = dst_rate // divisor
        self._position = 0  # in units of 1/dst of an input sample, from the kept sample
        self._last: int | None = None  # the last input sample of the piece before
        self._smooth = (0, 0)  # the two samples before, for the smoothing

    def _smoothed(self, samples: array) -> array:
        before2, before1 = self._smooth
        out = array("h", bytes(2 * len(samples)))
        for i, sample in enumerate(samples):
            out[i] = (before2 + 2 * before1 + sample) >> 2
            before2, before1 = before1, sample
        self._smooth = (before2, before1)
        return out

    def process(self, pcm: bytes) -> bytes:
        """The next piece of the stream, at the new rate."""
        samples = _samples(pcm)
        if not samples:
            return b""
        if self._src == self._dst:
            return _pcm(samples)
        if self._dst < self._src:
            samples = self._smoothed(samples)
        if self._last is not None:
            samples.insert(0, self._last)
        src, dst, position = self._src, self._dst, self._position
        last_index = len(samples) - 1
        out = array("h")
        while True:
            index, part = divmod(position, dst)
            if index >= last_index:
                break
            a, b = samples[index], samples[index + 1]
            out.append(a + ((b - a) * part) // dst)
            position += src
        self._position = position - last_index * dst
        self._last = samples[last_index]
        return _pcm(out)


def resample(pcm: bytes, src_rate: int, dst_rate: int) -> bytes:
    """A whole recording at once."""
    return Resampler(src_rate, dst_rate).process(pcm)


# --- loudness, WAV --------------------------------------------------------------------


def level(pcm: bytes) -> float:
    """How loud a piece is: its RMS, from 0 (silence) to 1 (full scale)."""
    samples = _samples(pcm)
    if not samples:
        return 0.0
    return math.sqrt(sum(s * s for s in samples) / len(samples)) / 32_768.0


def pcm_to_wav(pcm: bytes, rate: int = RATE) -> bytes:
    """PCM16 mono as a WAV file: what the speech-to-text providers accept."""
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(pcm[: len(pcm) - (len(pcm) % 2)])
    return out.getvalue()


def wav_to_pcm16(data: bytes, rate: int = RATE) -> bytes | None:
    """A WAV file as PCM16 mono at ``rate``. None when it is not 16-bit PCM WAV.

    A text-to-speech provider that answers with MP3 cannot be played on a
    call from here: decoding MP3 needs a library this project does not carry.
    """
    try:
        with wave.open(io.BytesIO(data), "rb") as wav:
            if wav.getsampwidth() != 2 or wav.getcomptype() != "NONE":
                return None
            channels, source_rate = wav.getnchannels(), wav.getframerate()
            frames = wav.readframes(wav.getnframes())
    except (wave.Error, EOFError, ValueError):
        return None
    if channels < 1 or source_rate <= 0:
        return None
    if channels > 1:  # keep the first channel
        samples = _samples(frames)
        frames = _pcm(array("h", samples[::channels]))
    return resample(frames, source_rate, rate)
