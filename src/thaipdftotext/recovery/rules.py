"""Raw-byte recovery rule types, implementations, and default ordering."""

from __future__ import annotations

import contextvars
import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, TypeVar, cast

from pypdf._cmap import _parse_encoding
from pypdf.generic import DictionaryObject

from thaipdftotext.cmap import _parse_single_byte_tounicode, _parse_tounicode_maps
from thaipdftotext.decode import (
    PUA_TO_THAI,
    decode_glyphs,
    is_c1_control,
    is_pua,
    is_reserved_thai_codepoint,
)
from thaipdftotext.outline.extract import extract_font_glyphs, extract_type0_glyphs, extract_type1_cff_glyphs_and_empty
from thaipdftotext.outline.features import (
    estimate_font_slant,
    estimate_font_vertical_metrics,
    extract_calibrated_hybrid,
    is_tofu_box,
)
from thaipdftotext.outline.model import (
    OutlineModel,
    apply_mllr_shift,
    choose_orthographic_candidate,
    compute_nearest_k3_mllr,
    is_thai_char,
    load_default_model,
    predict_ensemble,
    solve_type1_cff_hungarian,
)
from thaipdftotext.recovery.data import (
    AFFECTED_TYPE0_OUTLINE_TO_UNICODE_SHA256,
    AFII_MAI_HAN_AKAT_SWAPPED,
    AFII_SARA_A_SWAPPED,
    AFII_THAI_MAX,
    AFII_THAI_MIN,
    ASCII_TO_THAI_DIGIT,
    BUCKET_C_EXCLUDED_TO_UNICODE_SHA256,
    DEFAULT_OUTLINE_MIN_MARGIN,
    DEFAULT_OUTLINE_MIN_PROB,
    DEFAULT_OUTLINE_MIN_SIM,
    DEFAULT_THAI_NUMERAL_MIN_CONSENSUS,
    DEFAULT_THAI_NUMERAL_MIN_DIGITS,
    LEAKED_GLYPH_NAME_RULE_ID,
    MACTHAI_EXTENDED_BYTE_TO_UNICODE,
    MACTHAI_SYMBOL_MAPPED_RULE_ID,
    NIKHAHIT_GEOMETRIC_CRITERIA,
    THAI_NUMERAL_ASCII_RULE_ID,
    TRUETYPE_POST_UNI_RULE_ID,
    TYPE0_NIKHAHIT_RULE_ID,
    TYPE0_OUTLINE_MAP_RULE_ID,
    TYPE0_OUTLINE_MODEL_RULE_ID,
    TYPE0_WINGDINGS_GLYF_RULE_ID,
    TYPE1_CFF_EMPTY_SPACE_RULE_ID,
    TYPE1_FFFD_DIFFERENCES_RULE_ID,
    TYPE1_GID_OUTLINE_RULE_ID,
    TYPE1_MACTHAI_OUTLINE_RULE_ID,
    VERIFIED_MACTHAI_TO_UNICODE_SHA256,
    VERIFIED_NIKHAHIT_GLYF_SHA256,
    VERIFIED_NON_THAI_GLYPH_NAMES,
    VERIFIED_TYPE0_OUTLINE_MAP,
    VERIFIED_WINGDINGS_GLYF_SHA256,
    ZAPFDINGBATS_UNASSIGNED_RULE_ID,
)
from thaipdftotext.ttf import (
    _extract_type0_fontfile2_bytes,
    _inspect_ttf_nikhahit_glyph,
    _raw_ttf_glyf_sha256,
)

_AFII_THAI_RE = re.compile(r"^afii(\d+)$")
_F7XX_HEX_RE = re.compile(r"^f7([0-9a-fA-F]{2})$")
_UNI_GLYPH_NAME_RE = re.compile(r"^uni((?:[0-9A-Fa-f]{4})+)(?:\.[A-Za-z0-9_]+)?$")
_STANDARD_TYPOGRAPHIC_PUNCT = frozenset("\u2018\u2019\u201c\u201d\u2013\u2014\u2022\u2026")
_ASCII_DIGITS = frozenset("0123456789")
_THAI_DIGITS = frozenset(chr(cp) for cp in range(0x0E50, 0x0E5A))
_THAI_CROSS_SCRIPT_MIN_SIM = 0.90
_DIGIT_GLYPH_NAMES: dict[str, str] = {
    "zero": "0",
    "one": "1",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
    "six": "6",
    "seven": "7",
    "eight": "8",
    "nine": "9",
}

OutlineDiagnosticsSink = dict[tuple[str, str | None, int], dict[str, Any]]
_ACTIVE_OUTLINE_DIAGNOSTICS: contextvars.ContextVar[OutlineDiagnosticsSink | None] = contextvars.ContextVar(
    "thaipdftotext_active_outline_diagnostics",
    default=None,
)
_FontAnalysis = TypeVar("_FontAnalysis")
_FontAnalysisCache = dict[tuple[object, int], tuple[dict[str, Any], Any]]
_ACTIVE_FONT_ANALYSIS: contextvars.ContextVar[_FontAnalysisCache | None] = contextvars.ContextVar(
    "thaipdftotext_font_analysis", default=None
)


@contextmanager
def _font_analysis_scope(cache: _FontAnalysisCache | None) -> Iterator[None]:
    token = _ACTIVE_FONT_ANALYSIS.set({} if cache is None else cache)
    try:
        yield
    finally:
        _ACTIVE_FONT_ANALYSIS.reset(token)


def _cached_font_analysis(
    font: FontContext, rule_key: object, analyze: Callable[[], _FontAnalysis]
) -> _FontAnalysis:
    cache = _ACTIVE_FONT_ANALYSIS.get()
    if cache is None:
        return analyze()
    key = (rule_key, id(font.font_dict))
    if key not in cache:
        # Keep the resolved object alive for as long as its identity is a cache key.
        cache[key] = (font.font_dict, analyze())
    return cast(_FontAnalysis, cache[key][1])


def set_active_outline_diagnostics(
    sink: OutlineDiagnosticsSink | None,
) -> contextvars.Token[OutlineDiagnosticsSink | None]:
    """Bind a per-page outline diagnostics sink for abstained/tofu candidate reporting."""
    return _ACTIVE_OUTLINE_DIAGNOSTICS.set(sink)


def reset_active_outline_diagnostics(token: contextvars.Token[OutlineDiagnosticsSink | None]) -> None:
    """Restore the previous per-page outline diagnostics sink."""
    _ACTIVE_OUTLINE_DIAGNOSTICS.reset(token)


@dataclass(frozen=True)
class FontContext:
    """Resolved font metadata active for a text-showing run."""

    resource_name: str
    base_font: str
    subtype: str
    encoding: str
    font_dict: dict[str, Any]
    differences: dict[int, str]
    to_unicode_cmap: str | None
    to_unicode_sha256: str | None
    scope_path: tuple[str, ...]


@dataclass(frozen=True)
class RawTextRun:
    """Single raw-byte text-showing operand captured during page extraction."""

    operator: str
    raw_bytes: bytes
    font: FontContext | None
    font_size: float
    cm: tuple[float, ...]
    tm: tuple[float, ...]
    scope_path: tuple[str, ...]
    following_tj_bytes: tuple[bytes, ...] = ()


@dataclass(frozen=True)
class RecoveryAction:
    """Outcome reported when a recovery rule decodes a RawTextRun."""

    rule_id: str
    recovered_text: str
    count: int = 1
    font_base_font: str = ""
    detail: str | None = None
    extra_rule_counts: dict[str, int] | None = None


RecoveryRule = Callable[[RawTextRun], RecoveryAction | None]


def _resolve_uni_glyph_name(glyph_name: str) -> str | None:
    """Resolve explicit /uniXXXX(.variant) or ligature /uniXXXXYYYY glyph names to Unicode."""
    cleaned = glyph_name.lstrip("/")
    match = _UNI_GLYPH_NAME_RE.match(cleaned)
    if not match:
        return None
    hex_digits = match.group(1)
    return "".join(chr(int(hex_digits[i : i + 4], 16)) for i in range(0, len(hex_digits), 4))


def _pdf_char_width(font_dict: dict[str, Any], byte_val: int) -> float | None:
    """Return the PDF /Widths advance width for byte_val, or None if unavailable."""
    widths = font_dict.get("/Widths")
    if widths is None:
        return None
    w_obj = widths.get_object() if hasattr(widths, "get_object") else widths
    if not isinstance(w_obj, list):
        return None
    first_char = int(font_dict.get("/FirstChar", 0))
    idx = byte_val - first_char
    if 0 <= idx < len(w_obj):
        val = w_obj[idx]
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return float(val)
    return None


def _resolve_leaked_glyph_name(glyph_name: str, *, char_width: float | None = None) -> str | None:
    """Resolve one /Encoding /Differences glyph name to Unicode if deterministically known.

    Strips leading '/' and trailing ';'. Maps:
    - afii59681..afii59771 -> U+0E01 + (n - 59681).
      For afii59728 / afii59729, prefer the font's PDF /Widths advance width when available
      (width == 0 -> U+0E31 mai han-akat; width > 0 -> U+0E30 sara a; assumes valid font
      widths as verified across all 11 subsets in Bodhidharma.pdf and WatchAndKnow.pdf),
      falling back to the confirmed corpus swap (afii59728 -> U+0E31, afii59729 -> U+0E30)
      when widths are absent.
    - f7xx hex glyph names -> U+F7XX passed through existing PUA_TO_THAI.
    - Only the 7 observed non-Thai names in VERIFIED_NON_THAI_GLYPH_NAMES.
    Returns None for unrecognised or ambiguous glyph names so they remain preserved verbatim.
    """
    cleaned = glyph_name.lstrip("/").rstrip(";")
    if not cleaned:
        return None
    afii_match = _AFII_THAI_RE.match(cleaned)
    if afii_match:
        num = int(afii_match.group(1))
        if num in (AFII_MAI_HAN_AKAT_SWAPPED, AFII_SARA_A_SWAPPED):
            if char_width is not None:
                return "\u0e31" if char_width == 0 else "\u0e30"
            return "\u0e31" if num == AFII_MAI_HAN_AKAT_SWAPPED else "\u0e30"
        if AFII_THAI_MIN <= num <= AFII_THAI_MAX:
            return chr(0x0E01 + (num - AFII_THAI_MIN))
        return None
    f7_match = _F7XX_HEX_RE.match(cleaned)
    if f7_match:
        pua_char = chr(int(f7_match.group(0), 16))
        return PUA_TO_THAI.get(pua_char)
    return VERIFIED_NON_THAI_GLYPH_NAMES.get(cleaned)


def _is_thai_afii_glyph_name(glyph_name: str) -> bool:
    cleaned = glyph_name.lstrip("/").rstrip(";")
    m = _AFII_THAI_RE.match(cleaned)
    if not m:
        return False
    num = int(m.group(1))
    return AFII_THAI_MIN <= num <= AFII_THAI_MAX


def recover_leaked_glyph_names(run: RawTextRun) -> RecoveryAction | None:
    """Recover /afii (with or without trailing semicolon) and /f7xx; glyph names from raw bytes + /Differences."""
    font = run.font
    if font is None or font.subtype != "/TrueType":
        return None
    diffs = font.differences
    if not diffs:
        return None
    has_leaked = any(name.endswith(";") or _is_thai_afii_glyph_name(name) for name in diffs.values())
    tu_map = _parse_single_byte_tounicode(font.to_unicode_cmap, font.to_unicode_sha256)
    tu_20 = tu_map.get(0x20)
    space_doublemap = tu_20 is not None and tu_20 != " "
    if not has_leaked and not (
        space_doublemap and any(b not in tu_map and name == "/space" for b, name in diffs.items())
    ):
        return None
    chars: list[str] = []
    recovered_count = 0
    for byte_val in run.raw_bytes:
        if byte_val in tu_map:
            chars.append(tu_map[byte_val])
            continue
        glyph_name = diffs.get(byte_val)
        if glyph_name is not None:
            resolved = _resolve_leaked_glyph_name(
                glyph_name,
                char_width=_pdf_char_width(font.font_dict, byte_val),
            )
            if resolved is not None:
                chars.append(resolved)
                if (
                    glyph_name.endswith(";")
                    or _is_thai_afii_glyph_name(glyph_name)
                    or (space_doublemap and glyph_name == "/space")
                ):
                    recovered_count += 1
                continue
            chars.append(glyph_name)
            continue
        chars.append(chr(byte_val))
    if recovered_count == 0:
        return None
    return RecoveryAction(
        rule_id=LEAKED_GLYPH_NAME_RULE_ID,
        recovered_text="".join(chars),
        count=recovered_count,
        font_base_font=font.base_font,
    )


def recover_type1_fffd_differences(run: RawTextRun) -> RecoveryAction | None:
    """Recover /Type1 codes using explicit /Differences /uniXXXX names when ToUnicode disagrees or has U+FFFD."""
    font = run.font
    if font is None or font.subtype != "/Type1":
        return None
    diffs = font.differences
    if not diffs:
        return None
    tu_map = _parse_single_byte_tounicode(font.to_unicode_cmap, font.to_unicode_sha256)
    chars: list[str] = []
    recovered_count = 0
    for byte_val in run.raw_bytes:
        tu_val = tu_map.get(byte_val)
        glyph_name = diffs.get(byte_val)
        if glyph_name is not None:
            resolved = _resolve_uni_glyph_name(glyph_name)
            if resolved is not None:
                chars.append(resolved)
                if tu_val != resolved:
                    recovered_count += 1
                continue
        if tu_val is not None:
            chars.append(tu_val)
        else:
            chars.append(chr(byte_val))
    if recovered_count == 0:
        return None
    return RecoveryAction(
        rule_id=TYPE1_FFFD_DIFFERENCES_RULE_ID,
        recovered_text="".join(chars),
        count=recovered_count,
        font_base_font=font.base_font,
    )


def _decode_macthai_symbol_char(char: str) -> tuple[str, bool]:
    """Map one MacRoman-encoded MacThai ToUnicode character to Thai Unicode.

    Returns (decoded_char, was_recovered). ASCII 0x20..0x7E passes through unchanged
    with was_recovered=False.
    """
    code = ord(char)
    if 0x20 <= code <= 0x7E:
        return char, False
    if char == "\u03bc":  # /mu Greek small mu alias -> MacRoman 0xB5 -> ต
        mac_byte = 0xB5
    elif char == "\uf8ff":  # /apple -> MacRoman 0xF0 -> ๐
        mac_byte = 0xF0
    else:
        try:
            encoded = char.encode("mac_roman")
        except UnicodeEncodeError:
            return char, False
        if len(encoded) != 1:
            return char, False
        mac_byte = encoded[0]
    extended = MACTHAI_EXTENDED_BYTE_TO_UNICODE.get(mac_byte)
    if extended is not None:
        return extended, True
    if 0xA1 <= mac_byte <= 0xFB:
        return bytes([mac_byte]).decode("cp874"), True
    return char, False


def make_macthai_symbol_recovery_rule(
    verified_to_unicode_sha256: frozenset[str] = VERIFIED_MACTHAI_TO_UNICODE_SHA256,
) -> RecoveryRule:
    """Build a recovery rule strictly scoped to verified MacRoman-reencoded MacThai /Type1 CMaps."""

    def recover(run: RawTextRun) -> RecoveryAction | None:
        font = run.font
        if (
            font is None
            or font.subtype != "/Type1"
            or font.to_unicode_sha256 is None
            or font.to_unicode_sha256 not in verified_to_unicode_sha256
        ):
            return None
        tu_map = _parse_single_byte_tounicode(font.to_unicode_cmap, font.to_unicode_sha256)
        chars: list[str] = []
        recovered_count = 0
        for byte_val in run.raw_bytes:
            tu_val = tu_map.get(byte_val)
            if tu_val is None:
                chars.append(chr(byte_val))
                continue
            if len(tu_val) == 1:
                decoded_ch, was_recovered = _decode_macthai_symbol_char(tu_val)
                chars.append(decoded_ch)
                if was_recovered:
                    recovered_count += 1
            else:
                chars.append(tu_val)
        if recovered_count == 0:
            return None
        return RecoveryAction(
            rule_id=MACTHAI_SYMBOL_MAPPED_RULE_ID,
            recovered_text="".join(chars),
            count=recovered_count,
            font_base_font=font.base_font,
        )

    return recover


def make_type0_nikhahit_recovery_rule(
    verified_fingerprints: frozenset[str] = VERIFIED_NIKHAHIT_GLYF_SHA256,
    *,
    excluded_to_unicode_sha256: frozenset[str] = BUCKET_C_EXCLUDED_TO_UNICODE_SHA256,
) -> RecoveryRule:
    """Build a recovery rule for /Type0 U+FFFD codes matching verified nikhahit glyf outlines."""

    def recover(run: RawTextRun) -> RecoveryAction | None:
        font = run.font
        if font is None or font.subtype != "/Type0":
            return None
        if font.to_unicode_sha256 is not None and font.to_unicode_sha256 in excluded_to_unicode_sha256:
            return None
        raw_bytes = run.raw_bytes
        if len(raw_bytes) < 2:
            return None
        single_map, two_byte_map = _parse_tounicode_maps(font.to_unicode_cmap, font.to_unicode_sha256)
        if not two_byte_map:
            return None
        tokens = _tokenize_type0_run(raw_bytes, two_byte_map, single_map)
        # Fast exit if this run contains no 2-byte U+FFFD mappings.
        if not any(code is not None and val == "\ufffd" for code, val in tokens):
            return None
        ttf_bytes = _extract_type0_fontfile2_bytes(font.font_dict)
        if ttf_bytes is None:
            return None
        parts: list[str] = []
        recovered_count = 0
        for code, val in tokens:
            if code is not None and val == "\ufffd":
                is_ring, glyf_sha = _inspect_ttf_nikhahit_glyph(ttf_bytes, code, NIKHAHIT_GEOMETRIC_CRITERIA)
                if is_ring and glyf_sha is not None and glyf_sha in verified_fingerprints:
                    parts.append("\u0e4d")
                    recovered_count += 1
                else:
                    parts.append(val)
            else:
                parts.append(val if val is not None else "\ufffd")
        if recovered_count == 0:
            return None
        return RecoveryAction(
            rule_id=TYPE0_NIKHAHIT_RULE_ID,
            recovered_text="".join(parts),
            count=recovered_count,
            font_base_font=font.base_font,
        )

    return recover


def make_type0_outline_recovery_rule(
    outline_map: dict[str, str] = VERIFIED_TYPE0_OUTLINE_MAP,
    *,
    affected_to_unicode_sha256: frozenset[str] = AFFECTED_TYPE0_OUTLINE_TO_UNICODE_SHA256,
) -> RecoveryRule:
    """Build a recovery rule strictly scoped to verified Bucket C /Type0 CMaps."""

    def recover(run: RawTextRun) -> RecoveryAction | None:
        font = run.font
        if (
            font is None
            or font.subtype != "/Type0"
            or font.to_unicode_sha256 is None
            or font.to_unicode_sha256 not in affected_to_unicode_sha256
        ):
            return None
        raw_bytes = run.raw_bytes
        if len(raw_bytes) < 2:
            return None
        single_map, two_byte_map = _parse_tounicode_maps(font.to_unicode_cmap, font.to_unicode_sha256)
        if not two_byte_map:
            return None
        ttf_bytes = _extract_type0_fontfile2_bytes(font.font_dict)
        if ttf_bytes is None:
            return None
        parts: list[str] = []
        recovered_count = 0
        for code, val in _tokenize_type0_run(raw_bytes, two_byte_map, single_map):
            if code is not None and val is not None:
                glyf_sha = _raw_ttf_glyf_sha256(ttf_bytes, code)
                mapped = outline_map.get(glyf_sha) if glyf_sha is not None else None
                if mapped is not None and mapped != val:
                    parts.append(mapped)
                    recovered_count += 1
                else:
                    parts.append(val)
            else:
                parts.append(val if val is not None else "\ufffd")
        if recovered_count == 0:
            return None
        return RecoveryAction(
            rule_id=TYPE0_OUTLINE_MAP_RULE_ID,
            recovered_text="".join(parts),
            count=recovered_count,
            font_base_font=font.base_font,
        )

    return recover


def _has_unmapped_pua_char(text: str | None) -> bool:
    return bool(text and any(is_pua(ch) and ch not in PUA_TO_THAI for ch in text))


def _is_thai_unicode_char(ch: str) -> bool:
    code = ord(ch)
    return 0x0E00 <= code <= 0x0E7F


def _serialize_top3_candidates(ranked: list[tuple[str, float]]) -> list[dict[str, Any]]:
    return [{"char": ch, "prob": round(float(prob), 4)} for ch, prob in ranked[:3]]


def _record_outline_diagnostic(
    font: FontContext,
    *,
    rule_id: str,
    code_key: str,
    status: str,
    reason: str,
    declared_char: str | None,
    max_sim: float,
    prob: float,
    margin: float,
    top3: list[tuple[str, float]],
) -> None:
    sink = _ACTIVE_OUTLINE_DIAGNOSTICS.get()
    if sink is None:
        return
    font_id = (font.base_font, font.to_unicode_sha256, id(font.font_dict))
    entry = sink.setdefault(
        font_id,
        {
            "rule_id": rule_id,
            "tofu_box_count": 0,
            "abstained_count": 0,
            "glyphs": {},
        },
    )
    glyphs: dict[str, dict[str, Any]] = entry["glyphs"]
    if code_key not in glyphs:
        if status == "tofu_box":
            entry["tofu_box_count"] += 1
        else:
            entry["abstained_count"] += 1
        glyphs[code_key] = {
            "status": status,
            "reason": reason,
            "declared_char": declared_char,
            "max_sim": round(float(max_sim), 4),
            "prob": round(float(prob), 4),
            "margin": round(float(margin), 4),
            "top3": _serialize_top3_candidates(top3),
        }
    if rule_id == TYPE1_GID_OUTLINE_RULE_ID:
        glyph = glyphs[code_key]
        glyph["occurrences"] = glyph.get("occurrences", 0) + 1


def _is_ascii_alpha_char(ch: str) -> bool:
    return len(ch) == 1 and ch.isascii() and ch.isalpha()


def _is_thai_cmap_without_ascii_alpha(
    two_byte_map: dict[int, str],
    single_map: dict[int, str],
) -> bool:
    """Return True when a /Type0 CMap maps >=10 distinct Thai chars and no ASCII letters."""
    all_values = (*two_byte_map.values(), *single_map.values())
    if any(_is_ascii_alpha_char(ch) for val in all_values for ch in val):
        return False
    thai_chars = {val for val in two_byte_map.values() if len(val) == 1 and _is_thai_unicode_char(val)}
    return len(thai_chars) >= 10


def _has_thai_only_run_context(left_ctx: str, right_ctx: str) -> bool:
    """Return True when surrounding run context contains Thai chars and no ASCII letters or digits."""
    ctx = left_ctx + right_ctx
    return any(_is_thai_unicode_char(ch) for ch in ctx) and not any(ch.isascii() and ch.isalnum() for ch in ctx)


def _passes_thai_cmap_ascii_lookalike_gate(
    max_sim: float,
    top3: list[tuple[str, float]],
    *,
    min_prob: float,
    min_margin: float,
    min_sim: float = _THAI_CROSS_SCRIPT_MIN_SIM,
) -> bool:
    """Accept a Thai top-1 candidate when only ASCII lookalikes split its top-3 probability mass."""
    if max_sim < min_sim or len(top3) <= 1 or not _is_thai_unicode_char(top3[0][0]):
        return False
    if not all(_is_thai_unicode_char(c) or _is_ascii_alpha_char(c) for c, _ in top3):
        return False
    probs = [float(p) for _, p in top3]
    raw_sum = sum(probs)
    if any(p < 0.0 for p in probs) or raw_sum <= 0.0 or raw_sum > 1.0 + 1e-6:
        return False
    ascii_mass = sum(p for (c, _), p in zip(top3[1:], probs[1:]) if _is_ascii_alpha_char(c))
    if ascii_mass <= 0.0:
        return False
    denom = 1.0 - ascii_mass
    if denom <= 0.0:
        return False
    thai_probs = [min(1.0, p / denom) for (c, _), p in zip(top3, probs) if not _is_ascii_alpha_char(c)]
    top_prob = thai_probs[0]
    residual = max(0.0, 1.0 - sum(thai_probs))
    competitor = max(thai_probs[1], residual) if len(thai_probs) > 1 else residual
    return top_prob >= min_prob and (top_prob - competitor) >= min_margin


def _is_thai_cross_script_split(
    max_sim: float,
    ranked: list[tuple[str, float]],
    *,
    min_margin: float,
    min_sim: float = _THAI_CROSS_SCRIPT_MIN_SIM,
) -> bool:
    """Return True when a high-sim Thai prediction only loses softmax mass to non-Thai lookalikes.

    Example: Thai digit ``๐`` vs Latin ``o``/``O`` (sim >= 0.96, margin >= 0.15, prob ~0.41-0.55).
    Never fires on intra-Thai ambiguities or low-margin predictions.
    """
    if max_sim < min_sim or not ranked:
        return False
    top_char, top_prob = ranked[0]
    if not _is_thai_unicode_char(top_char):
        return False
    margin = float(top_prob - ranked[1][1]) if len(ranked) > 1 else float(top_prob)
    if margin < min_margin:
        return False
    return all(not _is_thai_unicode_char(c) for c, _ in ranked[1:3])


def _passes_outline_gate(
    max_sim: float,
    ranked: list[tuple[str, float]],
    *,
    tau_sim: float,
    min_prob: float,
    min_margin: float,
) -> tuple[bool, str, float, float]:
    """Apply strict (max_sim, prob, margin) abstention gates for runtime recovery."""
    if not ranked:
        return False, "no_candidates", 0.0, 0.0
    prob = float(ranked[0][1])
    margin = float(ranked[0][1] - ranked[1][1]) if len(ranked) > 1 else prob
    if max_sim < tau_sim:
        return False, "ood_low_sim", prob, margin
    if prob < min_prob:
        if _is_thai_cross_script_split(max_sim, ranked, min_margin=min_margin):
            return True, "accepted_thai_cross_script", prob, margin
        return False, "low_prob", prob, margin
    if margin < min_margin:
        return False, "low_margin", prob, margin
    return True, "accepted", prob, margin


def _tokenize_type0_run(
    raw_bytes: bytes,
    two_byte_map: dict[int, str],
    single_map: dict[int, str],
) -> list[tuple[int | None, str | None]]:
    """Tokenize a /Type0 byte run into (two_byte_code_or_None, decoded_val_or_None) pairs."""
    tokens: list[tuple[int | None, str | None]] = []
    idx = 0
    while idx + 1 < len(raw_bytes):
        two_byte_code = (raw_bytes[idx] << 8) | raw_bytes[idx + 1]
        if two_byte_code in two_byte_map:
            tokens.append((two_byte_code, two_byte_map[two_byte_code]))
            idx += 2
        elif raw_bytes[idx] in single_map:
            tokens.append((None, single_map[raw_bytes[idx]]))
            idx += 1
        else:
            tokens.append((two_byte_code, None))
            idx += 2
    if idx < len(raw_bytes):
        tokens.append((None, single_map.get(raw_bytes[idx])))
    return tokens


def _has_reserved_thai_char(text: str) -> bool:
    return any(is_reserved_thai_codepoint(ch) for ch in text)


def _is_space_before_sara_aa(values: list[str | None], pos: int) -> bool:
    if values[pos] != " " or pos + 1 >= len(values):
        return False
    next_value = values[pos + 1]
    return next_value == "า" or (
        next_value in ("่", "้", "๊", "๋") and pos + 2 < len(values) and values[pos + 2] == "า"
    )


def _is_suspect_type0_cmap(
    two_byte_map: dict[int, str],
    single_map: dict[int, str],
    raw_bytes: bytes,
    following_values: tuple[str | None, ...] = (),
) -> bool:
    """Return True if a /Type0 font shows U+FFFD, unmapped PUA, reserved Thai, leaked syllables, suspicious U+0E33 without U+0E4D, or unmapped codes."""
    has_sara_am = False
    has_nikhahit = False
    for mapped in two_byte_map.values():
        if mapped == "\ufffd":
            return True
        if mapped == "\u0e33":
            has_sara_am = True
        elif mapped == "\u0e4d":
            has_nikhahit = True
        if _has_unmapped_pua_char(mapped):
            return True
        if _has_reserved_thai_char(mapped):
            return True
        if len(mapped) > 1 and any(_is_thai_unicode_char(ch) for ch in mapped):
            return True
    if has_sara_am and not has_nikhahit:
        return True
    tokens = _tokenize_type0_run(raw_bytes, two_byte_map, single_map)
    values = [val for _, val in tokens] + list(following_values)
    return any(
        code is not None and (val is None or _is_space_before_sara_aa(values, idx))
        for idx, (code, val) in enumerate(tokens)
    )


def _is_macthai_candidate_cmap(one_byte_map: dict[int, str]) -> bool:
    """Return True if a single-byte /Type1 ToUnicode CMap looks MacRoman/symbol-mapped (non-Thai)."""
    if not one_byte_map:
        return False
    non_ws = 0
    thai_cnt = 0
    has_symbol_or_missing = False
    for val in one_byte_map.values():
        for ch in val:
            if ch.isspace():
                continue
            non_ws += 1
            if _is_thai_unicode_char(ch):
                thai_cnt += 1
                continue
            if ch == "\ufffd" or (is_pua(ch) and ch not in PUA_TO_THAI):
                has_symbol_or_missing = True
                continue
            if ord(ch) >= 0x80 and ch not in _STANDARD_TYPOGRAPHIC_PUNCT:
                if ch in ("\u03bc", "\uf8ff"):
                    has_symbol_or_missing = True
                else:
                    try:
                        enc = ch.encode("mac_roman")
                    except UnicodeEncodeError:
                        continue
                    if len(enc) == 1:
                        has_symbol_or_missing = True
    if not has_symbol_or_missing or non_ws == 0:
        return False
    return (thai_cnt / non_ws) < 0.05


def _analyze_type0_font_outlines(
    font: FontContext,
    two_byte_map: dict[int, str],
    model: OutlineModel,
    tau_sim: float,
) -> dict[int, tuple[bool, float, list[tuple[str, float]]]]:
    """Run Stages 0-3 on a /Type0 font, returning cid -> (is_tofu, max_sim, top3_ranked)."""
    recs = extract_type0_glyphs(font.font_dict)
    if not recs:
        return {}
    tofu_flags = [is_tofu_box(rec) for rec in recs]
    declared: list[str | None] = []
    for rec in recs:
        cid = rec.get("cid")
        val = two_byte_map.get(cid) if isinstance(cid, int) else None
        dec_val = decode_glyphs(val) if val is not None else None
        declared.append(dec_val)
        if (
            dec_val is not None
            and len(dec_val) == 1
            and dec_val != "\ufffd"
            and not _has_unmapped_pua_char(val)
            and "char" not in rec
        ):
            rec["char"] = dec_val

    non_tofu = [r for r, tf in zip(recs, tofu_flags) if not tf]
    slant_k = estimate_font_slant(non_tofu or recs)
    y_base, y_cap = estimate_font_vertical_metrics(non_tofu or recs)
    features = [
        extract_calibrated_hybrid(
            rec,
            slant_k=slant_k,
            y_base=y_base,
            y_cap=y_cap,
            use_rel_y=True,
            use_raster=True,
        )
        for rec in recs
    ]

    clean_items: list[tuple[str, str, list[float]]] = []
    stage2_raw: list[tuple[list[tuple[str, float]], float]] = []
    keys = [f"cid:{rec['cid']}" if "cid" in rec else f"idx:{i}" for i, rec in enumerate(recs)]
    for i, fx in enumerate(features):
        if tofu_flags[i]:
            stage2_raw.append(([], 0.0))
            continue
        ranked, ms = predict_ensemble(model, fx, fx)
        stage2_raw.append((ranked, ms))
        dec = declared[i]
        if (
            dec is not None
            and len(dec) == 1
            and dec != "\ufffd"
            and not _has_unmapped_pua_char(dec)
            and ms >= max(tau_sim, 0.85)
            and ranked
            and ranked[0][0] == dec
        ):
            clean_items.append((keys[i], dec, fx))

    results: dict[int, tuple[bool, float, list[tuple[str, float]]]] = {}
    for i, rec in enumerate(recs):
        cid = rec.get("cid")
        if not isinstance(cid, int):
            continue
        if tofu_flags[i]:
            results[cid] = (True, 0.0, [])
            continue
        delta, used_cons = compute_nearest_k3_mllr(clean_items, keys[i], model.k_by_c)
        if delta is not None:
            fx_adj = apply_mllr_shift(features[i], delta)
            ranked, ms = predict_ensemble(model, fx_adj, fx_adj, used_consonants=used_cons)
        else:
            ranked, ms = stage2_raw[i]
        results[cid] = (False, ms, ranked[:3])
    return results


def _is_double_quote_outline(rec: dict[str, Any]) -> bool:
    """Return True when a CFF glyph outline matches a spacing 2-contour upper-half double quote."""
    if rec.get("nc") != 2 or rec.get("adv_zero"):
        return False
    adv_norm = float(rec.get("adv_norm", 0.0))
    if adv_norm < 0.10:
        return False
    bbox = rec.get("bbox")
    if not isinstance(bbox, (tuple, list)) or len(bbox) != 4:
        return False
    xmin, ymin, _xmax, ymax = (float(v) for v in bbox)
    return xmin >= -0.05 and ymin >= 0.20 and ymax <= 0.65 and (ymax - ymin) <= 0.30


def _macthai_extended_candidate(tu_val: str | None) -> tuple[int, str] | None:
    """Return (mac_byte, mapped_unicode) if tu_val encodes to a MACTHAI_EXTENDED_BYTE_TO_UNICODE slot."""
    if tu_val is None or len(tu_val) != 1:
        return None
    code = ord(tu_val)
    if 0x20 <= code <= 0x7E:
        return None
    try:
        encoded = tu_val.encode("mac_roman")
    except UnicodeEncodeError:
        return None
    if len(encoded) != 1:
        return None
    mac_byte = encoded[0]
    ext_char = MACTHAI_EXTENDED_BYTE_TO_UNICODE.get(mac_byte)
    if ext_char is None:
        return None
    return mac_byte, ext_char


def _analyze_type1_cff_outlines(
    font: FontContext,
    model: OutlineModel,
    tau_sim: float,
    one_byte_map: dict[int, str] | None = None,
) -> tuple[dict[int, tuple[bool, str, float, list[tuple[str, float]], bool]], frozenset[int]] | None:
    """Analyze Type 1 CFF outlines, using MacThai assignment only with encoding evidence.

    Returns (by_byte, empty_bytes) where by_byte maps byte_val ->
    (is_tofu, assigned_char, max_sim, top3_ranked, is_double_quote_outline) and empty_bytes
    holds endchar-only spacing byte codes from the same CFF decompile, or None if not a
    Thai CFF font.
    """
    recs, empty_bytes = extract_type1_cff_glyphs_and_empty(font.font_dict)
    if not recs:
        return None
    tofu_flags = [is_tofu_box(rec) for rec in recs]
    non_tofu_indices = [i for i, tf in enumerate(tofu_flags) if not tf]
    if not non_tofu_indices:
        return None
    sub_recs = [recs[i] for i in non_tofu_indices]
    slant_k = estimate_font_slant(sub_recs)
    y_base, y_cap = estimate_font_vertical_metrics(sub_recs)
    sub_feats = [
        extract_calibrated_hybrid(
            rec,
            slant_k=slant_k,
            y_base=y_base,
            y_cap=y_cap,
            use_rel_y=True,
            use_raster=True,
        )
        for rec in sub_recs
    ]

    # Small MacThai subsets (e.g. 2-glyph UPCDLight containing only 0x8D 'ç' and 0x8E 'é')
    # cannot reach max(3, 60%) Thai votes; verify each glyph directly with predict_ensemble.
    if len(sub_recs) < 3 and one_byte_map is not None:
        quote_matches: list[tuple[int, str]] = []
        for rec in sub_recs:
            byte_val = rec.get("byte_val")
            if not isinstance(byte_val, int) or not _is_double_quote_outline(rec):
                quote_matches = []
                break
            ext_match = _macthai_extended_candidate(one_byte_map.get(byte_val))
            if ext_match is None or ext_match[0] not in (0x8D, 0x8E):
                quote_matches = []
                break
            quote_matches.append((byte_val, ext_match[1]))
        if quote_matches:
            by_byte_q: dict[int, tuple[bool, str, float, list[tuple[str, float]], bool]] = {}
            for (byte_val, ext_char), fx in zip(quote_matches, sub_feats):
                ranked, ms = predict_ensemble(model, fx, fx)
                by_byte_q[byte_val] = (False, ext_char, ms, ranked[:3], True)
            for i, tf in enumerate(tofu_flags):
                if tf:
                    byte_val = recs[i].get("byte_val")
                    if isinstance(byte_val, int):
                        by_byte_q[byte_val] = (True, "", 0.0, [], False)
            return by_byte_q, empty_bytes

    predictions = [predict_ensemble(model, fx, fx) for fx in sub_feats]
    thai_votes = sum(ms >= tau_sim and bool(ranked) and is_thai_char(ranked[0][0]) for ranked, ms in predictions)
    if thai_votes < max(3, int(0.6 * len(sub_recs))):
        return None

    if one_byte_map is None:
        solved = [(ranked[0][0], ms, ranked[:3]) for ranked, ms in predictions]
    else:
        solved = solve_type1_cff_hungarian(model, sub_recs, sub_feats, y_base, y_cap)
    by_byte: dict[int, tuple[bool, str, float, list[tuple[str, float]], bool]] = {}
    for idx, sol in zip(non_tofu_indices, solved):
        byte_val = recs[idx].get("byte_val")
        if isinstance(byte_val, int):
            assigned_char, ms, top3 = sol
            by_byte[byte_val] = (False, assigned_char, ms, top3, _is_double_quote_outline(recs[idx]))
    for i, tf in enumerate(tofu_flags):
        if tf:
            byte_val = recs[i].get("byte_val")
            if isinstance(byte_val, int):
                by_byte[byte_val] = (True, "", 0.0, [], False)
    return by_byte, empty_bytes


def make_type1_macthai_outline_recovery_rule(
    *,
    model: OutlineModel | None = None,
    verified_to_unicode_sha256: frozenset[str] = VERIFIED_MACTHAI_TO_UNICODE_SHA256,
    tau_sim: float = DEFAULT_OUTLINE_MIN_SIM,
    min_prob: float = DEFAULT_OUTLINE_MIN_PROB,
    min_margin: float = DEFAULT_OUTLINE_MIN_MARGIN,
) -> RecoveryRule:
    """Build a confidence/margin-gated outline recovery rule for unseen /Type1 MacThai CFF fonts."""
    cache: dict[
        tuple[str | None, str],
        tuple[dict[int, tuple[bool, str, float, list[tuple[str, float]], bool]], frozenset[int]] | None,
    ] = {}
    cached_model: list[OutlineModel] = []

    def _get_model() -> OutlineModel:
        if model is not None:
            return model
        if not cached_model:
            cached_model.append(load_default_model())
        return cached_model[0]

    def recover(run: RawTextRun) -> RecoveryAction | None:
        font = run.font
        if font is None or font.subtype != "/Type1" or font.to_unicode_cmap is None:
            return None
        if font.to_unicode_sha256 is not None and font.to_unicode_sha256 in verified_to_unicode_sha256:
            return None
        one_byte_map = _parse_single_byte_tounicode(font.to_unicode_cmap, font.to_unicode_sha256)
        if not _is_macthai_candidate_cmap(one_byte_map):
            return None

        cache_key = (font.to_unicode_sha256, font.base_font)
        if cache_key not in cache:
            cache[cache_key] = _analyze_type1_cff_outlines(
                font, _get_model(), tau_sim, one_byte_map=one_byte_map
            )
        analyzed = cache[cache_key]
        if analyzed is None:
            return None
        by_byte, empty_bytes = analyzed

        chars: list[str] = []
        recovered_count = 0
        empty_space_count = 0
        for byte_val in run.raw_bytes:
            tu_val = one_byte_map.get(byte_val)
            fallback = tu_val if tu_val is not None else chr(byte_val)
            entry = by_byte.get(byte_val)
            if entry is None:
                if byte_val in empty_bytes and not fallback.isspace():
                    chars.append(" ")
                    empty_space_count += 1
                    continue
                chars.append(fallback)
                continue
            is_tofu, assigned_char, max_sim, top3, is_quote_outline = entry
            if is_tofu:
                _record_outline_diagnostic(
                    font,
                    rule_id=TYPE1_MACTHAI_OUTLINE_RULE_ID,
                    code_key=f"byte:{byte_val}",
                    status="tofu_box",
                    reason="tofu_box",
                    declared_char=tu_val,
                    max_sim=0.0,
                    prob=0.0,
                    margin=0.0,
                    top3=[],
                )
                chars.append(fallback)
                continue
            # Do not convert ASCII '0'-'9' -> Thai digits '๐'-'๙' in Ticket 04 (deferred to Ticket 05).
            if tu_val is not None and len(tu_val) == 1 and 0x20 <= ord(tu_val) <= 0x7E:
                chars.append(fallback)
                continue
            # Cross-verify declared MacThai extended slots (e.g. 0x8D 'ç' -> “, 0x8E 'é' -> ”)
            # in confirmed MacThai CFF fonts against outline predictions / quote geometry.
            ext_match = _macthai_extended_candidate(tu_val)
            if ext_match is not None and max_sim >= 0.90:
                mac_byte, ext_char = ext_match
                if any(c == ext_char for c, _ in top3) or (mac_byte in (0x8D, 0x8E) and is_quote_outline):
                    chars.append(ext_char)
                    recovered_count += 1
                    continue
            # Cross-verify declared MacThai cp874 slots (e.g. U+00A0 -> MacRoman 0xCA -> 'ส')
            # against the outline model's top-3 when max_sim >= tau_sim and the declared
            # character itself carries meaningful probability.
            if tu_val is not None and len(tu_val) == 1 and max_sim >= tau_sim:
                macthai_char, was_macthai = _decode_macthai_symbol_char(tu_val)
                min_agree_prob = min(min_prob, 0.25)
                if was_macthai and any(c == macthai_char and p >= min_agree_prob for c, p in top3):
                    chars.append(macthai_char)
                    recovered_count += 1
                    continue
            dec_tu = decode_glyphs(tu_val) if tu_val is not None else None
            if dec_tu == assigned_char:
                chars.append(fallback)
                continue

            accepted, reason, prob, margin = _passes_outline_gate(
                max_sim,
                top3,
                tau_sim=tau_sim,
                min_prob=min_prob,
                min_margin=min_margin,
            )
            # When Hungarian resolves a 1-to-1 Thai collision by choosing a Top-3 runner-up,
            # allow it if overall outline similarity passes tau_sim and the assigned candidate
            # retains meaningful probability mass.
            assigned_prob = next((p for c, p in top3 if c == assigned_char), 0.0)
            if (
                not accepted
                and max_sim >= tau_sim
                and top3
                and assigned_char != top3[0][0]
                and assigned_prob >= 0.25
            ):
                accepted = True
                reason = "accepted_hungarian"
                prob = assigned_prob

            if accepted:
                chars.append(assigned_char)
                recovered_count += 1
            else:
                _record_outline_diagnostic(
                    font,
                    rule_id=TYPE1_MACTHAI_OUTLINE_RULE_ID,
                    code_key=f"byte:{byte_val}",
                    status="abstained",
                    reason=reason,
                    declared_char=tu_val,
                    max_sim=max_sim,
                    prob=prob,
                    margin=margin,
                    top3=top3,
                )
                chars.append(fallback)

        if recovered_count == 0 and empty_space_count == 0:
            return None
        if recovered_count == 0:
            return RecoveryAction(
                rule_id=TYPE1_CFF_EMPTY_SPACE_RULE_ID,
                recovered_text="".join(chars),
                count=empty_space_count,
                font_base_font=font.base_font,
            )
        extra = {TYPE1_CFF_EMPTY_SPACE_RULE_ID: empty_space_count} if empty_space_count > 0 else None
        return RecoveryAction(
            rule_id=TYPE1_MACTHAI_OUTLINE_RULE_ID,
            recovered_text="".join(chars),
            count=recovered_count,
            font_base_font=font.base_font,
            extra_rule_counts=extra,
        )

    return recover


def make_type0_outline_model_recovery_rule(
    *,
    model: OutlineModel | None = None,
    tau_sim: float = DEFAULT_OUTLINE_MIN_SIM,
    min_prob: float = DEFAULT_OUTLINE_MIN_PROB,
    min_margin: float = DEFAULT_OUTLINE_MIN_MARGIN,
    ortho_margin_gate: float = 0.45,
    force_verify: bool = False,
) -> RecoveryRule:
    """Build a Stage 0-4 confidence/margin-gated outline recovery rule for unseen /Type0 fonts."""
    rule_key = object()
    cached_model: list[OutlineModel] = []

    def _get_model() -> OutlineModel:
        if model is not None:
            return model
        if not cached_model:
            cached_model.append(load_default_model())
        return cached_model[0]

    def recover(run: RawTextRun) -> RecoveryAction | None:
        font = run.font
        if font is None or font.subtype != "/Type0":
            return None
        raw_bytes = run.raw_bytes
        if len(raw_bytes) < 2:
            return None
        single_map, two_byte_map = _parse_tounicode_maps(font.to_unicode_cmap, font.to_unicode_sha256)
        if not two_byte_map:
            return None
        following_values = tuple(
            val
            for prefix in run.following_tj_bytes
            for _, val in _tokenize_type0_run(prefix, two_byte_map, single_map)
        )[:2]
        if not force_verify and not _is_suspect_type0_cmap(two_byte_map, single_map, raw_bytes, following_values):
            return None

        analysis = _cached_font_analysis(
            font, rule_key, lambda: _analyze_type0_font_outlines(font, two_byte_map, _get_model(), tau_sim)
        )
        if not analysis:
            return None

        # Pre-tokenize run into (code, declared_val) pairs so Stage 4 has left/right context.
        tokens = _tokenize_type0_run(raw_bytes, two_byte_map, single_map)
        values = [val for _, val in tokens] + list(following_values)
        cmap_has_reserved_thai = any(_has_reserved_thai_char(v) for v in two_byte_map.values())
        thai_cmap_without_ascii_alpha = _is_thai_cmap_without_ascii_alpha(two_byte_map, single_map)

        parts: list[str] = []
        recovered_count = 0
        for pos, (code, val) in enumerate(tokens):
            fallback = val if val is not None else "\ufffd"
            if code is None:
                parts.append(fallback)
                continue
            entry = analysis.get(code)
            if entry is None:
                parts.append(fallback)
                continue
            is_tofu, max_sim, top3 = entry
            if is_tofu:
                _record_outline_diagnostic(
                    font,
                    rule_id=TYPE0_OUTLINE_MODEL_RULE_ID,
                    code_key=f"cid:{code}",
                    status="tofu_box",
                    reason="tofu_box",
                    declared_char=val,
                    max_sim=0.0,
                    prob=0.0,
                    margin=0.0,
                    top3=[],
                )
                parts.append(fallback)
                continue
            if not top3:
                parts.append(fallback)
                continue
            # Cross-verify Windows Symbol-offset PUA (U+F020..U+F07E) against outline top-3.
            if val is not None and len(val) == 1 and 0xF020 <= ord(val) <= 0xF07E:
                symbol_candidate = chr(ord(val) & 0xFF)
                if max_sim >= 0.90 and any(c == symbol_candidate for c, _ in top3):
                    parts.append(symbol_candidate)
                    recovered_count += 1
                    continue
            pred_char = top3[0][0]
            dec_val = decode_glyphs(val) if val is not None else None
            if dec_val is not None and len(dec_val) == 1 and dec_val == pred_char:
                parts.append(fallback)
                continue

            # In default runtime mode (force_verify=False), only recover genuinely suspect
            # tokens (unmapped, U+FFFD, unmapped PUA, leaked multi-char Thai syllables, or
            # Bucket C single-glyph sara-am mismaps) so clean glyphs in stylized/loopless
            # fonts are never corrupted.
            is_space_before_sara_aa = _is_space_before_sara_aa(values, pos)
            if not force_verify:
                is_suspect_token = (
                    val is None
                    or val == "\ufffd"
                    or _has_unmapped_pua_char(val)
                    or _has_reserved_thai_char(val)
                    or (is_space_before_sara_aa and pred_char == "ํ")
                    or any(0x2300 <= ord(ch) <= 0x23FF for ch in val)
                    or (len(val) > 1 and any(_is_thai_unicode_char(ch) for ch in val))
                    or (val == "\u0e33" and pred_char in ("\u0e32", "\u0e4d"))
                    or (
                        cmap_has_reserved_thai
                        and len(val) == 1
                        and 0x0E30 <= ord(val) <= 0x0E4E
                    )
                )
                if not is_suspect_token:
                    parts.append(fallback)
                    continue

            # Never overwrite a valid single-codepoint Thai character with a non-Thai character.
            if (
                dec_val is not None
                and len(dec_val) == 1
                and _is_thai_unicode_char(dec_val)
                and not _is_thai_unicode_char(pred_char)
            ):
                parts.append(fallback)
                continue

            # Never overwrite ASCII digits with Thai digits in Ticket 04 (deferred to Ticket 05).
            if dec_val is not None and dec_val in _ASCII_DIGITS and pred_char in _THAI_DIGITS:
                parts.append(fallback)
                continue

            # Context can flag an ambiguous outline without transferring confidence to another candidate.
            chosen = pred_char
            margin = float(top3[0][1] - top3[1][1]) if len(top3) > 1 else float(top3[0][1])
            left_ctx = "".join(parts)[-4:]
            right_limit = pos + 5 if is_space_before_sara_aa else min(pos + 5, len(tokens))
            right_ctx = "".join(tok_val or "" for tok_val in values[pos + 1 : right_limit])
            if margin < ortho_margin_gate and len(top3) > 1 and (left_ctx or right_ctx):
                chosen = choose_orthographic_candidate(
                    top3,
                    [(left_ctx, right_ctx)],
                    margin_gate=ortho_margin_gate,
                    top_k=3,
                    weight=0.75,
                )

            # Re-verify after Stage 4 if it selected the existing value.
            if dec_val is not None and len(dec_val) == 1 and chosen == dec_val:
                parts.append(fallback)
                continue

            accepted, reason, prob, eff_margin = _passes_outline_gate(
                max_sim,
                top3,
                tau_sim=tau_sim,
                min_prob=min_prob,
                min_margin=min_margin,
            )
            if (
                not accepted
                and chosen == pred_char
                and thai_cmap_without_ascii_alpha
                and (val is None or val == "\ufffd")
                and _has_thai_only_run_context(left_ctx, right_ctx)
                and _passes_thai_cmap_ascii_lookalike_gate(
                    max_sim,
                    top3,
                    min_prob=min_prob,
                    min_margin=min_margin,
                )
            ):
                accepted, reason = True, "accepted_thai_cmap_ascii_lookalike"
            if accepted and chosen != pred_char:
                accepted, reason = False, "context_candidate_unverified"
            if accepted:
                parts.append(pred_char)
                recovered_count += 1
            else:
                _record_outline_diagnostic(
                    font,
                    rule_id=TYPE0_OUTLINE_MODEL_RULE_ID,
                    code_key=f"cid:{code}",
                    status="abstained",
                    reason=reason,
                    declared_char=val,
                    max_sim=max_sim,
                    prob=prob,
                    margin=eff_margin,
                    top3=top3,
                )
                parts.append(fallback)

        if recovered_count == 0:
            return None
        return RecoveryAction(
            rule_id=TYPE0_OUTLINE_MODEL_RULE_ID,
            recovered_text="".join(parts),
            count=recovered_count,
            font_base_font=font.base_font,
        )

    return recover


def _ascii_digit_for_glyph_record(
    rec: dict[str, Any],
    subtype: str,
    one_byte_map: dict[int, str],
    two_byte_map: dict[int, str],
) -> str | None:
    """Resolve an extracted glyph record to its declared ASCII digit '0'-'9', if any."""
    if subtype == "/Type0":
        cid = rec.get("cid")
        val = two_byte_map.get(cid) if isinstance(cid, int) else None
        return val if val is not None and len(val) == 1 and val in _ASCII_DIGITS else None
    byte_val = rec.get("byte_val")
    if isinstance(byte_val, int):
        val = one_byte_map.get(byte_val)
        if val is not None:
            return val if len(val) == 1 and val in _ASCII_DIGITS else None
    codepoint = rec.get("codepoint")
    if isinstance(codepoint, int) and 0x30 <= codepoint <= 0x39:
        return chr(codepoint)
    gname = rec.get("gname")
    if isinstance(gname, str):
        return _DIGIT_GLYPH_NAMES.get(gname)
    return None


def _detect_thai_numeral_ascii_digits(
    font: FontContext,
    model: OutlineModel,
    *,
    min_digits: int,
    min_consensus: float,
    tau_sim: float,
    min_prob: float,
) -> frozenset[str]:
    """Return ASCII digits to convert to Thai numerals when font-level consensus triggers.

    Triggers only when the embedded font contains >= min_digits distinct ASCII digit
    glyphs ('0'-'9') AND >= min_consensus fraction of them classify as visual Thai
    numerals U+0E50-U+0E59 with prob >= min_prob and max_sim >= tau_sim.
    """
    recs = extract_font_glyphs(font.font_dict)
    if not recs:
        return frozenset()
    non_tofu = [r for r in recs if not is_tofu_box(r)]
    if len(non_tofu) < min_digits:
        return frozenset()
    if font.subtype == "/Type0":
        _, two_byte_map = _parse_tounicode_maps(font.to_unicode_cmap, font.to_unicode_sha256)
        one_byte_map: dict[int, str] = {}
    else:
        one_byte_map = _parse_single_byte_tounicode(font.to_unicode_cmap, font.to_unicode_sha256)
        two_byte_map = {}

    digit_recs: dict[str, dict[str, Any]] = {}
    for rec in non_tofu:
        digit = _ascii_digit_for_glyph_record(rec, font.subtype, one_byte_map, two_byte_map)
        if digit is not None and digit not in digit_recs:
            digit_recs[digit] = rec
    if len(digit_recs) < min_digits:
        return frozenset()

    slant_k = estimate_font_slant(non_tofu)
    y_base, y_cap = estimate_font_vertical_metrics(non_tofu)
    high_conf_thai = 0
    matched_digits: set[str] = set()
    for digit, rec in digit_recs.items():
        fx = extract_calibrated_hybrid(
            rec,
            slant_k=slant_k,
            y_base=y_base,
            y_cap=y_cap,
            use_rel_y=True,
            use_raster=True,
        )
        ranked, ms = predict_ensemble(model, fx, fx)
        if not ranked:
            continue
        top_char, top_prob = ranked[0]
        if ms >= tau_sim and top_char in _THAI_DIGITS and top_prob >= min_prob:
            high_conf_thai += 1
        if ms >= tau_sim and top_char == ASCII_TO_THAI_DIGIT[digit]:
            matched_digits.add(digit)

    if (high_conf_thai / len(digit_recs)) < min_consensus:
        return frozenset()
    return frozenset(matched_digits)


def make_thai_numeral_ascii_recovery_rule(
    *,
    model: OutlineModel | None = None,
    min_digits: int = DEFAULT_THAI_NUMERAL_MIN_DIGITS,
    min_consensus: float = DEFAULT_THAI_NUMERAL_MIN_CONSENSUS,
    tau_sim: float = DEFAULT_OUTLINE_MIN_SIM,
    min_prob: float = DEFAULT_OUTLINE_MIN_PROB,
) -> RecoveryRule:
    """Build a font-consensus rule converting Thai-numeral-in-ASCII digits '0'-'9' to '๐'-'๙'."""
    cache: dict[tuple[str, str | None, str], frozenset[str]] = {}
    cached_model: list[OutlineModel] = []

    def _get_model() -> OutlineModel:
        if model is not None:
            return model
        if not cached_model:
            cached_model.append(load_default_model())
        return cached_model[0]

    def recover(run: RawTextRun) -> RecoveryAction | None:
        font = run.font
        if font is None or not run.raw_bytes:
            return None

        if font.subtype == "/Type0":
            single_map, two_byte_map = _parse_tounicode_maps(font.to_unicode_cmap, font.to_unicode_sha256)
            if not two_byte_map:
                return None
            tokens: list[str] = []
            has_digit = False
            for _code, tok_val in _tokenize_type0_run(run.raw_bytes, two_byte_map, single_map):
                if tok_val is None:
                    return None
                tokens.append(tok_val)
                if len(tok_val) == 1 and tok_val in _ASCII_DIGITS:
                    has_digit = True
        else:
            one_byte_map = _parse_single_byte_tounicode(font.to_unicode_cmap, font.to_unicode_sha256)
            tokens = []
            has_digit = False
            if one_byte_map:
                for byte_val in run.raw_bytes:
                    if byte_val not in one_byte_map:
                        return None
                    val = one_byte_map[byte_val]
                    tokens.append(val)
                    if len(val) == 1 and val in _ASCII_DIGITS:
                        has_digit = True
            else:
                enc_obj = font.font_dict.get("/Encoding")
                enc_name = str(enc_obj) if isinstance(enc_obj, str) or hasattr(enc_obj, "name") else str(enc_obj or "")
                codec = {
                    "/WinAnsiEncoding": "cp1252",
                    "/MacRomanEncoding": "mac_roman",
                }.get(enc_name)
                if codec is None:
                    return None
                try:
                    decoded = run.raw_bytes.decode(codec)
                except UnicodeDecodeError:
                    return None
                for val in decoded:
                    tokens.append(val)
                    if val in _ASCII_DIGITS:
                        has_digit = True

        if not has_digit:
            return None

        cache_key = (font.subtype, font.to_unicode_sha256, font.base_font)
        if cache_key not in cache:
            cache[cache_key] = _detect_thai_numeral_ascii_digits(
                font,
                _get_model(),
                min_digits=min_digits,
                min_consensus=min_consensus,
                tau_sim=tau_sim,
                min_prob=min_prob,
            )
        convertible = cache[cache_key]
        if not convertible:
            return None

        out: list[str] = []
        converted = 0
        for tok in tokens:
            if len(tok) == 1 and tok in convertible:
                out.append(ASCII_TO_THAI_DIGIT[tok])
                converted += 1
            else:
                out.append(tok)
        if converted == 0:
            return None
        return RecoveryAction(
            rule_id=THAI_NUMERAL_ASCII_RULE_ID,
            recovered_text="".join(out),
            count=converted,
            font_base_font=font.base_font,
        )

    return recover


recover_macthai_symbol_mapped: RecoveryRule = make_macthai_symbol_recovery_rule()
recover_type0_nikhahit: RecoveryRule = make_type0_nikhahit_recovery_rule()
recover_type0_outline_map: RecoveryRule = make_type0_outline_recovery_rule()
recover_type1_macthai_outline: RecoveryRule = make_type1_macthai_outline_recovery_rule()
recover_type0_outline_model: RecoveryRule = make_type0_outline_model_recovery_rule()
recover_thai_numeral_ascii: RecoveryRule = make_thai_numeral_ascii_recovery_rule()

def _has_embedded_font_stream(font_dict: dict[str, Any]) -> bool:
    """Return True if a font dictionary's /FontDescriptor embeds a font program."""
    desc = font_dict.get("/FontDescriptor")
    if desc is None:
        return False
    desc_obj = desc.get_object() if hasattr(desc, "get_object") else desc
    if not isinstance(desc_obj, dict):
        return False
    return any(key in desc_obj for key in ("/FontFile", "/FontFile2", "/FontFile3"))


def recover_zapfdingbats_unassigned(run: RawTextRun) -> RecoveryAction | None:
    """Drop unassigned ZapfDingbats C1 gap bytes (0x8E..0x9F) that render nothing in standard PDF.

    Strictly scoped to unembedded /Type1 /ZapfDingbats fonts with no /ToUnicode and no
    /Encoding /Differences. raw_text remains unmodified and the drop is recorded in provenance.
    """
    font = run.font
    if (
        font is None
        or font.subtype != "/Type1"
        or font.base_font != "/ZapfDingbats"
        or font.to_unicode_cmap is not None
        or font.differences
        or _has_embedded_font_stream(font.font_dict)
    ):
        return None
    if not any(0x8E <= b <= 0x9F for b in run.raw_bytes):
        return None
    from pypdf._codecs.zapfding import _zapfding_encoding

    chars: list[str] = []
    dropped = 0
    for byte_val in run.raw_bytes:
        if 0x8E <= byte_val <= 0x9F:
            dropped += 1
            continue
        chars.append(_zapfding_encoding[byte_val])
    return RecoveryAction(
        rule_id=ZAPFDINGBATS_UNASSIGNED_RULE_ID,
        recovered_text="".join(chars),
        count=dropped,
        font_base_font=font.base_font,
    )


def make_type0_wingdings_recovery_rule(
    verified_glyf_map: dict[str, str] | None = None,
) -> RecoveryRule:
    """Recover verified unmapped /Type0 Wingdings CIDs by exact embedded glyf SHA-256."""
    table = VERIFIED_WINGDINGS_GLYF_SHA256 if verified_glyf_map is None else verified_glyf_map
    cache: dict[str, dict[int, str]] = {}

    def _font_cid_map(font: FontContext) -> dict[int, str]:
        cached = cache.get(font.base_font)
        if cached is not None:
            return cached
        cid_map: dict[int, str] = {}
        try:
            import hashlib
            import io

            from fontTools.ttLib import TTFont

            desc_list = font.font_dict.get("/DescendantFonts")
            desc0 = desc_list[0].get_object() if desc_list else None
            fdesc = desc0.get("/FontDescriptor").get_object() if desc0 and desc0.get("/FontDescriptor") else None
            ff2 = fdesc.get("/FontFile2").get_object() if fdesc and fdesc.get("/FontFile2") else None
            if ff2 is not None:
                tt = TTFont(io.BytesIO(ff2.get_data()))
                gorder = tt.getGlyphOrder()
                glyf = tt["glyf"]
                for cid, gn in enumerate(gorder):
                    if gn in glyf:
                        raw_g = glyf[gn].compile(glyf)
                        sha = hashlib.sha256(raw_g).hexdigest()
                        mapped = table.get(sha)
                        if mapped is not None:
                            cid_map[cid] = mapped
                tt.close()
        except Exception:  # noqa: BLE001
            cid_map = {}
        cache[font.base_font] = cid_map
        return cid_map

    def recover(run: RawTextRun) -> RecoveryAction | None:
        font = run.font
        if (
            font is None
            or font.subtype != "/Type0"
            or font.to_unicode_cmap is not None
            or "Wingdings" not in font.base_font
            or len(run.raw_bytes) < 2
            or len(run.raw_bytes) % 2 != 0
        ):
            return None
        cid_map = _font_cid_map(font)
        if not cid_map:
            return None
        chars: list[str] = []
        recovered_count = 0
        for i in range(0, len(run.raw_bytes), 2):
            cid = (run.raw_bytes[i] << 8) | run.raw_bytes[i + 1]
            mapped = cid_map.get(cid)
            if mapped is not None:
                chars.append(mapped)
                recovered_count += 1
            else:
                chars.append(chr(cid))
        if recovered_count == 0:
            return None
        return RecoveryAction(
            rule_id=TYPE0_WINGDINGS_GLYF_RULE_ID,
            recovered_text="".join(chars),
            count=recovered_count,
            font_base_font=font.base_font,
        )

    return recover


def make_truetype_post_uni_recovery_rule() -> RecoveryRule:
    """Recover unmapped PUA / C1 control bytes in /TrueType fonts via embedded cmap uniXXXX(.altN) names."""
    rule_key = object()

    def _font_mac_uni_map(font: FontContext) -> dict[int, str]:
        mapping: dict[int, str] = {}
        try:
            import io

            from fontTools.ttLib import TTFont

            fdesc = font.font_dict.get("/FontDescriptor")
            fdesc_obj = fdesc.get_object() if fdesc is not None and hasattr(fdesc, "get_object") else fdesc
            ff2 = fdesc_obj.get("/FontFile2") if isinstance(fdesc_obj, dict) else None
            ff2_obj = ff2.get_object() if ff2 is not None and hasattr(ff2, "get_object") else ff2
            if ff2_obj is not None:
                tt = TTFont(io.BytesIO(ff2_obj.get_data()))
                for table in tt["cmap"].tables:
                    if table.platformID == 1 and table.platEncID == 0:
                        for byte_val, gname in table.cmap.items():
                            if isinstance(gname, str):
                                resolved = _resolve_uni_glyph_name(gname)
                                if resolved is not None:
                                    mapping[int(byte_val)] = resolved
                tt.close()
        except Exception:  # noqa: BLE001
            mapping = {}
        return mapping

    def recover(run: RawTextRun) -> RecoveryAction | None:
        font = run.font
        if font is None or font.subtype != "/TrueType" or font.to_unicode_cmap is None:
            return None
        tu_map = _parse_single_byte_tounicode(font.to_unicode_cmap, font.to_unicode_sha256)
        if not tu_map:
            return None
        needs_fix = False
        for byte_val in run.raw_bytes:
            val = tu_map.get(byte_val)
            cand = val if val is not None else chr(byte_val)
            if len(cand) == 1 and ((is_pua(cand) and cand not in PUA_TO_THAI) or is_c1_control(cand)):
                needs_fix = True
                break
        if not needs_fix:
            return None
        uni_map = _cached_font_analysis(font, rule_key, lambda: _font_mac_uni_map(font))
        if not uni_map:
            return None
        parts: list[str] = []
        recovered_count = 0
        for byte_val in run.raw_bytes:
            val = tu_map.get(byte_val)
            cand = val if val is not None else chr(byte_val)
            if (
                len(cand) == 1
                and ((is_pua(cand) and cand not in PUA_TO_THAI) or is_c1_control(cand))
                and byte_val in uni_map
            ):
                parts.append(uni_map[byte_val])
                recovered_count += 1
            else:
                parts.append(cand)
        if recovered_count == 0:
            return None
        return RecoveryAction(
            rule_id=TRUETYPE_POST_UNI_RULE_ID,
            recovered_text="".join(parts),
            count=recovered_count,
            font_base_font=font.base_font,
        )

    return recover


_GID_GLYPH_NAME_RE = re.compile(r"^/G\d+$")


def make_type1_gid_outline_recovery_rule(
    *,
    model: OutlineModel | None = None,
    tau_sim: float = DEFAULT_OUTLINE_MIN_SIM,
    min_prob: float = DEFAULT_OUTLINE_MIN_PROB,
    min_margin: float = DEFAULT_OUTLINE_MIN_MARGIN,
) -> RecoveryRule:
    """Recover /Type1 CFF fonts lacking /ToUnicode whose /Differences encode raw /G<n> glyph IDs."""
    rule_key = object()
    encoding_key = object()
    cached_model: list[OutlineModel] = []

    def _get_model() -> OutlineModel:
        if model is not None:
            return model
        if not cached_model:
            cached_model.append(load_default_model())
        return cached_model[0]

    def recover(run: RawTextRun) -> RecoveryAction | None:
        font = run.font
        if font is None or font.subtype != "/Type1" or font.to_unicode_cmap is not None:
            return None
        diffs = font.differences
        if not any(_GID_GLYPH_NAME_RE.fullmatch(diffs.get(byte, "")) for byte in run.raw_bytes):
            return None
        analyzed = _cached_font_analysis(font, rule_key, lambda: _analyze_type1_cff_outlines(font, _get_model(), tau_sim))
        by_byte, empty_bytes = analyzed if analyzed is not None else ({}, frozenset())

        chars: list[str] = []
        recovered_count = 0
        for byte_val in run.raw_bytes:
            gname = diffs.get(byte_val, chr(byte_val))
            if not _GID_GLYPH_NAME_RE.fullmatch(gname):
                # Replay replaces the whole operand. Preserve pypdf's encoding for adjacent named glyphs.
                encoding = _cached_font_analysis(
                    font, encoding_key, lambda: _parse_encoding(cast(DictionaryObject, font.font_dict))
                )
                chars.append(encoding.get(byte_val, gname) if isinstance(encoding, dict) else gname)
                continue
            if byte_val in empty_bytes:
                chars.append(" ")
                recovered_count += 1
                continue
            entry = by_byte.get(byte_val)
            if entry is None:
                _record_outline_diagnostic(
                    font,
                    rule_id=TYPE1_GID_OUTLINE_RULE_ID,
                    code_key=f"byte:{byte_val}",
                    status="abstained",
                    reason="font_analysis_unavailable" if analyzed is None else "glyph_outline_unavailable",
                    declared_char=gname,
                    max_sim=0.0,
                    prob=0.0,
                    margin=0.0,
                    top3=[],
                )
                chars.append(gname)
                continue
            is_tofu, _, max_sim, top3, _is_quote = entry
            if is_tofu:
                _record_outline_diagnostic(
                    font,
                    rule_id=TYPE1_GID_OUTLINE_RULE_ID,
                    code_key=f"byte:{byte_val}",
                    status="tofu_box",
                    reason="tofu_box",
                    declared_char=gname,
                    max_sim=0.0,
                    prob=0.0,
                    margin=0.0,
                    top3=[],
                )
                chars.append(gname)
                continue
            accepted, reason, prob, eff_margin = _passes_outline_gate(
                max_sim,
                top3,
                tau_sim=tau_sim,
                min_prob=min_prob,
                min_margin=min_margin,
            )
            if accepted:
                chars.append(top3[0][0])
                recovered_count += 1
            else:
                _record_outline_diagnostic(
                    font,
                    rule_id=TYPE1_GID_OUTLINE_RULE_ID,
                    code_key=f"byte:{byte_val}",
                    status="abstained",
                    reason=reason,
                    declared_char=gname,
                    max_sim=max_sim,
                    prob=prob,
                    margin=eff_margin,
                    top3=top3,
                )
                chars.append(gname)
        if recovered_count == 0:
            return None
        return RecoveryAction(
            rule_id=TYPE1_GID_OUTLINE_RULE_ID,
            recovered_text="".join(chars),
            count=recovered_count,
            font_base_font=font.base_font,
        )

    return recover


recover_type1_gid_outline: RecoveryRule = make_type1_gid_outline_recovery_rule()
recover_truetype_post_uni: RecoveryRule = make_truetype_post_uni_recovery_rule()
recover_type0_wingdings: RecoveryRule = make_type0_wingdings_recovery_rule()

DEFAULT_RECOVERY_RULES: tuple[RecoveryRule, ...] = (
    recover_leaked_glyph_names,
    recover_type1_fffd_differences,
    recover_macthai_symbol_mapped,
    recover_type0_nikhahit,
    recover_type0_outline_map,
    recover_type1_macthai_outline,
    recover_type1_gid_outline,
    recover_type0_outline_model,
    recover_thai_numeral_ascii,
    recover_zapfdingbats_unassigned,
    recover_truetype_post_uni,
    recover_type0_wingdings,
)
