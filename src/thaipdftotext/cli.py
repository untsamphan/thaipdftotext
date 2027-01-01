"""Command-line entry point for thaipdftotext."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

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
        "-q",
        "--quiet",
        action="store_true",
        help="Suppress encoding and anomaly warnings printed to stderr.",
    )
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


def _format_warning(pdf_name: str, page: dict[str, object], warning: str) -> str:
    prefix = f"warning: {pdf_name}: page {page['pdf_page']}: {warning}"
    if warning == "unknown_private_use_characters":
        counts = page["unknown_pua_counts"]
        if isinstance(counts, dict) and counts:
            detail = ", ".join(f"{code}: {count}" for code, count in counts.items())
            return f"{prefix} ({detail})"
    elif warning == "c1_control_character":
        counts = page.get("c1_control_counts")
        if isinstance(counts, dict) and counts:
            detail = ", ".join(f"{code}: {count}" for code, count in counts.items())
            return f"{prefix} ({detail})"
    elif warning == "replacement_character":
        count = page.get("replacement_character_count")
        if isinstance(count, int) and count > 0:
            return f"{prefix} (U+FFFD: {count})"
    elif warning == "outline_glyph_abstained":
        glyphs = page.get("outline_abstained_glyphs")
        if isinstance(glyphs, list) and glyphs:
            parts: list[str] = []
            for item in glyphs:
                if not isinstance(item, dict):
                    continue
                codepoint = item.get("codepoint")
                code_key = str(item.get("code_key", ""))
                reason = str(item.get("reason", ""))
                label = f"{codepoint} [{code_key}]" if codepoint else code_key
                if item.get("glyph_name"):
                    label = f"{item['font_base_font']} {label}"
                parts.append(f"{label}: {reason}" if reason else label)
            if parts:
                return f"{prefix} ({', '.join(parts)})"
    elif warning == "used_font_without_to_unicode":
        fonts = page["used_fonts_needing_map_review"]
        if isinstance(fonts, list) and fonts:
            return f"{prefix} ({', '.join(str(name) for name in fonts)})"
    elif warning == "intracluster_space_detected":
        spaces = page["intracluster_spaces"]
        if isinstance(spaces, list):
            return f"{prefix} ({len(spaces)})"
    elif warning == "content_stream_upward_jump":
        suspects = page["order_suspects"]
        if isinstance(suspects, list):
            return f"{prefix} ({len(suspects)})"
    elif warning == "leaked_glyph_name":
        count = page["leaked_glyph_name_count"]
        if isinstance(count, int):
            return f"{prefix} ({count})"
    elif warning == "symbol_mapped_text_suspected":
        count = page["symbol_mapped_char_count"]
        if isinstance(count, int):
            return f"{prefix} ({count})"
    return prefix


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if not args.pdf.is_file():
        print(f"Error: PDF file not found: {args.pdf}", file=sys.stderr)
        return 1

    pages, _ = extract_pdf(args.pdf, diagnostics_dir=args.diagnostics_dir)

    if not args.quiet:
        for page in pages:
            for warning in page["warnings"]:
                print(_format_warning(args.pdf.name, page, warning), file=sys.stderr)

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
