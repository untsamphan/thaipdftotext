"""PDF text extraction with font, ToUnicode CMap, and layout diagnostics."""

from __future__ import annotations

import hashlib
import json
import re
import threading
from collections import Counter
from collections.abc import Callable, Sequence
from itertools import pairwise
from pathlib import Path
from typing import Any

import pypdf
import pypdf._text_extraction as _pypdf_text_extraction
import pypdf._text_extraction._text_extractor as _pypdf_text_extractor
from pypdf import PdfReader
from pypdf.generic import IndirectObject, NameObject

from thaipdftotext.cmap import _parse_tounicode_maps, parse_cmap_source_ranges
from thaipdftotext.decode import (
    count_codepoints,
    decode_glyphs,
    is_c1_control,
    is_pua,
    is_reserved_thai_codepoint,
)
from thaipdftotext.normalize import find_intracluster_spaces
from thaipdftotext.recovery import (
    DEFAULT_RECOVERY_RULES,
    THAI_NUMERAL_ASCII_RULE_ID,
    TYPE1_GID_OUTLINE_RULE_ID,
    VERIFIED_NON_THAI_GLYPH_NAMES,
    FontContext,
    OutlineDiagnosticsSink,
    RawTextRun,
    RecoveryAction,
    RecoveryRule,
    make_macthai_symbol_recovery_rule,
    make_thai_numeral_ascii_recovery_rule,
    make_type0_nikhahit_recovery_rule,
    make_type0_outline_model_recovery_rule,
    make_type0_outline_recovery_rule,
    make_type1_macthai_outline_recovery_rule,
    reset_active_outline_diagnostics,
    set_active_outline_diagnostics,
)
from thaipdftotext.recovery.rules import _font_analysis_scope, _FontAnalysisCache
from thaipdftotext.ttf import _extract_type0_fontfile2_bytes, _resolve_dict

__all__ = [
    "DEFAULT_RECOVERY_RULES",
    "LEAKED_GLYPH_NAME_RE",
    "STANDARD_TYPOGRAPHIC_PUNCTUATION",
    "SYMBOL_MAPPED_MAX_THAI_RATIO",
    "SYMBOL_MAPPED_MIN_CHARS",
    "SYMBOL_MAPPED_MIN_RATIO",
    "VERIFIED_NON_THAI_GLYPH_NAMES",
    "FontContext",
    "RawTextRun",
    "RecoveryAction",
    "RecoveryRule",
    "_extract_type0_fontfile2_bytes",
    "_parse_tounicode_maps",
    "_resolve_dict",
    "extract_page",
    "extract_pdf",
    "make_macthai_symbol_recovery_rule",
    "make_thai_numeral_ascii_recovery_rule",
    "make_type0_nikhahit_recovery_rule",
    "make_type0_outline_model_recovery_rule",
    "make_type0_outline_recovery_rule",
    "make_type1_macthai_outline_recovery_rule",
    "parse_cmap_source_ranges",
]

_PYPDF_TEXT_OPERANDS_LOCK = threading.Lock()

LEAKED_GLYPH_NAME_RE = re.compile(r"/afii[0-9()]+;?|/f[0-9a-fA-F()]{2,4};")
STANDARD_TYPOGRAPHIC_PUNCTUATION = frozenset("\u2018\u2019\u201c\u201d\u2013\u2014\u2022\u2026")
SYMBOL_MAPPED_MIN_CHARS = 20
SYMBOL_MAPPED_MAX_THAI_RATIO = 0.05
SYMBOL_MAPPED_MIN_RATIO = 0.30
OCR_GARBAGE_MIN_CHARS = 10
OCR_GARBAGE_MIN_PUNCT_RATIO = 0.35
_CONTENTS_DOT_LEADER_RE = re.compile(r"(?m)(?<=[A-Za-z])[ \t]*(\.{4,})(?=[ \t]*[0-9]+[ \t]*\r?$)")
_UNEXPECTED_C0_RE = re.compile(r"[\x00-\x08\x0b\x0e-\x1f]")  # Allow tabs, newlines, and page breaks.
UPWARD_JUMP_FONT_SIZE_FACTOR = 1.5
# Keep cross-operand lookahead within tight kerning (at most 0.05 em).
_TJ_LOOKAHEAD_MAX_ADJUSTMENT = 50


def _is_thai_char(char: str) -> bool:
    code = ord(char)
    return 0x0E00 <= code <= 0x0E7F


def _is_symbol_mapped_char(char: str) -> bool:
    if char in STANDARD_TYPOGRAPHIC_PUNCTUATION:
        return False
    code = ord(char)
    return 0x00A0 <= code <= 0x024F or 0x2010 <= code <= 0x26FF


def _encoding_anomaly_counts(decoded: str) -> dict[str, int]:
    """Count leaked glyph names, Thai chars, and symbol-mapped chars on a page."""
    leaked_glyph_name_count = len(LEAKED_GLYPH_NAME_RE.findall(decoded))
    non_ws_count = 0
    thai_count = 0
    symbol_mapped_char_count = 0
    punct_sym_count = 0
    for char in decoded:
        if char.isspace():
            continue
        non_ws_count += 1
        if _is_thai_char(char):
            thai_count += 1
        else:
            if not char.isalnum():
                punct_sym_count += 1
            if _is_symbol_mapped_char(char):
                symbol_mapped_char_count += 1
    return {
        "leaked_glyph_name_count": leaked_glyph_name_count,
        "non_ws_count": non_ws_count,
        "thai_count": thai_count,
        "symbol_mapped_char_count": symbol_mapped_char_count,
        "punct_sym_count": punct_sym_count,
    }


def _suspect_ocr_garbage(decoded: str, non_ws_count: int, punct_sym_count: int) -> bool:
    if non_ws_count < OCR_GARBAGE_MIN_CHARS or punct_sym_count / non_ws_count < OCR_GARBAGE_MIN_PUNCT_RATIO:
        return False
    # Dot leaders between Latin text and a page number are layout, not evidence of OCR errors.
    leader_dots = sum(len(match[1]) for match in _CONTENTS_DOT_LEADER_RE.finditer(decoded))
    remaining = non_ws_count - leader_dots
    return remaining >= OCR_GARBAGE_MIN_CHARS and (punct_sym_count - leader_dots) / remaining >= OCR_GARBAGE_MIN_PUNCT_RATIO


def _write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")


def _extract_encoding_differences(font: dict[str, Any]) -> dict[int, str]:
    """Extract explicit byte-code -> glyph-name mappings from /Encoding /Differences."""
    enc = _resolve_dict(font.get("/Encoding"))
    if enc is None:
        return {}
    raw_diffs = enc.get("/Differences")
    diffs = raw_diffs.get_object() if raw_diffs is not None and hasattr(raw_diffs, "get_object") else raw_diffs
    if not isinstance(diffs, list):
        return {}
    mapping: dict[int, str] = {}
    code = 0
    for item in diffs:
        item_obj = item.get_object() if hasattr(item, "get_object") else item
        if isinstance(item_obj, int) and not isinstance(item_obj, bool):
            code = item_obj
        elif isinstance(item_obj, NameObject):
            mapping[code] = str(item_obj)
            code += 1
    return mapping


def _build_font_context(resource_name: str, font: dict[str, Any], scope_path: tuple[str, ...]) -> FontContext:
    """Build FontContext including /Encoding /Differences and ToUnicode CMap."""
    cmap = font.get("/ToUnicode")
    if cmap is not None:
        cmap_obj = cmap.get_object() if hasattr(cmap, "get_object") else cmap
        map_bytes = cmap_obj.get_data() if cmap_obj is not None else b""
        to_unicode_sha256: str | None = hashlib.sha256(map_bytes).hexdigest()
        to_unicode_cmap: str | None = map_bytes.decode("latin-1")
    else:
        to_unicode_sha256 = None
        to_unicode_cmap = None
    enc_raw = font.get("/Encoding", "")
    enc_obj = enc_raw.get_object() if hasattr(enc_raw, "get_object") else enc_raw
    encoding_label = str(enc_obj.get("/BaseEncoding", "")) if isinstance(enc_obj, dict) else str(enc_obj)
    return FontContext(
        resource_name=resource_name,
        base_font=str(font.get("/BaseFont", "")),
        subtype=str(font.get("/Subtype", "")),
        encoding=encoding_label,
        font_dict=font,
        differences=_extract_encoding_differences(font),
        to_unicode_cmap=to_unicode_cmap,
        to_unicode_sha256=to_unicode_sha256,
        scope_path=scope_path,
    )


def _operand_raw_bytes(value: Any) -> bytes:
    """Return exact raw source bytes from a pypdf content-stream string operand."""
    if hasattr(value, "original_bytes"):
        return bytes(value.original_bytes)
    if isinstance(value, bytes):
        return bytes(value)
    return str(value).encode("latin-1")


def _tj_lookahead(strings: Sequence[Any], start: int) -> tuple[bytes, ...]:
    """Capture prefixes for two following glyphs, preserving string boundaries."""
    prefixes: list[bytes] = []
    adjustment = 0.0
    for idx in range(start, len(strings)):
        value = strings[idx]
        if isinstance(value, (int, float)):
            adjustment += abs(float(value))
            if adjustment > _TJ_LOOKAHEAD_MAX_ADJUSTMENT:
                break
        elif isinstance(value, (str, bytes)) and not isinstance(value, NameObject):
            prefix = _operand_raw_bytes(value)[:4]
            if prefix:
                prefixes.append(prefix)
                if len(prefixes) == 2 or len(prefix) == 4:
                    break
                adjustment = 0.0
        else:
            break
    return tuple(prefixes)


class _ScopeFrame:
    """Active resource and graphics-state font scope (page or nested /Form XObject)."""

    def __init__(self, resources: dict[str, Any] | None, scope_path: tuple[str, ...]) -> None:
        self.resources = resources
        self.scope_path = scope_path
        self.font_name: str | None = None
        self.font_size: float = 0.0
        self.font_cache: dict[str, FontContext | None] = {}
        self.gs_stack: list[tuple[str | None, float]] = []

    def current_font(self) -> FontContext | None:
        if self.font_name is None:
            return None
        if self.font_name not in self.font_cache:
            fonts = _resolve_dict(self.resources.get("/Font")) if self.resources is not None else None
            font = _resolve_dict(fonts.get(self.font_name)) if fonts is not None else None
            self.font_cache[self.font_name] = (
                _build_font_context(self.font_name, font, self.scope_path) if font is not None else None
            )
        return self.font_cache[self.font_name]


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


def _extract_with_recovered_runs(page: Any, overrides: dict[tuple[int, int], str]) -> str:
    """Replay page extraction through pypdf's own layout engine, substituting only recovered runs."""
    replay_op_idx = 0
    active_overrides: list[tuple[Any, str | None]] = []

    def before_replay(operator: bytes, operands: Any, cm: Any, tm: Any) -> None:
        nonlocal replay_op_idx, active_overrides
        if operator not in (b"Tj", b"TJ", b"'", b'"'):
            return
        op_idx = replay_op_idx
        replay_op_idx += 1
        strings = operands[0] if operator == b"TJ" else [operands[-1]]
        entries: list[tuple[Any, str | None]] = []
        str_idx = 0
        for value in strings:
            if isinstance(value, (str, bytes)) and not isinstance(value, NameObject):
                entries.append((value, overrides.get((op_idx, str_idx))))
                str_idx += 1
        active_overrides = entries

    def after_replay(operator: bytes, operands: Any, cm: Any, tm: Any) -> None:
        nonlocal active_overrides
        if operator in (b"Tj", b"TJ", b"'", b'"'):
            active_overrides = []

    with _PYPDF_TEXT_OPERANDS_LOCK:
        orig_get_text_operands = _pypdf_text_extractor.get_text_operands

        def wrapped_get_text_operands(
            operands: list[Any],
            cm_matrix: list[float],
            tm_matrix: list[float],
            font: Any,
            orientations: tuple[int, ...],
        ) -> tuple[str, bool, float]:
            text, is_str_operands, widths = orig_get_text_operands(
                operands, cm_matrix, tm_matrix, font, orientations
            )
            if operands and active_overrides and type(operands[0]) is not str:
                expected_obj, override_text = active_overrides[0]
                if operands[0] is expected_obj:
                    active_overrides.pop(0)
                    if override_text is not None:
                        matrix = _pypdf_text_extraction.mult(tm_matrix, cm_matrix)
                        if _pypdf_text_extraction.orient(matrix) in orientations:
                            return override_text, True, widths
            return text, is_str_operands, widths

        _pypdf_text_extractor.get_text_operands = wrapped_get_text_operands  # type: ignore[assignment]
        try:
            return page.extract_text(visitor_operand_before=before_replay, visitor_operand_after=after_replay) or ""
        finally:
            _pypdf_text_extractor.get_text_operands = orig_get_text_operands


def _merge_outline_diagnostics(inventory: dict[str, Any], sink: OutlineDiagnosticsSink) -> None:
    """Attach abstained/tofu outline diagnostics to matching inventory entries in fonts.json."""
    if not sink:
        return
    by_font: dict[tuple[str, str | None], dict[str, Any]] = {}
    for entry in inventory.values():
        by_font[(str(entry.get("base_font", "")), entry.get("to_unicode_sha256"))] = entry
    for (base_font, cmap_sha, _), diag in sink.items():
        target = by_font.get((base_font, cmap_sha))
        if target is None:
            continue
        existing = target.setdefault(
            "outline_diagnostics",
            {
                "rule_id": diag["rule_id"],
                "tofu_box_count": 0,
                "abstained_count": 0,
                "glyphs": {},
            },
        )
        glyphs: dict[str, dict[str, Any]] = existing["glyphs"]
        for code_key, g_diag in diag["glyphs"].items():
            if code_key not in glyphs:
                glyphs[code_key] = g_diag
                if g_diag["status"] == "tofu_box":
                    existing["tofu_box_count"] += 1
                else:
                    existing["abstained_count"] += 1


def extract_page(
    page: Any,
    pdf_page: int,
    inventory: dict[str, Any],
    *,
    recovery_rules: Sequence[RecoveryRule] = DEFAULT_RECOVERY_RULES,
    run_observer: Callable[[RawTextRun], None] | None = None,
    _font_analysis_cache: _FontAnalysisCache | None = None,
) -> dict[str, Any]:
    """Extract one PDF page with raw/decoded text, font inventory, and anomaly warnings."""
    font_keys = _collect_fonts(page, inventory)
    runs: list[dict[str, Any]] = []
    operations: Counter[str] = Counter()
    source_bytes = 0
    nonempty_show_ops = 0
    used_fonts_needing_map_review: set[str] = set()
    scope_stack: list[_ScopeFrame] = [_ScopeFrame(_resolve_dict(page.get("/Resources")), ())]
    do_stack: list[tuple[bool, tuple[int, int] | int | None]] = []
    active_form_ids: set[tuple[int, int] | int] = set()
    rules_applied: Counter[str] = Counter()
    recovered_runs = 0
    recovered_chars = 0
    show_op_idx = 0
    recovered_overrides: dict[tuple[int, int], str] = {}

    def before(operator: bytes, operands: Any, cm: Any, tm: Any) -> None:
        nonlocal source_bytes, nonempty_show_ops, recovered_runs, recovered_chars, show_op_idx
        frame = scope_stack[-1]
        if operator == b"q":
            frame.gs_stack.append((frame.font_name, frame.font_size))
            return
        if operator == b"Q":
            if frame.gs_stack:
                frame.font_name, frame.font_size = frame.gs_stack.pop()
            return
        if operator == b"Tf":
            if len(operands) >= 2:
                frame.font_name = str(operands[0])
                try:
                    frame.font_size = float(operands[1])
                except (TypeError, ValueError):
                    pass
            return
        if operator not in (b"Tj", b"TJ", b"'", b'"', b"Do"):
            return
        operations[operator.decode("ascii")] += 1
        if operator == b"Do":
            pushed = False
            pushed_id: tuple[int, int] | int | None = None
            if operands and frame.resources is not None:
                xobjects = _resolve_dict(frame.resources.get("/XObject"))
                ref = xobjects.get(operands[0]) if xobjects is not None else None
                if ref is not None:
                    form_id: tuple[int, int] | int = (
                        (ref.idnum, ref.generation) if isinstance(ref, IndirectObject) else id(ref)
                    )
                    xobject = _resolve_dict(ref)
                    if (
                        xobject is not None
                        and str(xobject.get("/Subtype", "")) == "/Form"
                        and form_id not in active_form_ids
                    ):
                        child_resources = _resolve_dict(xobject.get("/Resources"))
                        if child_resources is None:
                            child_resources = frame.resources
                        scope_stack.append(_ScopeFrame(child_resources, (*frame.scope_path, str(operands[0]))))
                        active_form_ids.add(form_id)
                        pushed = True
                        pushed_id = form_id
            do_stack.append((pushed, pushed_id))
            return
        op_idx = show_op_idx
        show_op_idx += 1
        strings = operands[0] if operator == b"TJ" else [operands[-1]]
        has_bytes = False
        need_runs = run_observer is not None or bool(recovery_rules)
        font_ctx = frame.current_font() if need_runs else None
        op_name = operator.decode("ascii")
        cm_tuple = tuple(float(x) for x in cm) if need_runs else ()
        tm_tuple = tuple(float(x) for x in tm) if need_runs else ()
        str_idx = 0
        for operand_idx, value in enumerate(strings):
            if isinstance(value, (str, bytes)) and not isinstance(value, NameObject):
                raw_bytes = _operand_raw_bytes(value)
                source_bytes += len(raw_bytes)
                if raw_bytes:
                    has_bytes = True
                if need_runs:
                    run = RawTextRun(
                        operator=op_name,
                        raw_bytes=raw_bytes,
                        font=font_ctx,
                        font_size=frame.font_size,
                        cm=cm_tuple,
                        tm=tm_tuple,
                        scope_path=frame.scope_path,
                        following_tj_bytes=(
                            _tj_lookahead(strings, operand_idx + 1)
                            if operator == b"TJ" and font_ctx is not None and font_ctx.subtype == "/Type0"
                            else ()
                        ),
                    )
                    if run_observer is not None:
                        run_observer(run)
                    for rule in recovery_rules:
                        action = rule(run)
                        if action is not None:
                            rules_applied[action.rule_id] += action.count
                            if action.extra_rule_counts:
                                for extra_id, extra_count in action.extra_rule_counts.items():
                                    rules_applied[extra_id] += extra_count
                            recovered_runs += 1
                            recovered_chars += len(action.recovered_text)
                            recovered_overrides[(op_idx, str_idx)] = action.recovered_text
                            break
                str_idx += 1
        if has_bytes:
            nonempty_show_ops += 1

    def after(operator: bytes, operands: Any, cm: Any, tm: Any) -> None:
        if operator == b"Do" and do_stack:
            pushed, form_id = do_stack.pop()
            if pushed:
                scope_stack.pop()
                if form_id is not None:
                    active_form_ids.discard(form_id)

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

    outline_diag_sink: OutlineDiagnosticsSink = {}
    with _font_analysis_scope(_font_analysis_cache):
        diag_token = set_active_outline_diagnostics(outline_diag_sink)
        try:
            raw = page.extract_text(visitor_text=visitor, visitor_operand_before=before, visitor_operand_after=after) or ""
        finally:
            reset_active_outline_diagnostics(diag_token)
    _merge_outline_diagnostics(inventory, outline_diag_sink)
    decoded_source = _extract_with_recovered_runs(page, recovered_overrides) if recovered_runs > 0 else raw
    decoded = decode_glyphs(decoded_source)
    unknown_pua = count_codepoints("".join(char for char in decoded if is_pua(char)))
    c0_controls = count_codepoints("".join(_UNEXPECTED_C0_RE.findall(decoded)))
    c1_controls = count_codepoints("".join(char for char in decoded if is_c1_control(char)))
    reserved_thai = count_codepoints("".join(char for char in decoded if is_reserved_thai_codepoint(char)))
    replacement_character_count = decoded.count("\ufffd")
    outline_abstained_glyphs: list[dict[str, str]] = []
    unresolved_gid_count = 0
    for (font_base_font, _sha, _identity), diag in outline_diag_sink.items():
        is_gid = diag["rule_id"] == TYPE1_GID_OUTLINE_RULE_ID
        for code_key, g_diag in diag.get("glyphs", {}).items():
            if is_gid:
                unresolved_gid_count += g_diag["occurrences"]
            if is_gid or g_diag.get("status") == "abstained":
                declared = g_diag.get("declared_char")
                item: dict[str, str] = {
                    "font_base_font": font_base_font,
                    "code_key": code_key,
                    "reason": str(g_diag.get("reason", "")),
                }
                if isinstance(declared, str) and declared:
                    item["codepoint"] = f"U+{ord(declared[0]):04X}" if len(declared) == 1 else declared
                if is_gid:
                    item["glyph_name"] = declared
                outline_abstained_glyphs.append(item)
    spacing_issues = find_intracluster_spaces(decoded)
    anomaly = _encoding_anomaly_counts(decoded)
    leaked_glyph_name_count = anomaly["leaked_glyph_name_count"] + unresolved_gid_count
    non_ws_count = anomaly["non_ws_count"]
    thai_count = anomaly["thai_count"]
    symbol_mapped_char_count = anomaly["symbol_mapped_char_count"]
    punct_sym_count = anomaly["punct_sym_count"]

    warnings: list[str] = []
    if unknown_pua:
        warnings.append("unknown_private_use_characters")
    if c0_controls:
        warnings.append("c0_control_character")
    if c1_controls:
        warnings.append("c1_control_character")
    if reserved_thai:
        warnings.append("reserved_thai_codepoint")
    if replacement_character_count:
        warnings.append("replacement_character")
    if outline_abstained_glyphs:
        warnings.append("outline_glyph_abstained")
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
    if thai_count == 0 and _suspect_ocr_garbage(decoded, non_ws_count, punct_sym_count):
        warnings.append("ocr_garbage_suspected")

    positions = [run for run in runs if run["raw_text"].strip()]
    upward_jumps = [
        {"from_tm": prev["tm"], "to_tm": curr["tm"]}
        for prev, curr in pairwise(positions)
        if curr["tm"][5] - prev["tm"][5]
        > max(prev["font_size"], curr["font_size"], 1.0) * UPWARD_JUMP_FONT_SIZE_FACTOR
    ]
    if upward_jumps:
        warnings.append("content_stream_upward_jump")
    if THAI_NUMERAL_ASCII_RULE_ID in rules_applied:
        warnings.append(THAI_NUMERAL_ASCII_RULE_ID)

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
        "c0_control_counts": c0_controls,
        "c1_control_counts": c1_controls,
        "reserved_thai_counts": reserved_thai,
        "replacement_character_count": replacement_character_count,
        "outline_abstained_glyphs": outline_abstained_glyphs,
        "intracluster_spaces": spacing_issues,
        "leaked_glyph_name_count": leaked_glyph_name_count,
        "symbol_mapped_char_count": symbol_mapped_char_count,
        "used_fonts_needing_map_review": sorted(used_fonts_needing_map_review),
        "order_suspects": upward_jumps,
        "warnings": warnings,
        "source_operations": dict(sorted(operations.items())),
        "source_string_bytes": source_bytes,
        "recovery_provenance": {
            "rules_applied": dict(sorted(rules_applied.items())),
            "recovered_runs": recovered_runs,
            "recovered_chars": recovered_chars,
        },
    }


def extract_pdf(
    path: Path,
    diagnostics_dir: Path | None = None,
    *,
    recovery_rules: Sequence[RecoveryRule] = DEFAULT_RECOVERY_RULES,
    run_observer: Callable[[RawTextRun], None] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Extract all pages from a PDF; optionally write full diagnostic artifacts."""
    pdf_bytes = path.read_bytes()
    pdf_hash = hashlib.sha256(pdf_bytes).hexdigest()
    reader = PdfReader(path)
    inventory: dict[str, Any] = {}
    font_analysis_cache: _FontAnalysisCache = {}
    pages: list[dict[str, Any]] = []
    warning_counts: Counter[str] = Counter()
    unknown_pua_totals: Counter[str] = Counter()
    c0_control_totals: Counter[str] = Counter()
    c1_control_totals: Counter[str] = Counter()
    reserved_thai_totals: Counter[str] = Counter()
    leaked_glyph_name_total = 0
    symbol_mapped_char_total = 0
    recovery_rules_total: Counter[str] = Counter()
    recovered_runs_total = 0
    recovered_chars_total = 0
    pages_with_recovery = 0

    for number, page in enumerate(reader.pages, 1):
        data = extract_page(
            page,
            number,
            inventory,
            recovery_rules=recovery_rules,
            run_observer=run_observer,
            _font_analysis_cache=font_analysis_cache,
        )
        pages.append(data)
        warning_counts.update(data["warnings"])
        unknown_pua_totals.update(data["unknown_pua_counts"])
        c0_control_totals.update(data["c0_control_counts"])
        c1_control_totals.update(data["c1_control_counts"])
        reserved_thai_totals.update(data["reserved_thai_counts"])
        leaked_glyph_name_total += data["leaked_glyph_name_count"]
        symbol_mapped_char_total += data["symbol_mapped_char_count"]
        prov = data["recovery_provenance"]
        recovery_rules_total.update(prov["rules_applied"])
        recovered_runs_total += prov["recovered_runs"]
        recovered_chars_total += prov["recovered_chars"]
        if prov["recovered_runs"] > 0:
            pages_with_recovery += 1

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
        "c0_control_counts": dict(sorted(c0_control_totals.items())),
        "c1_control_counts": dict(sorted(c1_control_totals.items())),
        "reserved_thai_counts": dict(sorted(reserved_thai_totals.items())),
        "leaked_glyph_name_count": leaked_glyph_name_total,
        "symbol_mapped_char_count": symbol_mapped_char_total,
        "recovery_provenance": {
            "rules_applied": dict(sorted(recovery_rules_total.items())),
            "recovered_runs": recovered_runs_total,
            "recovered_chars": recovered_chars_total,
            "pages_with_recovery": pages_with_recovery,
        },
    }

    outline_tofu_total = 0
    outline_abstained_total = 0
    outline_diag_fonts = 0
    for entry in inventory.values():
        odiag = entry.get("outline_diagnostics")
        if isinstance(odiag, dict):
            outline_diag_fonts += 1
            outline_tofu_total += int(odiag.get("tofu_box_count", 0))
            outline_abstained_total += int(odiag.get("abstained_count", 0))
    if outline_diag_fonts > 0:
        summary["outline_diagnostics"] = {
            "fonts_with_diagnostics": outline_diag_fonts,
            "tofu_box_count": outline_tofu_total,
            "abstained_count": outline_abstained_total,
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
