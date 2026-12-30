"""Derive raw-glyf SHA-256 outline map for Bucket C /Type0 fonts (Ticket 08).

Offline dev tool only (uses fontTools.ttLib to verify contours). Do NOT import
fontTools from runtime package code in src/thaipdftotext/.

Usage:
    .venv/bin/python3 scripts/derive_type0_outline_map.py
"""

from __future__ import annotations

import hashlib
import io
import json
import struct
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from fontTools.ttLib import TTFont
from pypdf import PdfReader

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from thaipdftotext.extract import _extract_type0_fontfile2_bytes, _parse_tounicode_maps, _resolve_dict

BOOK_DIR = Path("/Volumes/Elements/watsom/book")
TARGET_BOOKS = (
    "Book_Dhama in1hand_web.pdf",
    "book_Saitrong_Luangta_web.pdf",
)
OUTPUT_PATH = REPO_ROOT / "src" / "thaipdftotext" / "type0_outline_map.json"

# Explicit contour + context verified overrides for outlines that lack a clean
# single-codepoint peer in the corpus (or whose sole cross-subset peer is a
# leaked-syllable/wrong-slot entry). Keyed by (family, cid_hex) for readability
# and resolved strictly to raw glyf SHA-256 at generation time.
EXPLICIT_OUTLINE_VERIFIED_OVERRIDES: dict[tuple[str, int], tuple[str, str]] = {
    # U+FFFD nikhahit (nc=2, small closed ring above baseline, adv=0)
    ("DBKingKaan-Bold", 0x0056): ("\u0e4d", "contour_and_context_nikhahit_kam_tham"),
    ("JSJindara-Normal", 0x00CD): ("\u0e4d", "contour_and_context_nikhahit_kam_sam"),
    ("JSJindara-Bold", 0x00CD): ("\u0e4d", "contour_and_context_nikhahit_above_base_ring"),
    # Mis-mapped single-codepoint DBKingKaan-Bold 003E (no clean subset in corpus)
    ("DBKingKaan-Bold", 0x003E): ("\u0e32", "contour_and_context_sara_aa_kam_tham"),
    # U+FFFD CordiaNew / CordiaNew-Bold marks (verified via ASCII outline + prose context)
    ("CordiaNew", 0x0127): ("\u0e48", "contour_and_context_mai_ek_thua_pai"),
    ("CordiaNew", 0x0128): ("\u0e49", "contour_and_context_high_mai_tho"),
    ("CordiaNew", 0x012B): ("\u0e4c", "contour_and_context_thanthakhat_borisut"),
    ("CordiaNew", 0x0148): ("\u0e49", "contour_and_context_low_mai_tho_phu_sonjai"),
    ("CordiaNew-Bold", 0x0148): ("\u0e49", "contour_and_context_low_mai_tho_ru_thuk"),
    # U+FFFD DBThaiTextX-Bold / -Light 00B4 (visual outline + cross-subset votes confirm thanthakhat, NOT mai tho)
    ("DBThaiTextX-Bold", 0x00B4): ("\u0e4c", "contour_and_cross_subset_thanthakhat_likhasit"),
    ("DBThaiTextX-Light", 0x00B4): ("\u0e4c", "contour_and_cross_subset_thanthakhat_likhasit"),
    # Mis-mapped single-codepoint CordiaNew / CordiaNew-Bold marks (no clean corpus subset)
    ("CordiaNew", 0x0114): ("\u0e31", "contour_and_peer_mai_han_akat_matches_014C"),
    ("CordiaNew", 0x011A): ("\u0e37", "contour_two_right_stems_sara_uee"),
    ("CordiaNew", 0x011C): ("\u0e39", "contour_below_base_sara_uu"),
    ("CordiaNew-Bold", 0x011C): ("\u0e39", "contour_below_base_sara_uu"),
}

# Safety assertion: DBThaiTextX 00F8 (c92145496d...) passes naive nikhahit bbox
# criteria but context ("ผู้ใฝ่ธรรม") proves it is U+0E49 (mai tho), NEVER U+0E4D.
MAI_THO_TRAP_FAMILY_CID = ("DBThaiTextX", 0x00F8)


def _is_thai_multi(val: str) -> bool:
    return len(val) > 1 and any(0x0E00 <= ord(ch) <= 0x0E7F for ch in val)


def _raw_glyf_slice(ttf_bytes: bytes, gid: int) -> bytes:
    """Return the exact raw glyf table slice for gid as stored in the embedded TTF."""
    _sfnt, num_tables = struct.unpack_from(">IH", ttf_bytes, 0)
    tables: dict[bytes, tuple[int, int]] = {}
    for idx in range(num_tables):
        tag, _cs, offset, length = struct.unpack_from(">4sIII", ttf_bytes, 12 + idx * 16)
        tables[tag] = (offset, length)
    if not all(tag in tables for tag in (b"head", b"loca", b"glyf", b"maxp")):
        return b""
    head_off, _ = tables[b"head"]
    loca_off, _ = tables[b"loca"]
    glyf_off, glyf_len = tables[b"glyf"]
    maxp_off, _ = tables[b"maxp"]
    num_glyphs = struct.unpack_from(">H", ttf_bytes, maxp_off + 4)[0]
    if gid < 0 or gid >= num_glyphs:
        return b""
    index_to_loc_fmt = struct.unpack_from(">h", ttf_bytes, head_off + 50)[0]
    if index_to_loc_fmt == 0:
        g_start = struct.unpack_from(">H", ttf_bytes, loca_off + gid * 2)[0] * 2
        g_end = struct.unpack_from(">H", ttf_bytes, loca_off + (gid + 1) * 2)[0] * 2
    else:
        g_start = struct.unpack_from(">I", ttf_bytes, loca_off + gid * 4)[0]
        g_end = struct.unpack_from(">I", ttf_bytes, loca_off + (gid + 1) * 4)[0]
    if 0 <= g_start < g_end <= glyf_len:
        return ttf_bytes[glyf_off + g_start : glyf_off + g_end]
    return b""


def _glyph_meta(ttf_bytes: bytes, gid: int) -> dict[str, Any]:
    tt = TTFont(io.BytesIO(ttf_bytes))
    upm = tt["head"].unitsPerEm
    order = tt.getGlyphOrder()
    if gid >= len(order):
        return {}
    gname = order[gid]
    adv, _ = tt["hmtx"][gname]
    g = tt["glyf"][gname]
    if g.numberOfContours > 0:
        g.expand(tt["glyf"])
        return {
            "units_per_em": upm,
            "number_of_contours": g.numberOfContours,
            "advance_width": adv,
            "y_min_norm": round(g.yMin / upm, 4),
            "y_max_norm": round(g.yMax / upm, 4),
            "width_norm": round((g.xMax - g.xMin) / upm, 4),
            "height_norm": round((g.yMax - g.yMin) / upm, 4),
        }
    return {"units_per_em": upm, "number_of_contours": g.numberOfContours, "advance_width": adv}


def _collect_type0_fonts(pdf_path: Path) -> list[dict[str, Any]]:
    reader = PdfReader(pdf_path)
    seen: dict[tuple[str, str], dict[str, Any]] = {}
    for page in reader.pages:
        def walk(raw_res: Any) -> None:
            res = _resolve_dict(raw_res)
            if not res:
                return
            fonts = _resolve_dict(res.get("/Font"))
            if fonts:
                for ref in fonts.values():
                    font = _resolve_dict(ref)
                    if not font or str(font.get("/Subtype", "")) != "/Type0":
                        continue
                    cmap = font.get("/ToUnicode")
                    if cmap is None:
                        continue
                    cmap_obj = cmap.get_object() if hasattr(cmap, "get_object") else cmap
                    cmap_bytes = cmap_obj.get_data() if cmap_obj is not None else b""
                    cmap_sha = hashlib.sha256(cmap_bytes).hexdigest()
                    base_font = str(font.get("/BaseFont", ""))
                    key = (base_font, cmap_sha)
                    if key in seen:
                        continue
                    _, two_map = _parse_tounicode_maps(cmap_bytes.decode("latin-1"), cmap_sha)
                    ttf_bytes = _extract_type0_fontfile2_bytes(font)
                    multi = {c: v for c, v in two_map.items() if _is_thai_multi(v)}
                    fffd = {c: v for c, v in two_map.items() if "\ufffd" in v}
                    seen[key] = {
                        "book": pdf_path.name,
                        "base_font": base_font,
                        "family": base_font.split("+", 1)[-1].lstrip("/"),
                        "to_unicode_sha256": cmap_sha,
                        "ttf_bytes": ttf_bytes,
                        "two_map": two_map,
                        "multi_cids": multi,
                        "fffd_cids": fffd,
                        "is_affected": bool(multi or fffd),
                    }
            xobjs = _resolve_dict(res.get("/XObject"))
            if xobjs:
                for ref in xobjs.values():
                    xo = _resolve_dict(ref)
                    if xo and str(xo.get("/Subtype", "")) == "/Form":
                        walk(xo.get("/Resources"))

        walk(page.get("/Resources"))
    return list(seen.values())


def _unicode_label(ch: str) -> str:
    return f"U+{ord(ch):04X}"


def main() -> int:
    pdf_files = sorted(p for p in BOOK_DIR.glob("*.pdf") if not p.name.startswith("."))
    all_fonts: list[dict[str, Any]] = []
    for pdf_path in pdf_files:
        all_fonts.extend(_collect_type0_fonts(pdf_path))

    # Build cross-subset single-codepoint reference votes.
    clean_votes: dict[str, Counter[str]] = defaultdict(Counter)
    all_single_votes: dict[str, Counter[str]] = defaultdict(Counter)
    for font in all_fonts:
        ttf = font["ttf_bytes"]
        if ttf is None:
            continue
        for cid, val in font["two_map"].items():
            if len(val) != 1 or val == "\ufffd":
                continue
            raw_glyf = _raw_glyf_slice(ttf, cid)
            if not raw_glyf:
                continue
            sha = hashlib.sha256(raw_glyf).hexdigest()
            all_single_votes[sha][val] += 1
            if not font["is_affected"]:
                clean_votes[sha][val] += 1

    affected_fonts = [
        font for font in all_fonts if font["book"] in TARGET_BOOKS and font["is_affected"]
    ]
    affected_cmaps: dict[str, dict[str, Any]] = {}
    entries: dict[str, dict[str, Any]] = {}

    def record_entry(
        sha: str,
        target_char: str,
        verification: str,
        ref: str,
        category: str,
        ttf_bytes: bytes,
        cid: int,
    ) -> None:
        if len(target_char) != 1:
            raise SystemExit(f"Expected single codepoint for {ref}, got {target_char!r}")
        existing = entries.get(sha)
        if existing is not None:
            if existing["char"] != target_char:
                raise SystemExit(
                    f"Conflict for {sha[:10]}: existing {existing['char']!r} ({existing['seen_in']}) "
                    f"vs new {target_char!r} ({ref})"
                )
            if ref not in existing["seen_in"]:
                existing["seen_in"].append(ref)
            if category not in existing["categories"]:
                existing["categories"].append(category)
            return
        entries[sha] = {
            "target_unicode": _unicode_label(target_char),
            "char": target_char,
            "verification": verification,
            "categories": [category],
            "geometry": _glyph_meta(ttf_bytes, cid),
            "seen_in": [ref],
        }

    # Resolve explicit overrides strictly to their raw glyf SHA-256s.
    explicit_by_sha: dict[str, tuple[str, str]] = {}
    trap_sha: str | None = None
    for font in affected_fonts:
        ttf = font["ttf_bytes"]
        if ttf is None:
            continue
        cmap_sha = font["to_unicode_sha256"]
        cmap_entry = affected_cmaps.setdefault(
            cmap_sha,
            {"book": font["book"], "base_fonts": []},
        )
        if font["base_font"] not in cmap_entry["base_fonts"]:
            cmap_entry["base_fonts"].append(font["base_font"])

        for cid, val in sorted(font["two_map"].items()):
            raw_glyf = _raw_glyf_slice(ttf, cid)
            if not raw_glyf:
                continue
            sha = hashlib.sha256(raw_glyf).hexdigest()
            key = (font["family"], cid)
            if key == MAI_THO_TRAP_FAMILY_CID:
                trap_sha = sha
            if key in EXPLICIT_OUTLINE_VERIFIED_OVERRIDES:
                explicit_by_sha[sha] = EXPLICIT_OUTLINE_VERIFIED_OVERRIDES[key]

    # Populate all U+FFFD, thai_multi, and conflicted/explicit single-codepoint entries.
    for font in affected_fonts:
        ttf = font["ttf_bytes"]
        if ttf is None:
            continue
        for cid, val in sorted(font["two_map"].items()):
            raw_glyf = _raw_glyf_slice(ttf, cid)
            if not raw_glyf:
                continue
            sha = hashlib.sha256(raw_glyf).hexdigest()
            ref = f"{font['book']}:{font['base_font']}:0x{cid:04X}"
            cv = clean_votes.get(sha, Counter())
            sv = all_single_votes.get(sha, Counter())

            if "\ufffd" in val:
                if sha in explicit_by_sha:
                    target_ch, reason = explicit_by_sha[sha]
                    record_entry(sha, target_ch, reason, ref, "fffd", ttf, cid)
                elif len(cv) == 1:
                    target_ch = next(iter(cv))
                    record_entry(sha, target_ch, "clean_corpus_subset_match", ref, "fffd", ttf, cid)
                elif len(sv) == 1:
                    target_ch = next(iter(sv))
                    record_entry(sha, target_ch, "cross_subset_single_match", ref, "fffd", ttf, cid)
                else:
                    raise SystemExit(f"Unresolved U+FFFD CID: {ref} sha={sha[:10]} cln={dict(cv)} all={dict(sv)}")
            elif _is_thai_multi(val):
                first_ch = val[0]
                if len(cv) == 1 and next(iter(cv)) != first_ch:
                    raise SystemExit(f"Multi first-char mismatch vs clean ref: {ref} val={val!r} cln={dict(cv)}")
                if len(sv) == 1 and next(iter(sv)) != first_ch:
                    raise SystemExit(f"Multi first-char mismatch vs single ref: {ref} val={val!r} all={dict(sv)}")
                ver = (
                    "thai_multi_first_cp_and_clean_subset_match"
                    if len(cv) == 1
                    else "thai_multi_first_cp_and_single_subset_match"
                    if len(sv) == 1
                    else "thai_multi_first_cp_single_glyph"
                )
                record_entry(sha, first_ch, ver, ref, "thai_multi", ttf, cid)
            elif len(val) == 1:
                if sha in explicit_by_sha:
                    target_ch, reason = explicit_by_sha[sha]
                    if target_ch != val:
                        record_entry(sha, target_ch, reason, ref, "single_mismapped", ttf, cid)
                elif len(cv) == 1 and next(iter(cv)) != val:
                    target_ch = next(iter(cv))
                    record_entry(sha, target_ch, "clean_corpus_subset_match", ref, "single_mismapped", ttf, cid)
                elif not cv and len(sv) > 1:
                    # Cross-subset majority vote only when strictly dominant (never ambiguous tie).
                    top_two = sv.most_common(2)
                    if top_two[0][1] >= 2 and top_two[0][1] > top_two[1][1]:
                        target_ch = top_two[0][0]
                        if target_ch != val:
                            record_entry(
                                sha, target_ch, "cross_subset_majority_match", ref, "single_mismapped", ttf, cid
                            )
                    else:
                        raise SystemExit(f"Ambiguous single-cp conflict: {ref} val={val!r} all={dict(sv)}")

    # Mandatory trap assertion: DBThaiTextX 00F8 must map to U+0E49 (mai tho), NEVER U+0E4D.
    if trap_sha is None or entries[trap_sha]["target_unicode"] != "U+0E49":
        raise SystemExit(f"Trap assertion failed for DBThaiTextX 00F8: trap_sha={trap_sha}")

    for info in affected_cmaps.values():
        info["base_fonts"].sort()
    for entry in entries.values():
        entry["categories"].sort()
        entry["seen_in"].sort()

    payload = {
        "schema_version": 1,
        "target_books": list(TARGET_BOOKS),
        "affected_font_count": len(affected_fonts),
        "affected_to_unicode_sha256_count": len(affected_cmaps),
        "affected_to_unicode_sha256": dict(sorted(affected_cmaps.items())),
        "entry_count": len(entries),
        "entries": dict(sorted(entries.items())),
    }
    OUTPUT_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Wrote {OUTPUT_PATH}")
    print(f"Affected fonts: {len(affected_fonts)} ({len(affected_cmaps)} unique /ToUnicode CMaps)")
    print(f"Total verified raw-glyf SHA-256 entries: {len(entries)}")
    by_cat = Counter(cat for e in entries.values() for cat in e["categories"])
    print(f"By category: {dict(sorted(by_cat.items()))}")
    print(f"Trap check OK: DBThaiTextX:00F8 ({trap_sha[:10]}) -> {entries[trap_sha]['target_unicode']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
