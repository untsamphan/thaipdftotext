"""Raw-byte recovery rule types, implementations, and default ordering."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from thaipdftotext.cmap import _parse_single_byte_tounicode, _parse_tounicode_maps
from thaipdftotext.decode import PUA_TO_THAI
from thaipdftotext.recovery.data import (
    AFFECTED_TYPE0_OUTLINE_TO_UNICODE_SHA256,
    AFII_MAI_HAN_AKAT_SWAPPED,
    AFII_SARA_A_SWAPPED,
    AFII_THAI_MAX,
    AFII_THAI_MIN,
    BUCKET_C_EXCLUDED_TO_UNICODE_SHA256,
    LEAKED_GLYPH_NAME_RULE_ID,
    MACTHAI_EXTENDED_BYTE_TO_UNICODE,
    MACTHAI_SYMBOL_MAPPED_RULE_ID,
    NIKHAHIT_GEOMETRIC_CRITERIA,
    TYPE0_NIKHAHIT_RULE_ID,
    TYPE0_OUTLINE_MAP_RULE_ID,
    TYPE1_FFFD_DIFFERENCES_RULE_ID,
    VERIFIED_MACTHAI_TO_UNICODE_SHA256,
    VERIFIED_NIKHAHIT_GLYF_SHA256,
    VERIFIED_NON_THAI_GLYPH_NAMES,
    VERIFIED_TYPE0_OUTLINE_MAP,
)
from thaipdftotext.ttf import (
    _extract_type0_fontfile2_bytes,
    _inspect_ttf_nikhahit_glyph,
    _raw_ttf_glyf_sha256,
)

_AFII_THAI_RE = re.compile(r"^afii(\d+)$")
_F7XX_HEX_RE = re.compile(r"^f7([0-9a-fA-F]{2})$")
_UNI_GLYPH_NAME_RE = re.compile(r"^uni((?:[0-9A-Fa-f]{4})+)(?:\.[A-Za-z0-9_]+)?$")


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


@dataclass(frozen=True)
class RecoveryAction:
    """Outcome reported when a recovery rule decodes a RawTextRun."""

    rule_id: str
    recovered_text: str
    count: int = 1
    font_base_font: str = ""
    detail: str | None = None


RecoveryRule = Callable[[RawTextRun], RecoveryAction | None]


def _resolve_uni_glyph_name(glyph_name: str) -> str | None:
    """Resolve explicit /uniXXXX(.variant) or ligature /uniXXXXYYYY glyph names to Unicode."""
    cleaned = glyph_name.lstrip("/")
    match = _UNI_GLYPH_NAME_RE.match(cleaned)
    if not match:
        return None
    hex_digits = match.group(1)
    return "".join(chr(int(hex_digits[i : i + 4], 16)) for i in range(0, len(hex_digits), 4))


def _resolve_leaked_glyph_name(glyph_name: str) -> str | None:
    """Resolve one /Encoding /Differences glyph name to Unicode if deterministically known.

    Strips leading '/' and trailing ';'. Maps:
    - afii59681..afii59771 -> U+0E01 + (n - 59681), with confirmed corpus swap
      afii59728 -> U+0E31 (mai han-akat) and afii59729 -> U+0E30 (sara a).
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
        if num == AFII_MAI_HAN_AKAT_SWAPPED:
            return "\u0e31"
        if num == AFII_SARA_A_SWAPPED:
            return "\u0e30"
        if AFII_THAI_MIN <= num <= AFII_THAI_MAX:
            return chr(0x0E01 + (num - AFII_THAI_MIN))
        return None
    f7_match = _F7XX_HEX_RE.match(cleaned)
    if f7_match:
        pua_char = chr(int(f7_match.group(0), 16))
        return PUA_TO_THAI.get(pua_char)
    return VERIFIED_NON_THAI_GLYPH_NAMES.get(cleaned)


def recover_leaked_glyph_names(run: RawTextRun) -> RecoveryAction | None:
    """Recover trailing-semicolon /afii and /f7xx glyph names from raw bytes + /Differences."""
    font = run.font
    if font is None or font.subtype != "/TrueType":
        return None
    diffs = font.differences
    if not diffs or not any(name.endswith(";") for name in diffs.values()):
        return None
    tu_map = _parse_single_byte_tounicode(font.to_unicode_cmap, font.to_unicode_sha256)
    chars: list[str] = []
    recovered_count = 0
    for byte_val in run.raw_bytes:
        if byte_val in tu_map:
            chars.append(tu_map[byte_val])
            continue
        glyph_name = diffs.get(byte_val)
        if glyph_name is not None:
            resolved = _resolve_leaked_glyph_name(glyph_name)
            if resolved is not None:
                chars.append(resolved)
                if glyph_name.endswith(";"):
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
        # Fast exit if this run contains no 2-byte U+FFFD mappings.
        has_fffd_candidate = False
        idx = 0
        while idx + 1 < len(raw_bytes):
            code = (raw_bytes[idx] << 8) | raw_bytes[idx + 1]
            if code in two_byte_map:
                if two_byte_map[code] == "\ufffd":
                    has_fffd_candidate = True
                    break
                idx += 2
            elif raw_bytes[idx] in single_map:
                idx += 1
            else:
                idx += 2
        if not has_fffd_candidate:
            return None
        ttf_bytes = _extract_type0_fontfile2_bytes(font.font_dict)
        if ttf_bytes is None:
            return None
        parts: list[str] = []
        recovered_count = 0
        idx = 0
        while idx + 1 < len(raw_bytes):
            code = (raw_bytes[idx] << 8) | raw_bytes[idx + 1]
            if code in two_byte_map:
                val = two_byte_map[code]
                if val == "\ufffd":
                    is_ring, glyf_sha = _inspect_ttf_nikhahit_glyph(ttf_bytes, code, NIKHAHIT_GEOMETRIC_CRITERIA)
                    if is_ring and glyf_sha is not None and glyf_sha in verified_fingerprints:
                        parts.append("\u0e4d")
                        recovered_count += 1
                    else:
                        parts.append(val)
                else:
                    parts.append(val)
                idx += 2
            elif raw_bytes[idx] in single_map:
                parts.append(single_map[raw_bytes[idx]])
                idx += 1
            else:
                parts.append("\ufffd")
                idx += 2
        if idx < len(raw_bytes):
            parts.append(single_map.get(raw_bytes[idx], "\ufffd"))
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
        idx = 0
        while idx + 1 < len(raw_bytes):
            code = (raw_bytes[idx] << 8) | raw_bytes[idx + 1]
            if code in two_byte_map:
                val = two_byte_map[code]
                glyf_sha = _raw_ttf_glyf_sha256(ttf_bytes, code)
                mapped = outline_map.get(glyf_sha) if glyf_sha is not None else None
                if mapped is not None and mapped != val:
                    parts.append(mapped)
                    recovered_count += 1
                else:
                    parts.append(val)
                idx += 2
            elif raw_bytes[idx] in single_map:
                parts.append(single_map[raw_bytes[idx]])
                idx += 1
            else:
                parts.append("\ufffd")
                idx += 2
        if idx < len(raw_bytes):
            parts.append(single_map.get(raw_bytes[idx], "\ufffd"))
        if recovered_count == 0:
            return None
        return RecoveryAction(
            rule_id=TYPE0_OUTLINE_MAP_RULE_ID,
            recovered_text="".join(parts),
            count=recovered_count,
            font_base_font=font.base_font,
        )

    return recover


recover_macthai_symbol_mapped: RecoveryRule = make_macthai_symbol_recovery_rule()
recover_type0_nikhahit: RecoveryRule = make_type0_nikhahit_recovery_rule()
recover_type0_outline_map: RecoveryRule = make_type0_outline_recovery_rule()

DEFAULT_RECOVERY_RULES: tuple[RecoveryRule, ...] = (
    recover_leaked_glyph_names,
    recover_type1_fffd_differences,
    recover_macthai_symbol_mapped,
    recover_type0_nikhahit,
    recover_type0_outline_map,
)
