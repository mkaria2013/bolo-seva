"""A Gujarati form whose words are there and wrong.

Many state and municipal forms are typed in a pre-Unicode font. The file then
carries no honest table from its glyphs to the letters they stand for, and the
words come back with their conjuncts and some of their vowel signs replaced by
whatever character each glyph happens to sit at. A word count cannot catch it:
the count is right and only the letters are wrong, so the scanner takes the
nonsense for labels and the agent reads the nonsense out.

``app.forms.rasterize`` measures how much of what claims to be Indic script is
spelled with characters from outside it, and reads such a page again off a
picture. Those pages are the one case where the page's own words are dropped,
because keeping them would give the scanner both readings of every label.

The numbers the threshold sits between were measured on real files: an
Ahmedabad affidavit (sogandnama and bahendhari) scores 10.8% and 12.0%, and
the twelve pages of genuine Gujarati and Hindi in this app's own form packs
score 0.0%. The fixtures here stand in for those, so the suite needs no
government PDF and no Tesseract.
"""

from __future__ import annotations

import io
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from app.api import upload_form
from app.forms import photo, rasterize

# The repository's own Gujarati font, so these tests do not depend on what the
# machine happens to have installed.
FONT = Path(__file__).resolve().parents[2] / "docs" / "fonts" / "Lohit-Gujarati.ttf"

# What an Ahmedabad housing affidavit asks for.
LABELS = (
    "અરજદારનું નામ",
    "પિતાનું નામ",
    "રહેવાસી સરનામું",
    "તાલુકો અને જિલ્લો",
    "જન્મ તારીખ",
    "મોબાઈલ નંબર",
    "આવકનું પ્રમાણપત્ર",
    "સોગંદનામું સહી કરનાર",
)


# --- builders ---------------------------------------------------------------


def _gujarati_pdf(*, mangled: bool, pages: int = 1) -> bytes:
    """A Gujarati form, either properly mapped or font-mangled.

    The mangled one puts Latin letters among the Gujarati ones, in the places
    where a pre-Unicode file loses its conjuncts. Those stand in for the Latin
    Extended and Cyrillic characters a real one comes back with: the measure
    does not care which foreign letters they are, and these are ones that a
    built-in font can draw on any machine.
    """
    pdfmetrics.registerFont(TTFont("TestGujarati", str(FONT)))
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(595, 842))
    for _ in range(pages):
        for row, label in enumerate(LABELS * 3):
            top = 780 - row * 30
            c.setFont("TestGujarati", 12)
            c.drawString(50, top, label)
            if mangled:
                c.setFont("Helvetica", 12)
                c.drawString(200, top, "ñéØþ")
            c.line(300, top - 2, 540, top - 2)
        c.showPage()
    c.save()
    return buf.getvalue()


def _english_layer() -> bytes:
    """Stands in for what the reader returns: the same page, in words it can read."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(595, 842))
    for row, label in enumerate(["Applicant Name", "Father Name", "Address", "Taluka", "Mobile Number"]):
        top = 780 - row * 60
        c.drawString(50, top, label)
        c.line(300, top - 2, 540, top - 2)
    c.save()
    return buf.getvalue()


@pytest.fixture
def api(client: TestClient) -> Iterator[TestClient]:
    """The app with no upload limit in the way of the tests."""
    client.app.state.upload_guard = upload_form.RateGuard(per_minute=10_000)
    yield client


def _upload(api: TestClient, data: bytes):
    return api.post("/api/forms/upload", files={"file": ("form.pdf", data, "application/pdf")})


# --- the measure ------------------------------------------------------------


def test_properly_mapped_gujarati_is_all_its_own_script() -> None:
    assert rasterize.foreign_share("અરજદારનું નામ") == 0.0


def test_a_form_in_two_languages_is_judged_on_its_gujarati_only() -> None:
    """An English half is normal and says nothing about the Gujarati half."""
    assert rasterize.foreign_share("Applicant Name / અરજદારનું નામ") == 0.0


def test_the_symbols_on_a_sound_form_are_not_held_against_it() -> None:
    """A rupee sign, a degree sign and a dash are at home on an Indic page."""
    assert rasterize.foreign_share("વાર્ષિક આવક ₹ 1,20,000 — ઉંમર 45° વર્ષ") == 0.0


def test_a_font_mangled_page_shows_its_foreign_letters() -> None:
    mangled = "Ɇું સહ કરનાર ̒ી/̒ીમતી"
    assert rasterize.foreign_share(mangled) > rasterize.MAX_FOREIGN_SHARE


def test_a_c1_control_is_never_text_whatever_its_category() -> None:
    """These arrive from a mangled file and belong to no script at all."""
    assert rasterize.foreign_share("\u008e\u0087" + "અરજદાર") > 0.0


def test_text_with_no_indic_script_at_all_has_nothing_foreign_to_measure() -> None:
    """``foreign_share`` is the wrong instrument here; ``english_share`` is the right one."""
    assert rasterize.foreign_share("Applicant Name") == 0.0
    assert rasterize.foreign_share("") == 0.0


# --- the other measure: Latin that is not a language ------------------------
#
# The worse half of the same problem. Some legacy fonts put every Gujarati glyph
# inside the ASCII range, so the page comes back with no Indic character left to
# measure and looks, to the measure above, like a clean English page.

# Words from an Ahmedabad right-to-information page, as the file gives them: it
# says `અમદાવાદ મ્યુનિસિપલ કોર્પોરેશન ... સંગઠનની વિગતો, કાર્યો અને ફરજો`. Kept to the
# tokens that are letters throughout, which are the ones the measure weighs.
LEGACY_LINE = (
    "ybœtJtœ Bgwrlrmtj ftuvtuohtul mkdXlle rJdtu ftgtuo ylu Vhstu btrne "
    "ykdule ltb yl mhltbw fjb nuX le rJdJth yr rlgb"
)

ENGLISH_LINE = (
    "Application form for the allotment of a house under this scheme. The applicant "
    "shall declare the name and address of each member of the family, and the total "
    "annual income from all sources for the year said above. If any of these details "
    "is found to be false then the corporation may cancel it."
)


def test_a_page_of_real_english_is_believed() -> None:
    share = rasterize.english_share(ENGLISH_LINE)
    assert share is not None and share >= rasterize.MIN_ENGLISH_SHARE


def test_a_page_of_legacy_font_gujarati_is_not() -> None:
    """Nothing in these letters is foreign; what gives it away is that they are not words."""
    text = (LEGACY_LINE + " ") * 3
    # The first measure cannot even apply: there is no script left on the page to weigh.
    assert rasterize._indic_chars(text) < rasterize.MIN_INDIC_CHARS
    share = rasterize.english_share(text)
    assert share is not None and share < rasterize.MIN_ENGLISH_SHARE  # the second one is not
    assert rasterize.is_garbled(text) is True


def test_too_few_latin_words_is_not_an_answer_either_way() -> None:
    """A page of three captions proves nothing, so it is left alone rather than guessed at."""
    assert rasterize.english_share("Name Address Date") is None
    assert rasterize.english_share(LEGACY_LINE) is None  # one line is still too few
    assert rasterize.is_garbled("Name Address Date of birth Branch Mobile") is False


def test_a_plain_english_form_page_is_never_read_again() -> None:
    assert rasterize.is_garbled(ENGLISH_LINE) is False


def test_an_english_page_keeps_its_words_whatever_the_punctuation() -> None:
    """Stripping quotes and brackets must not turn real words into unknown ones."""
    noisy = ENGLISH_LINE.replace("the", '"the"').replace("and", "(and)")
    share = rasterize.english_share(noisy)
    assert share is not None and share >= rasterize.MIN_ENGLISH_SHARE


# --- which pages get read ---------------------------------------------------


def test_a_sound_gujarati_form_is_left_alone() -> None:
    sound = _gujarati_pdf(mangled=False)
    assert rasterize.garbled_pages(sound) == []
    assert rasterize.unreadable_pages(sound) == ([], [])


def test_a_font_mangled_gujarati_form_is_read_again() -> None:
    mangled = _gujarati_pdf(mangled=True)
    assert rasterize.garbled_pages(mangled) == [1]
    assert rasterize.unreadable_pages(mangled) == ([], [1])


def test_every_mangled_page_is_listed() -> None:
    assert rasterize.garbled_pages(_gujarati_pdf(mangled=True, pages=3)) == [1, 2, 3]


def test_a_page_counts_as_drawn_or_garbled_but_never_as_both() -> None:
    """A page with no words is read for the other reason, and only once."""
    drawn, garbled = rasterize.unreadable_pages(_gujarati_pdf(mangled=True, pages=2))
    assert not set(drawn) & set(garbled)


def test_a_heading_in_gujarati_is_not_enough_to_judge_a_page_by(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One stray word is not evidence, however it is spelled."""
    short = "અરજદાર ñéØþ " + "Applicant name and address of the branch " * 4
    monkeypatch.setattr(rasterize, "page_texts", lambda _: [short])
    assert rasterize.foreign_share(short) > rasterize.MAX_FOREIGN_SHARE  # the share is high
    assert rasterize.garbled_pages(b"") == []  # and the page is still left alone


def test_damaged_bytes_give_no_pages_instead_of_raising() -> None:
    assert rasterize.garbled_pages(b"not a pdf at all") == []
    assert rasterize.unreadable_pages(b"not a pdf at all") == ([], [])


def _latin_pdf(lines: str, pages: int = 1) -> bytes:
    """A page of Latin text only: built-in fonts, so it needs nothing installed."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(595, 842))
    for _ in range(pages):
        c.setFont("Helvetica", 11)
        for row in range(14):
            c.drawString(40, 780 - row * 30, lines[:95])
            lines = lines[95:] + lines[:95]
        c.showPage()
    c.save()
    return buf.getvalue()


def test_a_legacy_font_page_with_no_indic_left_is_still_read_again() -> None:
    """The page the first measure could not see. This is the AMC right-to-information case."""
    legacy = _latin_pdf((LEGACY_LINE + " ") * 12)
    assert rasterize.garbled_pages(legacy) == [1]
    assert rasterize.unreadable_pages(legacy) == ([], [1])


def test_a_plain_english_form_is_left_alone() -> None:
    """The guard that matters: a real English bank form must never be re-read."""
    english = _latin_pdf((ENGLISH_LINE + " ") * 6)
    assert rasterize.garbled_pages(english) == []
    assert rasterize.unreadable_pages(english) == ([], [])


def test_a_legacy_page_loses_its_words_like_any_other_garbled_page() -> None:
    """It is unreadable for a different reason, but the remedy is the same one."""
    legacy = _latin_pdf((LEGACY_LINE + " ") * 12)
    merged = rasterize._merge(legacy, {1: _english_layer()}, 0.0, drop_text=frozenset({1}))

    after = rasterize.page_texts(merged)[0]
    assert "Applicant Name" in after
    assert "Bgwrlrmtj" not in after


# --- dropping the words that were wrong -------------------------------------


def test_the_reading_replaces_the_mangled_words_instead_of_joining_them() -> None:
    """Both readings of a label would be worse than either. Only one may stay."""
    source = _gujarati_pdf(mangled=True)
    merged = rasterize._merge(source, {1: _english_layer()}, 0.0, drop_text=frozenset({1}))

    after = rasterize.page_texts(merged)[0]
    assert "Applicant Name" in after  # the reading is there
    assert "અરજદારનું" not in after  # and the file's own words are not
    assert rasterize.foreign_share(after) == 0.0


def test_a_page_that_was_only_drawn_keeps_what_it_had() -> None:
    """Without ``drop_text`` the words are added, not swapped in."""
    source = _gujarati_pdf(mangled=True)
    merged = rasterize._merge(source, {1: _english_layer()}, 0.0)

    after = rasterize.page_texts(merged)[0]
    assert "Applicant Name" in after
    assert "અરજદારનું" in after


def test_the_page_keeps_its_size_when_its_words_are_replaced() -> None:
    """The boxes are placed against the page, so it must not move or grow."""
    from pypdf import PdfReader

    source = _gujarati_pdf(mangled=True, pages=2)
    merged = rasterize._merge(source, {1: _english_layer()}, 0.0, drop_text=frozenset({1}))

    before, after = PdfReader(io.BytesIO(source)), PdfReader(io.BytesIO(merged))
    assert len(after.pages) == len(before.pages)
    assert round(float(after.pages[0].mediabox.width)) == round(float(before.pages[0].mediabox.width))
    assert round(float(after.pages[0].mediabox.height)) == round(float(before.pages[0].mediabox.height))
    # The page that was sound keeps its own text: only the page named loses it.
    assert "અરજદારનું" in (after.pages[1].extract_text() or "")


# --- the upload path --------------------------------------------------------


def test_a_mangled_form_is_read_and_the_citizen_is_told(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The warning says the file's own words were replaced, not merely added to."""
    monkeypatch.setattr(rasterize, "available", lambda: True)
    monkeypatch.setattr(rasterize, "unreadable_pages", lambda _: ([], [1]))
    monkeypatch.setattr(
        rasterize, "enrich", lambda source, pages, deadline=None, drop_text=(): _english_layer()
    )

    r = _upload(api, _gujarati_pdf(mangled=True))
    assert r.status_code == 200
    body = r.json()
    assert body["fields_to_ask"] > 0
    assert upload_form.GARBLED_WARNING in body["warnings"]
    assert upload_form.DRAWN_WARNING not in body["warnings"]


def test_the_garbled_pages_are_the_ones_whose_words_are_dropped(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A drawn page keeps its own words; a mangled page must not."""
    seen: dict[str, object] = {}

    def watch(source: bytes, pages: list[int], deadline: float | None = None, drop_text: tuple[int, ...] = ()):
        seen["pages"], seen["drop_text"] = list(pages), tuple(drop_text)
        return _english_layer()

    monkeypatch.setattr(rasterize, "available", lambda: True)
    monkeypatch.setattr(rasterize, "unreadable_pages", lambda _: ([2], [1, 3]))
    monkeypatch.setattr(rasterize, "enrich", watch)

    assert _upload(api, _gujarati_pdf(mangled=True)).status_code == 200
    assert seen["drop_text"] == (1, 3)
    assert sorted(seen["pages"]) == [1, 2, 3]  # every unreadable page is read


def test_a_form_with_both_kinds_of_page_reports_the_stronger_warning(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(rasterize, "available", lambda: True)
    monkeypatch.setattr(rasterize, "unreadable_pages", lambda _: ([2], [1]))
    monkeypatch.setattr(
        rasterize, "enrich", lambda source, pages, deadline=None, drop_text=(): _english_layer()
    )

    body = _upload(api, _gujarati_pdf(mangled=True)).json()
    assert upload_form.GARBLED_WARNING in body["warnings"]


def test_a_sound_gujarati_form_is_never_read_again(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Reading costs seconds. A form whose own words are sound must not pay it."""
    called = False

    def watch(source: bytes, pages: list[int], deadline: float | None = None, drop_text: tuple[int, ...] = ()):
        nonlocal called
        called = True
        return source

    monkeypatch.setattr(rasterize, "available", lambda: True)
    monkeypatch.setattr(rasterize, "enrich", watch)

    assert _upload(api, _gujarati_pdf(mangled=False)).status_code == 200
    assert called is False


def test_a_reader_that_fails_leaves_the_form_as_it_came(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A mangled form read badly is no worse off than before: no 500, no lost upload."""

    def boom(source: bytes, pages: list[int], deadline: float | None = None, drop_text: tuple[int, ...] = ()):
        raise rasterize.RasterizeFailed("no")

    monkeypatch.setattr(rasterize, "available", lambda: True)
    monkeypatch.setattr(rasterize, "unreadable_pages", lambda _: ([], [1]))
    monkeypatch.setattr(rasterize, "enrich", boom)

    r = _upload(api, _gujarati_pdf(mangled=True))
    assert r.status_code == 200
    assert upload_form.GARBLED_WARNING not in r.json()["warnings"]


def test_without_a_reader_a_mangled_form_goes_through_as_it_always_did(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No Tesseract: the form is scanned as it came, with no warning claimed."""
    monkeypatch.setattr(rasterize, "available", lambda: False)

    r = _upload(api, _gujarati_pdf(mangled=True))
    assert r.status_code == 200
    assert upload_form.GARBLED_WARNING not in r.json()["warnings"]


# --- which script a page is read in -----------------------------------------
#
# Tesseract decides per word which of the languages it was given a glyph came
# from, and Gujarati and Devanagari share a layout, so a wrong decision reads
# as ordinary text. A page is therefore read in one Indic script, not two.

ALL_LANGUAGES = ("eng", "hin", "guj", "mar")


def test_a_gujarati_page_names_its_own_script() -> None:
    assert rasterize.script_of(" ".join(LABELS)) == "gujarati"


def test_a_devanagari_page_names_its_own_script() -> None:
    hindi = "आवेदन पत्र आवेदक का नाम और पता तथा परिवार के सदस्यों की वार्षिक आय का विवरण"
    assert rasterize.script_of(hindi) == "devanagari"


def test_a_legacy_font_page_names_no_script_rather_than_the_wrong_one() -> None:
    """Its glyphs all landed in ASCII, so the page says nothing. Guessing is how this breaks."""
    assert rasterize.script_of((LEGACY_LINE + " ") * 3) is None


def test_a_page_with_one_indic_word_names_no_script() -> None:
    assert rasterize.script_of("Applicant name અરજદાર") is None


def test_a_mostly_gujarati_page_with_a_hindi_line_is_read_as_gujarati() -> None:
    mixed = " ".join(LABELS) * 3 + " आवेदन पत्र"
    assert rasterize.script_of(mixed) == "gujarati"


def test_a_gujarati_page_is_read_in_gujarati_and_english_only() -> None:
    """Hindi and Marathi are what bleed in, so they are not offered."""
    assert rasterize.languages_for("gujarati", ALL_LANGUAGES) == ("eng", "guj")


def test_a_devanagari_page_keeps_both_languages_of_its_own_script() -> None:
    """Hindi and Marathi share a script, so choosing between them is not ours to do."""
    assert rasterize.languages_for("devanagari", ALL_LANGUAGES) == ("eng", "hin", "mar")


def test_a_page_of_unknown_script_is_offered_everything_as_before() -> None:
    assert rasterize.languages_for(None, ALL_LANGUAGES) == ALL_LANGUAGES


def test_only_the_languages_this_machine_has_are_asked_for() -> None:
    assert rasterize.languages_for("gujarati", ("eng", "guj")) == ("eng", "guj")
    assert rasterize.languages_for("gujarati", ("eng", "hin")) == ("eng", "hin")  # nothing to narrow to


def test_the_trial_picks_the_script_the_page_reads_best_in(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The real gap is 88-93 against 55-63, so this is a wide margin to judge on."""
    scores = {("eng", "guj"): 92.2, ("eng", "hin", "mar"): 55.0}
    monkeypatch.setattr(rasterize, "_mean_confidence", lambda image, langs: scores[langs])
    assert rasterize.trial_script(Path("page.png"), ALL_LANGUAGES) == "gujarati"


def test_a_trial_too_close_to_call_decides_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    """Then the page is read in every language, exactly as it was before."""
    monkeypatch.setattr(rasterize, "_mean_confidence", lambda image, langs: 80.0)
    assert rasterize.trial_script(Path("page.png"), ALL_LANGUAGES) is None


def test_with_one_indic_script_installed_there_is_nothing_to_try(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """And no trial is run, so no time is spent on a choice that does not exist."""
    called = False

    def watch(image: Path, langs: tuple[str, ...]) -> float:
        nonlocal called
        called = True
        return 90.0

    monkeypatch.setattr(rasterize, "_mean_confidence", watch)
    assert rasterize.trial_script(Path("page.png"), ("eng", "guj")) is None
    assert called is False


def _two_page_pdf(first: bytes, second: bytes) -> bytes:
    """One form out of two one-page ones, so a test can mix the two kinds of page."""
    from pypdf import PdfReader, PdfWriter

    writer = PdfWriter()
    for part in (first, second):
        writer.add_page(PdfReader(io.BytesIO(part)).pages[0])
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def test_each_page_is_read_in_the_script_it_is_in(monkeypatch: pytest.MonkeyPatch) -> None:
    """The wiring: a page that names its script is read in it, and no trial is run."""
    asked: dict[int, tuple[str, ...]] = {}
    tried = False

    def watch(image, out, languages):
        asked[int(image.stem.lstrip("p"))] = languages
        return _english_layer()

    def no_trial(image, available):
        nonlocal tried
        tried = True
        return None

    monkeypatch.setattr(photo, "languages", lambda: ALL_LANGUAGES)
    monkeypatch.setattr(rasterize, "_read_page", watch)
    monkeypatch.setattr(rasterize, "trial_script", no_trial)

    # Page 1 is mangled Gujarati and says so; page 2 is legacy ASCII and cannot.
    form = _two_page_pdf(_gujarati_pdf(mangled=True), _latin_pdf((LEGACY_LINE + " ") * 12))
    rasterize.enrich(form, [1, 2], drop_text=(1, 2))

    assert asked[1] == ("eng", "guj")  # from its own surviving letters
    assert asked[2] == ("eng", "guj")  # borrowed from page 1 of the same form
    assert tried is False  # a page of this form knew, so nothing had to be tried


def test_a_form_where_no_page_names_its_script_asks_tesseract_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Every page is legacy ASCII, so the trial decides for all of them, once."""
    asked: dict[int, tuple[str, ...]] = {}
    trials = 0

    def watch(image, out, languages):
        asked[int(image.stem.lstrip("p"))] = languages
        return _english_layer()

    def one_trial(image, available):
        nonlocal trials
        trials += 1
        return "gujarati"

    monkeypatch.setattr(photo, "languages", lambda: ALL_LANGUAGES)
    monkeypatch.setattr(rasterize, "_read_page", watch)
    monkeypatch.setattr(rasterize, "trial_script", one_trial)

    legacy = _latin_pdf((LEGACY_LINE + " ") * 12, pages=2)
    rasterize.enrich(legacy, [1, 2], drop_text=(1, 2))

    assert asked == {1: ("eng", "guj"), 2: ("eng", "guj")}
    assert trials == 1  # one trial for the form, not one for each page


def test_an_inconclusive_trial_leaves_every_language_on(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Reading in all four is what this did before; an unsure trial must not make it worse."""
    asked: dict[int, tuple[str, ...]] = {}

    def watch(image, out, languages):
        asked[int(image.stem.lstrip("p"))] = languages
        return _english_layer()

    monkeypatch.setattr(photo, "languages", lambda: ALL_LANGUAGES)
    monkeypatch.setattr(rasterize, "_read_page", watch)
    monkeypatch.setattr(rasterize, "trial_script", lambda image, available: None)

    rasterize.enrich(_latin_pdf((LEGACY_LINE + " ") * 12), [1], drop_text=(1,))
    assert asked[1] == ALL_LANGUAGES
