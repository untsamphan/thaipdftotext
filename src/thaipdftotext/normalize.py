"""Thai Unicode normalization for extracted PDF text.

Standard Unicode NFC/NFD does not repair Thai PDF encoding artifacts such as
decomposed Sara Am, misordered tone marks, or double Sara E.
"""

from __future__ import annotations

import re
import unicodedata

from thaipdftotext.decode import PUA_TRANSLATION_TABLE

RE_PUA = re.compile(r"[\uf700-\uf71f\ue000-\uf8ff]")
RE_ZERO_WIDTH = re.compile(r"[\ufeff\u200b\u200c\u200d]")

RE_LEADING_VOWEL_ILLEGAL_MARKS = re.compile(r"([\u0e40-\u0e44])[\u0e31\u0e34-\u0e3a\u0e47-\u0e4e]+")
RE_FOLLOWING_VOWEL_TONES = re.compile(r"([\u0e30\u0e32\u0e45])[\u0e48-\u0e4b]+")

RE_DOUBLE_SARA_E = re.compile(r"\u0e40\u0e40")
RE_MULTI_SARA_AE = re.compile(r"\u0e41{2,}")

RE_NIKHAHIT_TONE_SARA_AA = re.compile(r"\u0e4d([\u0e48-\u0e4b])\u0e32")
RE_TONE_NIKHAHIT_SARA_AA = re.compile(r"([\u0e48-\u0e4b])\u0e4d\u0e32")
RE_NIKHAHIT_SARA_AA = re.compile(r"\u0e4d\u0e32")
RE_SARA_AM_TONE = re.compile(r"\u0e33([\u0e48-\u0e4b])")

RE_TONE_BEFORE_UPPER = re.compile(r"([\u0e48-\u0e4b])([\u0e31\u0e34-\u0e37\u0e47\u0e4d])")
RE_TONE_BEFORE_LOWER = re.compile(r"([\u0e48-\u0e4b])([\u0e38\u0e39\u0e3a])")

RE_DUP_TONES = re.compile(r"([\u0e48-\u0e4b])[\u0e48-\u0e4b]+")
RE_DUP_MARKS = re.compile(r"([\u0e30\u0e32\u0e33\u0e31\u0e34-\u0e3a\u0e47\u0e4c-\u0e4e])\1+")

RE_STACKED_UPPER_VOWELS = re.compile(r"([\u0e31\u0e34-\u0e37])[\u0e31\u0e34-\u0e37]+")
RE_UPPER_LOWER_COLLISION_1 = re.compile(r"([\u0e31\u0e34-\u0e37])[\u0e38\u0e39]+")
RE_UPPER_LOWER_COLLISION_2 = re.compile(r"[\u0e38\u0e39]+([\u0e31\u0e34-\u0e37])")

RE_MAITAIKHU_TONE = re.compile(r"\u0e47[\u0e48-\u0e4b]+")
RE_TONE_MAITAIKHU = re.compile(r"[\u0e48-\u0e4b]+\u0e47")

RE_LATIN_L_BEFORE_THAI = re.compile(r"(^|[\s\(\[\{])l([\u0e01-\u0e2e])")

# Diagnostic detector for broken Sara Am / combining sequences caused by literal or inferred spaces.
RE_INTRACLUSTER_SPACE = re.compile(r"\u0e4d[ \t]+[\u0e48-\u0e4b]?\u0e32")


def normalize_thai_text(text: str) -> str:
    """Normalize Thai Unicode text while preserving unknown PUA codes and Phinthu/Nikhahit/Yamakkan."""
    if not text:
        return ""

    text = unicodedata.normalize("NFC", text)

    if RE_PUA.search(text):
        text = text.translate(PUA_TRANSLATION_TABLE)

    if "\ufeff" in text or "\u200b" in text or "\u200c" in text or "\u200d" in text:
        text = RE_ZERO_WIDTH.sub("", text)

    if "l" in text:
        text = RE_LATIN_L_BEFORE_THAI.sub(r"\g<1>เ\g<2>", text)

    if "\u0e40" in text or "\u0e41" in text:
        text = RE_DOUBLE_SARA_E.sub("\u0e41", text)
        text = RE_MULTI_SARA_AE.sub("\u0e41", text)

    text = RE_LEADING_VOWEL_ILLEGAL_MARKS.sub(r"\1", text)

    if "\u0e4d" in text or "\u0e33" in text:
        text = RE_NIKHAHIT_TONE_SARA_AA.sub(r"\1" + "\u0e33", text)
        text = RE_TONE_NIKHAHIT_SARA_AA.sub(r"\1" + "\u0e33", text)
        text = RE_NIKHAHIT_SARA_AA.sub("\u0e33", text)
        text = RE_SARA_AM_TONE.sub(r"\1" + "\u0e33", text)

    text = RE_FOLLOWING_VOWEL_TONES.sub(r"\1", text)

    text = RE_TONE_BEFORE_UPPER.sub(r"\2\1", text)
    text = RE_TONE_BEFORE_LOWER.sub(r"\2\1", text)

    if "\u0e47" in text:
        text = RE_MAITAIKHU_TONE.sub("\u0e47", text)
        text = RE_TONE_MAITAIKHU.sub("\u0e47", text)

    text = RE_DUP_TONES.sub(r"\1", text)
    text = RE_DUP_MARKS.sub(r"\1", text)
    text = RE_STACKED_UPPER_VOWELS.sub(r"\1", text)

    if "\u0e38" in text or "\u0e39" in text:
        text = RE_UPPER_LOWER_COLLISION_1.sub(r"\1", text)
        text = RE_UPPER_LOWER_COLLISION_2.sub(r"\1", text)

    if "\u0e33" in text:
        text = RE_SARA_AM_TONE.sub(r"\1" + "\u0e33", text)

    return text


def find_intracluster_spaces(text: str) -> list[dict[str, object]]:
    """Return matches where whitespace splits Nikhahit and (tone+)Sara Aa."""
    return [
        {"start": m.start(), "end": m.end(), "text": m.group(0)}
        for m in RE_INTRACLUSTER_SPACE.finditer(text)
    ]
