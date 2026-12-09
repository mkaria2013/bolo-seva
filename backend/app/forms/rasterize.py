"""A form whose words cannot be read -> the same form with a text layer.

A page arrives unreadable in one of two ways, and both end here.

Some bank forms are made in a drawing program and saved with every label as
vector outlines. A person reads them without difficulty, but there is no text
in the file: ``pdfplumber`` finds two words on a page that shows two hundred.
The scanner still finds the drawn cells, because those are rectangles, but it
has no label to put against any of them. Every box stays unnamed, nothing can
be asked, and the upload is refused with "no box to fill was found".

A Gujarati or Hindi form fails the other way, and worse, because it looks like
it worked. Many state and municipal forms are typed in a pre-Unicode font, and
the file carries no honest table from its glyphs to the letters they stand for.
Every word comes out with its conjuncts and some of its vowel signs replaced by
whatever character the glyph happens to sit at: an Ahmedabad affidavit reads
back as "Ɇું સહ કરનાર" where it says "હું સહી કરનાર". A word count cannot catch
this, because the count is right; only the letters are wrong. The labels are
then nonsense, and the agent reads that nonsense out to the citizen.

The same font does it in a second, nastier way. Where the mapping is missing
altogether, every glyph lands in the ASCII range and not one Indic character
survives: an Ahmedabad right-to-information page reads back as
"Bttrn<e(bu¤JJtlt) yr^fth" where it says "માહિતી(મેળવવાના) અધિકાર". Nothing
there is foreign, so a page like that looks like an ordinary English form.

So a page's own text is not trusted merely for existing. ``garbled_pages``
weighs it twice. Where enough of the script survived, it measures how much of
what claims to be Indic is spelled with characters from outside it: the
affidavit above scores 11%, and twelve pages of real Gujarati and Hindi in the
forms this app already carries score 0.0%. Where no script survived, it asks
instead whether the Latin on the page is a language at all, by how many of its
words are ordinary English: the thirty-four English pages of those same forms
score 34% and upward, and the legacy-font pages of two Ahmedabad forms score
under 1%. Either way the page is read again.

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

A garbled page is the one case where the page's own words have to go. Leaving
them would give the scanner both readings of every label, the wrong one beside
the right one, which is worse than either alone. Only the words go: the drawn
cells and rules stay, and the reader's picture of the page goes underneath to
put the printing back. Such a page therefore looks like a scan of itself and
costs what a scan costs, which is why ``MAX_PAGES`` stands where it does.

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
import unicodedata
from pathlib import Path

log = logging.getLogger(__name__)

# A page with fewer words than this carries no usable labels. A drawn form page
# still holds a stray word or two: a signature line, a footer, a page number.
MIN_WORDS = 8
# The scripts the forms here are printed in besides Latin. A page in one of
# these can carry a text layer that is present and wrong (see the module note).
INDIC_BLOCKS = ((0x0900, 0x097F), (0x0A80, 0x0AFF))  # Devanagari, Gujarati
# Letters and the marks that hang off them: the characters that spell a word.
# A symbol is not one. A rupee sign, a degree sign or a dash is at home on an
# Indic page and says nothing about whether the page was mapped properly, so
# counting those would call a sound form garbled.
_SPELLING = frozenset({"Lu", "Ll", "Lt", "Lm", "Lo", "Mn", "Mc", "Me"})
# A page needs this much Indic script before its spelling is judged at all. One
# stray letter in a heading is not evidence, and a Latin form is not our business.
MIN_INDIC_CHARS = 40
# Of the characters spelling the Indic words, the share that may come from
# outside the script before the page is read again. A properly mapped form
# measures 0.0% and a font-mangled one 11%, so anything in between will do;
# this sits near the bottom of that gap, where a stray foreign name is still
# too small to matter.
MAX_FOREIGN_SHARE = 0.03
# The other half of the same problem. Some legacy fonts put every Gujarati glyph
# inside the ASCII range, so the page comes back with no Indic character at all
# to measure: an Ahmedabad right-to-information page reads `Bttrn<e(bu¤JJtlt)
# yr^fth` where it says `માહિતી(મેળવવાના) અધિકાર`. Nothing about those letters
# is foreign, so the share above sees a clean page. What gives it away is that
# the words are not words: a page of real English is full of the short ones
# below, and a page of mangled Gujarati has almost none.
#
# These are the commonest words of English plus the ones a form is made of. The
# list only has to be long enough to separate two populations that sit far
# apart; it is not a dictionary and does not try to be.
_ENGLISH_WORDS = frozenset(
    """the of and to in for a is are be as or by with on at from this that
    shall will not no any all such other form name address date number details
    application applicant department office corporation municipal city zone
    information act rule section sub clause page total yes year said per bank
    account branch customer please signature declaration i we my our you your
    if may must been has have was were it its their his her he she them who
    whom which when where how what than then also only but so because about
    above below under over between during before after against each both few
    more most some same such nor too very can""".split()
)
# A page needs this many Latin words before it is judged as English at all.
# Below that it is a caption or a stub, and a stub proves nothing either way.
MIN_LATIN_WORDS = 40
# The share of a page's Latin words that must be ordinary English for the page
# to be believed. Measured over the forms this app carries: the 34 English pages
# of its seven packs score between 34% and 72%, and the legacy-font pages of two
# Ahmedabad forms score between 0.0% and 0.8%. At 10% the nearest real English
# page is still more than three times clear of the line.
MIN_ENGLISH_SHARE = 0.10
# Tesseract takes a list of languages and decides, word by word, which of them a
# glyph came from. Given Gujarati and Devanagari together it sometimes decides
# wrongly, and because the two scripts share a layout the mistake looks like
# ordinary text: an affidavit comes back saying `श्री/श्रीमती` where the paper
# says `શ્રી/શ્રીમતી`, and `छे` where it says `છે`. Nothing downstream can tell.
#
# Reading a page in one script instead removes those words outright. Measured on
# four pages of three Ahmedabad forms: 49, 20, 20 and 0 stray Devanagari
# characters became 0, and mean confidence moved by less than a point. English
# comes along every time, because these forms are printed in two languages.
SCRIPT_LANGUAGES = {"gujarati": ("guj",), "devanagari": ("hin", "mar")}
# When the page's own text cannot say which script it is in, Tesseract is asked.
# Reading a page in the wrong script costs it dearly in confidence -- 55 to 63
# against 88 to 93 for the right one, over those same pages -- so one trial page
# read each way settles it for the whole form. Below this gap the trial is called
# inconclusive and the page is read in every language, as it was before.
MIN_SCRIPT_CONFIDENCE_GAP = 10.0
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


def page_texts(source: bytes) -> list[str]:
    """What each page's own text layer says, in page order. Empty when it cannot be read."""
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(source))
        return [page.extract_text() or "" for page in reader.pages]
    except Exception:
        return []


def word_counts(source: bytes) -> list[int]:
    """How many words each page already carries, in page order."""
    return [len(text.split()) for text in page_texts(source)]


def foreign_share(text: str) -> float:
    """How much of this text's Indic spelling is not Indic: 0.0 when all of it is.

    A page typed in a pre-Unicode font comes back as its own script with holes
    in it, each hole filled by a character from wherever that glyph happened to
    live: Latin Extended, Cyrillic, a bare combining accent, a C1 control. Those
    are counted against the Indic letters they are standing in for. ASCII is not
    counted either way, because a form in two languages is perfectly normal and
    its English half proves nothing about its Gujarati half.
    """
    indic = foreign = 0
    for ch in text:
        code = ord(ch)
        if any(low <= code <= high for low, high in INDIC_BLOCKS):
            indic += 1
        elif code < 0x80:
            continue  # the Latin half of a bilingual form, and all punctuation
        elif 0x80 <= code <= 0x9F or unicodedata.category(ch) in _SPELLING:
            # A C1 control is never text anywhere, so it counts whatever its category.
            foreign += 1
    total = indic + foreign
    return foreign / total if total else 0.0


def _indic_chars(text: str) -> int:
    """How many characters of this text belong to a script we expect to see."""
    return sum(1 for ch in text if any(low <= ord(ch) <= high for low, high in INDIC_BLOCKS))


def english_share(text: str) -> float | None:
    """How much of this text's Latin is ordinary English, or ``None`` if too short.

    ``None`` means the page gave too few Latin words to judge, which is not the
    same answer as 0.0: a page of three captions is not evidence of anything.
    """
    words = [word.strip(".,:;()[]/-*_'\"‘’“”").lower() for word in text.split()]
    words = [word for word in words if word.isalpha() and len(word) > 1]
    if len(words) < MIN_LATIN_WORDS:
        return None
    return sum(word in _ENGLISH_WORDS for word in words) / len(words)


def is_drawn(text: str) -> bool:
    """True when this page's labels are drawn, so there is nothing to read."""
    return len(text.split()) < MIN_WORDS


def is_garbled(text: str) -> bool:
    """True when this page's words are there but not to be believed.

    A page with words enough to pass ``is_drawn`` can still be unreadable, in
    either of the two ways a legacy font breaks it. Where enough of the script
    survived, the giveaway is the foreign letters standing in for the glyphs
    that did not. Where none of it survived, the page looks like plain Latin,
    and the giveaway is that its Latin is not a language.
    """
    if is_drawn(text):
        return False  # a drawn page; it is read for the other reason
    if _indic_chars(text) >= MIN_INDIC_CHARS:
        return foreign_share(text) >= MAX_FOREIGN_SHARE
    share = english_share(text)
    return share is not None and share < MIN_ENGLISH_SHARE


def drawn_pages(source: bytes) -> list[int]:
    """The 1-based pages whose labels are drawn, so there is nothing to read."""
    return [n for n, text in enumerate(page_texts(source), start=1) if is_drawn(text)]


def garbled_pages(source: bytes) -> list[int]:
    """The 1-based pages whose words are there but cannot be trusted."""
    return [n for n, text in enumerate(page_texts(source), start=1) if is_garbled(text)]


def unreadable_pages(source: bytes) -> tuple[list[int], list[int]]:
    """The drawn pages and the garbled ones, 1-based, from a single reading.

    The two lists never overlap, and either may be empty. Reading the pages
    costs about a second on a long form, so the caller gets both at once.
    """
    drawn, garbled = [], []
    for number, text in enumerate(page_texts(source), start=1):
        if is_drawn(text):
            drawn.append(number)
        elif is_garbled(text):
            garbled.append(number)
    return drawn, garbled


def pages_to_read(pages: list[int]) -> list[int]:
    """The pages one upload may read, in order. A long form is read to the cap."""
    return sorted(set(pages))[:MAX_PAGES]


def script_of(text: str) -> str | None:
    """Which Indic script this page is printed in, by its own text, or ``None``.

    ``None`` is the honest answer for a page whose glyphs all landed in the
    ASCII range: such a page says nothing about its own script, and guessing
    from nothing is how the wrong one gets picked.
    """
    counts = {name: 0 for name in SCRIPT_LANGUAGES}
    for ch in text:
        code = ord(ch)
        if 0x0900 <= code <= 0x097F:
            counts["devanagari"] += 1
        elif 0x0A80 <= code <= 0x0AFF:
            counts["gujarati"] += 1
    best = max(counts, key=lambda name: counts[name])
    return best if counts[best] >= MIN_INDIC_CHARS else None


def languages_for(script: str | None, available: tuple[str, ...]) -> tuple[str, ...]:
    """The languages to read a page of this script in. Everything, when unknown.

    Narrowing is only worth doing when this machine has the script the page is
    in. Where it does not, the page is offered everything installed: there is
    nothing to be gained by taking the other Indic language away too, and
    leaving English alone would read a Gujarati page as English.
    """
    if script is None:
        return available
    own = tuple(code for code in available if code in SCRIPT_LANGUAGES[script])
    if not own:
        return available
    return tuple(code for code in available if code in {*own, "eng"})


def _mean_confidence(image: Path, languages: tuple[str, ...]) -> float:
    """How sure Tesseract is of the words it read, 0 when it read none.

    This is the trial pass, so it asks for a table of words rather than a PDF.
    """
    exe = shutil.which("tesseract")
    if exe is None:
        return 0.0
    try:
        done = subprocess.run(  # noqa: S603 - a fixed program on a file we wrote
            [exe, str(image), "stdout", "--dpi", str(round(72 * RENDER_SCALE)),
             "-l", "+".join(languages), "tsv"],
            capture_output=True, text=True, timeout=OCR_TIMEOUT_S, check=False,
        )  # fmt: skip
    except subprocess.TimeoutExpired:
        return 0.0
    scores = []
    for line in done.stdout.splitlines()[1:]:  # the first line names the columns
        fields = line.split("\t")
        if len(fields) >= 12 and fields[11].strip():
            try:
                scores.append(float(fields[10]))
            except ValueError:
                continue
    return sum(scores) / len(scores) if scores else 0.0


def trial_script(image: Path, available: tuple[str, ...]) -> str | None:
    """Read one page each way and return the script it reads best in.

    ``None`` when the scripts come out too close to call, or when only one is
    installed and there is nothing to choose between.
    """
    candidates = {
        name: languages_for(name, available)
        for name, codes in SCRIPT_LANGUAGES.items()
        if any(code in available for code in codes)
    }
    if len(candidates) < 2:
        return None
    scored = sorted(
        ((_mean_confidence(image, langs), name) for name, langs in candidates.items()),
        reverse=True,
    )
    (best, name), (second, _) = scored[0], scored[1]
    return name if best - second >= MIN_SCRIPT_CONFIDENCE_GAP else None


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


def enrich(
    source: bytes,
    pages: list[int],
    deadline: float | None = None,
    drop_text: tuple[int, ...] = (),
) -> bytes:
    """Return the PDF with a text layer added to the given 1-based pages.

    ``drop_text`` names the pages, among those, whose own words are wrong and
    must give way to the reading instead of standing beside it. Those pages keep
    their drawn cells and get the reader's picture of the page underneath, so
    the printing a citizen sees is still there.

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

        # Which script each page is in, so that none is read in two Indic
        # scripts at once. Most pages say so themselves, in whatever survived
        # of their own text. For the pages that cannot, one of them is read
        # both ways and the answer stands for all of them: legacy pages of one
        # form are in one language, and a trial for each would cost as much as
        # the reading itself.
        texts = page_texts(source)
        scripts = {n: script_of(texts[n - 1]) if n <= len(texts) else None for n in shots}
        # A page that cannot name its own script borrows the answer: from a page
        # of this form that could, or failing that from the trial, which is run
        # on one of the pages that could not and only when there is one.
        unknown = [n for n, script in scripts.items() if script is None]
        known = [script for script in scripts.values() if script is not None]
        fallback = None
        if unknown:
            fallback = known[0] if known else trial_script(shots[unknown[0]], languages)
            if fallback is not None:
                log.info("%d page(s) that do not name their script are read as %s.", len(unknown), fallback)

        with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as pool:
            running = {
                pool.submit(
                    _read_page,
                    shot,
                    here / f"o{number}",
                    languages_for(scripts[number] or fallback, languages),
                ): number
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
    return _merge(source, layers, started, drop_text=frozenset(drop_text))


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


def _reader_page(layer: bytes) -> object:
    """The reader's page whole: the picture it worked from, with its words over it."""
    from pypdf import PdfReader

    return PdfReader(io.BytesIO(layer)).pages[0]


def _merge(
    source: bytes,
    layers: dict[int, bytes],
    started: float,
    drop_text: frozenset[int] = frozenset(),
) -> bytes:
    """Lay each text layer under its own page, keeping everything the page already had."""
    from pypdf import PdfWriter

    try:
        writer = PdfWriter(clone_from=io.BytesIO(source))
        bare = None
        if drop_text:
            # The same form with every text operator gone. Only the pages named
            # take their content from it, so a sound page keeps its own words.
            bare = PdfWriter(clone_from=io.BytesIO(source))
            bare.remove_text()
        for number, layer in layers.items():
            target = writer.pages[number - 1]
            if bare is not None and number in drop_text:
                # Out go the wrong words, and with them the printing a person
                # reads, so the reader's picture comes in whole to put it back.
                target.replace_contents(bare.pages[number - 1].get_contents())
                page = _reader_page(layer)
            else:
                page = _words_only(layer)
            # Under, not over: the words sit beneath the drawing they came from,
            # so the citizen still gets the form they brought.
            target.merge_page(page, over=False)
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
