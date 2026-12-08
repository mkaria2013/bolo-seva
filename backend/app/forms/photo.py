"""A photo of a paper form -> a PDF the scanner can read.

A citizen holds a paper form and a phone. The upload path reads a PDF by its
text layer, and a photo has none. Here the photo is turned upright, shrunk,
and handed to Tesseract, which writes a PDF of the same picture with the
words it read laid invisibly over it. After that the file is an ordinary PDF:
it goes through ``sanitize`` and ``ingest`` like any other.

What comes out is weaker than a real PDF. There are no drawn cells to find, so
every box is a guess beside its label, and a word read wrongly gives a wrong
question. The upload answer says so, and the review screen is where a human
puts it right.

Nothing leaves the machine: Tesseract runs here, with no key. When it is not
installed (``available()`` is false) a photo is refused as before.

Privacy: a form can arrive half filled. Nothing read from the picture is ever
logged; sizes and counts only.
"""

from __future__ import annotations

import functools
import io
import logging
import shutil
import subprocess
import tempfile
from pathlib import Path

log = logging.getLogger(__name__)

# The languages a form here is printed in. Only those installed are used.
LANGUAGES = ("eng", "hin", "guj", "mar")
MAX_SIDE = 2400  # pixels; enough for small print, small enough to read in seconds
MAX_PIXELS = 60_000_000  # a larger picture is refused before it is decoded in full
PAGE_POINTS = 842.0  # the long side of A4: the scanner's distances are tuned to that page
OCR_TIMEOUT_S = 40.0
MAX_TILT = 8.0  # degrees; a page more crooked than this is taken again, not guessed at


class PhotoUnreadable(Exception):
    """The picture cannot be opened, or nothing could be read from it."""


@functools.lru_cache(maxsize=1)
def _languages() -> tuple[str, ...]:
    exe = shutil.which("tesseract")
    if exe is None:
        return ()
    try:
        import PIL  # noqa: F401  (comes with pdfplumber)

        listed = subprocess.run(  # noqa: S603 - a fixed program, no user text
            [exe, "--list-langs"], capture_output=True, text=True, timeout=10, check=False
        ).stdout.split()
    except Exception:
        return ()
    return tuple(code for code in LANGUAGES if code in listed)


def languages() -> tuple[str, ...]:
    """The form languages this machine can read. Empty when there is no reader."""
    return _languages()


def available() -> bool:
    """True when a photo can be read on this machine."""
    return bool(_languages())


def _row_contrast(picture: object) -> int:
    """How sharply the rows go from print to gap and back: highest when the lines of text are level."""
    from PIL import Image

    rows = picture.resize((1, picture.height), Image.Resampling.BOX).tobytes()  # type: ignore[attr-defined]
    return sum((a - b) ** 2 for a, b in zip(rows, rows[1:], strict=False))


def tilt(picture: object) -> float:
    """The angle, in degrees, that turns a slightly crooked page level. 0.0 when it already is.

    A hand-held photo is rarely straight, and two degrees are enough to break
    the lines of text apart for the reader and for the scanner after it. The
    page is tried at each half degree on a small grey copy; the angle at which
    its rows of print stand out most is the one that makes them level.
    """
    from PIL import ImageOps

    small = ImageOps.grayscale(picture)  # type: ignore[arg-type]
    small.thumbnail((600, 600))
    steps = range(-int(MAX_TILT * 2), int(MAX_TILT * 2) + 1)
    best = max(steps, key=lambda step: _row_contrast(small.rotate(step / 2, fillcolor=255)))
    return best / 2


def to_pdf(data: bytes) -> bytes:
    """The photo as a one-page PDF with a text layer. Raises ``PhotoUnreadable``."""
    languages = _languages()
    exe = shutil.which("tesseract")
    if not languages or exe is None:
        raise PhotoUnreadable("no reader")

    from PIL import Image, ImageOps

    try:
        with Image.open(io.BytesIO(data)) as opened:
            width, height = opened.size
            if width * height > MAX_PIXELS:
                raise PhotoUnreadable("too many pixels")
            # A phone stores a sideways picture with a note saying which way is up.
            picture = ImageOps.exif_transpose(opened).convert("RGB")
    except PhotoUnreadable:
        raise
    except Exception as exc:  # Pillow raises many types for a file it cannot decode (HEIC among them)
        raise PhotoUnreadable(type(exc).__name__) from exc
    picture.thumbnail((MAX_SIDE, MAX_SIDE))
    angle = tilt(picture)
    if angle:
        picture = picture.rotate(angle, expand=True, fillcolor=(255, 255, 255))
    # Tell Tesseract a resolution that makes the page about A4: the PDF's size follows from it.
    dpi = max(72, round(max(picture.size) * 72 / PAGE_POINTS))

    with tempfile.TemporaryDirectory(prefix="photo-") as folder:
        source = Path(folder) / "photo.jpg"
        picture.save(source, format="JPEG", quality=88, dpi=(dpi, dpi))
        try:
            done = subprocess.run(  # noqa: S603 - a fixed program on a file we wrote
                [exe, str(source), str(Path(folder) / "out"), "--dpi", str(dpi), "-l", "+".join(languages), "pdf"],
                capture_output=True,
                timeout=OCR_TIMEOUT_S,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise PhotoUnreadable("timeout") from exc
        result = Path(folder) / "out.pdf"
        if done.returncode != 0 or not result.exists():
            raise PhotoUnreadable(f"reader exit {done.returncode}")
        pdf = result.read_bytes()
    log.info("Photo read: %d bytes in, %dx%d pixels, %d bytes of PDF out.", len(data), *picture.size, len(pdf))
    return pdf
