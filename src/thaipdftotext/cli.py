"""Command-line entry point for thaipdftotext."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence

from thaipdftotext.extract import extract_pdf
from thaipdftotext.normalize import normalize_thai_text


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="thaipdftotext",
        description="Convert poorly encoded Thai PDFs into plain text with encoding diagnostics.",
    )
    parser.add_argument("pdf", type=Path, help="Path to input PDF file.")
    parser.add_argument("-o", "--output", type=Path, help="Write plain text output to this file instead of stdout.")
    parser.add_argument(
        "--diagnostics-dir",
        type=Path,
        help="Write raw.txt, decoded.txt, pages.jsonl, fonts.json, and summary.json to this directory.",
    )
    parser.add_argument(
        "--page-separator",
        default="\f",
        help="Separator inserted between pages in plain text output (default: form feed \\f).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if not args.pdf.is_file():
        print(f"Error: PDF file not found: {args.pdf}", file=sys.stderr)
        return 1

    pages, _ = extract_pdf(args.pdf, diagnostics_dir=args.diagnostics_dir)

    rendered_pages = [normalize_thai_text(page["decoded_text"]) for page in pages]

    output_text = args.page_separator.join(rendered_pages)
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(output_text, encoding="utf-8")
    else:
        sys.stdout.write(output_text)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
