"""A form whose words are drawn, not written -> the same form with a text layer.

Some bank forms are made in a drawing program and saved with every label as
vector outlines. A person reads them without difficulty, but there is no text
in the file: ``pdfplumber`` finds two words on a page that shows two hundred.
The scanner still finds the drawn cells, because those are rectangles, but it
has no label to put against any of them. Every box stays unnamed, nothing can
be asked, and the upload is refused with "no box to fill was found".

Here each such page goes to Tesseract, which reads the words off a picture of
the page. What comes back is laid over the ORIGINAL page, not in place of it.
That order is the whole point: the original keeps its drawn cells, so a comb
box is still a comb box, and the OCR adds only the missing words. Reading the
picture alone loses the cells and turns every field into a guess beside a
label.

The page is rendered at a scale, and Tesseract is told the matching resolution,
so the page that comes back has the same size in points as the one that went
in. Distances therefore mean the same thing in both, and a box found on the
enriched copy sits where it should on the form the citizen gets back.

The enriched copy, not the form as it arrived, goes into the pack. The filler
finds each box by looking for its label in the pack's own PDF, and the form as
it arrived holds no such words. The picture the reader worked from goes under
the page it came from, so the citizen still gets the form they brought.

What comes out is weaker than a real text layer, in the way a photo is: a word
read wrongly gives a wrong question. The upload answer says so, and the review
screen is where a human puts it right.

Nothing leaves the machine: Tesseract runs here, with no key. Without it, or
without the renderer, ``available()`` is false and an upload behaves as before.

Privacy: a form can arrive half filled. Nothing read from the page is ever
logged; sizes and counts only.
"""

from __future__ import annotations

import concurrent.futures
import functools
import io
import logging
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

log = logging.getLogger(__name__)

# A page with fewer words than this carries no usable labels. A drawn form page
# still holds a stray word or two: a signature line, a footer, a page number.
MIN_WORDS = 8
RENDER_SCALE = 200 / 72  # pixels per point; enough for the small print on a bank form
MAX_PAGES = 12  # a long form is read to here, and the rest keeps its own text
WORKERS = 4  # Tesseract is a separate program, so these overlap
OCR_TIMEOUT_S = 40.0  # one page


class RasterizeFailed(Exception):
    """The pages could not be read. The caller keeps the proposal it already had."""


@functools.lru_cache(maxsize=1)
def _renderer() -> object | None:
    try:
        import pypdfium2

        return pypdfium2
    except Exception:
        return None


def available() -> bool:
    """True when a drawn page can be read on this machine."""
    from app.forms import photo

    return _renderer() is not None and photo.available()


def word_counts(source: bytes) -> list[int]:
    """How many words each page already carries, in page order."""
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(source))
        return [len((page.extract_text() or "").split()) for page in reader.pages]
    except Exception:
        return []


def drawn_pages(source: bytes) -> list[int]:
    """The 1-based pages whose labels are drawn, so there is nothing to read."""
    return [n for n, words in enumerate(word_counts(source), start=1) if words < MIN_WORDS]


def pages_to_read(pages: list[int]) -> list[int]:
    """The pages one upload may read, in order. A long form is read to the cap."""
    return sorted(set(pages))[:MAX_PAGES]


def _read_page(image: Path, out: Path, languages: tuple[str, ...]) -> bytes:
    """Tesseract on one rendered page. The result keeps the page's size in points."""
    exe = shutil.which("tesseract")
    if exe is None:
        raise RasterizeFailed("no reader")
    done = subprocess.run(  # noqa: S603 - a fixed program on a file we wrote
        [
            exe,
            str(image),
            str(out),
            "--dpi",
            str(round(72 * RENDER_SCALE)),
            "-l",
            "+".join(languages),
            "pdf",
        ],
        capture_output=True,
        timeout=OCR_TIMEOUT_S,
        check=False,
    )
    result = out.with_suffix(".pdf")
    if done.returncode != 0 or not result.exists():
        raise RasterizeFailed(f"reader exit {done.returncode}")
    return result.read_bytes()


def enrich(source: bytes, pages: list[int], deadline: float | None = None) -> bytes:
    """Return the PDF with a text layer added to the given 1-based pages.

    The original bytes come back when no page could be read in the time left.
    """
    from app.forms import photo

    renderer = _renderer()
    languages = photo.languages()
    wanted = pages_to_read(pages)
    if renderer is None or not languages or not wanted:
        return source

    started = time.monotonic()
    layers: dict[int, bytes] = {}
    with tempfile.TemporaryDirectory(prefix="drawn-") as folder:
        here = Path(folder)
        # Rendering is quick and the renderer is one object, so pages go one at a
        # time to a file. Reading them is the slow part, and that runs together.
        shots: dict[int, Path] = {}
        document = renderer.PdfDocument(source)  # type: ignore[attr-defined]
        try:
            for number in wanted:
                if deadline is not None and time.monotonic() > deadline:
                    break
                if not 1 <= number <= len(document):
                    continue  # a page that is not there is not an error here
                shot = here / f"p{number}.png"
                document[number - 1].render(scale=RENDER_SCALE).to_pil().save(shot)
                shots[number] = shot
        finally:
            document.close()

        if not shots:
            return source
        with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as pool:
            running = {
                pool.submit(_read_page, shot, here / f"o{number}", languages): number
                for number, shot in shots.items()
            }
            for done in concurrent.futures.as_completed(running):
                number = running[done]
                try:
                    layers[number] = done.result()
                except Exception as exc:  # one unreadable page must not lose the rest
                    log.info("Page %d could not be read (%s).", number, type(exc).__name__)

    if not layers:
        return source
    return _merge(source, layers, started)


def _words_only(layer: bytes) -> object:
    """The reader's page with the picture taken out, leaving the words it read.

    Tesseract returns the picture it worked from with the words laid invisibly
    over it. Only the words are wanted: the page they belong to is already in
    the form. Dropping the picture keeps the file near the size it arrived at
    (a 4 MB form stays about 5 MB instead of reaching 15 MB).
    """
    from pypdf import PdfReader, PdfWriter

    writer = PdfWriter(clone_from=io.BytesIO(layer))
    writer.remove_images()
    out = io.BytesIO()
    writer.write(out)
    return PdfReader(io.BytesIO(out.getvalue())).pages[0]


def _merge(source: bytes, layers: dict[int, bytes], started: float) -> bytes:
    """Lay each text layer under its own page, keeping everything the page already had."""
    from pypdf import PdfWriter

    try:
        writer = PdfWriter(clone_from=io.BytesIO(source))
        for number, layer in layers.items():
            page = _words_only(layer)
            # Under, not over: the words sit beneath the drawing they came from,
            # so the citizen still gets the form they brought.
            writer.pages[number - 1].merge_page(page, over=False)
        out = io.BytesIO()
        writer.write(out)
    except Exception as exc:
        raise RasterizeFailed(type(exc).__name__) from exc
    data = out.getvalue()
    log.info(
        "Drawn pages read: %d page(s) in %.1f s, %d bytes in, %d bytes out.",
        len(layers),
        time.monotonic() - started,
        len(source),
        len(data),
    )
    return data
