"""Propose a fieldmap.json for an official bank PDF.

This is a build-time tool. A developer runs it once for each new form.
The output is a proposal. A human must review every field and then set
``verified`` to true. The script always writes ``"verified": false``.

Usage:

    python -I ingest_form.py <input.pdf> [--out fieldmap.json] [--page N] [--json]

The scanning itself lives in ``app/forms/ingest.py``, because the upload path
("fill any form") runs the same code. This file is only the command line.
Every public name of that module is also a name of this one, so older code
and the tests that import ``ingest_form`` keep working.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))  # ``python -I`` leaves the backend off the path.

from app.forms.ingest import *  # noqa: E402,F401,F403
from app.forms.ingest import (  # noqa: E402
    Report,
    build_fieldmap,
    ingest,
    validate_fieldmap,
)


def print_summary(report: Report, as_json: bool) -> None:
    """Print the human summary, or a JSON summary, to stderr."""
    if as_json:
        print(
            json.dumps(
                {
                    "pages": report.pages,
                    "text_layer": report.has_text_layer,
                    "counts": report.counts,
                    "review": [{"id": i, "note": n} for i, n in report.review],
                    "warnings": report.warnings,
                },
                indent=2,
            ),
            file=sys.stderr,
        )
        return
    err = sys.stderr
    print("Ingest summary", file=err)
    print(f"  pages: {report.pages}", file=err)
    layer = {True: "yes", False: "no", None: "unknown"}[report.has_text_layer]
    print(f"  text layer: {layer}", file=err)
    for name, count in report.counts.items():
        print(f"  {name}: {count}", file=err)
    print(f"  fields proposed: {len(report.fields)} (all unverified)", file=err)
    for warning in report.warnings:
        print(f"  WARNING: {warning}", file=err)
    if report.review:
        print("Fields that need review:", file=err)
        for field_id, note in report.review:
            print(f"  - {field_id}: {note}", file=err)


def main(argv: list[str] | None = None) -> int:
    """Run the command line tool."""
    parser = argparse.ArgumentParser(description="Propose a fieldmap.json for a bank PDF.")
    parser.add_argument("pdf", type=Path, help="input PDF")
    parser.add_argument("--out", type=Path, help="write the JSON here, not to stdout")
    parser.add_argument("--page", type=int, help="scan only this page (1-based)")
    parser.add_argument("--json", action="store_true", help="print the summary as JSON")
    args = parser.parse_args(argv)

    if not args.pdf.is_file():
        print(f"error: file not found: {args.pdf}", file=sys.stderr)
        return 2
    try:
        report = ingest(args.pdf, args.page)
    except Exception as exc:  # A damaged PDF raises many error types.
        print(f"error: could not read the PDF: {exc}", file=sys.stderr)
        return 2

    data = build_fieldmap(report)
    print_summary(report, args.json)
    status = 0
    if not report.fields:
        print("warning: no fields found. The map is empty.", file=sys.stderr)
        status = 1
    else:
        problem = validate_fieldmap(data)
        if problem:
            print(f"warning: FieldMap validation: {problem}", file=sys.stderr)
            status = 1

    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    if args.out:
        args.out.write_text(text, encoding="utf-8")
        print(f"wrote {args.out}", file=sys.stderr)
    else:
        sys.stdout.write(text)
    return status


if __name__ == "__main__":
    sys.exit(main())
