"""Recovery rule constants and packaged JSON reference data loaders."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

LEAKED_GLYPH_NAME_RULE_ID = "leaked_glyph_name_differences"
TYPE1_FFFD_DIFFERENCES_RULE_ID = "type1_fffd_differences"
MACTHAI_SYMBOL_MAPPED_RULE_ID = "macthai_symbol_mapped_tounicode"
TYPE0_NIKHAHIT_RULE_ID = "type0_nikhahit_outline"
TYPE0_OUTLINE_MAP_RULE_ID = "type0_outline_cmap_recovery"
TYPE1_CFF_EMPTY_SPACE_RULE_ID = "type1_cff_empty_space"
TYPE1_MACTHAI_OUTLINE_RULE_ID = "type1_macthai_outline_verification"
TYPE0_OUTLINE_MODEL_RULE_ID = "type0_outline_model_recovery"
THAI_NUMERAL_ASCII_RULE_ID = "thai_numeral_in_ascii_converted"
ZAPFDINGBATS_UNASSIGNED_RULE_ID = "zapfdingbats_unassigned_c1_dropped"
TYPE0_WINGDINGS_GLYF_RULE_ID = "type0_wingdings_glyf_fingerprint"
TRUETYPE_POST_UNI_RULE_ID = "truetype_post_uni_glyph_name"
TYPE1_GID_OUTLINE_RULE_ID = "type1_gid_outline_recovery"

DEFAULT_OUTLINE_MIN_SIM = 0.76
DEFAULT_OUTLINE_MIN_PROB = 0.55
DEFAULT_OUTLINE_MIN_MARGIN = 0.15
DEFAULT_THAI_NUMERAL_MIN_DIGITS = 3
DEFAULT_THAI_NUMERAL_MIN_CONSENSUS = 0.80
ASCII_TO_THAI_DIGIT: dict[str, str] = {str(d): chr(0x0E50 + d) for d in range(10)}

_PACKAGE_ROOT = Path(__file__).resolve().parent.parent
_NIKHAHIT_FINGERPRINTS_PATH = _PACKAGE_ROOT / "nikhahit_fingerprints.json"
_TYPE0_OUTLINE_MAP_PATH = _PACKAGE_ROOT / "type0_outline_map.json"


def _load_json_dict(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise TypeError(f"Expected JSON object in {path.name}")
    return data


def _load_nikhahit_fingerprint_data() -> tuple[frozenset[str], frozenset[str], dict[str, Any]]:
    data = _load_json_dict(_NIKHAHIT_FINGERPRINTS_PATH)
    return (
        frozenset(data["fingerprints"].keys()),
        frozenset(data["bucket_c_excluded_to_unicode_sha256"].keys()),
        data["geometric_criteria"],
    )


def _load_type0_outline_map_data() -> tuple[dict[str, str], frozenset[str]]:
    data = _load_json_dict(_TYPE0_OUTLINE_MAP_PATH)
    outline_map = {sha: entry["char"] for sha, entry in data["entries"].items()}
    affected_cmaps = frozenset(data["affected_to_unicode_sha256"].keys())
    return outline_map, affected_cmaps


(
    VERIFIED_NIKHAHIT_GLYF_SHA256,
    BUCKET_C_EXCLUDED_TO_UNICODE_SHA256,
    NIKHAHIT_GEOMETRIC_CRITERIA,
) = _load_nikhahit_fingerprint_data()
VERIFIED_TYPE0_OUTLINE_MAP, AFFECTED_TYPE0_OUTLINE_TO_UNICODE_SHA256 = _load_type0_outline_map_data()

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

# Exact verified non-Thai glyph names observed across corpus audits (no full AGL table).
VERIFIED_NON_THAI_GLYPH_NAMES: dict[str, str] = {
    "space": " ",
    "quotedblleft": "\u201c",
    "quotedblright": "\u201d",
    "parenleft": "(",
    "ellipsis": "\u2026",
    "endash": "\u2013",
    "quoteright": "\u2019",
}

# Confirmed afii glyph-number range and corpus swap for leaked /Encoding /Differences names.
AFII_THAI_MIN = 59681
AFII_THAI_MAX = 59771
AFII_MAI_HAN_AKAT_SWAPPED = 59728  # Confirmed corpus swap -> U+0E31 (mai han-akat)
AFII_SARA_A_SWAPPED = 59729  # Confirmed corpus swap -> U+0E30 (sara a)

# Verified /Type0 Wingdings embedded glyf SHA-256 -> Unicode (visually confirmed from DailyPrayer.pdf).
VERIFIED_WINGDINGS_GLYF_SHA256: dict[str, str] = {
    "f4a8ef44c303ed09060c162284fcbdc855f2c638d17ffce8fe495ef43f880341": "\u2610",  # Ballot box ☐ (p.206)
    "aa454af3c404aae3130d3d52f68843b41a0ea67ba13f3a85e471ed856a54f80c": "\u2748",  # Heavy sparkle ❈ (p.2 header)
    "3beaf11bb6cf7bb5df0ba8c3b1f76a8222afbd48f0a14f69d438a86d2ae17b34": "\u2756",  # Black diamond minus white X ❖ (p.256)
}
