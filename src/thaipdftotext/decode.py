"""Legacy Windows and Mac Thai Private Use Area (PUA) glyph decoding.

Mappings follow TLWG's documented positional glyph tables:
https://linux.thai.net/~thep/th-otf/shaping.html
Unrecognized PUA characters are preserved visibly for inspection.
"""

from __future__ import annotations

from collections import Counter

PUA_TO_THAI: dict[str, str] = {
    # Windows variants (including legacy Angsana New fonts).
    "\uf700": "\u0e10",  # Descender-less Tho Than (ฐ)
    "\uf701": "\u0e34",  # Left Sara I
    "\uf702": "\u0e35",  # Left Sara Ii
    "\uf703": "\u0e36",  # Left Sara Ue
    "\uf704": "\u0e37",  # Left Sara Uee
    "\uf705": "\u0e48",  # Low-left Mai Ek
    "\uf706": "\u0e49",  # Low-left Mai Tho
    "\uf707": "\u0e4a",  # Low-left Mai Tri
    "\uf708": "\u0e4b",  # Low-left Mai Chattawa
    "\uf709": "\u0e4c",  # Low-left Thanthakhat
    "\uf70a": "\u0e48",  # Low Mai Ek
    "\uf70b": "\u0e49",  # Low Mai Tho
    "\uf70c": "\u0e4a",  # Low Mai Tri
    "\uf70d": "\u0e4b",  # Low Mai Chattawa
    "\uf70e": "\u0e4c",  # Low Thanthakhat
    "\uf70f": "\u0e0d",  # Descender-less Yo Ying (ญ)
    "\uf710": "\u0e31",  # Left Mai Han-Akat
    "\uf711": "\u0e4d",  # Left Nikhahit
    "\uf712": "\u0e47",  # Left Maitaikhu
    "\uf713": "\u0e48",  # Left Mai Ek
    "\uf714": "\u0e49",  # Left Mai Tho
    "\uf715": "\u0e4a",  # Left Mai Tri
    "\uf716": "\u0e4b",  # Left Mai Chattawa
    "\uf717": "\u0e4c",  # Left Thanthakhat
    "\uf718": "\u0e38",  # Low Sara U
    "\uf719": "\u0e39",  # Low Sara Uu
    "\uf71a": "\u0e3a",  # Low Phinthu
    # Mac variants occupy a different PUA range.
    "\uf884": "\u0e31",  # Left Mai Han-Akat
    "\uf885": "\u0e34",  # Left Sara I
    "\uf886": "\u0e35",  # Left Sara Ii
    "\uf887": "\u0e36",  # Left Sara Ue
    "\uf888": "\u0e37",  # Left Sara Uee
    "\uf889": "\u0e47",  # Left Maitaikhu
    "\uf88a": "\u0e48",  # Left Mai Ek
    "\uf88b": "\u0e48",  # Low Mai Ek
    "\uf88c": "\u0e48",  # Low-left Mai Ek
    "\uf88d": "\u0e49",  # Left Mai Tho
    "\uf88e": "\u0e49",  # Low Mai Tho
    "\uf88f": "\u0e49",  # Low-left Mai Tho
    "\uf890": "\u0e4a",  # Left Mai Tri
    "\uf891": "\u0e4a",  # Low Mai Tri
    "\uf892": "\u0e4a",  # Low-left Mai Tri
    "\uf893": "\u0e4b",  # Left Mai Chattawa
    "\uf894": "\u0e4b",  # Low Mai Chattawa
    "\uf895": "\u0e4b",  # Low-left Mai Chattawa
    "\uf896": "\u0e4c",  # Left Thanthakhat
    "\uf897": "\u0e4c",  # Low Thanthakhat
    "\uf898": "\u0e4c",  # Low-left Thanthakhat
    "\uf899": "\u0e4d",  # Left Nikhahit
    "\uf89a": "\u0e0d",  # Descender-less Yo Ying (ญ)
    "\uf89b": "\u0e38",  # Low Sara U
    "\uf89c": "\u0e39",  # Low Sara Uu
    "\uf89d": "\u0e3a",  # Low Phinthu
    "\uf89e": "\u0e10",  # Descender-less Tho Than (ฐ)
}

PUA_TRANSLATION_TABLE: dict[int, str] = str.maketrans(PUA_TO_THAI)


def decode_glyphs(text: str) -> str:
    """Translate documented positional Thai PUA glyphs; preserve all other characters."""
    if not text:
        return ""
    return text.translate(PUA_TRANSLATION_TABLE)


def is_pua(char: str) -> bool:
    """Return True if char lies in any Unicode Private Use Area."""
    code = ord(char)
    return 0xE000 <= code <= 0xF8FF or 0xF0000 <= code <= 0xFFFFD or 0x100000 <= code <= 0x10FFFD


def is_c1_control(char: str) -> bool:
    """Return True if char is a C1 control character (U+0080..U+009F)."""
    code = ord(char)
    return 0x0080 <= code <= 0x009F


def is_reserved_thai_codepoint(char: str) -> bool:
    """Return True if char is in an unassigned/reserved Thai Unicode range."""
    code = ord(char)
    return 0x0E3B <= code <= 0x0E3E or 0x0E5C <= code <= 0x0E7F


def count_codepoints(text: str) -> dict[str, int]:
    """Return sorted Unicode code point counts (U+XXXX -> count)."""
    return {f"U+{ord(char):04X}": count for char, count in sorted(Counter(text).items())}
