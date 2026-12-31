"""Unit tests for Phase A offline outline verification (thaipdftotext.outline.audit)."""

from __future__ import annotations

import io
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    NumberObject,
)

from thaipdftotext.extract import extract_pdf
from thaipdftotext.outline import (
    AUDIT_SCHEMA_VERSION,
    OutlineModel,
    audit_pdf,
    extract_calibrated_hybrid,
    extract_glyph_record,
    extract_truetype_glyphs,
    extract_type0_glyphs,
    extract_type1_cff_glyphs,
    load_default_model,
    load_ttf_defensive,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
VERIFY_SCRIPT = REPO_ROOT / "scripts" / "verify_outlines.py"
SAMPLE_02_PDF = REPO_ROOT / "samples" / "02_unknown_pua_f71b_mbu68_p925.pdf"


def _build_rect_ttglyph(x0: int, y0: int, x1: int, y1: int) -> Any:
    pen = TTGlyphPen(None)
    pen.moveTo((x0, y0))
    pen.lineTo((x1, y0))
    pen.lineTo((x1, y1))
    pen.lineTo((x0, y1))
    pen.closePath()
    return pen.glyph()


def _build_poly_ttglyph(points: list[tuple[int, int]]) -> Any:
    pen = TTGlyphPen(None)
    pen.moveTo(points[0])
    for pt in points[1:]:
        pen.lineTo(pt)
    pen.closePath()
    return pen.glyph()


def _build_tounicode_cmap_2byte(mapping: dict[int, str]) -> bytes:
    lines = [
        "/CIDInit /ProcSet findresource begin",
        "12 dict begin",
        "begincmap",
        "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def",
        "/CMapName /Synth-UCS def",
        "/CMapType 2 def",
        "1 begincodespacerange",
        "<0000> <FFFF>",
        "endcodespacerange",
        f"{len(mapping)} beginbfchar",
    ]
    for cid, text in sorted(mapping.items()):
        hex_dst = "".join(f"{ord(ch):04X}" for ch in text)
        lines.append(f"<{cid:04X}> <{hex_dst}>")
    lines.extend(["endbfchar", "endcmap", "CMapName currentdict /CMap defineresource pop", "end", "end"])
    return "\n".join(lines).encode("latin-1")


def _build_tounicode_cmap_1byte(mapping: dict[int, str]) -> bytes:
    lines = [
        "/CIDInit /ProcSet findresource begin",
        "12 dict begin",
        "begincmap",
        "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def",
        "/CMapName /Synth1-UCS def",
        "/CMapType 2 def",
        "1 begincodespacerange",
        "<00> <FF>",
        "endcodespacerange",
        f"{len(mapping)} beginbfchar",
    ]
    for code, text in sorted(mapping.items()):
        hex_dst = "".join(f"{ord(ch):04X}" for ch in text)
        lines.append(f"<{code:02X}> <{hex_dst}>")
    lines.extend(["endbfchar", "endcmap", "CMapName currentdict /CMap defineresource pop", "end", "end"])
    return "\n".join(lines).encode("latin-1")


def _build_distinct_ttf_bytes(include_tofu: bool = False) -> tuple[bytes, dict[int, str]]:
    """Build synthetic TTF with 4 geometrically distinct non-rect glyphs (+ optional solid tofu box)."""
    fb = FontBuilder(1000, isTTF=True)
    glyph_order = [".notdef", "g_ko", "g_kho", "g_kho_k", "g_ngo"]
    cmap = {0x0E01: "g_ko", 0x0E02: "g_kho", 0x0E04: "g_kho_k", 0x0E07: "g_ngo"}
    if include_tofu:
        glyph_order.append("g_tofu")
        cmap[0xF71B] = "g_tofu"
    fb.setupGlyphOrder(glyph_order)
    fb.setupCharacterMap(cmap)

    glyf: dict[str, Any] = {
        ".notdef": _build_rect_ttglyph(50, 0, 450, 700),
        # Distinct angular silhouettes so 557-dim Vector-HOG+raster clearly separates them
        "g_ko": _build_poly_ttglyph([(80, 0), (140, 500), (420, 500), (460, 0), (380, 0), (350, 410), (190, 410), (160, 0)]),
        "g_kho": _build_poly_ttglyph([(100, 500), (420, 500), (420, 0), (80, 0), (80, 320), (180, 260), (180, 90), (330, 90), (330, 410), (100, 410)]),
        "g_kho_k": _build_poly_ttglyph([(80, 0), (80, 480), (260, 520), (460, 420), (460, 0), (370, 0), (370, 360), (250, 420), (170, 390), (170, 0)]),
        "g_ngo": _build_poly_ttglyph([(380, 500), (460, 500), (460, 0), (120, 180), (160, 260), (370, 140)]),
    }
    if include_tofu:
        glyf["g_tofu"] = _build_rect_ttglyph(50, 0, 450, 620)
    fb.setupGlyf(glyf)

    metrics = {g: (520, 60) for g in glyph_order}
    fb.setupHorizontalMetrics(metrics)
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "SynthAudit", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()

    buf = io.BytesIO()
    fb.font.save(buf)
    return buf.getvalue(), {idx: ch for idx, ch in enumerate(glyph_order) if idx > 0}


def _build_proto_model_from_features(char_to_feat: dict[str, list[float]], *, name: str = "SynthModel") -> OutlineModel:
    """Build a deterministic OutlineModel whose prototypes match exact extracted glyph features."""
    classes = tuple(sorted(char_to_feat.keys()))
    dim = len(next(iter(char_to_feat.values())))
    protos = [char_to_feat[c] for c in classes]
    k_by_c = {c: [char_to_feat[c]] for c in classes}
    return OutlineModel(
        name=name,
        dim=dim,
        hidden=1,
        classes=classes,
        thai_classes=tuple(c for c in classes if 0x0E01 <= ord(c) <= 0x0E5B),
        p_chars=classes,
        k_by_c=k_by_c,
        mean_x=[0.0] * dim,
        std_x=[1.0] * dim,
        protos=protos,
        W1=[[0.0] * dim],
        b1=[0.0],
        W2=[[0.0] for _ in classes],
        b2=[0.0 for _ in classes],
        gamma=18.0,
        tau_sim=0.76,
        uniq_penalty=0.35,
    )


def _write_pdf_with_font(
    path: Path,
    font_dict: DictionaryObject,
    content_bytes: bytes,
    *,
    font_key: str = "/F1",
) -> None:
    writer = PdfWriter()
    page = writer.add_blank_page(width=400, height=400)
    font_ref = writer._add_object(font_dict)
    content_stream = DecodedStreamObject()
    content_stream.set_data(content_bytes)
    content_ref = writer._add_object(content_stream)
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject(font_key): font_ref})}
    )
    page[NameObject("/Contents")] = content_ref
    with path.open("wb") as fh:
        writer.write(fh)


def _make_type0_font_dict(
    ttf_bytes: bytes,
    tounicode_map: dict[int, str],
    *,
    base_font: str = "/ABCDEF+SynthThai",
) -> DictionaryObject:
    ff2 = DecodedStreamObject()
    ff2.set_data(ttf_bytes)
    tu = DecodedStreamObject()
    tu.set_data(_build_tounicode_cmap_2byte(tounicode_map))
    return DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type0"),
            NameObject("/BaseFont"): NameObject(base_font),
            NameObject("/Encoding"): NameObject("/Identity-H"),
            NameObject("/ToUnicode"): tu,
            NameObject("/DescendantFonts"): ArrayObject(
                [
                    DictionaryObject(
                        {
                            NameObject("/Type"): NameObject("/Font"),
                            NameObject("/Subtype"): NameObject("/CIDFontType2"),
                            NameObject("/BaseFont"): NameObject(base_font),
                            NameObject("/CIDToGIDMap"): NameObject("/Identity"),
                            NameObject("/FontDescriptor"): DictionaryObject(
                                {
                                    NameObject("/Type"): NameObject("/FontDescriptor"),
                                    NameObject("/FontName"): NameObject(base_font),
                                    NameObject("/FontFile2"): ff2,
                                }
                            ),
                        }
                    )
                ]
            ),
        }
    )


def _extract_model_for_ttf(ttf_bytes: bytes, gid_to_char: dict[int, str]) -> OutlineModel:
    tt = load_ttf_defensive(ttf_bytes)
    gset = tt.getGlyphSet()
    order = tt.getGlyphOrder()
    hmtx = tt["hmtx"].metrics
    upm = float(tt["head"].unitsPerEm)
    feats: dict[str, list[float]] = {}
    for gid, ch in gid_to_char.items():
        gname = order[gid]
        rec = extract_glyph_record(gset, gname, upm, float(hmtx[gname][0]))
        assert rec is not None
        feats[ch] = extract_calibrated_hybrid(rec, slant_k=0.0, y_base=0.0, y_cap=0.50, use_rel_y=True, use_raster=True)
    tt.close()
    return _build_proto_model_from_features(feats)


def test_clean_type0_subset_and_silent_mismap_and_raw_text_untouched(tmp_path: Path) -> None:
    ttf_bytes, _ = _build_distinct_ttf_bytes(include_tofu=False)
    true_map = {1: "ก", 2: "ข", 3: "ค", 4: "ง"}
    # Build matching model using real features extracted via audit pipeline calibration
    clean_fd = _make_type0_font_dict(ttf_bytes, true_map)
    recs = extract_type0_glyphs(clean_fd)
    feats = {
        true_map[r["cid"]]: extract_calibrated_hybrid(r, slant_k=0.0, y_base=0.0, y_cap=0.50)
        for r in recs
        if r["cid"] in true_map
    }
    model = _build_proto_model_from_features(feats)

    clean_pdf = tmp_path / "clean_type0.pdf"
    _write_pdf_with_font(clean_pdf, clean_fd, b"BT /F1 12 Tf 72 300 Td <0001000200030004> Tj ET")
    clean_rep = audit_pdf(clean_pdf, model=model)
    assert clean_rep["schema_version"] == AUDIT_SCHEMA_VERSION
    assert clean_rep["summary"]["verified"] == 4
    assert clean_rep["summary"]["mismap_suspected"] == 0
    assert clean_rep["alerts"]["mismap_suspected_fonts"] == 0

    # Inject a silent single-codepoint mismap: CID 2 truly looks like ข, declared as ค
    mismap_map = {1: "ก", 2: "ค", 3: "ค", 4: "ง"}
    mismap_fd = _make_type0_font_dict(ttf_bytes, mismap_map, base_font="/XYZ+SynthMismap")
    mismap_pdf = tmp_path / "mismap_type0.pdf"
    _write_pdf_with_font(mismap_pdf, mismap_fd, b"BT /F1 12 Tf 72 300 Td <0001000200030004> Tj ET")

    before_pages, _ = extract_pdf(mismap_pdf)
    mismap_rep = audit_pdf(mismap_pdf, model=model)
    after_pages, _ = extract_pdf(mismap_pdf)

    # raw_text and decoded_text are strictly untouched by offline auditing
    assert before_pages[0]["raw_text"] == after_pages[0]["raw_text"]
    assert before_pages[0]["decoded_text"] == after_pages[0]["decoded_text"]

    assert mismap_rep["alerts"]["mismap_suspected_fonts"] == 1
    assert mismap_rep["summary"]["mismap_suspected"] == 1
    bad_glyph = next(g for g in mismap_rep["fonts"][0]["glyphs"] if g["cid"] == 2)
    assert bad_glyph["status"] == "mismap_suspected"
    assert bad_glyph["decoded_char"] == "ค"
    assert bad_glyph["predicted_char"] == "ข"
    assert len(bad_glyph["top3"]) == 3


def test_tofu_box_f71b_precedes_pua_unmapped(tmp_path: Path) -> None:
    ttf_bytes, _ = _build_distinct_ttf_bytes(include_tofu=True)
    tu_map = {1: "ก", 2: "ข", 3: "ค", 4: "ง", 5: "\uf71b"}
    fd = _make_type0_font_dict(ttf_bytes, tu_map)
    recs = extract_type0_glyphs(fd)
    feats = {
        tu_map[r["cid"]]: extract_calibrated_hybrid(r, slant_k=0.0, y_base=0.0, y_cap=0.50)
        for r in recs
        if r["cid"] in tu_map and r["cid"] != 5
    }
    model = _build_proto_model_from_features(feats)

    pdf_path = tmp_path / "tofu_f71b.pdf"
    _write_pdf_with_font(pdf_path, fd, b"BT /F1 12 Tf 72 300 Td <00010005> Tj ET")
    rep = audit_pdf(pdf_path, model=model)
    # Both .notdef (CID 0) and U+F71B (CID 5) are solid rectangular tofu boxes.
    assert rep["summary"]["tofu_box"] == 2
    assert rep["alerts"]["tofu_box_fonts"] == 1
    tofu_glyph = next(g for g in rep["fonts"][0]["glyphs"] if g["cid"] == 5)
    assert tofu_glyph["status"] == "tofu_box"
    assert tofu_glyph["declared_codepoint"] == "U+F71B"
    assert tofu_glyph["predicted_char"] is None


def test_type1_macthai_cff_consensus_accuracy(tmp_path: Path) -> None:
    fb = FontBuilder(1000, isTTF=False)
    order = [".notdef", "g_ko", "g_kho", "g_ngo"]
    fb.setupGlyphOrder(order)
    fb.setupCharacterMap({0x0E01: "g_ko", 0x0E02: "g_kho", 0x0E07: "g_ngo"})

    cs: dict[str, Any] = {}
    pen_nd = T2CharStringPen(500, None)
    pen_nd.moveTo((50, 0))
    pen_nd.lineTo((450, 0))
    pen_nd.lineTo((450, 700))
    pen_nd.lineTo((50, 700))
    pen_nd.closePath()
    cs[".notdef"] = pen_nd.getCharString()

    shapes = {
        "g_ko": [(80, 0), (140, 500), (420, 500), (460, 0), (380, 0), (350, 410), (190, 410), (160, 0)],
        "g_kho": [(100, 500), (420, 500), (420, 0), (80, 0), (80, 320), (180, 260), (180, 90), (330, 90), (330, 410), (100, 410)],
        "g_ngo": [(380, 500), (460, 500), (460, 0), (120, 180), (160, 260), (370, 140)],
    }
    for name, pts in shapes.items():
        pen = T2CharStringPen(520, None)
        pen.moveTo(pts[0])
        for pt in pts[1:]:
            pen.lineTo(pt)
        pen.closePath()
        cs[name] = pen.getCharString()

    fb.setupCFF(
        psName="SynthMacThaiCFF",
        fontInfo={"FullName": "SynthMacThaiCFF"},
        charStringsDict=cs,
        privateDict={"defaultWidthX": 0, "nominalWidthX": 0},
    )
    fb.setupHorizontalMetrics({g: (520, 60) for g in order})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "SynthMacThaiCFF", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()

    out = io.BytesIO()
    fb.font["CFF "].cff.compile(out, fb.font)
    cff_bytes = out.getvalue()

    ff3 = DecodedStreamObject()
    ff3.set_data(cff_bytes)
    tu = DecodedStreamObject()
    tu.set_data(_build_tounicode_cmap_1byte({0xA1: "ก", 0xA2: "ข", 0xA7: "ง"}))
    t1_dict = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/SynthMacThaiCFF"),
            NameObject("/Encoding"): DictionaryObject(
                {
                    NameObject("/Type"): NameObject("/Encoding"),
                    NameObject("/Differences"): ArrayObject(
                        [
                            NumberObject(0xA1),
                            NameObject("/g_ko"),
                            NameObject("/g_kho"),
                            NumberObject(0xA7),
                            NameObject("/g_ngo"),
                        ]
                    ),
                }
            ),
            NameObject("/ToUnicode"): tu,
            NameObject("/FontDescriptor"): DictionaryObject(
                {
                    NameObject("/Type"): NameObject("/FontDescriptor"),
                    NameObject("/FontName"): NameObject("/SynthMacThaiCFF"),
                    NameObject("/FontFile3"): ff3,
                }
            ),
        }
    )

    recs = extract_type1_cff_glyphs(t1_dict)
    name_to_char = {"g_ko": "ก", "g_kho": "ข", "g_ngo": "ง"}
    feats = {
        name_to_char[r["gname"]]: extract_calibrated_hybrid(r, slant_k=0.0, y_base=0.0, y_cap=0.50)
        for r in recs
        if r["gname"] in name_to_char
    }
    model = _build_proto_model_from_features(feats)

    pdf_path = tmp_path / "macthai_cff.pdf"
    _write_pdf_with_font(pdf_path, t1_dict, b"BT /F1 12 Tf 72 300 Td <A1A2A7> Tj ET")
    rep = audit_pdf(pdf_path, model=model)
    font_rep = rep["fonts"][0]
    assert font_rep["subtype"] == "/Type1"
    assert font_rep["macthai_cff_consensus_accuracy"] == 1.0
    assert font_rep["counts"]["verified"] == 3
    assert font_rep["counts"]["mismap_suspected"] == 0


def test_thai_numeral_in_ascii_alert(tmp_path: Path) -> None:
    fb = FontBuilder(1000, isTTF=True)
    order = [".notdef", "zero", "one", "two", "three"]
    fb.setupGlyphOrder(order)
    fb.setupCharacterMap({0x30: "zero", 0x31: "one", 0x32: "two", 0x33: "three"})
    glyf = {
        ".notdef": _build_rect_ttglyph(50, 0, 450, 700),
        "zero": _build_poly_ttglyph([(120, 400), (260, 500), (400, 400), (400, 100), (260, 0), (120, 100)]),
        "one": _build_poly_ttglyph([(100, 350), (280, 500), (420, 320), (360, 0), (240, 0), (300, 260), (150, 260)]),
        "two": _build_poly_ttglyph([(100, 500), (220, 500), (220, 120), (420, 120), (420, 480), (490, 480), (490, 40), (140, 40)]),
        "three": _build_poly_ttglyph([(100, 0), (100, 450), (260, 500), (440, 380), (440, 0), (360, 0), (360, 320), (260, 410), (180, 360), (180, 0)]),
    }
    fb.setupGlyf(glyf)
    fb.setupHorizontalMetrics({g: (520, 60) for g in order})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "UPCMNumericSynth", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()

    buf = io.BytesIO()
    fb.font.save(buf)
    ttf_bytes = buf.getvalue()

    ff2 = DecodedStreamObject()
    ff2.set_data(ttf_bytes)
    tu = DecodedStreamObject()
    tu.set_data(_build_tounicode_cmap_1byte({0x30: "0", 0x31: "1", 0x32: "2", 0x33: "3"}))
    tt_fd = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/TrueType"),
            NameObject("/BaseFont"): NameObject("/UPCMNumericSynth"),
            NameObject("/ToUnicode"): tu,
            NameObject("/FontDescriptor"): DictionaryObject(
                {
                    NameObject("/Type"): NameObject("/FontDescriptor"),
                    NameObject("/FontName"): NameObject("/UPCMNumericSynth"),
                    NameObject("/FontFile2"): ff2,
                }
            ),
        }
    )

    recs = extract_truetype_glyphs(tt_fd)
    cp_to_thai = {0x30: "๐", 0x31: "๑", 0x32: "๒", 0x33: "๓"}
    feats = {
        cp_to_thai[r["codepoint"]]: extract_calibrated_hybrid(r, slant_k=0.0, y_base=0.0, y_cap=0.50)
        for r in recs
        if r.get("codepoint") in cp_to_thai
    }
    model = _build_proto_model_from_features(feats)

    pdf_path = tmp_path / "thai_num_ascii.pdf"
    _write_pdf_with_font(pdf_path, tt_fd, b"BT /F1 12 Tf 72 300 Td (0123) Tj ET")

    before_pages, _ = extract_pdf(pdf_path)
    rep = audit_pdf(pdf_path, model=model)
    after_pages, _ = extract_pdf(pdf_path)

    # raw_text stays strictly ASCII digits
    assert before_pages[0]["raw_text"] == after_pages[0]["raw_text"]
    assert "0123" in after_pages[0]["raw_text"]

    font_rep = rep["fonts"][0]
    assert font_rep["thai_numeral_in_ascii"]["alert"] is True
    assert font_rep["thai_numeral_in_ascii"]["ascii_digit_glyphs"] == 4
    assert font_rep["thai_numeral_in_ascii"]["thai_digit_matches"] == 4
    assert font_rep["thai_numeral_in_ascii"]["ratio"] == 1.0
    assert "thai_numeral_in_ascii" in font_rep["alerts"]
    assert rep["alerts"]["thai_numeral_in_ascii_fonts"] == 1


def test_real_sample02_detects_tofu_box_and_cli_runs() -> None:
    assert SAMPLE_02_PDF.is_file()
    model = load_default_model()
    before_pages, _ = extract_pdf(SAMPLE_02_PDF)
    rep = audit_pdf(SAMPLE_02_PDF, model=model)
    after_pages, _ = extract_pdf(SAMPLE_02_PDF)

    assert before_pages[0]["raw_text"] == after_pages[0]["raw_text"]
    assert rep["font_count"] >= 1
    assert rep["summary"]["tofu_box"] >= 1
    assert rep["alerts"]["tofu_box_fonts"] >= 1

    # CLI JSON output smoke test
    proc = subprocess.run(
        [sys.executable, str(VERIFY_SCRIPT), str(SAMPLE_02_PDF), "--json"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    parsed = json.loads(proc.stdout)
    assert parsed["schema_version"] == 1
    assert parsed["count"] == 1
    assert parsed["reports"][0]["summary"]["tofu_box"] >= 1

    # Optional --oracle openthai-ocr cleanly reports missing out-of-band dependency
    oracle_proc = subprocess.run(
        [sys.executable, str(VERIFY_SCRIPT), str(SAMPLE_02_PDF), "--oracle", "openthai-ocr"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert oracle_proc.returncode == 2
    assert "not bundled in core" in oracle_proc.stderr
