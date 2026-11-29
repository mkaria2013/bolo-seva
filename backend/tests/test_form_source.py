"""Tests for the live or bundled PDF choice. No network is used."""

from __future__ import annotations

import hashlib
from types import SimpleNamespace

import pytest

from app.forms import source
from app.forms.pack import PACKS_DIR, load_pack
from app.forms.source import FetchError, clear_cache, resolve_pdf


@pytest.fixture()
def pack():
    dirs = sorted(
        p for p in PACKS_DIR.iterdir() if p.is_dir() and not p.name.startswith((".", "_"))
    )
    return load_pack(dirs[0])


@pytest.fixture(autouse=True)
def _reset():
    clear_cache()
    yield
    clear_cache()


def _settings(live: bool = True):
    return SimpleNamespace(form_live_fetch=live, form_fetch_timeout_ms=500)


def _with_url(pack):
    """Return a pack whose source has a pdf_url, whatever the real pack has."""
    src = pack.source.model_copy(update={"pdf_url": "https://example.test/f.pdf"})
    return type(pack)(
        path=pack.path,
        source=src,
        fieldmap=pack.fieldmap,
        services=pack.services,
        rules=pack.rules,
        page_sizes=pack.page_sizes,
    )


def _patch(monkeypatch, fn):
    calls: list[str] = []

    def wrapper(url, timeout_s, max_bytes):
        calls.append(url)
        return fn(url, timeout_s, max_bytes)

    monkeypatch.setattr(source, "_fetch", wrapper)
    return calls


def _raise(exc):
    def fn(*args):
        raise exc

    return fn


def test_live_off_makes_no_network_call(monkeypatch, pack):
    calls = _patch(monkeypatch, _raise(AssertionError("network used")))
    result = resolve_pdf(_with_url(pack), _settings(live=False))
    assert result.origin == "bundled" and result.matches_expected
    assert result.path == pack.pdf_path
    assert calls == []


def test_live_match_returns_live(monkeypatch, pack):
    good = pack.pdf_path.read_bytes()
    _patch(monkeypatch, lambda *a: good)
    result = resolve_pdf(_with_url(pack), _settings())
    assert result.origin == "live" and result.matches_expected
    assert result.sha256 == hashlib.sha256(good).hexdigest()
    assert result.path != pack.pdf_path
    assert result.path.read_bytes() == good


def test_hash_mismatch_falls_back_with_drift_note(monkeypatch, pack):
    _patch(monkeypatch, lambda *a: b"%PDF-1.7 changed")
    result = resolve_pdf(_with_url(pack), _settings())
    assert result.origin == "bundled"
    assert result.matches_expected is False
    assert result.note and "review" in result.note
    assert result.path == pack.pdf_path


def test_timeout_falls_back(monkeypatch, pack):
    _patch(monkeypatch, _raise(FetchError("timed out")))
    result = resolve_pdf(_with_url(pack), _settings())
    assert result.origin == "bundled" and result.matches_expected


def test_non_pdf_falls_back(monkeypatch, pack):
    _patch(monkeypatch, lambda *a: b"<html>not a pdf</html>")
    result = resolve_pdf(_with_url(pack), _settings())
    assert result.origin == "bundled" and result.matches_expected


def test_oversize_falls_back(monkeypatch, pack):
    seen = {}

    def fn(url, timeout_s, max_bytes):
        seen["max"] = max_bytes
        raise FetchError("the response is too large")

    _patch(monkeypatch, fn)
    monkeypatch.setenv("FORM_FETCH_MAX_BYTES", "1024")
    result = resolve_pdf(_with_url(pack), _settings())
    assert seen["max"] == 1024
    assert result.origin == "bundled"


def test_cache_stops_second_fetch(monkeypatch, pack):
    good = pack.pdf_path.read_bytes()
    calls = _patch(monkeypatch, lambda *a: good)
    p = _with_url(pack)
    first = resolve_pdf(p, _settings())
    second = resolve_pdf(p, _settings())
    assert len(calls) == 1
    assert first == second
    clear_cache()
    resolve_pdf(p, _settings())
    assert len(calls) == 2


def test_failure_is_cached_too(monkeypatch, pack):
    calls = _patch(monkeypatch, _raise(FetchError("down")))
    p = _with_url(pack)
    resolve_pdf(p, _settings())
    resolve_pdf(p, _settings())
    assert len(calls) == 1
