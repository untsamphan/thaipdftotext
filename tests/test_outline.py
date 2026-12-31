"""Unit tests for thaipdftotext.outline extraction, calibration, tofu gating, and Hybrid features."""

from __future__ import annotations

import io
import math
import struct
from typing import Any

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._c_m_a_p import CmapSubtable
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from thaipdftotext.outline import (
    FlattenContoursPen,
    estimate_font_slant,
    estimate_font_vertical_metrics,
    extract_calibrated_hybrid,
    extract_glyph_record,
    extract_truetype_glyphs,
    extract_type0_glyphs,
    extract_type1_cff_glyphs,
    is_geom_combining,
    is_tofu_box,
    load_ttf_defensive,
    read_ttf_cmap,
)
from thaipdftotext.ttf import (
    _decode_cid_to_gid_map_stream,
    _extract_type0_fontfile2_and_cid_map,
    _extract_type0_fontfile2_bytes,
)


def _build_rect_ttglyph(x0: int, y0: int, x1: int, y1: int) -> Any:
    pen = TTGlyphPen(None)
    pen.moveTo((x0, y0))
    pen.lineTo((x1, y0))
    pen.lineTo((x1, y1))
    pen.lineTo((x0, y1))
    pen.closePath()
    return pen.glyph()


def _build_synthetic_ttf_bytes(
    *,
    include_composite: bool = True,
    wrap_negative_adv: bool = False,
) -> bytes:
    fb = FontBuilder(1000, isTTF=True)
    glyph_order = [".notdef", "base_rect", "mark_curve", "wrapped_mark"]
    if include_composite:
        glyph_order.append("comp_glyph")
    fb.setupGlyphOrder(glyph_order)

    cmap = {0x0041: "base_rect", 0x0E34: "mark_curve", 0x0E48: "wrapped_mark"}
    if include_composite:
        cmap[0x0E01] = "comp_glyph"
    fb.setupCharacterMap(cmap)

    # Curved Thai-like above mark (quadratic Bezier)
    curve_pen = TTGlyphPen(None)
    curve_pen.moveTo((100, 620))
    curve_pen.qCurveTo((220, 740), (360, 620))
    curve_pen.lineTo((320, 580))
    curve_pen.qCurveTo((220, 660), (140, 580))
    curve_pen.closePath()
    mark_glyph = curve_pen.glyph()

    glyf: dict[str, Any] = {
        ".notdef": _build_rect_ttglyph(50, 0, 450, 700),
        "base_rect": _build_rect_ttglyph(50, 0, 450, 500),
        "mark_curve": mark_glyph,
        "wrapped_mark": _build_rect_ttglyph(120, 600, 260, 740),
    }
    if include_composite:
        comp_pen = TTGlyphPen(glyf)
        comp_pen.addComponent("base_rect", (1, 0, 0, 1, 0, 0))
        comp_pen.addComponent("mark_curve", (1, 0, 0, 1, 40, -10))
        glyf["comp_glyph"] = comp_pen.glyph()
    fb.setupGlyf(glyf)

    metrics: dict[str, tuple[int, int]] = {
        ".notdef": (500, 50),
        "base_rect": (500, 50),
        "mark_curve": (0, 100),
        "wrapped_mark": (65532 if wrap_negative_adv else 0, 120),
    }
    if include_composite:
        metrics["comp_glyph"] = (540, 50)
    fb.setupHorizontalMetrics(metrics)
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "SynthThai", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()

    buf = io.BytesIO()
    fb.font.save(buf)
    return buf.getvalue()


def _truncate_ttf_hmtx(ttf_bytes: bytes, keep_bytes: int = 8) -> bytes:
    """Return a copy of ttf_bytes whose hmtx table directory entry is truncated."""
    data = bytearray(ttf_bytes)
    _sfnt, num_tables = struct.unpack_from(">IH", data, 0)
    for i in range(num_tables):
        entry_off = 12 + i * 16
        tag = bytes(data[entry_off : entry_off + 4])
        if tag == b"hmtx":
            _checksum, _offset, length = struct.unpack_from(">III", data, entry_off + 4)
            new_len = min(keep_bytes, length - 4)
            struct.pack_into(">I", data, entry_off + 12, new_len)
            break
    return bytes(data)


def _build_synthetic_cff_bytes() -> bytes:
    fb = FontBuilder(1000, isTTF=False)
    fb.setupGlyphOrder([".notdef", "baseA", "combMark"])
    fb.setupCharacterMap({0x0041: "baseA", 0x0E48: "combMark"})

    cs: dict[str, Any] = {}
    pen_nd = T2CharStringPen(500, None)
    pen_nd.moveTo((50, 0))
    pen_nd.lineTo((450, 0))
    pen_nd.lineTo((450, 700))
    pen_nd.lineTo((50, 700))
    pen_nd.closePath()
    cs[".notdef"] = pen_nd.getCharString()

    pen_a = T2CharStringPen(520, None)
    pen_a.moveTo((60, 0))
    pen_a.curveTo((60, 300), (200, 500), (300, 500))
    pen_a.curveTo((400, 500), (460, 300), (460, 0))
    pen_a.lineTo((380, 0))
    pen_a.lineTo((380, 380))
    pen_a.lineTo((140, 380))
    pen_a.lineTo((140, 0))
    pen_a.closePath()
    cs["baseA"] = pen_a.getCharString()

    # Non-zero-width combining mark (like MacThai /Type1 CFF)
    pen_m = T2CharStringPen(180, None)
    pen_m.moveTo((20, 620))
    pen_m.lineTo((160, 620))
    pen_m.lineTo((160, 760))
    pen_m.lineTo((20, 760))
    pen_m.closePath()
    cs["combMark"] = pen_m.getCharString()

    fb.setupCFF(
        psName="SynthCFF",
        fontInfo={"FullName": "SynthCFF Regular"},
        charStringsDict=cs,
        privateDict={"defaultWidthX": 0, "nominalWidthX": 0},
    )
    fb.setupHorizontalMetrics({".notdef": (500, 50), "baseA": (520, 60), "combMark": (180, 20)})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "SynthCFF", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()

    cff_table = fb.font["CFF "].cff
    out = io.BytesIO()
    cff_table.compile(out, fb.font)
    return out.getvalue()


def test_flatten_simple_and_composite_ttf_and_wrapped_negative_adv() -> None:
    ttf_bytes = _build_synthetic_ttf_bytes(include_composite=True, wrap_negative_adv=True)
    tt = load_ttf_defensive(ttf_bytes)
    gset = tt.getGlyphSet()
    hmtx = tt["hmtx"].metrics
    upm = float(tt["head"].unitsPerEm)

    # Simple curved glyph
    rec_mark = extract_glyph_record(gset, "mark_curve", upm, float(hmtx["mark_curve"][0]))
    assert rec_mark is not None
    assert rec_mark["nc"] == 1
    assert rec_mark["adv_zero"] is True
    assert len(rec_mark["contours"][0]) > 10

    # Composite glyph recursively flattens both components
    rec_comp = extract_glyph_record(gset, "comp_glyph", upm, float(hmtx["comp_glyph"][0]))
    assert rec_comp is not None
    assert rec_comp["nc"] == 2
    assert rec_comp["adv_zero"] is False

    # Wrapped negative hmtx advance (> 32767) treated as zero-width
    rec_wrap = extract_glyph_record(gset, "wrapped_mark", upm, float(hmtx["wrapped_mark"][0]))
    assert rec_wrap is not None
    assert rec_wrap["adv_zero"] is True
    assert rec_wrap["adv_norm"] == 0.0
    tt.close()


def test_truncated_hmtx_ttf_loads_defensively() -> None:
    ttf_bytes = _build_synthetic_ttf_bytes(include_composite=True, wrap_negative_adv=True)
    trunc_bytes = _truncate_ttf_hmtx(ttf_bytes, keep_bytes=8)

    # Loading defensively pads hmtx and extracts glyphs without crashing
    tt = load_ttf_defensive(trunc_bytes)
    gset = tt.getGlyphSet()
    hmtx = tt["hmtx"].metrics
    upm = float(tt["head"].unitsPerEm)
    rec = extract_glyph_record(gset, "comp_glyph", upm, float(hmtx["comp_glyph"][0]))
    assert rec is not None
    assert rec["nc"] == 2
    assert rec["adv_zero"] is True  # padded advance is 0
    tt.close()


def test_read_ttf_cmap_reads_platform_1_0_and_3_0() -> None:
    ttf_bytes = _build_synthetic_ttf_bytes(include_composite=False)
    tt = TTFont(io.BytesIO(ttf_bytes))
    sub_3_0 = CmapSubtable.newSubtable(4)
    sub_3_0.platformID = 3
    sub_3_0.platEncID = 0
    sub_3_0.language = 0
    sub_3_0.cmap = {0xF042: "base_rect"}

    sub_1_0 = CmapSubtable.newSubtable(0)
    sub_1_0.platformID = 1
    sub_1_0.platEncID = 0
    sub_1_0.language = 0
    sub_1_0.cmap = {0x43: "mark_curve"}

    tt["cmap"].tables = [sub_3_0, sub_1_0]
    merged = read_ttf_cmap(tt)
    assert merged.get(0xF042) == "base_rect"
    assert merged.get(0x43) == "mark_curve"
    tt.close()


def test_stream_cid_to_gid_map_decoding_and_type0_extraction() -> None:
    ttf_bytes = _build_synthetic_ttf_bytes(include_composite=True)
    # Map CID 10 -> GID 1 (base_rect), CID 11 -> GID 2 (mark_curve), CID 12 -> GID 4 (comp_glyph)
    entries = [0] * 13
    entries[10] = 1
    entries[11] = 2
    entries[12] = 4
    map_bytes = b"".join(struct.pack(">H", g) for g in entries)

    decoded = _decode_cid_to_gid_map_stream(map_bytes)
    assert decoded[10] == 1
    assert decoded[11] == 2
    assert decoded[12] == 4

    ff2 = DecodedStreamObject()
    ff2.set_data(ttf_bytes)
    cid_map_stream = DecodedStreamObject()
    cid_map_stream.set_data(map_bytes)
    font_dict = DictionaryObject(
        {
            NameObject("/Subtype"): NameObject("/Type0"),
            NameObject("/DescendantFonts"): [
                DictionaryObject(
                    {
                        NameObject("/Subtype"): NameObject("/CIDFontType2"),
                        NameObject("/CIDToGIDMap"): cid_map_stream,
                        NameObject("/FontDescriptor"): DictionaryObject({NameObject("/FontFile2"): ff2}),
                    }
                )
            ],
        }
    )
    # Identity-only helper still rejects stream-based /CIDToGIDMap
    assert _extract_type0_fontfile2_bytes(font_dict) is None
    # Extended helper returns decoded stream mapping
    pair = _extract_type0_fontfile2_and_cid_map(font_dict)
    assert pair is not None
    assert pair[0] == ttf_bytes
    assert pair[1] == decoded

    recs = extract_type0_glyphs(font_dict, cids=[10, 11, 12])
    assert [r["cid"] for r in recs] == [10, 11, 12]
    assert [r["gname"] for r in recs] == ["base_rect", "mark_curve", "comp_glyph"]


def test_truetype_and_cff_type1_extraction_reads_width_post_draw() -> None:
    ttf_bytes = _build_synthetic_ttf_bytes(include_composite=True)
    ff2 = DecodedStreamObject()
    ff2.set_data(ttf_bytes)
    tt_font_dict = DictionaryObject(
        {
            NameObject("/Subtype"): NameObject("/TrueType"),
            NameObject("/FontDescriptor"): DictionaryObject({NameObject("/FontFile2"): ff2}),
        }
    )
    tt_recs = extract_truetype_glyphs(tt_font_dict)
    assert len(tt_recs) >= 3

    cff_bytes = _build_synthetic_cff_bytes()
    ff3 = DecodedStreamObject()
    ff3.set_data(cff_bytes)
    t1_font_dict = DictionaryObject(
        {
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/FontDescriptor"): DictionaryObject({NameObject("/FontFile3"): ff3}),
        }
    )
    cff_recs = extract_type1_cff_glyphs(t1_font_dict)
    by_name = {r["gname"]: r for r in cff_recs}
    assert "baseA" in by_name
    assert "combMark" in by_name
    assert math.isclose(by_name["baseA"]["adv_norm"], 0.52, abs_tol=1e-6)
    # Non-zero-width combining mark preserves width post-draw and is caught geometrically
    assert math.isclose(by_name["combMark"]["adv_norm"], 0.18, abs_tol=1e-6)
    assert by_name["combMark"]["adv_zero"] is False
    assert is_geom_combining(by_name["combMark"], y_base=0.0, y_cap=0.50) is True


def test_ccw_winding_invariance_557_dim() -> None:
    ttf_bytes = _build_synthetic_ttf_bytes(include_composite=True)
    tt = load_ttf_defensive(ttf_bytes)
    gset = tt.getGlyphSet()
    rec = extract_glyph_record(gset, "comp_glyph", 1000.0, 540.0, extra={"char": "\u0e01"})
    tt.close()
    assert rec is not None

    rev_rec = dict(rec)
    rev_rec["contours"] = [list(reversed(c)) for c in rec["contours"]]

    f1 = extract_calibrated_hybrid(rec, slant_k=0.1, y_base=0.0, y_cap=0.45, use_rel_y=True, use_raster=True)
    f2 = extract_calibrated_hybrid(rev_rec, slant_k=0.1, y_base=0.0, y_cap=0.45, use_rel_y=True, use_raster=True)
    assert len(f1) == 557
    assert len(f2) == 557
    max_diff = max(abs(a - b) for a, b in zip(f1, f2))
    assert max_diff < 1e-7


def test_is_tofu_box_positive_and_negative_cases() -> None:
    # Solid single-contour rectangle (U+F71B style)
    solid_tofu = {
        "contours": [[(0.05, 0.0), (0.45, 0.0), (0.45, 0.65), (0.05, 0.65), (0.05, 0.0)]],
        "nc": 1,
        "bbox": (0.05, 0.0, 0.45, 0.65),
    }
    assert is_tofu_box(solid_tofu) is True

    # Hollow concentric two-contour rectangle (.notdef style)
    hollow_tofu = {
        "contours": [
            [(0.05, 0.0), (0.45, 0.0), (0.45, 0.68), (0.05, 0.68), (0.05, 0.0)],
            [(0.10, 0.05), (0.40, 0.05), (0.40, 0.63), (0.10, 0.63), (0.10, 0.05)],
        ],
        "nc": 2,
        "bbox": (0.05, 0.0, 0.45, 0.68),
    }
    assert is_tofu_box(hollow_tofu) is True

    # Non-rectangular Thai-like outlines (น / ป / ฮ style with diagonal/curved strokes & loops)
    no_nu_like = {
        "contours": [
            [(0.08, 0.42), (0.16, 0.45), (0.16, 0.05), (0.38, 0.14), (0.48, 0.02), (0.48, 0.45), (0.42, 0.45), (0.42, 0.12), (0.22, 0.18), (0.22, 0.48), (0.08, 0.42)],
        ],
        "nc": 1,
        "bbox": (0.08, 0.02, 0.48, 0.48),
    }
    po_pla_like = {
        "contours": [
            [(0.08, 0.42), (0.16, 0.42), (0.16, 0.04), (0.46, 0.04), (0.46, 0.72), (0.40, 0.72), (0.40, 0.10), (0.22, 0.10), (0.22, 0.48), (0.08, 0.42)],
        ],
        "nc": 1,
        "bbox": (0.08, 0.04, 0.46, 0.72),
    }
    ho_nokhuk_like = {
        "contours": [
            [(0.08, 0.42), (0.16, 0.45), (0.16, 0.05), (0.48, 0.05), (0.48, 0.42), (0.36, 0.54), (0.28, 0.48), (0.42, 0.38), (0.42, 0.11), (0.22, 0.11), (0.22, 0.48), (0.08, 0.42)],
        ],
        "nc": 1,
        "bbox": (0.08, 0.05, 0.48, 0.54),
    }
    assert is_tofu_box(no_nu_like) is False
    assert is_tofu_box(po_pla_like) is False
    assert is_tofu_box(ho_nokhuk_like) is False


def test_stage1_slant_and_vertical_metrics_fallback() -> None:
    # Upright font -> slant_k == 0.0
    upright_recs = [
        {
            "contours": [[(0.1, 0.0), (0.1, 0.45), (0.4, 0.45), (0.4, 0.0), (0.1, 0.0)]],
            "bbox": (0.1, 0.0, 0.4, 0.45),
            "adv_zero": False,
        }
        for _ in range(10)
    ]
    assert estimate_font_slant(upright_recs) == 0.0

    # Unlabeled fallback (y0 < 0.35) ignores high above-marks
    unlabeled_recs = [
        {"bbox": (0.1, 0.0, 0.4, 0.48), "adv_zero": False},
        {"bbox": (0.1, 0.02, 0.4, 0.50), "adv_zero": False},
        {"bbox": (0.1, 0.0, 0.4, 0.46), "adv_zero": False},
        {"bbox": (0.1, 0.01, 0.4, 0.49), "adv_zero": False},
        {"bbox": (0.1, 0.55, 0.3, 0.92), "adv_zero": False},  # high mark excluded by y0 < 0.35
    ]
    yb, yc = estimate_font_vertical_metrics(unlabeled_recs)
    assert abs(yb - 0.01) < 0.02
    assert abs(yc - 0.48) < 0.03


def test_flatten_contours_pen_closes_open_path() -> None:
    pen = FlattenContoursPen(None, steps=4)
    pen.moveTo((0, 0))
    pen.lineTo((10, 0))
    pen.lineTo((10, 10))
    pen.endPath()
    assert len(pen.contours) == 1
    assert pen.contours[0][0] == pen.contours[0][-1]
