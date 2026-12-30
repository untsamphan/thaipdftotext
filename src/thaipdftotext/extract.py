"""PDF text extraction with font, ToUnicode CMap, and layout diagnostics."""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from itertools import pairwise
from pathlib import Path
from typing import Any

import pypdf
from pypdf import PdfReader
from pypdf.generic import IndirectObject

from thaipdftotext.decode import count_codepoints, decode_glyphs, is_pua
from thaipdftotext.normalize import find_intracluster_spaces

LEAKED_GLYPH_NAME_RE = re.compile(r"/afii[0-9()]+;|/f[0-9a-fA-F()]{2,4};")
STANDARD_TYPOGRAPHIC_PUNCTUATION = frozenset("\u2018\u2019\u201c\u201d\u2013\u2014\u2022\u2026")
SYMBOL_MAPPED_MIN_CHARS = 20
SYMBOL_MAPPED_MAX_THAI_RATIO = 0.05
SYMBOL_MAPPED_MIN_RATIO = 0.30


def _is_thai_char(char: str) -> bool:
    code = ord(char)
    return 0x0E00 <= code <= 0x0E7F


def _is_symbol_mapped_char(char: str) -> bool:
    if char in STANDARD_TYPOGRAPHIC_PUNCTUATION:
        return False
    code = ord(char)
    return 0x00A0 <= code <= 0x024F or 0x2010 <= code <= 0x26FF


def _hex_contains_fffd(hex_value: str) -> bool:
    """Return True if a hex UTF-16BE CMap destination contains U+FFFD."""
    cleaned = hex_value.strip().upper()
    if not cleaned or len(cleaned) % 4 != 0 or not re.fullmatch(r"[0-9A-F]+", cleaned):
        return False
    return any(cleaned[idx : idx + 4] == "FFFD" for idx in range(0, len(cleaned), 4))


def _fffd_codes_in_bfrange(low: str, high: str, destination: str) -> tuple[set[str], list[str]]:
    """Return source codes mapped to U+FFFD and any parse errors for one bfrange entry."""
    codes: set[str] = set()
    errors: list[str] = []
    valid_range = len(low) == len(high) and len(low) % 2 == 0 and int(high, 16) >= int(low, 16)
    if destination.startswith("["):
        items = re.findall(r"<([^>]+)>", destination)
        if len(items) != (int(high, 16) - int(low, 16) + 1):
            errors.append("bfrange_destination_array_length")
        if valid_range:
            low_val = int(low, 16)
            range_len = int(high, 16) - low_val
            width = len(low)
            for offset, item in enumerate(items):
                if offset > range_len:
                    break
                if _hex_contains_fffd(item):
                    codes.add(f"{low_val + offset:0{width}X}")
    elif valid_range:
        dest_hex = destination[1:-1].strip().upper()
        if len(dest_hex) >= 4 and len(dest_hex) % 4 == 0 and re.fullmatch(r"[0-9A-F]+", dest_hex):
            low_val = int(low, 16)
            range_len = int(high, 16) - low_val
            width = len(low)
            prefix_has_fffd = any(
                dest_hex[idx : idx + 4] == "FFFD" for idx in range(0, len(dest_hex) - 4, 4)
            )
            if prefix_has_fffd:
                for offset in range(range_len + 1):
                    codes.add(f"{low_val + offset:0{width}X}")
            else:
                dest_start = int(dest_hex[-4:], 16)
                dest_end = dest_start + range_len
                if dest_start <= 0xFFFD <= dest_end:
                    codes.add(f"{low_val + (0xFFFD - dest_start):0{width}X}")
    return codes, errors


def _encoding_anomaly_counts(decoded: str) -> dict[str, int]:
    """Count leaked glyph names, Thai chars, and symbol-mapped chars on a page."""
    leaked_glyph_name_count = len(LEAKED_GLYPH_NAME_RE.findall(decoded))
    non_ws_count = 0
    thai_count = 0
    symbol_mapped_char_count = 0
    for char in decoded:
        if char.isspace():
            continue
        non_ws_count += 1
        if _is_thai_char(char):
            thai_count += 1
        elif _is_symbol_mapped_char(char):
            symbol_mapped_char_count += 1
    return {
        "leaked_glyph_name_count": leaked_glyph_name_count,
        "non_ws_count": non_ws_count,
        "thai_count": thai_count,
        "symbol_mapped_char_count": symbol_mapped_char_count,
    }


def _write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")


def parse_cmap_source_ranges(cmap: str) -> dict[str, Any]:
    """Inventory explicit bfchar/bfrange source codes in a ToUnicode CMap."""
    text = re.sub(r"%[^\r\n]*", "", cmap)
    ranges: list[dict[str, Any]] = []
    errors: list[str] = []
    fffd_source_codes: set[str] = set()
    for kind in ("bfchar", "bfrange"):
        for block in re.finditer(rf"(\d+)\s+begin{kind}\b(.*?)end{kind}\b", text, re.DOTALL):
            if kind == "bfchar":
                entries = re.findall(r"<([0-9a-fA-F]+)>\s*<([0-9a-fA-F]+)>", block.group(2))
                source_pairs = [(entry[0], entry[0]) for entry in entries]
                for src, destination in entries:
                    if len(src) % 2 == 0 and _hex_contains_fffd(destination):
                        fffd_source_codes.add(src.upper())
            else:
                entries = re.findall(
                    r"<([0-9a-fA-F]+)>\s*<([0-9a-fA-F]+)>\s*(<[^>]+>|\[[^\]]*\])",
                    block.group(2),
                    re.DOTALL,
                )
                source_pairs = [(entry[0], entry[1]) for entry in entries]
                for low, high, destination in entries:
                    range_fffd, range_errors = _fffd_codes_in_bfrange(low, high, destination)
                    fffd_source_codes.update(range_fffd)
                    errors.extend(range_errors)
            if len(entries) != int(block.group(1)):
                errors.append(f"{kind}_declared_entry_count")
            for low, high in source_pairs:
                if len(low) != len(high) or len(low) % 2 or int(high, 16) < int(low, 16):
                    errors.append("invalid_source_range")
                    continue
                ranges.append({"start": low.upper(), "end": high.upper(), "bytes": len(low) // 2})
    if "usecmap" in text:
        errors.append("inherited_cmap_not_resolved")
    if not ranges:
        errors.append("no_explicit_source_mapping")
    return {
        "source_code_ranges": ranges,
        "source_code_widths": sorted({entry["bytes"] for entry in ranges}),
        "parse_errors": sorted(set(errors)),
        "fffd_source_codes": sorted(fffd_source_codes),
    }


def _resolve_dict(value: Any) -> dict[str, Any] | None:
    obj = value.get_object() if hasattr(value, "get_object") else value
    return obj if isinstance(obj, dict) else None


def _collect_fonts(page: Any, inventory: dict[str, Any]) -> list[str]:
    keys: list[str] = []
    visited_xobjects: set[tuple[int, int]] = set()

    def walk_resources(raw_resources: Any) -> None:
        resources = _resolve_dict(raw_resources)
        if resources is None:
            return
        fonts = _resolve_dict(resources.get("/Font"))
        if fonts is not None:
            for resource_name, reference in fonts.items():
                font = _resolve_dict(reference)
                if font is None:
                    continue
                cmap = font.get("/ToUnicode")
                if cmap is not None:
                    cmap_obj = cmap.get_object() if hasattr(cmap, "get_object") else cmap
                    map_bytes = cmap_obj.get_data() if cmap_obj is not None else b""
                    to_unicode_sha256: str | None = hashlib.sha256(map_bytes).hexdigest()
                    to_unicode_cmap: str | None = map_bytes.decode("latin-1")
                else:
                    to_unicode_sha256 = None
                    to_unicode_cmap = None
                descriptor = {
                    "base_font": str(font.get("/BaseFont", "")),
                    "subtype": str(font.get("/Subtype", "")),
                    "encoding": str(font.get("/Encoding", "")),
                    "has_to_unicode": cmap is not None,
                    "to_unicode_sha256": to_unicode_sha256,
                    "to_unicode_cmap": to_unicode_cmap,
                }
                key = hashlib.sha256(json.dumps(descriptor, sort_keys=True).encode()).hexdigest()
                if key not in inventory:
                    cmap_summary = parse_cmap_source_ranges(to_unicode_cmap) if to_unicode_cmap is not None else None
                    inventory[key] = {**descriptor, "cmap_summary": cmap_summary, "resources": [], "pdf_pages": []}
                entry = inventory[key]
                if str(resource_name) not in entry["resources"]:
                    entry["resources"].append(str(resource_name))
                keys.append(key)

        xobjects = _resolve_dict(resources.get("/XObject"))
        if xobjects is not None:
            for reference in xobjects.values():
                if isinstance(reference, IndirectObject):
                    ref_id = (reference.idnum, reference.generation)
                    if ref_id in visited_xobjects:
                        continue
                    visited_xobjects.add(ref_id)
                xobject = _resolve_dict(reference)
                if xobject is None or str(xobject.get("/Subtype", "")) != "/Form":
                    continue
                walk_resources(xobject.get("/Resources"))

    walk_resources(page.get("/Resources"))
    return sorted(set(keys))


def extract_page(page: Any, pdf_page: int, inventory: dict[str, Any]) -> dict[str, Any]:
    """Extract one PDF page with raw/decoded text, font inventory, and anomaly warnings."""
    font_keys = _collect_fonts(page, inventory)
    runs: list[dict[str, Any]] = []
    operations: Counter[str] = Counter()
    source_bytes = 0
    nonempty_show_ops = 0
    used_fonts_needing_map_review: set[str] = set()

    def before(operator: bytes, operands: Any, cm: Any, tm: Any) -> None:
        nonlocal source_bytes, nonempty_show_ops
        if operator not in (b"Tj", b"TJ", b"'", b'"', b"Do"):
            return
        operations[operator.decode("ascii")] += 1
        if operator == b"Do":
            return
        strings = operands[0] if operator == b"TJ" else [operands[-1]]
        has_bytes = False
        for value in strings:
            if isinstance(value, (str, bytes)):
                raw_bytes = (
                    value.original_bytes
                    if hasattr(value, "original_bytes")
                    else bytes(value)
                    if isinstance(value, bytes)
                    else value.encode("utf-8")
                )
                source_bytes += len(raw_bytes)
                if raw_bytes:
                    has_bytes = True
        if has_bytes:
            nonempty_show_ops += 1

    def visitor(text: str, cm: Any, tm: Any, font: Any, size: float) -> None:
        name = str(font.get("/BaseFont", "")) if font is not None else None
        runs.append(
            {
                "raw_text": text,
                "tm": list(tm),
                "font_name": name,
                "font_size": float(size),
                "has_to_unicode": bool(font is not None and "/ToUnicode" in font),
            }
        )
        if text.strip() and (font is None or "/ToUnicode" not in font):
            standard_ascii = (
                font is not None
                and str(font.get("/Subtype", "")) in ("/Type1", "/TrueType")
                and str(font.get("/Encoding", "/StandardEncoding"))
                in ("/WinAnsiEncoding", "/StandardEncoding")
                and text.isascii()
            )
            if not standard_ascii:
                used_fonts_needing_map_review.add(name or "unknown")

    raw = page.extract_text(visitor_text=visitor, visitor_operand_before=before) or ""
    decoded = decode_glyphs(raw)
    unknown_pua = count_codepoints("".join(char for char in decoded if is_pua(char)))
    spacing_issues = find_intracluster_spaces(decoded)
    anomaly = _encoding_anomaly_counts(decoded)
    leaked_glyph_name_count = anomaly["leaked_glyph_name_count"]
    non_ws_count = anomaly["non_ws_count"]
    thai_count = anomaly["thai_count"]
    symbol_mapped_char_count = anomaly["symbol_mapped_char_count"]

    warnings: list[str] = []
    if unknown_pua:
        warnings.append("unknown_private_use_characters")
    if "\ufffd" in decoded:
        warnings.append("replacement_character")
    if used_fonts_needing_map_review:
        warnings.append("used_font_without_to_unicode")
    if not decoded.strip():
        warnings.append("blank_extracted_page")
        if nonempty_show_ops:
            warnings.append("text_operations_without_extracted_text")
        if operations["Do"]:
            warnings.append("blank_page_with_xobject")
    if spacing_issues:
        warnings.append("intracluster_space_detected")
    if leaked_glyph_name_count:
        warnings.append("leaked_glyph_name")
    if (
        non_ws_count >= SYMBOL_MAPPED_MIN_CHARS
        and (thai_count / non_ws_count) < SYMBOL_MAPPED_MAX_THAI_RATIO
        and (symbol_mapped_char_count / non_ws_count) >= SYMBOL_MAPPED_MIN_RATIO
    ):
        warnings.append("symbol_mapped_text_suspected")

    positions = [run for run in runs if run["raw_text"].strip()]
    upward_jumps = [
        {"from_tm": prev["tm"], "to_tm": curr["tm"]}
        for prev, curr in pairwise(positions)
        if curr["tm"][5] - prev["tm"][5] > max(prev["font_size"], curr["font_size"], 1.0) * 1.5
    ]
    if upward_jumps:
        warnings.append("content_stream_upward_jump")

    for key in font_keys:
        inventory[key]["pdf_pages"].append(pdf_page)

    return {
        "pdf_page": pdf_page,
        "raw_text": raw,
        "decoded_text": decoded,
        "raw_text_sha256": hashlib.sha256(raw.encode("utf-8")).hexdigest(),
        "decoded_text_sha256": hashlib.sha256(decoded.encode("utf-8")).hexdigest(),
        "font_keys": font_keys,
        "unknown_pua_counts": unknown_pua,
        "intracluster_spaces": spacing_issues,
        "leaked_glyph_name_count": leaked_glyph_name_count,
        "symbol_mapped_char_count": symbol_mapped_char_count,
        "used_fonts_needing_map_review": sorted(used_fonts_needing_map_review),
        "order_suspects": upward_jumps,
        "warnings": warnings,
        "source_operations": dict(sorted(operations.items())),
        "source_string_bytes": source_bytes,
    }


def extract_pdf(path: Path, diagnostics_dir: Path | None = None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Extract all pages from a PDF; optionally write full diagnostic artifacts."""
    pdf_bytes = path.read_bytes()
    pdf_hash = hashlib.sha256(pdf_bytes).hexdigest()
    reader = PdfReader(path)
    inventory: dict[str, Any] = {}
    pages: list[dict[str, Any]] = []
    warning_counts: Counter[str] = Counter()
    unknown_pua_totals: Counter[str] = Counter()
    leaked_glyph_name_total = 0
    symbol_mapped_char_total = 0

    for number, page in enumerate(reader.pages, 1):
        data = extract_page(page, number, inventory)
        pages.append(data)
        warning_counts.update(data["warnings"])
        unknown_pua_totals.update(data["unknown_pua_counts"])
        leaked_glyph_name_total += data["leaked_glyph_name_count"]
        symbol_mapped_char_total += data["symbol_mapped_char_count"]

    summary: dict[str, Any] = {
        "schema_version": 1,
        "input_filename": path.name,
        "input_sha256": pdf_hash,
        "input_bytes": len(pdf_bytes),
        "extractor": "pypdf",
        "extractor_version": pypdf.__version__,
        "decode_policy": "documented PUA_TO_THAI only; unknown codes preserved",
        "pages": len(reader.pages),
        "fonts": len(inventory),
        "warning_counts": dict(sorted(warning_counts.items())),
        "unknown_pua_counts": dict(sorted(unknown_pua_totals.items())),
        "leaked_glyph_name_count": leaked_glyph_name_total,
        "symbol_mapped_char_count": symbol_mapped_char_total,
    }

    if diagnostics_dir is not None:
        diagnostics_dir.mkdir(parents=True, exist_ok=True)
        with (
            (diagnostics_dir / "pages.jsonl").open("w", encoding="utf-8") as pages_file,
            (diagnostics_dir / "raw.txt").open("w", encoding="utf-8") as raw_file,
            (diagnostics_dir / "decoded.txt").open("w", encoding="utf-8") as decoded_file,
        ):
            for idx, page_data in enumerate(pages, 1):
                pages_file.write(
                    json.dumps(page_data, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
                )
                if idx > 1:
                    raw_file.write("\f")
                    decoded_file.write("\f")
                raw_file.write(page_data["raw_text"])
                decoded_file.write(page_data["decoded_text"])
        _write_json(diagnostics_dir / "fonts.json", inventory)
        _write_json(diagnostics_dir / "summary.json", summary)

    return pages, summary
