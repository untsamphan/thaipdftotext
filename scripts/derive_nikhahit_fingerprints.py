"""Derive outline fingerprints for /Type0 nikhahit (U+0E4D) U+FFFD subsets.

Offline dev tool only (uses fontTools.ttLib). Do NOT import fontTools from
runtime package code in src/thaipdftotext/.

Usage:
    .venv/bin/python3 scripts/derive_nikhahit_fingerprints.py
"""

from __future__ import annotations

import hashlib
import io
import json
import struct
import sys
from pathlib import Path
from typing import Any

from fontTools.ttLib import TTFont
from pypdf import PdfReader

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from thaipdftotext.extract import _resolve_dict, parse_cmap_source_ranges

BOOK_DIR = Path("/Volumes/Elements/watsom/book")
BUCKET_B_BOOKS = (
    "Book_KaeFaoDoo_Web.pdf",
    "KarnRooTham.pdf",
    "mindfulness-the-secret-to-introspection.pdf",
)
BUCKET_C_BOOKS = (
    "Book_Dhama in1hand_web.pdf",
    "book_Saitrong_Luangta_web.pdf",
)
OUTPUT_PATH = REPO_ROOT / "src" / "thaipdftotext" / "nikhahit_fingerprints.json"

# Explicit geometric criteria for an above-base closed-ring nikhahit (U+0E4D).
MIN_Y_NORM = 0.38
MAX_Y_MIN_NORM = 0.52
MIN_Y_MAX_NORM = 0.50
MAX_Y_MAX_NORM = 0.65
MIN_SIZE_NORM = 0.09
MAX_SIZE_NORM = 0.17
MIN_ASPECT = 0.80
MAX_ASPECT = 1.45


def _contour_bbox(coords: Any, start: int, end: int) -> tuple[int, int, int, int]:
    xs = [coords[i][0] for i in range(start, end + 1)]
    ys = [coords[i][1] for i in range(start, end + 1)]
    return min(xs), min(ys), max(xs), max(ys)


def _check_nikhahit_geometry(glyph: Any, upm: int, advance_width: int) -> tuple[bool, dict[str, Any], str]:
    """Check explicit geometric criteria: nc=2, small closed ring above baseline, adv=0."""
    nc = glyph.numberOfContours
    if nc != 2:
        return False, {"number_of_contours": nc}, f"nc={nc} != 2"
    if advance_width != 0:
        return False, {"advance_width": advance_width}, f"adv={advance_width} != 0"
    ends = glyph.endPtsOfContours
    c0 = _contour_bbox(glyph.coordinates, 0, ends[0])
    c1 = _contour_bbox(glyph.coordinates, ends[0] + 1, ends[1])
    b0_contains_b1 = c0[0] < c1[0] and c0[1] < c1[1] and c0[2] > c1[2] and c0[3] > c1[3]
    b1_contains_b0 = c1[0] < c0[0] and c1[1] < c0[1] and c1[2] > c0[2] and c1[3] > c0[3]
    w_norm = (glyph.xMax - glyph.xMin) / upm
    h_norm = (glyph.yMax - glyph.yMin) / upm
    y_min_norm = glyph.yMin / upm
    y_max_norm = glyph.yMax / upm
    aspect = (w_norm / h_norm) if h_norm > 0 else 0.0
    metrics = {
        "units_per_em": upm,
        "number_of_contours": nc,
        "contour_point_counts": [ends[0] + 1, ends[1] - ends[0]],
        "advance_width": advance_width,
        "bbox": [glyph.xMin, glyph.yMin, glyph.xMax, glyph.yMax],
        "y_min_norm": round(y_min_norm, 4),
        "y_max_norm": round(y_max_norm, 4),
        "width_norm": round(w_norm, 4),
        "height_norm": round(h_norm, 4),
        "aspect_ratio": round(aspect, 4),
        "is_nested_ring": bool(b0_contains_b1 or b1_contains_b0),
    }
    if not (b0_contains_b1 or b1_contains_b0):
        return False, metrics, "contours_not_nested"
    if not (MIN_Y_NORM <= y_min_norm <= MAX_Y_MIN_NORM and MIN_Y_MAX_NORM <= y_max_norm <= MAX_Y_MAX_NORM):
        return False, metrics, f"y_norm_out_of_range({y_min_norm:.3f},{y_max_norm:.3f})"
    if not (MIN_SIZE_NORM <= w_norm <= MAX_SIZE_NORM and MIN_SIZE_NORM <= h_norm <= MAX_SIZE_NORM):
        return False, metrics, f"size_norm_out_of_range({w_norm:.3f},{h_norm:.3f})"
    if not (MIN_ASPECT <= aspect <= MAX_ASPECT):
        return False, metrics, f"aspect_out_of_range({aspect:.2f})"
    return True, metrics, "ok"


def _iter_type0_fffd_fonts(pdf_path: Path) -> list[dict[str, Any]]:
    reader = PdfReader(pdf_path)
    seen: set[tuple[str, tuple[str, ...], str]] = set()
    items: list[dict[str, Any]] = []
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
                    fffd_codes = parse_cmap_source_ranges(cmap_bytes.decode("latin-1"))["fffd_source_codes"]
                    if not fffd_codes:
                        continue
                    base_font = str(font.get("/BaseFont", ""))
                    key = (base_font, tuple(fffd_codes), cmap_sha)
                    if key in seen:
                        continue
                    seen.add(key)
                    desc = font.get("/DescendantFonts")
                    desc_list = desc.get_object() if hasattr(desc, "get_object") else desc
                    dfont = _resolve_dict(desc_list[0]) if desc_list else None
                    if not dfont:
                        continue
                    fdesc = _resolve_dict(dfont.get("/FontDescriptor"))
                    ff2 = fdesc.get("/FontFile2") if fdesc else None
                    if ff2 is None:
                        continue
                    ff2_obj = ff2.get_object() if hasattr(ff2, "get_object") else ff2
                    items.append(
                        {
                            "book": pdf_path.name,
                            "base_font": base_font,
                            "to_unicode_sha256": cmap_sha,
                            "cid_to_gid_map": str(dfont.get("/CIDToGIDMap", "")),
                            "fffd_codes": fffd_codes,
                            "ttf_bytes": ff2_obj.get_data(),
                        }
                    )
            xobjs = _resolve_dict(res.get("/XObject"))
            if xobjs:
                for ref in xobjs.values():
                    xo = _resolve_dict(ref)
                    if xo and str(xo.get("/Subtype", "")) == "/Form":
                        walk(xo.get("/Resources"))

        walk(page.get("/Resources"))
    return items


def _raw_glyf_slice(ttf_bytes: bytes, gid: int) -> bytes:
    """Return the exact raw glyf table slice for gid as stored in the embedded TTF."""
    _sfnt, num_tables = struct.unpack_from(">IH", ttf_bytes, 0)
    tables: dict[bytes, tuple[int, int]] = {}
    for idx in range(num_tables):
        tag, _cs, offset, length = struct.unpack_from(">4sIII", ttf_bytes, 12 + idx * 16)
        tables[tag] = (offset, length)
    head_off, _ = tables[b"head"]
    loca_off, _ = tables[b"loca"]
    glyf_off, _ = tables[b"glyf"]
    index_to_loc_fmt = struct.unpack_from(">h", ttf_bytes, head_off + 50)[0]
    if index_to_loc_fmt == 0:
        g_start = struct.unpack_from(">H", ttf_bytes, loca_off + gid * 2)[0] * 2
        g_end = struct.unpack_from(">H", ttf_bytes, loca_off + (gid + 1) * 2)[0] * 2
    else:
        g_start = struct.unpack_from(">I", ttf_bytes, loca_off + gid * 4)[0]
        g_end = struct.unpack_from(">I", ttf_bytes, loca_off + (gid + 1) * 4)[0]
    return ttf_bytes[glyf_off + g_start : glyf_off + g_end]


def main() -> int:
    fingerprints: dict[str, dict[str, Any]] = {}
    bucket_c_excluded_cmaps: dict[str, dict[str, Any]] = {}
    negative_checks: list[dict[str, Any]] = []

    for book in BUCKET_B_BOOKS:
        pdf_path = BOOK_DIR / book
        for item in _iter_type0_fffd_fonts(pdf_path):
            tt = TTFont(io.BytesIO(item["ttf_bytes"]))
            upm = tt["head"].unitsPerEm
            glyf = tt["glyf"]
            hmtx = tt["hmtx"]
            glyph_order = tt.getGlyphOrder()
            for code_hex in item["fffd_codes"]:
                cid = int(code_hex, 16)
                if cid >= len(glyph_order):
                    continue
                gname = glyph_order[cid]
                glyph = glyf[gname]
                if glyph.numberOfContours > 0:
                    glyph.expand(glyf)
                adv, _ = hmtx[gname]
                ok, metrics, reason = _check_nikhahit_geometry(glyph, upm, adv)
                if not ok:
                    raise SystemExit(
                        f"Unexpected non-nikhahit glyph in Bucket B {book} {item['base_font']} 0x{code_hex}: {reason}"
                    )
                raw_glyf = _raw_glyf_slice(item["ttf_bytes"], cid)
                glyf_sha = hashlib.sha256(raw_glyf).hexdigest()
                entry = fingerprints.setdefault(
                    glyf_sha,
                    {
                        "target_unicode": "U+0E4D",
                        "geometry": metrics,
                        "seen_in": [],
                    },
                )
                ref = f"{book}:{item['base_font']}:0x{code_hex}"
                if ref not in entry["seen_in"]:
                    entry["seen_in"].append(ref)

    for book in BUCKET_C_BOOKS:
        pdf_path = BOOK_DIR / book
        for item in _iter_type0_fffd_fonts(pdf_path):
            tt = TTFont(io.BytesIO(item["ttf_bytes"]))
            upm = tt["head"].unitsPerEm
            glyf = tt["glyf"]
            hmtx = tt["hmtx"]
            glyph_order = tt.getGlyphOrder()
            for code_hex in item["fffd_codes"]:
                cid = int(code_hex, 16)
                if cid >= len(glyph_order):
                    continue
                gname = glyph_order[cid]
                glyph = glyf[gname]
                if glyph.numberOfContours > 0:
                    glyph.expand(glyf)
                adv, _ = hmtx[gname]
                ok, metrics, reason = _check_nikhahit_geometry(glyph, upm, adv)
                raw_glyf = _raw_glyf_slice(item["ttf_bytes"], cid) if glyph.numberOfContours > 0 else b""
                glyf_sha = hashlib.sha256(raw_glyf).hexdigest() if raw_glyf else None
                in_derived_set = glyf_sha in fingerprints if glyf_sha else False
                negative_checks.append(
                    {
                        "book": book,
                        "base_font": item["base_font"],
                        "code": f"0x{code_hex}",
                        "geometry_match": ok,
                        "geometry_reason": reason,
                        "in_derived_fingerprint_set": in_derived_set,
                        "glyf_sha256": glyf_sha,
                        "to_unicode_sha256": item["to_unicode_sha256"],
                    }
                )
                # Exclude every Bucket C subset whose non-FFFD characters are corrupted
                # (or explicitly listed in Ticket 03 as unrecovered: DBGillSiamX-Light and
                # book_Saitrong_Luangta_web.pdf).
                if in_derived_set:
                    bucket_c_excluded_cmaps[item["to_unicode_sha256"]] = {
                        "book": book,
                        "base_font": item["base_font"],
                        "reason": "Bucket C subset excluded (corrupted non-FFFD text or Ticket 03 scope)",
                    }

    payload = {
        "schema_version": 1,
        "target_unicode": "U+0E4D",
        "geometric_criteria": {
            "number_of_contours": 2,
            "is_nested_ring": True,
            "advance_width": 0,
            "y_min_norm": [MIN_Y_NORM, MAX_Y_MIN_NORM],
            "y_max_norm": [MIN_Y_MAX_NORM, MAX_Y_MAX_NORM],
            "width_norm": [MIN_SIZE_NORM, MAX_SIZE_NORM],
            "height_norm": [MIN_SIZE_NORM, MAX_SIZE_NORM],
            "aspect_ratio": [MIN_ASPECT, MAX_ASPECT],
        },
        "fingerprint_count": len(fingerprints),
        "fingerprints": dict(sorted(fingerprints.items())),
        "bucket_c_excluded_to_unicode_sha256": dict(sorted(bucket_c_excluded_cmaps.items())),
        "bucket_c_negative_checks": {
            "total_codes_checked": len(negative_checks),
            "rejected_by_geometry": sum(1 for c in negative_checks if not c["geometry_match"]),
            "passed_geometry_not_in_derived_set": sum(
                1 for c in negative_checks if c["geometry_match"] and not c["in_derived_fingerprint_set"]
            ),
            "shared_outline_excluded_by_bucket_c_cmap": sum(
                1 for c in negative_checks if c["in_derived_fingerprint_set"]
            ),
        },
    }
    OUTPUT_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Wrote {OUTPUT_PATH}")
    print(f"Derived fingerprints: {len(fingerprints)}")
    print(f"Bucket C checks: {payload['bucket_c_negative_checks']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
