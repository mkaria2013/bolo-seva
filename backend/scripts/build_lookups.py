"""Build the offline lookup files the application reads at run time.

    python scripts/build_lookups.py pincodes <all_india_pin_code.csv>
    python scripts/build_lookups.py ifsc <directory of the RBI's per-bank .xlsx files>

Two public datasets, downloaded once by a person and never fetched by the
running application (it must work with no network):

* **PIN codes**: the Department of Posts' "All India Pincode Directory",
  published on data.gov.in. One row for each post office.
* **IFSC codes**: the Reserve Bank of India's lists of branches in NEFT, one
  spreadsheet for each bank.

Each output file records where its data came from, the file's SHA-256 and the
day it was built, so a reader can check it. Nothing is added from memory:
a PIN code or a bank that is not in the source is not in the output.

What the script deliberately leaves out, because the source cannot be trusted
for it:

* A PIN code shared by post offices in two districts has no district.
* The PIN directory predates Telangana (2014), Ladakh (2019) and the merger
  of Dadra & Nagar Haveli with Daman & Diu (2020). Where the state it prints
  may have changed since, the state is left out: a missing value is asked,
  a wrong one is printed on a bank form.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import io
import json
import re
import sys
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

DATA_DIR = Path(__file__).resolve().parent.parent / "app" / "data"

PIN_SOURCE_URL = "https://data.gov.in/sites/default/files/all_india_pin_code.csv"
PIN_SOURCE_PAGE = "https://www.data.gov.in/catalog/all-india-pincode-directory"
IFSC_SOURCE_PAGE = "https://www.rbi.org.in/Scripts/bs_viewcontent.aspx?Id=2009"

# Spellings in the directory that differ from the name in use.
_STATE_NAMES = {"CHATTISGARH": "CHHATTISGARH", "PONDICHERRY": "PUDUCHERRY", "ORISSA": "ODISHA"}


def _state_is_stale(state: str, pin: str) -> bool:
    """True where the directory's state may no longer be the state today."""
    if state == "ANDHRA PRADESH" and pin.startswith("50"):
        return True  # The 50 region became Telangana in 2014.
    if state == "JAMMU & KASHMIR":
        return True  # Ladakh was separated in 2019; the directory does not say which offices.
    return state in {"DADRA & NAGAR HAVELI", "DAMAN & DIU"}  # One union territory since 2020.


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 16), b""):
            digest.update(block)
    return digest.hexdigest()


def build_pincodes(csv_path: Path, today: dt.date | None = None) -> dict[str, Any]:
    """PIN code -> [district, state]. Either may be null (see the module docstring)."""
    districts: dict[str, set[str]] = {}
    states: dict[str, set[str]] = {}
    rows = 0
    with io.open(csv_path, encoding="latin-1", newline="") as fh:
        for raw in csv.DictReader(fh):
            row = {(k or "").strip().lower(): (v or "").strip() for k, v in raw.items()}
            pin = row.get("pincode", "")
            if not re.fullmatch(r"[1-9]\d{5}", pin):
                continue
            rows += 1
            district = " ".join(row.get("districtname", "").upper().split())
            state = " ".join(row.get("statename", "").upper().split())
            if district:
                districts.setdefault(pin, set()).add(district)
            if state:
                states.setdefault(pin, set()).add(_STATE_NAMES.get(state, state))
    pins: dict[str, list[str | None]] = {}
    for pin in sorted(set(districts) | set(states)):
        d, s = districts.get(pin, set()), states.get(pin, set())
        state = next(iter(s)) if len(s) == 1 else None
        if state is not None and _state_is_stale(state, pin):
            state = None
        pins[pin] = [next(iter(d)) if len(d) == 1 else None, state]
    return {
        "_source": {
            "title": "All India Pincode Directory, Department of Posts",
            "page": PIN_SOURCE_PAGE,
            "url": PIN_SOURCE_URL,
            "sha256": sha256_of(csv_path),
            "built_on": (today or dt.date.today()).isoformat(),
            "rows_read": rows,
            "pin_codes": len(pins),
            "notes": (
                "district is null when post offices of one PIN code lie in two districts. "
                "state is null where it may have changed since the directory was made "
                "(Telangana, Ladakh, Dadra & Nagar Haveli and Daman & Diu) or is not unique."
            ),
        },
        "pins": pins,
    }


# --- the RBI's spreadsheets -------------------------------------------------------

_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


def _shared_strings(book: zipfile.ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in book.namelist():
        return []
    root = ElementTree.fromstring(book.read("xl/sharedStrings.xml"))  # noqa: S314 - a file we downloaded from the RBI
    return ["".join(t.text or "" for t in item.iter(f"{{{_NS['m']}}}t")) for item in root.findall("m:si", _NS)]


def _column(ref: str) -> int:
    letters = re.match(r"[A-Z]+", ref)
    number = 0
    for ch in letters.group() if letters else "A":
        number = number * 26 + ord(ch) - 64
    return number - 1


def read_xlsx(path: Path) -> list[list[str]]:
    """The first sheet of an .xlsx file as rows of text. Standard library only."""
    with zipfile.ZipFile(path) as book:
        strings = _shared_strings(book)
        sheets = sorted(n for n in book.namelist() if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n))
        if not sheets:
            return []
        root = ElementTree.fromstring(book.read(sheets[0]))  # noqa: S314
    rows: list[list[str]] = []
    for row in root.iter(f"{{{_NS['m']}}}row"):
        cells: dict[int, str] = {}
        for cell in row.findall("m:c", _NS):
            value = cell.find("m:v", _NS)
            inline = cell.find("m:is", _NS)
            if cell.get("t") == "s" and value is not None and value.text:
                text = strings[int(value.text)]
            elif inline is not None:
                text = "".join(t.text or "" for t in inline.iter(f"{{{_NS['m']}}}t"))
            else:
                text = value.text if value is not None and value.text else ""
            cells[_column(cell.get("r", "A1"))] = text.strip()
        if cells:
            rows.append([cells.get(i, "") for i in range(max(cells) + 1)])
    return rows


_IFSC = re.compile(r"[A-Z]{4}0[A-Z0-9]{6}")


def build_ifsc(directory: Path, today: dt.date | None = None) -> dict[str, Any]:
    """Bank code (the first four letters of an IFSC code) -> the bank's name, and every branch.

    ``branches`` maps an IFSC code to ``[branch, city]``. The bank's name is
    not repeated for each branch: it is found by the first four letters.
    """
    banks: dict[str, str] = {}
    branches: dict[str, list[str]] = {}
    files = sorted(directory.glob("*.xlsx"))
    unreadable: list[str] = []
    for path in files:
        try:
            rows = read_xlsx(path)
        except (zipfile.BadZipFile, ElementTree.ParseError, KeyError, ValueError):
            unreadable.append(path.name)
            continue
        header = next((r for r in rows if any(c.strip().upper() == "IFSC" for c in r)), None)
        if header is None:
            unreadable.append(path.name)
            continue
        names = [c.strip().upper() for c in header]
        col = {name: names.index(name) for name in names if name}
        i_ifsc, i_bank = col["IFSC"], col.get("BANK")
        i_branch = col.get("BRANCH")
        i_city = next((col[k] for k in ("CITY1", "CITY", "CENTRE") if k in col), None)
        for row in rows[rows.index(header) + 1 :]:
            code = row[i_ifsc].strip().upper() if i_ifsc < len(row) else ""
            if not _IFSC.fullmatch(code):
                continue
            bank = " ".join(row[i_bank].upper().split()) if i_bank is not None and i_bank < len(row) else ""
            if bank:
                banks.setdefault(code[:4], bank)
            branch = " ".join(row[i_branch].upper().split()) if i_branch is not None and i_branch < len(row) else ""
            city = " ".join(row[i_city].upper().split()) if i_city is not None and i_city < len(row) else ""
            branches[code] = [branch, city]
    listing = hashlib.sha256("\n".join(f"{p.name}:{sha256_of(p)}" for p in files).encode()).hexdigest()
    return {
        "_source": {
            "title": "List of NEFT enabled bank branches (bank-wise), Reserve Bank of India",
            "page": IFSC_SOURCE_PAGE,
            "files": len(files),
            "files_unreadable": unreadable,
            "sha256_of_file_list": listing,
            "built_on": (today or dt.date.today()).isoformat(),
            "banks": len(banks),
            "branches": len(branches),
        },
        "banks": dict(sorted(banks.items())),
        "branches": dict(sorted(branches.items())),
    }


def write_json(data: dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=False) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the offline PIN code and IFSC lookup files.")
    parser.add_argument("what", choices=["pincodes", "ifsc"])
    parser.add_argument("source", type=Path, help="the downloaded CSV, or the directory of .xlsx files")
    parser.add_argument("--out", type=Path, help="output file (default: app/data/...)")
    args = parser.parse_args(argv)
    if not args.source.exists():
        print(f"error: not found: {args.source}", file=sys.stderr)
        return 2
    if args.what == "pincodes":
        data, out = build_pincodes(args.source), args.out or DATA_DIR / "pincodes.json"
    else:
        data, out = build_ifsc(args.source), args.out or DATA_DIR / "ifsc.json"
    write_json(data, out)
    info = data["_source"]
    print(f"wrote {out} ({out.stat().st_size} bytes): " + ", ".join(f"{k}={v}" for k, v in info.items() if isinstance(v, int)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
