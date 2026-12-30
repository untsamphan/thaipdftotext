"""PDF text extraction with font, ToUnicode CMap, and layout diagnostics."""

from __future__ import annotations

import hashlib
import json
import math
import re
import struct
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path
from typing import Any

import pypdf
from pypdf import PdfReader
from pypdf.generic import IndirectObject, NameObject

from thaipdftotext.decode import PUA_TO_THAI, count_codepoints, decode_glyphs, is_pua
from thaipdftotext.normalize import find_intracluster_spaces

LEAKED_GLYPH_NAME_RE = re.compile(r"/afii[0-9()]+;|/f[0-9a-fA-F()]{2,4};")
LEAKED_GLYPH_NAME_RULE_ID = "leaked_glyph_name_differences"
TYPE1_FFFD_DIFFERENCES_RULE_ID = "type1_fffd_differences"
MACTHAI_SYMBOL_MAPPED_RULE_ID = "macthai_symbol_mapped_tounicode"
TYPE0_NIKHAHIT_RULE_ID = "type0_nikhahit_outline"
TYPE0_OUTLINE_MAP_RULE_ID = "type0_outline_cmap_recovery"
_NIKHAHIT_FINGERPRINTS_PATH = Path(__file__).with_name("nikhahit_fingerprints.json")
_TYPE0_OUTLINE_MAP_PATH = Path(__file__).with_name("type0_outline_map.json")


def _load_nikhahit_fingerprint_data() -> tuple[frozenset[str], frozenset[str], dict[str, Any]]:
    data = json.loads(_NIKHAHIT_FINGERPRINTS_PATH.read_text(encoding="utf-8"))
    return (
        frozenset(data["fingerprints"].keys()),
        frozenset(data["bucket_c_excluded_to_unicode_sha256"].keys()),
        data["geometric_criteria"],
    )


def _load_type0_outline_map_data() -> tuple[dict[str, str], frozenset[str]]:
    data = json.loads(_TYPE0_OUTLINE_MAP_PATH.read_text(encoding="utf-8"))
    outline_map = {sha: entry["char"] for sha, entry in data["entries"].items()}
    affected_cmaps = frozenset(data["affected_to_unicode_sha256"].keys())
    return outline_map, affected_cmaps


(
    VERIFIED_NIKHAHIT_GLYF_SHA256,
    BUCKET_C_EXCLUDED_TO_UNICODE_SHA256,
    NIKHAHIT_GEOMETRIC_CRITERIA,
) = _load_nikhahit_fingerprint_data()
VERIFIED_TYPE0_OUTLINE_MAP, AFFECTED_TYPE0_OUTLINE_TO_UNICODE_SHA256 = _load_type0_outline_map_data()
_TTF_GLYPH_CHECK_CACHE: dict[tuple[str, int], tuple[bool, str | None]] = {}
_TTF_RAW_GLYF_SHA_CACHE: dict[tuple[str, int], str | None] = {}
# Verified MacRoman-reencoded MacThai /Type1 ToUnicode CMap SHA-256 allowlist (Ticket 04 + fontTools CFF check).
# Excludes /Type3 /circle bullet fonts (LuangTaHotline obj:291:0, Satipattan obj:2190:0)
# and /WinAnsiEncoding numeric font (MindfulnessHandbook obj:225:0 /LEACHK+UPCMNumeric).
VERIFIED_MACTHAI_TO_UNICODE_SHA256: frozenset[str] = frozenset(
    {
        "e2d30b2f9c9985590bb347825663a48cf5e56beb4ac76798d4cebd0f5e63cd68",  # LuangTaHotline.pdf /AIJNPA+UPCCLight
        "7000e67c16a09e6c914ec3734a401f7d5cc7211e5f9fbecbacf447931d39b965",  # LuangTaHotline.pdf /AIJPCN+UPCCBold
        "80e43c6f3f291e34eee1f0a66f15b78c222cf152459b7acc6ed59ac691055a62",  # LuangTaHotline.pdf /AIJPJC+DBWittayu-Normal
        "ac867c08e7ca959d4e3cf2587e4d07c94bf7051087329f3c70166224a35f3358",  # LuangTaHotline.pdf /AIKABJ+DBJariyaTham-Bold
        "70534144f6bbcf99b04541e8ac5ca6a5095eec6697279dbfe8dcbe712362b3d3",  # LuangTaHotline.pdf /AIKJJL+DBFongNam
        "7da6dbd2a752119b1b6b5a60f4b87b5c05e7f6a4606795130d52696ed353c936",  # LuangTaHotline.pdf /AILCMK+DBWittayu-Medium
        "4e90fe15b750d2e480ca13d69b43918fb9a67a5bd54e10195aad533ba700a959",  # LuangTaHotline.pdf /AILDJD+DBWittayu-Bold
        "b2f92c26675e11980e65b243a825b1942ed6a96bd86ab4d68b7f49181a5c7436",  # LuangTaHotline.pdf /AIPDAO+UPCDLight
        "0a9951f1d300db077a975904104ecbcd58221e2c517018e32d996337a1fd7282",  # LuangTaHotline.pdf /AOCCKK+PSL-ThaiCommon
        "c7bb2e80458358eec23bd21bfa6e8fc3420abf3faefd9e56a684fbedea17f858",  # MindfulnessHandbook.pdf /LEACDJ+UPCDLight
        "ab108ddfebb598861560f5f23e59dd95dd21bfba501519e609290b2cc61c1443",  # MindfulnessHandbook.pdf /LEACFK+SRFahMai9-Bold
        "063e71e670d25dfc34edf1f5360d64b5d3da4efc12fe446eccb078f4de5289e1",  # MindfulnessHandbook.pdf /LEACOI+PSL-Kittithada
        "9e796dba7f9df692ae3e1481ab00eaf4c3714bfefefd83898ba149204f76dbce",  # MindfulnessHandbook.pdf /LEADCI+DC-Palamongkol9-Bold
        "a6a22acb1d93a56821bfbf68ee823bf02611a21080eecdeb791527bad29f08a0",  # MindfulnessHandbook.pdf /LEADDI+AksaramateeOS9-Bold
        "7ec9c2f64726779c9e1d69f451a3651997ed0508c788e17d53858d0f3dda8504",  # MindfulnessHandbook.pdf /LEADEJ+UPCDBold
        "e896e0ef6fcd5a80b8c74ce6e69f15dcbe17d0aafe94ea4d8f46bfd97130c72d",  # Satipattan.pdf /DABIBP+PSL-ThaiCommon
        "c8642b016e3e53edec2ff254e0076c115e568be639429e6397ad1e3ae7f739d3",  # Satipattan.pdf /DABKBE+PSL-Display
        "b8c17656ab2c986774379946f034598c40bbd80fa2e6876d5ead0b4729febb98",  # Satipattan.pdf /DABKGI+UPCCBold
        "dc48f0e7e5633b449067d0577990e5971ea407b76e7085e4e47aa4d46a21f47f",  # Satipattan.pdf /DABNKL+UPCCLight
        "238228c6ba7c1263ec29bc45659a2e08043777fe550abbcdc774e0f18814ccb0",  # Satipattan.pdf /DABOEC+DBFongNam
        "a99fe7531aa3468493d96990b6b5ed5198906476dd74787f8ad1c6824a55e977",  # Satipattan.pdf /DACONN+UPCDLight
        "c504df64ae5057061e99c34f6934a944fb59292ffb4796bbe3c83fa55d7fb988",  # Satipattan.pdf /DACPEC+UPCDBold
        "6152a7b2d974f55cedc6372179a12c91f23e73b28d663b0ea26d18d305ad4252",  # Satipattan.pdf /DAGDCG+PSL-ThaiCommonBold
        "b2a491ce4558b9fb5fc85a22e284c56159b9fa73a605ab41382bbc08bae552ba",  # Satipattan.pdf /DAGDDI+UPCABold
        "055f2bd096d86318002f955a86c68043befc2a52a5a27ac89b47b01fb861c634",  # Satipattan.pdf /DAGIDM+PSL-DisplayBold
        "e482bc8f7a06b20f1a47303929445266a827ffc0669132875f90ddcec1f0cde6",  # Satipattan.pdf /DGAMBA+PSL-Display
        "aa79c2d49bcca17cef300c52316c972296eb21d0e0d5e49f9f3c08f5d4c4e25d",  # Satipattan.pdf /DGAMLH+UPCABold
        "d7498b614fdde30b1a320a020e61940455bc3dd2dc319319c4be2b716b35fd4f",  # Satipattan.pdf /DGBCFC+PSL-DisplayBold
        "b77b9a218559f14b4b36d7117f62a1e984a168380327d929248bd2bdf6fc299e",  # Satipattan.pdf /DGBDFN+UPCDLight
        "aacd0d0f309275ccad60760a314895fa8b257db61fa9097d2986fac247b0c055",  # Satipattan.pdf /DGBDND+UPCDBold
        "c6ae842f896dc5310ba96d41bdf3515d039bcd688801713ff800d12501102a90",  # Satipattan.pdf /DGBEKN+PSL-ThaiCommon
        "71a929e89f101ea7dd47a9bf53b648a0c0b0f05aec5a5bed06d93b92cab54f4d",  # Satipattan.pdf /DGBIPK+PSL-ThaiCommonBold
        "f34ddb740130dc1e90fa8b26e01713b26e6d4f0ee89131402d06605d3843dcd3",  # Satipattan.pdf /DGBJPF+DBSteel-Normal
        "e1d395c21c0dea928eb87edeace312e9b0d8f3c7bc07abb37c0a818f06b37bab",  # Satipattan.pdf /DJKMIL+UPCCLight
        "3de2aa488cd17c937c6814d0a9840678b795f16b8918716db71e7bc3fc233b60",  # Satipattan.pdf /DJKNCC+UPCCBold
        "6dc3bb34bae0dbee8fa07da4a1d904c9dfac8f846543f1db1d5c6734f098e181",  # Satipattan.pdf /DJLBKB+DBThaiTextBold
        "8878767d55e9ec02440aa0a5038f4ea9f0b503f6cb691cc66ace518a8b8bb13b",  # Satipattan.pdf /DJMGPN+PSL-KittithadaBold
        "6f044c8dc342aeb78ae84c604a940ff31fa44db454104a365a4b013f40b507d3",  # Satipattan.pdf /DJMHOH+PSL-ChalalaiClassic
    }
)
# Verified extended / positional MacThai byte slots (Ticket 04 + fontTools CFF outline checks).
MACTHAI_EXTENDED_BYTE_TO_UNICODE: dict[int, str] = {
    0x82: "\u2026",  # Horizontal ellipsis … (Satipattan p.72 CFF: 3 baseline dots)
    0x83: "\u0e48",  # Low-left Mai Ek
    0x84: "\u0e49",  # Low-left Mai Tho
    0x85: "\u0e4a",  # Low-left Mai Tri
    0x86: "\u0e4b",  # Low-left Mai Chattawa
    0x88: "\u0e48",  # Low Mai Ek
    0x89: "\u0e49",  # Low Mai Tho
    0x8A: "\u0e4a",  # Low Mai Tri
    0x8B: "\u0e4b",  # Low Mai Chattawa
    0x8C: "\u0e4c",  # Low Thanthakhat
    0x8D: "\u201c",  # Left double quotation mark “
    0x8E: "\u201d",  # Right double quotation mark ”
    0x90: "\u0e0d",  # Descender-less Yo Ying (ญ)
    0x92: "\u0e31",  # Left Mai Han-Akat
    0x93: "\u0e47",  # Left Maitaikhu
    0x94: "\u0e34",  # Left Sara I
    0x95: "\u0e35",  # Left Sara Ii
    0x96: "\u0e36",  # Left Sara Ue
    0x97: "\u0e37",  # Left Sara Uee
    0x98: "\u0e48",  # High-left Mai Ek
    0x99: "\u0e49",  # High-left Mai Tho
    0x9A: "\u0e4a",  # High-left Mai Tri
    0x9F: "\u0e10",  # Descender-less Tho Than (ฐ)
    0xDD: "\u2013",  # En-dash –
    0xFE: "\u0e3a",  # Phinthu
}
# Exact non-Thai glyph names observed in audit 06 + Bodhidharma.pdf ticket 09 (no full AGL table).
AUDIT_06_NON_THAI_GLYPH_NAMES: dict[str, str] = {
    "space": " ",
    "quotedblleft": "\u201c",
    "quotedblright": "\u201d",
    "parenleft": "(",
    "ellipsis": "\u2026",
    "endash": "\u2013",
    "quoteright": "\u2019",
}
_AFII_THAI_RE = re.compile(r"^afii(\d+)$")
_F7XX_HEX_RE = re.compile(r"^f7([0-9a-fA-F]{2})$")
_UNI_GLYPH_NAME_RE = re.compile(r"^uni((?:[0-9A-Fa-f]{4})+)(?:\.[A-Za-z0-9_]+)?$")
_CMAP_MAPS_CACHE: dict[str, tuple[dict[int, str], dict[int, str]]] = {}
STANDARD_TYPOGRAPHIC_PUNCTUATION = frozenset("\u2018\u2019\u201c\u201d\u2013\u2014\u2022\u2026")
SYMBOL_MAPPED_MIN_CHARS = 20
SYMBOL_MAPPED_MAX_THAI_RATIO = 0.05
SYMBOL_MAPPED_MIN_RATIO = 0.30


def _is_thai_char(char: str) -> bool:
    code = ord(char)
    return 0x0E00 <= code <= 0x0E7F


def _is_thai_combining_mark(char: str) -> bool:
    code = ord(char)
    return code == 0x0E31 or 0x0E34 <= code <= 0x0E3A or 0x0E47 <= code <= 0x0E4E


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


def _parse_tounicode_maps(cmap: str | None, sha256: str | None) -> tuple[dict[int, str], dict[int, str]]:
    """Parse 1-byte and 2-byte bfchar/bfrange entries from a ToUnicode CMap."""
    if not cmap:
        return {}, {}
    if sha256 is not None and sha256 in _CMAP_MAPS_CACHE:
        return _CMAP_MAPS_CACHE[sha256]
    single_byte: dict[int, str] = {}
    two_byte: dict[int, str] = {}
    cleaned = re.sub(r"%[^\r\n]*", "", cmap)
    for block in re.findall(r"\d+\s+beginbfchar\b(.*?)endbfchar\b", cleaned, re.DOTALL):
        for src, dst in re.findall(r"<([0-9a-fA-F]+)>\s*<([0-9a-fA-F]+)>", block):
            if len(dst) % 4 != 0:
                continue
            decoded = "".join(chr(int(dst[i : i + 4], 16)) for i in range(0, len(dst), 4))
            if len(src) == 2:
                single_byte[int(src, 16)] = decoded
            elif len(src) == 4:
                two_byte[int(src, 16)] = decoded
    for block in re.findall(r"\d+\s+beginbfrange\b(.*?)endbfrange\b", cleaned, re.DOTALL):
        for low, high, dst in re.findall(
            r"<([0-9a-fA-F]+)>\s*<([0-9a-fA-F]+)>\s*(<[^>]+>|\[[^\]]*\])", block, re.DOTALL
        ):
            if len(low) != len(high) or len(low) not in (2, 4):
                continue
            target = single_byte if len(low) == 2 else two_byte
            low_val, high_val = int(low, 16), int(high, 16)
            if dst.startswith("["):
                for offset, item in enumerate(re.findall(r"<([^>]+)>", dst)):
                    if offset <= high_val - low_val and len(item) % 4 == 0:
                        target[low_val + offset] = "".join(
                            chr(int(item[i : i + 4], 16)) for i in range(0, len(item), 4)
                        )
            else:
                dest_hex = dst[1:-1].strip()
                if len(dest_hex) >= 4 and len(dest_hex) % 4 == 0:
                    prefix = "".join(
                        chr(int(dest_hex[i : i + 4], 16)) for i in range(0, len(dest_hex) - 4, 4)
                    )
                    dest_start = int(dest_hex[-4:], 16)
                    for offset in range(high_val - low_val + 1):
                        target[low_val + offset] = prefix + chr(dest_start + offset)
    result = (single_byte, two_byte)
    if sha256 is not None:
        _CMAP_MAPS_CACHE[sha256] = result
    return result


def _parse_single_byte_tounicode(cmap: str | None, sha256: str | None) -> dict[int, str]:
    """Parse single-byte bfchar/bfrange entries from a ToUnicode CMap."""
    return _parse_tounicode_maps(cmap, sha256)[0]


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
    - Only the 7 observed non-Thai names (space, quotedblleft, quotedblright, parenleft, ellipsis, endash, quoteright).
    Returns None for unrecognised or ambiguous glyph names so they remain preserved verbatim.
    """
    cleaned = glyph_name.lstrip("/").rstrip(";")
    if not cleaned:
        return None
    afii_match = _AFII_THAI_RE.match(cleaned)
    if afii_match:
        num = int(afii_match.group(1))
        if num == 59728:
            return "\u0e31"
        if num == 59729:
            return "\u0e30"
        if 59681 <= num <= 59771:
            return chr(0x0E01 + (num - 59681))
        return None
    f7_match = _F7XX_HEX_RE.match(cleaned)
    if f7_match:
        pua_char = chr(int(f7_match.group(0), 16))
        return PUA_TO_THAI.get(pua_char)
    return AUDIT_06_NON_THAI_GLYPH_NAMES.get(cleaned)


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


recover_macthai_symbol_mapped: RecoveryRule = make_macthai_symbol_recovery_rule()


def _parse_ttf_tables(ttf_bytes: bytes) -> dict[bytes, tuple[int, int]] | None:
    """Parse TrueType sfnt table directory offsets using stdlib struct only."""
    if len(ttf_bytes) < 12:
        return None
    _sfnt_version, num_tables = struct.unpack_from(">IH", ttf_bytes, 0)
    if 12 + num_tables * 16 > len(ttf_bytes):
        return None
    tables: dict[bytes, tuple[int, int]] = {}
    for idx in range(num_tables):
        tag, _checksum, offset, length = struct.unpack_from(">4sIII", ttf_bytes, 12 + idx * 16)
        if offset + length <= len(ttf_bytes):
            tables[tag] = (offset, length)
    return tables


def _decode_simple_glyph_contour_bboxes(
    raw_glyf: bytes,
) -> tuple[int, int, int, int, list[tuple[int, int, int, int]]] | None:
    """Decode xMin/yMin/xMax/yMax and per-contour bboxes for an nc=2 simple TrueType glyph."""
    if len(raw_glyf) < 16:
        return None
    nc, x_min, y_min, x_max, y_max = struct.unpack_from(">hhhhh", raw_glyf, 0)
    if nc != 2:
        return None
    end0, end1, ins_len = struct.unpack_from(">HHH", raw_glyf, 10)
    if end1 < end0:
        return None
    n_pts = end1 + 1
    pos = 16 + ins_len
    if pos > len(raw_glyf):
        return None
    flags: list[int] = []
    while len(flags) < n_pts:
        if pos >= len(raw_glyf):
            return None
        flag = raw_glyf[pos]
        pos += 1
        flags.append(flag)
        if flag & 0x08:  # repeat flag
            if pos >= len(raw_glyf):
                return None
            repeat = raw_glyf[pos]
            pos += 1
            flags.extend([flag] * repeat)
    if len(flags) != n_pts:
        return None
    xs: list[int] = []
    cur_x = 0
    for flag in flags:
        if flag & 0x02:  # x-short vector
            if pos >= len(raw_glyf):
                return None
            dx = raw_glyf[pos]
            pos += 1
            cur_x += dx if (flag & 0x10) else -dx
        elif not (flag & 0x10):  # signed 16-bit delta
            if pos + 2 > len(raw_glyf):
                return None
            cur_x += struct.unpack_from(">h", raw_glyf, pos)[0]
            pos += 2
        xs.append(cur_x)
    ys: list[int] = []
    cur_y = 0
    for flag in flags:
        if flag & 0x04:  # y-short vector
            if pos >= len(raw_glyf):
                return None
            dy = raw_glyf[pos]
            pos += 1
            cur_y += dy if (flag & 0x20) else -dy
        elif not (flag & 0x20):  # signed 16-bit delta
            if pos + 2 > len(raw_glyf):
                return None
            cur_y += struct.unpack_from(">h", raw_glyf, pos)[0]
            pos += 2
        ys.append(cur_y)
    bboxes: list[tuple[int, int, int, int]] = []
    for start, end in ((0, end0), (end0 + 1, end1)):
        c_xs = xs[start : end + 1]
        c_ys = ys[start : end + 1]
        bboxes.append((min(c_xs), min(c_ys), max(c_xs), max(c_ys)))
    return x_min, y_min, x_max, y_max, bboxes


def _inspect_ttf_nikhahit_glyph(ttf_bytes: bytes, gid: int) -> tuple[bool, str | None]:
    """Return (matches_nikhahit_geometry, glyf_sha256) using stdlib TTF parsing only."""
    ttf_sha = hashlib.sha256(ttf_bytes).hexdigest()
    cache_key = (ttf_sha, gid)
    cached = _TTF_GLYPH_CHECK_CACHE.get(cache_key)
    if cached is not None:
        return cached
    result: tuple[bool, str | None] = (False, None)
    tables = _parse_ttf_tables(ttf_bytes)
    required = (b"head", b"hhea", b"hmtx", b"loca", b"maxp", b"glyf")
    if tables is not None and all(tag in tables for tag in required):
        head_off, head_len = tables[b"head"]
        hhea_off, hhea_len = tables[b"hhea"]
        hmtx_off, hmtx_len = tables[b"hmtx"]
        loca_off, loca_len = tables[b"loca"]
        maxp_off, maxp_len = tables[b"maxp"]
        glyf_off, glyf_len = tables[b"glyf"]
        if head_len >= 52 and hhea_len >= 36 and maxp_len >= 6:
            upm = struct.unpack_from(">H", ttf_bytes, head_off + 18)[0]
            index_to_loc_fmt = struct.unpack_from(">h", ttf_bytes, head_off + 50)[0]
            num_hmetrics = struct.unpack_from(">H", ttf_bytes, hhea_off + 34)[0]
            num_glyphs = struct.unpack_from(">H", ttf_bytes, maxp_off + 4)[0]
            if upm > 0 and num_hmetrics > 0 and 0 <= gid < num_glyphs:
                hmtx_idx = min(gid, num_hmetrics - 1)
                if hmtx_idx * 4 + 2 <= hmtx_len:
                    adv = struct.unpack_from(">H", ttf_bytes, hmtx_off + hmtx_idx * 4)[0]
                    if adv == 0:
                        if index_to_loc_fmt == 0 and (gid + 2) * 2 <= loca_len:
                            g_start = struct.unpack_from(">H", ttf_bytes, loca_off + gid * 2)[0] * 2
                            g_end = struct.unpack_from(">H", ttf_bytes, loca_off + (gid + 1) * 2)[0] * 2
                        elif index_to_loc_fmt == 1 and (gid + 2) * 4 <= loca_len:
                            g_start = struct.unpack_from(">I", ttf_bytes, loca_off + gid * 4)[0]
                            g_end = struct.unpack_from(">I", ttf_bytes, loca_off + (gid + 1) * 4)[0]
                        else:
                            g_start = g_end = 0
                        if 0 <= g_start < g_end <= glyf_len:
                            raw_glyf = ttf_bytes[glyf_off + g_start : glyf_off + g_end]
                            decoded = _decode_simple_glyph_contour_bboxes(raw_glyf)
                            if decoded is not None:
                                x_min, y_min, x_max, y_max, (c0, c1) = decoded
                                b0_in = c0[0] < c1[0] and c0[1] < c1[1] and c0[2] > c1[2] and c0[3] > c1[3]
                                b1_in = c1[0] < c0[0] and c1[1] < c0[1] and c1[2] > c0[2] and c1[3] > c0[3]
                                w_norm = (x_max - x_min) / upm
                                h_norm = (y_max - y_min) / upm
                                y_min_norm = y_min / upm
                                y_max_norm = y_max / upm
                                aspect = (w_norm / h_norm) if h_norm > 0 else 0.0
                                crit = NIKHAHIT_GEOMETRIC_CRITERIA
                                y_min_lo, y_min_hi = crit["y_min_norm"]
                                y_max_lo, y_max_hi = crit["y_max_norm"]
                                w_lo, w_hi = crit["width_norm"]
                                a_lo, a_hi = crit["aspect_ratio"]
                                if (
                                    (b0_in or b1_in)
                                    and y_min_lo <= y_min_norm <= y_min_hi
                                    and y_max_lo <= y_max_norm <= y_max_hi
                                    and w_lo <= w_norm <= w_hi
                                    and w_lo <= h_norm <= w_hi
                                    and a_lo <= aspect <= a_hi
                                ):
                                    result = (True, hashlib.sha256(raw_glyf).hexdigest())
    _TTF_GLYPH_CHECK_CACHE[cache_key] = result
    return result


def _extract_type0_fontfile2_bytes(font_dict: dict[str, Any]) -> bytes | None:
    """Return embedded /FontFile2 TTF bytes for a /Type0 font using /CIDToGIDMap /Identity."""
    descendants = font_dict.get("/DescendantFonts")
    desc_list = descendants.get_object() if descendants is not None and hasattr(descendants, "get_object") else descendants
    if not isinstance(desc_list, list) or not desc_list:
        return None
    dfont = _resolve_dict(desc_list[0])
    if dfont is None or str(dfont.get("/CIDToGIDMap", "")) != "/Identity":
        return None
    fdesc = _resolve_dict(dfont.get("/FontDescriptor"))
    if fdesc is None:
        return None
    ff2 = fdesc.get("/FontFile2")
    if ff2 is None:
        return None
    ff2_obj = ff2.get_object() if hasattr(ff2, "get_object") else ff2
    if ff2_obj is None or not hasattr(ff2_obj, "get_data"):
        return None
    data = ff2_obj.get_data()
    return bytes(data) if data else None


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
                    is_ring, glyf_sha = _inspect_ttf_nikhahit_glyph(ttf_bytes, code)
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


def _raw_ttf_glyf_sha256(ttf_bytes: bytes, gid: int) -> str | None:
    """Return SHA-256 of the raw glyf table slice for gid using stdlib struct only."""
    ttf_sha = hashlib.sha256(ttf_bytes).hexdigest()
    cache_key = (ttf_sha, gid)
    if cache_key in _TTF_RAW_GLYF_SHA_CACHE:
        return _TTF_RAW_GLYF_SHA_CACHE[cache_key]
    result: str | None = None
    tables = _parse_ttf_tables(ttf_bytes)
    if tables is not None and all(tag in tables for tag in (b"head", b"loca", b"maxp", b"glyf")):
        head_off, head_len = tables[b"head"]
        loca_off, loca_len = tables[b"loca"]
        maxp_off, maxp_len = tables[b"maxp"]
        glyf_off, glyf_len = tables[b"glyf"]
        if head_len >= 52 and maxp_len >= 6:
            index_to_loc_fmt = struct.unpack_from(">h", ttf_bytes, head_off + 50)[0]
            num_glyphs = struct.unpack_from(">H", ttf_bytes, maxp_off + 4)[0]
            if 0 <= gid < num_glyphs:
                if index_to_loc_fmt == 0 and (gid + 2) * 2 <= loca_len:
                    g_start = struct.unpack_from(">H", ttf_bytes, loca_off + gid * 2)[0] * 2
                    g_end = struct.unpack_from(">H", ttf_bytes, loca_off + (gid + 1) * 2)[0] * 2
                elif index_to_loc_fmt == 1 and (gid + 2) * 4 <= loca_len:
                    g_start = struct.unpack_from(">I", ttf_bytes, loca_off + gid * 4)[0]
                    g_end = struct.unpack_from(">I", ttf_bytes, loca_off + (gid + 1) * 4)[0]
                else:
                    g_start = g_end = 0
                if 0 <= g_start < g_end <= glyf_len:
                    result = hashlib.sha256(ttf_bytes[glyf_off + g_start : glyf_off + g_end]).hexdigest()
    _TTF_RAW_GLYF_SHA_CACHE[cache_key] = result
    return result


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


recover_type0_nikhahit: RecoveryRule = make_type0_nikhahit_recovery_rule()
recover_type0_outline_map: RecoveryRule = make_type0_outline_recovery_rule()


DEFAULT_RECOVERY_RULES: tuple[RecoveryRule, ...] = (
    recover_leaked_glyph_names,
    recover_type1_fffd_differences,
    recover_macthai_symbol_mapped,
    recover_type0_nikhahit,
    recover_type0_outline_map,
)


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


def extract_page(
    page: Any,
    pdf_page: int,
    inventory: dict[str, Any],
    *,
    recovery_rules: Sequence[RecoveryRule] = DEFAULT_RECOVERY_RULES,
    run_observer: Callable[[RawTextRun], None] | None = None,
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
    recovered_parts: list[str] = []
    last_page_y: list[float | None] = [None]
    prev_page_y: list[float | None] = [None]
    pending_break: list[bool] = [False]

    def _request_newline() -> None:
        if recovered_parts and not recovered_parts[-1].endswith("\n"):
            pending_break[0] = True

    def _flush_pending_break(next_text: str) -> None:
        if not pending_break[0]:
            return
        pending_break[0] = False
        if next_text and _is_thai_combining_mark(next_text[0]):
            last_page_y[0] = prev_page_y[0]
            return
        if recovered_parts and not recovered_parts[-1].endswith("\n"):
            recovered_parts.append("\n")

    def _decode_unrecovered_run(run: RawTextRun) -> str:
        font = run.font
        if font is None:
            return run.raw_bytes.decode("latin-1")
        single_map, two_byte_map = _parse_tounicode_maps(font.to_unicode_cmap, font.to_unicode_sha256)
        if font.subtype == "/Type0" and two_byte_map:
            parts: list[str] = []
            idx = 0
            raw_bytes = run.raw_bytes
            while idx + 1 < len(raw_bytes):
                code = (raw_bytes[idx] << 8) | raw_bytes[idx + 1]
                if code in two_byte_map:
                    parts.append(two_byte_map[code])
                elif raw_bytes[idx] in single_map:
                    parts.append(single_map[raw_bytes[idx]])
                    idx += 1
                    continue
                else:
                    parts.append("\ufffd")
                idx += 2
            if idx < len(raw_bytes):
                parts.append(single_map.get(raw_bytes[idx], "\ufffd"))
            return "".join(parts)
        diffs = font.differences
        parts = []
        for byte_val in run.raw_bytes:
            if byte_val in single_map:
                parts.append(single_map[byte_val])
            elif byte_val in diffs:
                resolved = _resolve_leaked_glyph_name(diffs[byte_val])
                parts.append(resolved if resolved is not None else diffs[byte_val])
            else:
                parts.append(chr(byte_val))
        return "".join(parts)

    def before(operator: bytes, operands: Any, cm: Any, tm: Any) -> None:
        nonlocal source_bytes, nonempty_show_ops, recovered_runs, recovered_chars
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
        if recovery_rules and operator in (b"Td", b"TD", b"T*", b"Tm"):
            cm_sy = math.hypot(float(cm[2]), float(cm[3])) if cm and len(cm) >= 4 else 1.0
            cm_ty = float(cm[5]) if cm and len(cm) >= 6 else 0.0
            tm_sy = math.hypot(float(tm[2]), float(tm[3])) if tm and len(tm) >= 4 else 1.0
            tm_d = float(tm[3]) if tm and len(tm) >= 4 else 1.0
            tm_ty = float(tm[5]) if tm and len(tm) >= 6 else 0.0
            eff_fs = max(abs(frame.font_size) * tm_sy * cm_sy, 1.0)
            if operator == b"T*":
                prev_page_y[0] = last_page_y[0]
                _request_newline()
                last_page_y[0] = tm_ty * cm_sy + cm_ty
            elif operator in (b"Td", b"TD") and len(operands) >= 2:
                dy_text = float(operands[1])
                dy_page = abs(dy_text) * tm_sy * cm_sy
                if dy_page > 0.35 * eff_fs:
                    prev_page_y[0] = last_page_y[0] if last_page_y[0] is not None else tm_ty * cm_sy + cm_ty
                    _request_newline()
                last_page_y[0] = (tm_ty + dy_text * tm_d) * cm_sy + cm_ty
            elif operator == b"Tm" and len(operands) >= 6:
                new_tm_sy = math.hypot(float(operands[2]), float(operands[3]))
                new_eff_fs = max(abs(frame.font_size) * new_tm_sy * cm_sy, 1.0)
                new_page_y = float(operands[5]) * cm_sy + cm_ty
                if last_page_y[0] is not None and abs(new_page_y - last_page_y[0]) > 0.35 * new_eff_fs:
                    prev_page_y[0] = last_page_y[0]
                    _request_newline()
                last_page_y[0] = new_page_y
            return
        if operator not in (b"Tj", b"TJ", b"'", b'"', b"Do"):
            return
        operations[operator.decode("ascii")] += 1
        if operator == b"Do":
            if recovery_rules:
                _request_newline()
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
        if recovery_rules and operator in (b"'", b'"'):
            _request_newline()
        strings = operands[0] if operator == b"TJ" else [operands[-1]]
        has_bytes = False
        need_runs = run_observer is not None or bool(recovery_rules)
        font_ctx = frame.current_font() if need_runs else None
        op_name = operator.decode("ascii")
        cm_tuple = tuple(float(x) for x in cm) if need_runs else ()
        tm_tuple = tuple(float(x) for x in tm) if need_runs else ()
        for value in strings:
            if isinstance(value, (str, bytes)) and not isinstance(value, NameObject):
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
                if need_runs:
                    run = RawTextRun(
                        operator=op_name,
                        raw_bytes=_operand_raw_bytes(value),
                        font=font_ctx,
                        font_size=frame.font_size,
                        cm=cm_tuple,
                        tm=tm_tuple,
                        scope_path=frame.scope_path,
                    )
                    if run_observer is not None:
                        run_observer(run)
                    matched_action: RecoveryAction | None = None
                    for rule in recovery_rules:
                        action = rule(run)
                        if action is not None:
                            rules_applied[action.rule_id] += action.count
                            recovered_runs += 1
                            recovered_chars += len(action.recovered_text)
                            matched_action = action
                            break
                    if recovery_rules:
                        chunk = (
                            matched_action.recovered_text
                            if matched_action is not None
                            else _decode_unrecovered_run(run)
                        )
                        if chunk:
                            _flush_pending_break(chunk)
                        recovered_parts.append(chunk)
            elif (
                recovery_rules
                and operator == b"TJ"
                and isinstance(value, (int, float))
                and abs(float(value)) >= 190.0
                and not pending_break[0]
                and recovered_parts
                and not recovered_parts[-1].endswith((" ", "\n"))
            ):
                recovered_parts.append(" ")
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

    raw = page.extract_text(visitor_text=visitor, visitor_operand_before=before, visitor_operand_after=after) or ""
    decoded = decode_glyphs("".join(recovered_parts)) if recovered_runs > 0 else decode_glyphs(raw)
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
    pages: list[dict[str, Any]] = []
    warning_counts: Counter[str] = Counter()
    unknown_pua_totals: Counter[str] = Counter()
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
        )
        pages.append(data)
        warning_counts.update(data["warnings"])
        unknown_pua_totals.update(data["unknown_pua_counts"])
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
        "leaked_glyph_name_count": leaked_glyph_name_total,
        "symbol_mapped_char_count": symbol_mapped_char_total,
        "recovery_provenance": {
            "rules_applied": dict(sorted(recovery_rules_total.items())),
            "recovered_runs": recovered_runs_total,
            "recovered_chars": recovered_chars_total,
            "pages_with_recovery": pages_with_recovery,
        },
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
