"""A form whose labels are drawn, not written.

Some bank forms carry every label as vector outlines. The scanner finds the
drawn cells but no words to name them with, so nothing can be asked and the
upload used to be refused. ``app.forms.rasterize`` reads those words off a
picture of the page and lays them over the page itself.

Most tests here put a stand-in in place of the reader, so they prove the wiring
on any machine. The last one uses the real reader and is skipped without it.
"""

from __future__ import annotations

import io
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader
from reportlab.pdfgen import canvas

from app.api import upload_form
from app.forms import photo, rasterize


# --- builders ---------------------------------------------------------------


def _drawn_pdf(pages: int = 1) -> bytes:
    """A form with cells to fill and no text at all: the labels are only lines."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(595, 842))
    for _ in range(pages):
        for row in range(6):
            top = 780 - row * 60
            # The label, drawn as a box instead of written as a word.
            c.rect(50, top, 90, 14, stroke=1, fill=0)
            for cell in range(10):  # the comb cells a person writes in
                c.rect(150 + cell * 18, top, 18, 14, stroke=1, fill=0)
        c.showPage()
    c.save()
    return buf.getvalue()


def _written_pdf() -> bytes:
    """The same shape, with the labels written as words."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(595, 842))
    labels = ["Full Name", "Father Name", "Mobile Number", "City", "PIN Code", "Place of Birth"]
    for row, label in enumerate(labels):
        top = 780 - row * 60
        c.drawString(50, top, label)
        c.line(150, top - 2, 450, top - 2)
    c.save()
    return buf.getvalue()


def _labelled_layer() -> bytes:
    """Stands in for what the reader returns: the same page, with words on it."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(595, 842))
    for row, label in enumerate(["Full Name", "Mobile Number", "City", "PIN Code", "Place of Birth"]):
        top = 780 - row * 60
        c.drawString(50, top, label)
        for cell in range(10):
            c.rect(150 + cell * 18, top, 18, 14, stroke=1, fill=0)
    c.save()
    return buf.getvalue()


@pytest.fixture
def api(client: TestClient) -> Iterator[TestClient]:
    """The app with no upload limit in the way of the tests."""
    client.app.state.upload_guard = upload_form.RateGuard(per_minute=10_000)
    yield client


def _upload(api: TestClient, data: bytes):
    return api.post("/api/forms/upload", files={"file": ("form.pdf", data, "application/pdf")})


# --- finding the pages that need reading ------------------------------------


def test_a_page_of_drawn_labels_counts_no_words() -> None:
    assert rasterize.word_counts(_drawn_pdf()) == [0]
    assert rasterize.drawn_pages(_drawn_pdf()) == [1]


def test_a_page_with_written_labels_is_left_alone() -> None:
    assert rasterize.drawn_pages(_written_pdf()) == []


def test_every_drawn_page_is_listed() -> None:
    assert rasterize.drawn_pages(_drawn_pdf(pages=3)) == [1, 2, 3]


def test_damaged_bytes_give_no_pages_instead_of_raising() -> None:
    assert rasterize.word_counts(b"not a pdf at all") == []
    assert rasterize.drawn_pages(b"not a pdf at all") == []


# --- the reader is optional -------------------------------------------------


def test_without_a_reader_nothing_is_available(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(photo, "available", lambda: False)
    assert rasterize.available() is False


def test_without_a_reader_the_pdf_comes_back_unchanged(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(photo, "languages", lambda: ())
    source = _drawn_pdf()
    assert rasterize.enrich(source, [1]) is source


def test_with_no_pages_named_the_pdf_comes_back_unchanged() -> None:
    source = _drawn_pdf()
    assert rasterize.enrich(source, []) is source


def test_only_so_many_pages_are_read() -> None:
    """A long form is read to the cap, so one upload cannot hold every worker."""
    asked = list(range(1, 40))
    chosen = rasterize.pages_to_read(asked)
    assert len(chosen) == rasterize.MAX_PAGES
    assert chosen == asked[: rasterize.MAX_PAGES]


def test_the_pages_to_read_are_in_order_and_counted_once() -> None:
    assert rasterize.pages_to_read([3, 1, 3, 2]) == [1, 2, 3]


# --- the upload path --------------------------------------------------------


def test_a_drawn_form_is_refused_when_there_is_no_reader(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without a reader the behaviour is exactly what it was before."""
    monkeypatch.setattr(rasterize, "available", lambda: False)
    r = _upload(api, _drawn_pdf())
    assert r.status_code == 422
    assert r.json()["error"]["code"] in {"no_fields", "scan_needs_vision"}


def test_a_drawn_form_is_read_and_asked_about(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With a reader the same form goes through, and says how it was read."""
    monkeypatch.setattr(rasterize, "available", lambda: True)
    monkeypatch.setattr(rasterize, "unreadable_pages", lambda _: ([1], []))
    monkeypatch.setattr(rasterize, "enrich", lambda source, pages, deadline=None, drop_text=(): _labelled_layer())

    r = _upload(api, _drawn_pdf())
    assert r.status_code == 200
    body = r.json()
    assert body["fields_to_ask"] > 0
    assert upload_form.DRAWN_WARNING in body["warnings"]


def test_a_reading_that_finds_no_words_still_refuses(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A reading that puts no words on the page leaves the refusal as it was."""
    monkeypatch.setattr(rasterize, "available", lambda: True)
    monkeypatch.setattr(rasterize, "unreadable_pages", lambda _: ([1], []))
    monkeypatch.setattr(rasterize, "enrich", lambda source, pages, deadline=None, drop_text=(): _drawn_pdf())

    r = _upload(api, _drawn_pdf())
    assert r.status_code == 422
    assert r.json()["error"]["code"] in {"no_fields", "scan_needs_vision"}


def test_a_reader_that_fails_leaves_the_first_scan_standing(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(
        source: bytes,
        pages: list[int],
        deadline: float | None = None,
        drop_text: tuple[int, ...] = (),
    ) -> bytes:
        raise rasterize.RasterizeFailed("no")

    monkeypatch.setattr(rasterize, "available", lambda: True)
    monkeypatch.setattr(rasterize, "unreadable_pages", lambda _: ([1], []))
    monkeypatch.setattr(rasterize, "enrich", boom)

    r = _upload(api, _drawn_pdf())
    assert r.status_code == 422  # refused as before, not a 500


def test_a_form_that_already_asks_is_never_read_again(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Reading costs seconds. A form whose own words are enough must not pay it."""
    called = False

    def watch(
        source: bytes,
        pages: list[int],
        deadline: float | None = None,
        drop_text: tuple[int, ...] = (),
    ) -> bytes:
        nonlocal called
        called = True
        return source

    monkeypatch.setattr(rasterize, "available", lambda: True)
    monkeypatch.setattr(rasterize, "enrich", watch)
    r = _upload(api, _written_pdf())
    assert r.status_code == 200
    assert called is False


def test_the_two_limits_stay_under_what_nginx_waits_for() -> None:
    """nginx gives the API 120 s. Past that the citizen gets a gateway error."""
    assert upload_form.PARSE_TIMEOUT_S + upload_form.OCR_BUDGET_S < 120.0


# --- the real reader --------------------------------------------------------


@pytest.mark.skipif(not rasterize.available(), reason="no renderer or no Tesseract here")
def test_the_real_reader_draws_the_page_and_reads_it_back() -> None:
    """End to end: render, read, and lay the words over the page they came from."""
    source = _written_pdf()
    before = rasterize.word_counts(source)[0]
    enriched = rasterize.enrich(source, [1])

    assert enriched is not source
    assert rasterize.word_counts(enriched)[0] > before  # the reader added its own layer
    # The page count and its size must not move: the boxes are placed against them.
    first, second = PdfReader(io.BytesIO(source)), PdfReader(io.BytesIO(enriched))
    assert len(second.pages) == len(first.pages)
    assert round(float(second.pages[0].mediabox.width)) == round(float(first.pages[0].mediabox.width))
    assert round(float(second.pages[0].mediabox.height)) == round(float(first.pages[0].mediabox.height))
