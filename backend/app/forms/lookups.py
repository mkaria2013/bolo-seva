"""Offline lookups: what a PIN code and an IFSC code say about themselves.

The files in ``app/data`` are built once by ``scripts/build_lookups.py`` from
public datasets and never fetched at run time. A file that is not there is
not an error: every function then answers "unknown" and the conversation
asks the customer, as it did before.

A lookup never overrides the customer. It offers ("PIN code 388001: Anand,
Gujarat. Is that right?") or warns; the customer's yes decides.
"""

from __future__ import annotations

import json
import logging
from functools import lru_cache
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


@lru_cache(maxsize=None)
def _load(name: str) -> dict[str, Any]:
    path = DATA_DIR / name
    if not path.is_file():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        log.warning("Lookup file %s cannot be read: %s", name, type(exc).__name__)
        return {}


def pin_info(pin: str) -> tuple[str | None, str | None] | None:
    """``(district, state)`` for a PIN code, or None when the directory does not have it.

    Either part may be None: the directory does not know it for sure (see
    ``scripts/build_lookups.py``).
    """
    entry = _load("pincodes.json").get("pins", {}).get(str(pin).strip())
    if not entry:
        return None
    return entry[0] or None, entry[1] or None


def place_text(pin: str) -> str | None:
    """"ANAND, GUJARAT" for a PIN code, only when both the district and the state are sure."""
    info = pin_info(pin)
    if info is None or info[0] is None or info[1] is None:
        return None
    return f"{info[0]}, {info[1]}"


def ifsc_bank(code: str) -> str | None:
    """The bank an IFSC code belongs to, by its first four letters. None when unknown."""
    return _load("ifsc.json").get("banks", {}).get(str(code).strip().upper()[:4])


def ifsc_branch(code: str) -> tuple[str, str] | None:
    """``(branch, city)`` of an IFSC code, or None when the list does not have it."""
    entry = _load("ifsc.json").get("branches", {}).get(str(code).strip().upper())
    return (entry[0], entry[1]) if entry else None


def sources() -> dict[str, Any]:
    """Where each lookup file came from, for the status page. Empty when a file is absent."""
    return {name: data["_source"] for name in ("pincodes.json", "ifsc.json") if (data := _load(name)).get("_source")}
