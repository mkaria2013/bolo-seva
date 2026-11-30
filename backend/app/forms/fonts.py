"""Font resolution for the PDF filler.

The values that go on a bank form are Latin capitals, because banks ask for
block capitals. The built-in ReportLab fonts draw those. The cover sheet also
shows Gujarati and Devanagari labels, and a built-in font cannot draw those.

This module finds a Unicode font on the system. It never fails. If it finds no
font, the caller prints the English text only and adds a note. The repository
holds no font file, because a font file is large.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFError, TTFont

log = logging.getLogger("app.forms.fonts")

# Built-in fonts. These always work. They draw Latin text only.
MONO = "Courier"
MONO_BOLD = "Courier-Bold"
SANS = "Helvetica"
SANS_BOLD = "Helvetica-Bold"

# The name we register a found Unicode font under.
INDIC = "BoloIndic"
INDIC_DEVANAGARI = "BoloDevanagari"

# Where a Noto font usually sits. The Debian package is fonts-noto-core.
_GUJARATI_CANDIDATES = (
    "/usr/share/fonts/truetype/noto/NotoSansGujarati-Regular.ttf",
    "/usr/share/fonts/truetype/noto/NotoSerifGujarati-Regular.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansGujarati-Regular.ttf",
    "/usr/share/fonts/truetype/lohit-gujarati/Lohit-Gujarati.ttf",
    "C:/Windows/Fonts/NotoSansGujarati-Regular.ttf",
    "C:/Windows/Fonts/Shruti.ttf",
    "/Library/Fonts/NotoSansGujarati-Regular.ttf",
    "/System/Library/Fonts/Supplemental/Gujarati Sangam MN.ttc",
)

_DEVANAGARI_CANDIDATES = (
    "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansDevanagari-Regular.ttf",
    "/usr/share/fonts/truetype/lohit-devanagari/Lohit-Devanagari.ttf",
    "C:/Windows/Fonts/NotoSansDevanagari-Regular.ttf",
    "C:/Windows/Fonts/mangal.ttf",
    "/Library/Fonts/NotoSansDevanagari-Regular.ttf",
)

# Unicode blocks. The cover sheet uses these to pick a font per line.
_GUJARATI_RANGE = (0x0A80, 0x0AFF)
_DEVANAGARI_RANGE = (0x0900, 0x097F)


@dataclass(frozen=True)
class FontSupport:
    """Which scripts this process can draw."""

    gujarati: bool
    devanagari: bool

    @property
    def note(self) -> str | None:
        """A line for the cover sheet when a script is missing."""
        missing = []
        if not self.gujarati:
            missing.append("Gujarati")
        if not self.devanagari:
            missing.append("Devanagari")
        if not missing:
            return None
        names = " and ".join(missing)
        return (
            f"This server has no {names} font installed, so those labels show "
            f"in English only. The values themselves are complete."
        )


_support: FontSupport | None = None


def _register(name: str, candidates: tuple[str, ...]) -> bool:
    """Register the first font that exists and loads. Return True on success."""
    for raw in candidates:
        path = Path(raw)
        if not path.is_file():
            continue
        try:
            pdfmetrics.registerFont(TTFont(name, str(path)))
        except (TTFError, OSError) as exc:  # a .ttc or a broken file
            log.info("Font %s did not load: %s", path.name, exc)
            continue
        log.info("Registered %s from %s.", name, path)
        return True
    return False


def ensure_fonts() -> FontSupport:
    """Find the Unicode fonts once. Later calls return the same answer."""
    global _support
    if _support is None:
        _support = FontSupport(
            gujarati=_register(INDIC, _GUJARATI_CANDIDATES),
            devanagari=_register(INDIC_DEVANAGARI, _DEVANAGARI_CANDIDATES),
        )
        if _support.note:
            log.info("%s", _support.note)
    return _support


def reset_for_test() -> None:
    """Forget the cached answer. Tests call this."""
    global _support
    _support = None


def script_of(text: str) -> str:
    """Return "gujarati", "devanagari" or "latin" for this text."""
    for ch in text:
        code = ord(ch)
        if _GUJARATI_RANGE[0] <= code <= _GUJARATI_RANGE[1]:
            return "gujarati"
        if _DEVANAGARI_RANGE[0] <= code <= _DEVANAGARI_RANGE[1]:
            return "devanagari"
    return "latin"


def font_for(text: str, *, bold: bool = False, mono: bool = False) -> str:
    """Pick a font that can draw this text.

    Latin text uses a built-in font. Indic text uses a registered font. If no
    Indic font exists, return the built-in font: the caller must not send
    Indic text in that case, because the glyphs come out as black boxes.
    """
    support = ensure_fonts()
    script = script_of(text)
    if script == "gujarati" and support.gujarati:
        return INDIC
    if script == "devanagari" and support.devanagari:
        return INDIC_DEVANAGARI
    if mono:
        return MONO_BOLD if bold else MONO
    return SANS_BOLD if bold else SANS


def _builtin_can_draw(ch: str) -> bool:
    """The built-in PDF fonts (Courier, Helvetica) cover Windows-1252 only."""
    try:
        ch.encode("cp1252")
        return True
    except UnicodeEncodeError:
        return False


def can_draw(text: str) -> bool:
    """True when a font exists for every character of this text.

    Gujarati and Devanagari need a registered font. Everything else must be in
    the built-in fonts' character set: Bengali, emoji or "Ā" would print as
    black boxes, so they count as not drawable and the caller refuses the value.
    """
    support = None
    for ch in text:
        code = ord(ch)
        if _GUJARATI_RANGE[0] <= code <= _GUJARATI_RANGE[1]:
            support = support or ensure_fonts()
            if not support.gujarati:
                return False
        elif _DEVANAGARI_RANGE[0] <= code <= _DEVANAGARI_RANGE[1]:
            support = support or ensure_fonts()
            if not support.devanagari:
                return False
        elif not _builtin_can_draw(ch):
            return False
    return True
