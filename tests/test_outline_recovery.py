"""Runtime integration tests for Phase B gated /Type0 and /Type1 MacThai outline recovery."""

from __future__ import annotations

import io
import json
import math
from pathlib import Path
from typing import Any

import pytest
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
    OutlineModel,
    extract_calibrated_hybrid,
    extract_type0_glyphs,
    extract_type1_cff_glyphs,
    load_default_model,
)
from thaipdftotext.recovery import (
    THAI_NUMERAL_ASCII_RULE_ID,
    TYPE0_OUTLINE_MODEL_RULE_ID,
    TYPE1_GID_OUTLINE_RULE_ID,
    TYPE1_MACTHAI_OUTLINE_RULE_ID,
    make_thai_numeral_ascii_recovery_rule,
    make_truetype_post_uni_recovery_rule,
    make_type0_outline_model_recovery_rule,
    make_type1_gid_outline_recovery_rule,
    make_type1_macthai_outline_recovery_rule,
)


def _rect_ttglyph(x0: int, y0: int, x1: int, y1: int) -> Any:
    pen = TTGlyphPen(None)
    pen.moveTo((x0, y0))
    pen.lineTo((x1, y0))
    pen.lineTo((x1, y1))
    pen.lineTo((x0, y1))
    pen.closePath()
    return pen.glyph()


def _poly_ttglyph(points: list[tuple[int, int]]) -> Any:
    pen = TTGlyphPen(None)
    pen.moveTo(points[0])
    for pt in points[1:]:
        pen.lineTo(pt)
    pen.closePath()
    return pen.glyph()


def _poly_t2cs(points: list[tuple[int, int]], width: int = 520) -> Any:
    pen = T2CharStringPen(width, None)
    pen.moveTo(points[0])
    for pt in points[1:]:
        pen.lineTo(pt)
    pen.closePath()
    return pen.getCharString()


def _cmap_2byte(mapping: dict[int, str]) -> bytes:
    lines = [
        "/CIDInit /ProcSet findresource begin",
        "12 dict begin",
        "begincmap",
        "1 begincodespacerange",
        "<0000> <FFFF>",
        "endcodespacerange",
        f"{len(mapping)} beginbfchar",
    ]
    for cid, text in sorted(mapping.items()):
        hex_dst = "".join(f"{ord(ch):04X}" for ch in text)
        lines.append(f"<{cid:04X}> <{hex_dst}>")
    lines.extend(["endbfchar", "endcmap", "end", "end"])
    return "\n".join(lines).encode("latin-1")


def _cmap_1byte(mapping: dict[int, str]) -> bytes:
    lines = [
        "/CIDInit /ProcSet findresource begin",
        "12 dict begin",
        "begincmap",
        "1 begincodespacerange",
        "<00> <FF>",
        "endcodespacerange",
        f"{len(mapping)} beginbfchar",
    ]
    for code, text in sorted(mapping.items()):
        hex_dst = "".join(f"{ord(ch):04X}" for ch in text)
        lines.append(f"<{code:02X}> <{hex_dst}>")
    lines.extend(["endbfchar", "endcmap", "end", "end"])
    return "\n".join(lines).encode("latin-1")


def _build_proto_model(char_to_feat: dict[str, list[float]], *, name: str = "SynthRecoveryModel") -> OutlineModel:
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


def _write_single_page_pdf(path: Path, font_dict: DictionaryObject, content_bytes: bytes) -> None:
    writer = PdfWriter()
    page = writer.add_blank_page(width=400, height=400)
    font_ref = writer._add_object(font_dict)
    content = DecodedStreamObject()
    content.set_data(content_bytes)
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_ref})}
    )
    page[NameObject("/Contents")] = writer._add_object(content)
    with path.open("wb") as fh:
        writer.write(fh)


def _make_type0_font(ttf_bytes: bytes, tounicode_map: dict[int, str], base_font: str) -> DictionaryObject:
    ff2 = DecodedStreamObject()
    ff2.set_data(ttf_bytes)
    tu = DecodedStreamObject()
    tu.set_data(_cmap_2byte(tounicode_map))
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


def _build_synth_type0_ttf(
    *, include_tofu: bool = False, include_ood: bool = False, include_space: bool = False
) -> bytes:
    fb = FontBuilder(1000, isTTF=True)
    glyph_order = [".notdef", "g_kho", "g_nik", "g_aa", "g_tho", "g_phinthu"]
    if include_tofu:
        glyph_order.append("g_tofu")
    if include_ood:
        glyph_order.append("g_ood")
    if include_space:
        glyph_order.append("space")
    fb.setupGlyphOrder(glyph_order)
    fb.setupCharacterMap({})
    glyf: dict[str, Any] = {
        ".notdef": _rect_ttglyph(50, 0, 450, 700),
        "g_kho": _poly_ttglyph(
            [(80, 0), (80, 480), (260, 520), (460, 420), (460, 0), (370, 0), (370, 360), (250, 420), (170, 390), (170, 0)]
        ),
        "g_nik": _poly_ttglyph(
            [(180, 560), (280, 560), (320, 620), (280, 680), (180, 680), (140, 620)]
        ),
        "g_aa": _poly_ttglyph(
            [(160, 480), (420, 480), (440, 0), (350, 0), (340, 390), (180, 390)]
        ),
        "g_tho": _poly_ttglyph(
            [(100, 0), (100, 500), (420, 500), (420, 0), (340, 0), (340, 410), (180, 410), (180, 0)]
        ),
        # Below-baseline dot (Pali phinthu U+0E3A)
        "g_phinthu": _poly_ttglyph([(200, -180), (280, -180), (280, -100), (200, -100)]),
    }
    if include_tofu:
        glyf["g_tofu"] = _rect_ttglyph(50, 0, 450, 620)
    if include_ood:
        # Distinct rotated star-like zigzag far from all Thai prototypes
        glyf["g_ood"] = _poly_ttglyph(
            [(50, 200), (150, 450), (230, 120), (310, 480), (400, 80), (470, 300), (420, 340), (360, 180), (270, 420), (190, 180)]
        )
    if include_space:
        glyf["space"] = TTGlyphPen(None).glyph()
    fb.setupGlyf(glyf)
    metrics = {g: (0 if g in ("g_nik", "g_phinthu") else 520, 0) for g in glyph_order}
    fb.setupHorizontalMetrics(metrics)
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "SynthType0", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()
    buf = io.BytesIO()
    fb.font.save(buf)
    return buf.getvalue()


@pytest.mark.parametrize(
    ("show_text", "expected", "recovered"),
    [
        (b"[<00040002> -17 <0003>] TJ", "ทํา", True),
        (b"[<00040002> -17 <0005> 6 <0003>] TJ", "ทํ้า", True),
        (b"[<00040006> -17 <0003>] TJ", "ท า", False),
        (b"[<00040002>] TJ [<0003>] TJ", "ท า", False),
        (b"[<00040002> -500 <0003>] TJ", "ท า", False),
    ],
    ids=["sara-aa", "tone-then-sara-aa", "genuine-space", "separate-tj", "word-gap"],
)
def test_type0_nikhahit_in_split_tj(
    tmp_path: Path, show_text: bytes, expected: str, recovered: bool
) -> None:
    ttf_bytes = _build_synth_type0_ttf(include_space=True)
    true_map = {2: "ํ", 3: "า", 4: "ท", 5: "้", 6: " "}
    font = _make_type0_font(ttf_bytes, {**true_map, 2: " "}, "/TEST+SplitNikhahit")
    features = {
        true_map[rec["cid"]]: extract_calibrated_hybrid(rec, slant_k=0.0, y_base=0.0, y_cap=0.50)
        for rec in extract_type0_glyphs(font)
        if rec["cid"] in true_map
    }
    model = _build_proto_model(features)
    pdf = tmp_path / "split-nikhahit.pdf"
    _write_single_page_pdf(pdf, font, b"BT /F1 12 Tf 72 350 Td " + show_text + b" ET")

    pages, summary = extract_pdf(pdf, recovery_rules=[make_type0_outline_model_recovery_rule(model=model)])

    assert pages[0]["raw_text"] == expected.replace("ํ", " ")
    assert pages[0]["decoded_text"] == expected
    assert summary["recovery_provenance"]["rules_applied"] == ({TYPE0_OUTLINE_MODEL_RULE_ID: 1} if recovered else {})


def test_type0_thai_context_cannot_promote_weak_lookalike(tmp_path: Path) -> None:
    ttf_bytes = _build_synth_type0_ttf()
    font = _make_type0_font(ttf_bytes, {1: "ก", 4: "\ufffd"}, "/TEST+LatinInThai")
    latin = next(rec for rec in extract_type0_glyphs(font) if rec["cid"] == 4)
    feature = extract_calibrated_hybrid(latin, slant_k=0.0, y_base=0.0, y_cap=0.50)
    model = _build_proto_model({"U": feature, "u": [0.8 * v for v in feature], "บ": [-v for v in feature]})
    model.b2[:] = [4.0, 0.0, -4.0]
    pdf = tmp_path / "latin_in_thai.pdf"
    _write_single_page_pdf(pdf, font, b"BT /F1 12 Tf 72 350 Td <00010004> Tj ET")

    pages, _ = extract_pdf(pdf, recovery_rules=[make_type0_outline_model_recovery_rule(model=model)])

    assert pages[0]["raw_text"] == "ก\ufffd"
    assert pages[0]["decoded_text"] == "กU"


@pytest.mark.parametrize(
    ("extra_cmap", "run_bytes", "target_probs", "expected_raw", "expected_decoded", "recovered"),
    [
        ({}, b"<00010004>", [0.3584, 0.3169, 0.1248, 0.10, 0.0999], "ก\ufffd", "กบ", True),
        ({20: "A"}, b"<00010004>", [0.3584, 0.3169, 0.1248, 0.10, 0.0999], "ก\ufffd", "ก\ufffd", False),
        ({}, b"<00010004>", [0.32, 0.20, 0.18, 0.20, 0.10], "ก\ufffd", "ก\ufffd", False),
        ({}, b"<0004>", [0.3584, 0.3169, 0.1248, 0.10, 0.0999], "\ufffd", "\ufffd", False),
    ],
    ids=[
        "thai-only-recovers",
        "mixed-script-abstains",
        "low-residual-prob-abstains",
        "no-thai-context-abstains",
    ],
)
def test_type0_thai_cmap_ascii_lookalike_gate(
    tmp_path: Path,
    extra_cmap: dict[int, str],
    run_bytes: bytes,
    target_probs: list[float],
    expected_raw: str,
    expected_decoded: str,
    recovered: bool,
) -> None:
    ttf_bytes = _build_synth_type0_ttf()
    thai_map = {10 + i: chr(0x0E01 + i) for i in range(10)}
    tounicode = {1: "ก", 4: "\ufffd", **thai_map, **extra_cmap}
    font = _make_type0_font(ttf_bytes, tounicode, "/TEST+ThaiOnlyLookalike")
    glyph = next(rec for rec in extract_type0_glyphs(font) if rec["cid"] == 4)
    feature = extract_calibrated_hybrid(glyph, slant_k=0.0, y_base=0.0, y_cap=0.50)
    # Build a 5-class model whose softmax at `feature` matches `target_probs` (บ, U, u, จ, ง).
    model = _build_proto_model({"บ": feature, "U": feature, "u": feature, "จ": feature, "ง": feature})
    prob_by_class = dict(zip(("บ", "U", "u", "จ", "ง"), target_probs))
    for idx, cls in enumerate(model.classes):
        model.b2[idx] = 2.0 * math.log(prob_by_class[cls])
    for row in model.W2:
        row[:] = [0.0] * len(row)
    pdf = tmp_path / "thai_only_lookalike.pdf"
    _write_single_page_pdf(pdf, font, b"BT /F1 12 Tf 72 350 Td " + run_bytes + b" Tj ET")

    diag_dir = tmp_path / "diag"
    pages, summary = extract_pdf(
        pdf,
        diagnostics_dir=diag_dir,
        recovery_rules=[make_type0_outline_model_recovery_rule(model=model)],
    )

    assert pages[0]["raw_text"] == expected_raw
    assert pages[0]["decoded_text"] == expected_decoded
    assert summary["recovery_provenance"]["rules_applied"] == ({TYPE0_OUTLINE_MODEL_RULE_ID: 1} if recovered else {})
    if not recovered:
        fonts_json = json.loads((diag_dir / "fonts.json").read_text(encoding="utf-8"))
        font_entry = next(f for f in fonts_json.values() if "ThaiOnlyLookalike" in f["base_font"])
        diag = font_entry["outline_diagnostics"]["glyphs"]["cid:4"]
        assert diag["prob"] == pytest.approx(diag["top3"][0]["prob"], abs=1e-4)
        expected_margin = diag["top3"][0]["prob"] - diag["top3"][1]["prob"]
        assert diag["margin"] == pytest.approx(expected_margin, abs=1e-4)


def test_thai_cmap_ascii_lookalike_gate_checks_single_map_and_min_sim() -> None:
    from thaipdftotext.recovery.rules import (
        _is_thai_cmap_without_ascii_alpha,
        _passes_thai_cmap_ascii_lookalike_gate,
    )

    thai_map = {10 + i: chr(0x0E01 + i) for i in range(10)}
    assert _is_thai_cmap_without_ascii_alpha(thai_map, {0x20: " "}) is True
    assert _is_thai_cmap_without_ascii_alpha(thai_map, {0x41: "A"}) is False
    # Multi-char strings should not satisfy the >=10 distinct Thai char threshold.
    leaked_map = {10 + i: f"ก{i}" for i in range(10)}
    assert _is_thai_cmap_without_ascii_alpha(leaked_map, {}) is False

    top3 = [("บ", 0.3584), ("U", 0.3169), ("u", 0.1248)]
    assert _passes_thai_cmap_ascii_lookalike_gate(0.90, top3, min_prob=0.55, min_margin=0.15) is True
    assert _passes_thai_cmap_ascii_lookalike_gate(0.89, top3, min_prob=0.55, min_margin=0.15) is False
    # Multi-Thai top3 must account for residual probability mass outside top3.
    # Renormalized: บ=0.5571, จ=0.0286, residual=0.4143 -> margin 0.1429 < 0.15.
    assert (
        _passes_thai_cmap_ascii_lookalike_gate(
            0.95, [("บ", 0.39), ("U", 0.30), ("จ", 0.02)], min_prob=0.55, min_margin=0.15
        )
        is False
    )
    # Unnormalized inputs above 1.0 must abstain instead of clamping to fake confidence.
    assert _passes_thai_cmap_ascii_lookalike_gate(0.95, [("บ", 0.6), ("U", 0.5)], min_prob=0.55, min_margin=0.15) is False


def test_runtime_type0_unseen_bucket_c_and_raw_text_untouched(tmp_path: Path) -> None:
    ttf_bytes = _build_synth_type0_ttf(include_tofu=True, include_ood=False)
    true_map = {1: "\u0e04", 2: "\u0e4d", 3: "\u0e32", 4: "\u0e16", 5: "\u0e3a"}  # ค ํ า ถ ฺ
    ref_fd = _make_type0_font(ttf_bytes, true_map, "/UNSEEN+BucketCFamily")
    recs = extract_type0_glyphs(ref_fd)
    feats = {
        true_map[r["cid"]]: extract_calibrated_hybrid(r, slant_k=0.0, y_base=0.0, y_cap=0.50)
        for r in recs
        if r["cid"] in true_map
    }
    model = _build_proto_model(feats)

    # Corrupted Bucket C ToUnicode: leaked syllable "คำ", U+FFFD, silent mismap "ำ"->"า", clean "ถ", "ฺ", tofu U+F71B
    corrupt_map = {
        1: "\u0e04\u0e33",  # leaked syllable -> ค
        2: "\ufffd",  # U+FFFD -> ํ
        3: "\u0e33",  # silent mismap -> า
        4: "\u0e16",  # clean ถ
        5: "\u0e3a",  # Pali phinthu ฺ (must remain untouched)
        6: "\uf71b",  # Tofu box (must remain preserved, never guessed/stripped)
    }
    pdf_path = tmp_path / "unseen_type0_bucket_c.pdf"
    _write_single_page_pdf(
        pdf_path,
        _make_type0_font(ttf_bytes, corrupt_map, "/UNSEEN+BucketCFamily"),
        b"BT /F1 12 Tf 72 350 Td <000100020003000400050006> Tj ET",
    )

    diag_dir = tmp_path / "diag"
    rule = make_type0_outline_model_recovery_rule(model=model, min_prob=0.50)
    pages, summary = extract_pdf(pdf_path, diagnostics_dir=diag_dir, recovery_rules=[rule])

    # raw_text remains unmodified stock pypdf output.
    assert "\ufffd" in pages[0]["raw_text"]
    assert "\uf71b" in pages[0]["raw_text"]
    # decoded_text recovers ค ํ า, keeps clean ถ and Pali phinthu ฺ, preserves tofu U+F71B.
    assert pages[0]["decoded_text"] == "\u0e04\u0e4d\u0e32\u0e16\u0e3a\uf71b"
    assert "replacement_character" not in pages[0]["warnings"]
    assert "unknown_private_use_characters" in pages[0]["warnings"]
    assert summary["schema_version"] == 1
    assert summary["recovery_provenance"]["rules_applied"] == {TYPE0_OUTLINE_MODEL_RULE_ID: 3}
    assert summary["outline_diagnostics"]["tofu_box_count"] >= 1

    fonts_json = json.loads((diag_dir / "fonts.json").read_text(encoding="utf-8"))
    font_entry = next(iter(fonts_json.values()))
    odiag = font_entry["outline_diagnostics"]
    assert odiag["glyphs"]["cid:6"]["status"] == "tofu_box"
    assert odiag["glyphs"]["cid:6"]["top3"] == []


def test_runtime_type0_abstains_low_sim_ood_and_emits_top3(tmp_path: Path) -> None:
    ttf_bytes = _build_synth_type0_ttf(include_tofu=False, include_ood=True)
    true_map = {1: "\u0e04", 2: "\u0e4d", 3: "\u0e32", 4: "\u0e16", 5: "\u0e3a"}
    ref_fd = _make_type0_font(ttf_bytes, true_map, "/UNSEEN+OODFamily")
    recs = extract_type0_glyphs(ref_fd)
    feats = {
        true_map[r["cid"]]: extract_calibrated_hybrid(r, slant_k=0.0, y_base=0.0, y_cap=0.50)
        for r in recs
        if r["cid"] in true_map
    }
    model = _build_proto_model(feats)

    # CID 6 is the OOD zigzag mapped to U+FFFD; must abstain and emit Top-3 diagnostics.
    cmap_map = {1: "\u0e04", 2: "\u0e4d", 3: "\u0e32", 4: "\u0e16", 5: "\u0e3a", 6: "\ufffd"}
    pdf_path = tmp_path / "unseen_type0_ood.pdf"
    _write_single_page_pdf(
        pdf_path,
        _make_type0_font(ttf_bytes, cmap_map, "/UNSEEN+OODFamily"),
        b"BT /F1 12 Tf 72 350 Td <00010006> Tj ET",
    )

    diag_dir = tmp_path / "diag"
    rule = make_type0_outline_model_recovery_rule(model=model, tau_sim=0.95)
    pages, summary = extract_pdf(pdf_path, diagnostics_dir=diag_dir, recovery_rules=[rule])

    assert pages[0]["decoded_text"] == "\u0e04\ufffd"
    assert "replacement_character" in pages[0]["warnings"]
    assert "outline_glyph_abstained" in pages[0]["warnings"]
    assert summary["warning_counts"]["outline_glyph_abstained"] == 1
    assert summary["schema_version"] == 1
    assert summary["recovery_provenance"]["recovered_runs"] == 0
    assert summary["outline_diagnostics"]["abstained_count"] == 1

    fonts_json = json.loads((diag_dir / "fonts.json").read_text(encoding="utf-8"))
    font_entry = next(iter(fonts_json.values()))
    g6 = font_entry["outline_diagnostics"]["glyphs"]["cid:6"]
    assert g6["status"] == "abstained"
    assert g6["reason"] == "ood_low_sim"
    assert len(g6["top3"]) == 3


def test_runtime_type1_macthai_cff_unseen_hungarian_recovery(tmp_path: Path) -> None:
    fb = FontBuilder(1000, isTTF=False)
    glyph_order = [".notdef", "g_ko", "g_kho", "g_kho_k", "g_ngo"]
    fb.setupGlyphOrder(glyph_order)
    fb.setupCharacterMap({})
    charstrings = {
        ".notdef": _poly_t2cs([(50, 0), (450, 0), (450, 700), (50, 700)], width=500),
        "g_ko": _poly_t2cs(
            [(80, 0), (140, 500), (420, 500), (460, 0), (380, 0), (350, 410), (190, 410), (160, 0)]
        ),
        "g_kho": _poly_t2cs(
            [(100, 500), (420, 500), (420, 0), (80, 0), (80, 320), (180, 260), (180, 90), (330, 90), (330, 410), (100, 410)]
        ),
        "g_kho_k": _poly_t2cs(
            [(80, 0), (80, 480), (260, 520), (460, 420), (460, 0), (370, 0), (370, 360), (250, 420), (170, 390), (170, 0)]
        ),
        "g_ngo": _poly_t2cs([(380, 500), (460, 500), (460, 0), (120, 180), (160, 260), (370, 140)]),
    }
    fb.setupCFF(
        psName="UNSEEN+SynthMacThai",
        fontInfo={"FullName": "SynthMacThai"},
        charStringsDict=charstrings,
        privateDict={},
    )
    fb.setupHorizontalMetrics({g: (520, 60) for g in glyph_order})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "SynthMacThai", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()

    raw_otf = io.BytesIO()
    fb.font.save(raw_otf)
    from fontTools.ttLib import TTFont

    tt = TTFont(io.BytesIO(raw_otf.getvalue()))
    cff_bytes = tt.reader["CFF "]
    tt.close()

    ff3 = DecodedStreamObject()
    ff3.set_data(cff_bytes)
    ff3[NameObject("/Subtype")] = NameObject("/Type1C")

    # MacRoman-symbol ToUnicode CMap NOT in legacy VERIFIED_MACTHAI_TO_UNICODE_SHA256
    tu_map = {0xA1: "\u00a1", 0xA2: "\u00a2", 0xA3: "\u00a3", 0xA4: "\u00a4"}
    tu = DecodedStreamObject()
    tu.set_data(_cmap_1byte(tu_map))

    diff_arr = ArrayObject(
        [NumberObject(0xA1), NameObject("/g_ko"), NameObject("/g_kho"), NameObject("/g_kho_k"), NameObject("/g_ngo")]
    )
    font_dict = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/UNSEEN+SynthMacThai"),
            NameObject("/Encoding"): DictionaryObject(
                {
                    NameObject("/Type"): NameObject("/Encoding"),
                    NameObject("/BaseEncoding"): NameObject("/MacRomanEncoding"),
                    NameObject("/Differences"): diff_arr,
                }
            ),
            NameObject("/ToUnicode"): tu,
            NameObject("/FontDescriptor"): DictionaryObject(
                {
                    NameObject("/Type"): NameObject("/FontDescriptor"),
                    NameObject("/FontName"): NameObject("/UNSEEN+SynthMacThai"),
                    NameObject("/FontFile3"): ff3,
                }
            ),
        }
    )

    recs = extract_type1_cff_glyphs(font_dict)
    true_by_byte = {0xA1: "\u0e01", 0xA2: "\u0e02", 0xA3: "\u0e04", 0xA4: "\u0e07"}  # ก ข ค ง
    feats = {
        true_by_byte[r["byte_val"]]: extract_calibrated_hybrid(r, slant_k=0.0, y_base=0.0, y_cap=0.50)
        for r in recs
        if r.get("byte_val") in true_by_byte
    }
    model = _build_proto_model(feats)

    pdf_path = tmp_path / "unseen_macthai_cff.pdf"
    _write_single_page_pdf(pdf_path, font_dict, b"BT /F1 12 Tf 72 350 Td <A1A2A3A4> Tj ET")

    rule = make_type1_macthai_outline_recovery_rule(model=model)
    pages, summary = extract_pdf(pdf_path, recovery_rules=[rule])

    # raw_text stays unmodified MacRoman symbols; decoded_text recovers exact Thai via Hungarian.
    assert pages[0]["raw_text"] == "\u00a1\u00a2\u00a3\u00a4"
    assert pages[0]["decoded_text"] == "\u0e01\u0e02\u0e04\u0e07"
    assert summary["schema_version"] == 1
    assert summary["recovery_provenance"]["rules_applied"] == {TYPE1_MACTHAI_OUTLINE_RULE_ID: 4}


def _gid_font() -> tuple[DictionaryObject, OutlineModel]:
    from fontTools.ttLib import TTFont

    fb = FontBuilder(1000, isTTF=False)
    charstrings = {
        ".notdef": T2CharStringPen(500, None).getCharString(),
        "G1": _poly_t2cs([(80, 0), (140, 500), (420, 500), (460, 0), (380, 0), (350, 410), (190, 410), (160, 0)]),
        "G2": _poly_t2cs([(100, 0), (100, 500), (420, 500), (420, 410), (190, 410), (190, 0)]),
        "G3": _poly_t2cs([(380, 500), (460, 500), (460, 0), (120, 180), (160, 260), (370, 140)]),
        "G4": _poly_t2cs([(190, 0), (100, 200), (100, 330), (190, 530), (260, 530), (190, 330), (190, 200), (260, 0)]),
    }
    fb.setupGlyphOrder(list(charstrings))
    fb.setupCharacterMap({})
    fb.setupCFF("SynthGID", {}, charstrings, {})
    fb.setupHorizontalMetrics(dict.fromkeys(charstrings, (520, 0)))
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "SynthGID", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()
    raw_otf = io.BytesIO()
    fb.font.save(raw_otf)
    ff3 = DecodedStreamObject()
    with TTFont(raw_otf) as tt:
        ff3.set_data(tt.reader["CFF "])
    ff3[NameObject("/Subtype")] = NameObject("/Type1C")
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/SynthGID"),
        NameObject("/Encoding"): DictionaryObject({
            NameObject("/Differences"): ArrayObject([
                NumberObject(1), *(NameObject(f"/G{i}") for i in range(1, 6)), NameObject("/parenright"),
            ]),
        }),
        NameObject("/FontDescriptor"): DictionaryObject({NameObject("/FontFile3"): ff3}),
    })
    characters = {1: "ก", 2: "ข", 3: "ง", 4: "("}
    features = {
        characters[rec["byte_val"]]: extract_calibrated_hybrid(rec, slant_k=0.0, y_base=0.0, y_cap=0.50)
        for rec in extract_type1_cff_glyphs(font) if "byte_val" in rec
    }
    return font, _build_proto_model(features)


def test_type1_gid_recovers_punctuation_with_its_own_outline_score(tmp_path: Path) -> None:
    font, model = _gid_font()
    pdf = tmp_path / "gid_punctuation.pdf"
    _write_single_page_pdf(pdf, font, b"BT /F1 12 Tf 72 350 Td <0104020306> Tj ET")

    pages, summary = extract_pdf(pdf, recovery_rules=[make_type1_gid_outline_recovery_rule(model=model)])

    assert pages[0]["raw_text"] == "/G1/G4/G2/G3)"
    assert pages[0]["decoded_text"] == "ก(ขง)"
    assert summary["recovery_provenance"]["rules_applied"] == {TYPE1_GID_OUTLINE_RULE_ID: 4}


@pytest.mark.parametrize("embedded", [True, False], ids=["missing-glyph", "missing-program"])
def test_type1_gid_preserves_and_reports_unresolved_names(tmp_path: Path, embedded: bool) -> None:
    from thaipdftotext.cli import _format_warning

    font, model = _gid_font()
    if not embedded:
        del font[NameObject("/FontDescriptor")]
    pdf = tmp_path / "unresolved_gid.pdf"
    operands = b"010505" if embedded else b"0505"
    _write_single_page_pdf(pdf, font, b"BT /F1 12 Tf 72 350 Td <" + operands + b"> Tj ET")

    pages, summary = extract_pdf(pdf, recovery_rules=[make_type1_gid_outline_recovery_rule(model=model)])

    page = pages[0]
    assert page["raw_text"] == ("/G1/G5/G5" if embedded else "/G5/G5")
    assert page["decoded_text"] == ("ก/G5/G5" if embedded else "/G5/G5")
    assert page["leaked_glyph_name_count"] == summary["leaked_glyph_name_count"] == 2
    assert "outline_glyph_abstained" in page["warnings"]
    warning = _format_warning(pdf.name, page, "outline_glyph_abstained")
    assert all(detail in warning for detail in ("page 1", "/SynthGID", "/G5", "byte:5"))


def test_type1_gid_font_recovery_is_independent_of_document_order(tmp_path: Path) -> None:
    font, model = _gid_font()
    present = tmp_path / "gid_embedded.pdf"
    missing = tmp_path / "gid_missing.pdf"
    content = b"BT /F1 12 Tf 72 350 Td <01> Tj ET"
    _write_single_page_pdf(present, font, content)
    del font[NameObject("/FontDescriptor")]
    _write_single_page_pdf(missing, font, content)

    for order in ((present, missing), (missing, present)):
        rule = make_type1_gid_outline_recovery_rule(model=model)
        output = {pdf: extract_pdf(pdf, recovery_rules=[rule])[0][0]["decoded_text"] for pdf in order}
        assert output == {present: "ก", missing: "/G1"}


def _named_truetype_font(embedded_name: str) -> DictionaryObject:
    from fontTools.ttLib.tables._c_m_a_p import CmapSubtable

    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder([".notdef", embedded_name])
    fb.setupCharacterMap({})
    mac_cmap = CmapSubtable.newSubtable(0)
    mac_cmap.platformID, mac_cmap.platEncID, mac_cmap.language = 1, 0, 0
    mac_cmap.cmap = {1: embedded_name}
    fb.font["cmap"].tables.append(mac_cmap)
    fb.setupGlyf({
        ".notdef": TTGlyphPen(None).glyph(),
        embedded_name: _poly_ttglyph([(80, 0), (140, 500), (420, 500), (460, 0), (360, 400), (190, 400)]),
    })
    fb.setupHorizontalMetrics({".notdef": (520, 0), embedded_name: (520, 80)})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "SynthNamed", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()
    buffer = io.BytesIO()
    fb.font.save(buffer)
    ff2 = DecodedStreamObject()
    ff2.set_data(buffer.getvalue())
    cmap = DecodedStreamObject()
    cmap.set_data(_cmap_1byte({1: "\uf71b"}))
    return DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/TrueType"),
        NameObject("/BaseFont"): NameObject("/SynthNamed"),
        NameObject("/ToUnicode"): cmap,
        NameObject("/FontDescriptor"): DictionaryObject({NameObject("/FontFile2"): ff2}),
    })


def test_truetype_recovery_uses_each_documents_embedded_font(tmp_path: Path) -> None:
    expected = {tmp_path / "ko.pdf": "ก", tmp_path / "kho.pdf": "ข", tmp_path / "missing.pdf": "\uf71b"}
    for pdf, name in zip(expected, ("uni0E01.alt1", "uni0E02.alt1", "uni0E01.alt1")):
        font = _named_truetype_font(name)
        if pdf.name == "missing.pdf":
            del font[NameObject("/FontDescriptor")]
        _write_single_page_pdf(pdf, font, b"BT /F1 12 Tf 72 350 Td <01> Tj ET")

    for order in (list(expected), list(reversed(expected))):
        rule = make_truetype_post_uni_recovery_rule()
        output = {pdf: extract_pdf(pdf, recovery_rules=[rule])[0][0]["decoded_text"] for pdf in order}
        assert output == expected


def test_sample_02_preserves_f71b_tofu_box_with_default_rules(tmp_path: Path) -> None:
    sample = Path("samples/02_unknown_pua_f71b_mbu68_p925.pdf")
    diag_dir = tmp_path / "diag_sample02"
    pages, summary = extract_pdf(sample, diagnostics_dir=diag_dir)

    assert "\uf71b" in pages[0]["raw_text"]
    assert "\uf71b" in pages[0]["decoded_text"]
    assert "unknown_private_use_characters" in pages[0]["warnings"]
    assert summary["schema_version"] == 1
    assert summary["recovery_provenance"]["recovered_runs"] == 0
    assert summary["outline_diagnostics"]["tofu_box_count"] >= 1
    # Verify default model loads cleanly and Stage 0 tofu check protected U+F71B.
    assert load_default_model().tau_sim == 0.76


def _build_synth_digit_type0_ttf(glyph_names: list[str]) -> bytes:
    """Build a synthetic TrueType font with distinct geometric contours for digit glyphs."""
    shapes: dict[str, list[tuple[int, int]]] = {
        "g_0": [(120, 0), (380, 0), (420, 260), (380, 520), (120, 520), (80, 260)],
        "g_1": [(100, 0), (100, 460), (260, 520), (420, 420), (420, 0), (330, 0), (330, 360), (190, 400), (190, 0)],
        "g_2": [(80, 0), (440, 0), (440, 90), (190, 90), (420, 360), (360, 520), (120, 520), (120, 420), (310, 420)],
        "g_3": [(90, 0), (430, 0), (430, 520), (90, 520), (90, 430), (330, 430), (330, 290), (180, 290), (180, 210), (330, 210), (330, 90), (90, 90)],
        "g_4": [(340, 0), (430, 0), (430, 520), (340, 520), (340, 240), (170, 240), (170, 520), (80, 520), (80, 150), (340, 150)],
    }
    fb = FontBuilder(1000, isTTF=True)
    order = [".notdef", *glyph_names]
    fb.setupGlyphOrder(order)
    fb.setupCharacterMap({})
    glyf: dict[str, Any] = {".notdef": _rect_ttglyph(50, 0, 450, 700)}
    for g in glyph_names:
        glyf[g] = _poly_ttglyph(shapes[g])
    fb.setupGlyf(glyf)
    fb.setupHorizontalMetrics({g: (520, 60) for g in order})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "SynthDigits", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()
    buf = io.BytesIO()
    fb.font.save(buf)
    return buf.getvalue()


def test_thai_numeral_ascii_consensus_converts_true_font(tmp_path: Path) -> None:
    ttf_bytes = _build_synth_digit_type0_ttf(["g_0", "g_1", "g_2", "g_3"])
    cmap = {1: "0", 2: "1", 3: "2", 4: "3"}
    font_dict = _make_type0_font(ttf_bytes, cmap, "/SYNTH+ThaiNumAscii")
    recs = extract_type0_glyphs(font_dict)
    true_thai = {1: "\u0e50", 2: "\u0e51", 3: "\u0e52", 4: "\u0e53"}
    feats = {
        true_thai[r["cid"]]: extract_calibrated_hybrid(r, slant_k=0.0, y_base=0.0, y_cap=0.52)
        for r in recs
        if r["cid"] in true_thai
    }
    model = _build_proto_model(feats)

    pdf_path = tmp_path / "thai_num_ascii_true.pdf"
    _write_single_page_pdf(pdf_path, font_dict, b"BT /F1 12 Tf 72 350 Td <0001000200030004> Tj ET")
    rule = make_thai_numeral_ascii_recovery_rule(model=model)
    pages, summary = extract_pdf(pdf_path, recovery_rules=[rule])

    assert pages[0]["raw_text"] == "0123"
    assert pages[0]["decoded_text"] == "\u0e50\u0e51\u0e52\u0e53"
    assert THAI_NUMERAL_ASCII_RULE_ID in pages[0]["warnings"]
    assert summary["schema_version"] == 1
    assert summary["recovery_provenance"]["rules_applied"] == {THAI_NUMERAL_ASCII_RULE_ID: 4}
    assert summary["warning_counts"][THAI_NUMERAL_ASCII_RULE_ID] == 1


def test_thai_numeral_ascii_skips_normal_ascii_digit_font(tmp_path: Path) -> None:
    ttf_bytes = _build_synth_digit_type0_ttf(["g_0", "g_1", "g_2", "g_3"])
    cmap = {1: "0", 2: "1", 3: "2", 4: "3"}
    font_dict = _make_type0_font(ttf_bytes, cmap, "/SYNTH+NormalAsciiDigits")
    recs = extract_type0_glyphs(font_dict)
    feats = {
        cmap[r["cid"]]: extract_calibrated_hybrid(r, slant_k=0.0, y_base=0.0, y_cap=0.52)
        for r in recs
        if r["cid"] in cmap
    }
    model = _build_proto_model(feats)

    pdf_path = tmp_path / "thai_num_ascii_normal.pdf"
    _write_single_page_pdf(pdf_path, font_dict, b"BT /F1 12 Tf 72 350 Td <0001000200030004> Tj ET")
    rule = make_thai_numeral_ascii_recovery_rule(model=model)
    pages, summary = extract_pdf(pdf_path, recovery_rules=[rule])

    assert pages[0]["raw_text"] == "0123"
    assert pages[0]["decoded_text"] == "0123"
    assert THAI_NUMERAL_ASCII_RULE_ID not in pages[0]["warnings"]
    assert summary["recovery_provenance"]["recovered_runs"] == 0


def test_thai_numeral_ascii_skips_sparse_single_digit_font(tmp_path: Path) -> None:
    ttf_bytes = _build_synth_digit_type0_ttf(["g_0"])
    cmap = {1: "0"}
    font_dict = _make_type0_font(ttf_bytes, cmap, "/SYNTH+SparseStylizedZero")
    recs = extract_type0_glyphs(font_dict)
    feats = {
        "\u0e50": extract_calibrated_hybrid(recs[0], slant_k=0.0, y_base=0.0, y_cap=0.52)
    }
    model = _build_proto_model(feats)

    pdf_path = tmp_path / "thai_num_ascii_sparse.pdf"
    _write_single_page_pdf(pdf_path, font_dict, b"BT /F1 12 Tf 72 350 Td <0001> Tj ET")
    rule = make_thai_numeral_ascii_recovery_rule(model=model)
    pages, summary = extract_pdf(pdf_path, recovery_rules=[rule])

    assert pages[0]["raw_text"] == "0"
    assert pages[0]["decoded_text"] == "0"
    assert THAI_NUMERAL_ASCII_RULE_ID not in pages[0]["warnings"]
    assert summary["recovery_provenance"]["recovered_runs"] == 0


def test_thai_numeral_ascii_abstains_on_unmapped_type0_and_type1_tokens(tmp_path: Path) -> None:
    ttf_bytes = _build_synth_digit_type0_ttf(["g_0", "g_1", "g_2", "g_3"])
    cmap = {1: "0", 2: "1", 3: "2", 4: "3"}
    font_dict = _make_type0_font(ttf_bytes, cmap, "/SYNTH+ThaiNumAsciiUnmapped")
    recs = extract_type0_glyphs(font_dict)
    true_thai = {1: "\u0e50", 2: "\u0e51", 3: "\u0e52", 4: "\u0e53"}
    feats = {
        true_thai[r["cid"]]: extract_calibrated_hybrid(r, slant_k=0.0, y_base=0.0, y_cap=0.52)
        for r in recs
        if r["cid"] in true_thai
    }
    model = _build_proto_model(feats)

    # Type0 run contains unmapped CID 0x0099 alongside mapped digits; rule must abstain
    # instead of emitting U+FFFD.
    pdf_path = tmp_path / "thai_num_ascii_unmapped.pdf"
    _write_single_page_pdf(pdf_path, font_dict, b"BT /F1 12 Tf 72 350 Td <0001009900020003> Tj ET")
    rule = make_thai_numeral_ascii_recovery_rule(model=model)
    pages, summary = extract_pdf(pdf_path, recovery_rules=[rule])
    assert pages[0]["decoded_text"] == pages[0]["raw_text"]
    assert THAI_NUMERAL_ASCII_RULE_ID not in pages[0]["warnings"]
    assert summary["recovery_provenance"]["recovered_runs"] == 0

    # _ascii_digit_for_glyph_record must not guess raw bytes 0x30-0x39 when ToUnicode lacks an entry.
    from thaipdftotext.recovery.rules import _ascii_digit_for_glyph_record

    assert _ascii_digit_for_glyph_record({"byte_val": 0x30}, "/Type1", {}, {}) is None
    assert _ascii_digit_for_glyph_record({"byte_val": 0x30, "gname": "custom_g0"}, "/Type1", {}, {}) is None
    assert _ascii_digit_for_glyph_record({"byte_val": 0x30}, "/Type1", {0x30: "0"}, {}) == "0"


def test_default_packaged_model_recovers_unseen_font_pdf_end_to_end(tmp_path: Path) -> None:
    font_path = Path("/System/Library/Fonts/Supplemental/Ayuthaya.ttf")
    if not font_path.exists():
        import pytest

        pytest.skip("macOS Ayuthaya.ttf not available in this environment")

    from fontTools.ttLib import TTFont

    tt = TTFont(str(font_path))
    try:
        cmap = tt.getBestCmap() or {}
        gs = tt.getGlyphSet()
        target_cps = [0x0E01, 0x0E02, 0x0E04, 0x0E07, 0x0E19, 0x0E21, 0x0E23, 0x0E25]
        selected = [(cp, cmap[cp]) for cp in target_cps if cp in cmap]
        assert len(selected) >= 6

        fb = FontBuilder(int(tt["head"].unitsPerEm), isTTF=True)
        glyph_names = [".notdef"] + [gn for _, gn in selected]
        fb.setupGlyphOrder(glyph_names)
        fb.setupCharacterMap({})
        from fontTools.pens.ttGlyphPen import TTGlyphPen

        glyf = {}
        metrics = {}
        for gn in glyph_names:
            pen = TTGlyphPen(None)
            gs[gn].draw(pen)
            glyf[gn] = pen.glyph()
            metrics[gn] = tt["hmtx"].metrics[gn]
        fb.setupGlyf(glyf)
        fb.setupHorizontalMetrics(metrics)
        fb.setupHorizontalHeader(ascent=tt["hhea"].ascent, descent=tt["hhea"].descent)
        fb.setupNameTable({"familyName": "UnseenAyuthayaSubset", "styleName": "Regular"})
        fb.setupOS2()
        fb.setupPost()
        buf = io.BytesIO()
        fb.font.save(buf)
        subset_ttf = buf.getvalue()
    finally:
        tt.close()

    # Corrupt CID 1 (ก) to U+FFFD while keeping remaining consonants mapped properly.
    tu_map = {idx + 1: chr(cp) for idx, (cp, _) in enumerate(selected)}
    tu_map[1] = "\ufffd"
    font_dict = _make_type0_font(subset_ttf, tu_map, "/UNSEEN+AyuthayaSubset")
    hex_codes = "".join(f"{cid:04X}" for cid in sorted(tu_map))
    pdf_path = tmp_path / "unseen_ayuthaya_default_model.pdf"
    _write_single_page_pdf(pdf_path, font_dict, f"BT /F1 12 Tf 72 350 Td <{hex_codes}> Tj ET".encode())

    rule = make_type0_outline_model_recovery_rule()
    pages, summary = extract_pdf(pdf_path, recovery_rules=[rule])
    expected = "".join(chr(cp) for cp, _ in selected)
    assert "\ufffd" in pages[0]["raw_text"]
    assert pages[0]["decoded_text"] == expected
    assert summary["recovery_provenance"]["rules_applied"].get(TYPE0_OUTLINE_MODEL_RULE_ID) == 1


def test_thai_cross_script_split_gate_and_combining_filter() -> None:
    from thaipdftotext.recovery.rules import _is_thai_cross_script_split, _passes_outline_gate

    # Thai digit ๐ beating Latin o/O at high similarity and margin >= 0.15 passes.
    thai_zero_split = [("\u0e50", 0.44), ("o", 0.23), ("O", 0.05)]
    assert _is_thai_cross_script_split(0.96, thai_zero_split, min_margin=0.15)
    ok, reason, _, _ = _passes_outline_gate(0.96, thai_zero_split, tau_sim=0.76, min_prob=0.55, min_margin=0.15)
    assert ok and reason == "accepted_thai_cross_script"

    # Intra-Thai ambiguity must NOT bypass min_prob=0.55.
    intra_thai = [("\u0e48", 0.44), ("\u0e49", 0.23), ("\u0e4a", 0.05)]
    assert not _is_thai_cross_script_split(0.96, intra_thai, min_margin=0.15)
    ok2, reason2, _, _ = _passes_outline_gate(0.96, intra_thai, tau_sim=0.76, min_prob=0.55, min_margin=0.15)
    assert not ok2 and reason2 == "low_prob"

    # Low similarity (< 0.90) must NOT bypass min_prob=0.55.
    assert not _is_thai_cross_script_split(0.85, thai_zero_split, min_margin=0.15)
    # Tight margin (< 0.15) must NOT bypass min_prob=0.55.
    tight_split = [("\u0e50", 0.40), ("o", 0.30), ("O", 0.05)]
    assert not _is_thai_cross_script_split(0.96, tight_split, min_margin=0.15)


def test_windows_symbol_offset_and_macthai_extended_helpers() -> None:
    from thaipdftotext.decode import is_c1_control
    from thaipdftotext.recovery.rules import _is_double_quote_outline, _macthai_extended_candidate

    assert is_c1_control("\x80")
    assert is_c1_control("\x95")
    assert is_c1_control("\x9f")
    assert not is_c1_control("\x7f")
    assert not is_c1_control("\xa0")

    assert _macthai_extended_candidate("ç") == (0x8D, "\u201c")
    assert _macthai_extended_candidate("é") == (0x8E, "\u201d")
    assert _macthai_extended_candidate("A") is None
    assert _macthai_extended_candidate("ก") is None

    # UPCDLight / Votr4a quote geometry passes; combining marks / single contours fail.
    assert _is_double_quote_outline(
        {"nc": 2, "adv_zero": False, "adv_norm": 0.201, "bbox": (0.028, 0.331, 0.178, 0.456)}
    )
    assert _is_double_quote_outline(
        {"nc": 2, "adv_zero": False, "adv_norm": 0.233, "bbox": (-0.012, 0.303, 0.227, 0.479)}
    )
    assert not _is_double_quote_outline(
        {"nc": 2, "adv_zero": False, "adv_norm": 0.001, "bbox": (-0.428, 0.452, -0.138, 0.717)}
    )
    assert not _is_double_quote_outline(
        {"nc": 1, "adv_zero": False, "adv_norm": 0.25, "bbox": (0.02, 0.30, 0.20, 0.45)}
    )


def test_cli_format_warning_includes_codepoints_and_counts() -> None:
    from thaipdftotext.cli import _format_warning

    c1_page = {"pdf_page": 33, "c1_control_counts": {"U+0095": 2}}
    assert (
        _format_warning("Bodhidharma.pdf", c1_page, "c1_control_character")
        == "warning: Bodhidharma.pdf: page 33: c1_control_character (U+0095: 2)"
    )

    rep_page: dict[str, object] = {"pdf_page": 4, "replacement_character_count": 3}
    assert (
        _format_warning("doc.pdf", rep_page, "replacement_character")
        == "warning: doc.pdf: page 4: replacement_character (U+FFFD: 3)"
    )

    abs_page = {
        "pdf_page": 2,
        "outline_abstained_glyphs": [
            {
                "font_base_font": "/F1",
                "code_key": "cid:16",
                "codepoint": "U+F02D",
                "reason": "low_prob",
            }
        ],
    }
    assert (
        _format_warning("book.pdf", abs_page, "outline_glyph_abstained")
        == "warning: book.pdf: page 2: outline_glyph_abstained (U+F02D [cid:16]: low_prob)"
    )


@pytest.mark.corpus
def test_type0_symbol_offset_cross_verification_on_lpteean15() -> None:
    from thaipdftotext.extract import extract_pdf

    sample = Path("pdf/lpteean/15_เปิดประตูสู่สัจจธรรม.pdf")
    if not sample.is_file():
        pytest.skip("lpteean 15 PDF not present")
    pages, summary = extract_pdf(sample)
    p2 = pages[1]["decoded_text"]
    assert "โทรศัพท์ ๐-๒๒๗๙-๗๘๓๘" in p2
    assert "ISBN : 978-974-04-7554-5" in p2
    assert "unknown_private_use_characters" not in pages[1]["warnings"]
    assert "outline_glyph_abstained" not in pages[1]["warnings"]
    assert summary["unknown_pua_counts"] == {}


def test_zapfdingbats_unassigned_c1_dropped_and_scoped() -> None:
    from thaipdftotext.recovery import (
        ZAPFDINGBATS_UNASSIGNED_RULE_ID,
        FontContext,
        RawTextRun,
        recover_zapfdingbats_unassigned,
    )

    clean_font = FontContext(
        resource_name="/R174",
        base_font="/ZapfDingbats",
        subtype="/Type1",
        encoding="",
        font_dict={},
        differences={},
        to_unicode_cmap=None,
        to_unicode_sha256=None,
        scope_path=(),
    )
    run = RawTextRun(
        operator="Tj",
        raw_bytes=b"\x95\x6c",
        font=clean_font,
        font_size=7.0,
        cm=(1.0, 0.0, 0.0, 1.0, 0.0, 0.0),
        tm=(1.0, 0.0, 0.0, 1.0, 0.0, 0.0),
        scope_path=(),
    )
    action = recover_zapfdingbats_unassigned(run)
    assert action is not None
    assert action.rule_id == ZAPFDINGBATS_UNASSIGNED_RULE_ID
    assert action.recovered_text == "●"
    assert action.count == 1

    # Must not fire when an embedded font stream, /Differences, or /ToUnicode is present.
    embedded_font = FontContext(
        **{**clean_font.__dict__, "font_dict": {"/FontDescriptor": {"/FontFile": b"x"}}}
    )
    assert recover_zapfdingbats_unassigned(RawTextRun(**{**run.__dict__, "font": embedded_font})) is None
    diff_font = FontContext(**{**clean_font.__dict__, "differences": {0x95: "bullet"}})
    assert recover_zapfdingbats_unassigned(RawTextRun(**{**run.__dict__, "font": diff_font})) is None
    tu_font = FontContext(**{**clean_font.__dict__, "to_unicode_cmap": "cmap"})
    assert recover_zapfdingbats_unassigned(RawTextRun(**{**run.__dict__, "font": tu_font})) is None


@pytest.mark.corpus
def test_zapfdingbats_unassigned_on_bodhidharma_p33() -> None:
    from thaipdftotext.extract import extract_pdf
    from thaipdftotext.recovery import ZAPFDINGBATS_UNASSIGNED_RULE_ID

    sample = Path("pdf/watsom/Bodhidharma.pdf")
    if not sample.is_file():
        pytest.skip("Bodhidharma.pdf not present")
    pages, summary = extract_pdf(sample)
    p33 = pages[32]
    assert "\x95" in p33["raw_text"]
    assert "\x95" not in p33["decoded_text"]
    assert "c1_control_character" not in p33["warnings"]
    assert p33["recovery_provenance"]["rules_applied"].get(ZAPFDINGBATS_UNASSIGNED_RULE_ID) == 2
    assert summary["c1_control_counts"] == {}


def test_differences_space_doublemap_recovery() -> None:
    from thaipdftotext.recovery import (
        LEAKED_GLYPH_NAME_RULE_ID,
        FontContext,
        RawTextRun,
        recover_leaked_glyph_names,
    )

    cmap = (
        "/CIDInit /ProcSet findresource begin\n"
        "12 dict begin begincmap\n"
        "1 begincodespacerange\n<00> <FF>\nendcodespacerange\n"
        "2 beginbfrange\n<02> <02> <0032>\n<20> <20> <0054>\nendbfrange\n"
        "endcmap end end\n"
    )
    font = FontContext(
        resource_name="/R12",
        base_font="/HZCJUS+TTE13B1828t00",
        subtype="/TrueType",
        encoding="",
        font_dict={},
        differences={0x01: "/space", 0x20: "/T"},
        to_unicode_cmap=cmap,
        to_unicode_sha256="test-space-doublemap",
        scope_path=(),
    )
    run = RawTextRun(
        operator="Tj",
        raw_bytes=b"\x02\x01\x20",
        font=font,
        font_size=12.0,
        cm=(1.0, 0.0, 0.0, 1.0, 0.0, 0.0),
        tm=(1.0, 0.0, 0.0, 1.0, 0.0, 0.0),
        scope_path=(),
    )
    action = recover_leaked_glyph_names(run)
    assert action is not None
    assert action.rule_id == LEAKED_GLYPH_NAME_RULE_ID
    assert action.recovered_text == "2 T"
    assert action.count == 1


@pytest.mark.corpus
def test_type1_cff_differences_takes_precedence_over_internal_encoding_on_lpteean13() -> None:
    from thaipdftotext.extract import extract_pdf

    sample = Path("pdf/lpteean/13_จิตหลุดพ้น_แล้วญาณย่อมมี.pdf")
    if not sample.is_file():
        pytest.skip("lpteean 13 PDF not present")
    pages, summary = extract_pdf(sample)
    assert "สงวนสิทธิ์ตามพระราชบัญญัติลิขสิทธิ์ พ.ศ.๒๕๒๑" in pages[0]["decoded_text"]
    assert "โทรศัพท์  ๐-๒๘๘๘-๗๐๒๖, ๐-๒๘๘๘-๘๓๕๖" in pages[0]["decoded_text"]
    assert "\u2039" not in pages[0]["decoded_text"]
    assert "ı" not in pages[0]["decoded_text"]
    assert "outline_glyph_abstained" not in pages[0]["warnings"]
    assert summary.get("outline_diagnostics") is None
    assert summary["recovery_provenance"]["rules_applied"].get("type1_cff_empty_space") == 1


@pytest.mark.corpus
def test_dailyprayer_wingdings_glyf_recovery() -> None:
    from thaipdftotext.extract import extract_pdf
    from thaipdftotext.recovery import TYPE0_WINGDINGS_GLYF_RULE_ID

    sample = Path("pdf/watsom/DailyPrayer.pdf")
    if not sample.is_file():
        pytest.skip("DailyPrayer.pdf not present")
    pages, summary = extract_pdf(sample)
    assert summary["c1_control_counts"] == {}
    assert "c1_control_character" not in summary["warning_counts"]
    assert summary["recovery_provenance"]["rules_applied"].get(TYPE0_WINGDINGS_GLYF_RULE_ID) == 273
    assert "2 \u2748 ทำวัตรเช้า-เย็น และ มหาสติปัฏฐานสูตร แปล" in pages[1]["decoded_text"]
    assert "\u2610  เจริญพระพุทธมนต์ \u2610 แสดงพระธรรมเทศนา" in pages[205]["decoded_text"]
    assert "\u2756\u2756\u2756\u2756\u2756" in pages[255]["decoded_text"]


@pytest.mark.corpus
def test_macthai_cp874_outline_cross_verification_on_lpteean14() -> None:
    from thaipdftotext.extract import extract_pdf

    sample = Path("pdf/lpteean/14_ชีวิตคืออะไร.pdf")
    if not sample.is_file():
        pytest.skip("lpteean 14 PDF not present")
    pages, summary = extract_pdf(sample)
    assert "หลวงพ่อเทียน จิตฺตสุโภ   ๑" in pages[0]["decoded_text"]
    assert "\u00a0" not in "".join(pg["decoded_text"] for pg in pages)
    assert "outline_glyph_abstained" not in summary["warning_counts"]
    assert summary.get("outline_diagnostics") is None


def test_afii59728_59729_disambiguated_by_pdf_char_width() -> None:
    from thaipdftotext.recovery.rules import _pdf_char_width, _resolve_leaked_glyph_name

    # Combining mark (width == 0) is always mai han-akat (U+0E31), regardless of swap direction.
    assert _resolve_leaked_glyph_name("/afii59728;", char_width=0.0) == "\u0e31"
    assert _resolve_leaked_glyph_name("/afii59729;", char_width=0.0) == "\u0e31"
    # Spacing vowel (width > 0) is always sara a (U+0E30), regardless of swap direction.
    assert _resolve_leaked_glyph_name("/afii59728;", char_width=358.0) == "\u0e30"
    assert _resolve_leaked_glyph_name("/afii59729;", char_width=350.0) == "\u0e30"
    # Without /Widths, falls back to the documented corpus default.
    assert _resolve_leaked_glyph_name("/afii59728;") == "\u0e31"
    assert _resolve_leaked_glyph_name("/afii59729;") == "\u0e30"

    # _pdf_char_width handles /FirstChar offsets, indirect objects, out-of-range, and bad entries.
    class _Indirect:
        def __init__(self, value: object) -> None:
            self._value = value

        def get_object(self) -> object:
            return self._value

    font_dict = {"/FirstChar": 4, "/Widths": _Indirect([358, 0, True, "bad", 421.5])}
    assert _pdf_char_width(font_dict, 4) == 358.0
    assert _pdf_char_width(font_dict, 5) == 0.0
    assert _pdf_char_width(font_dict, 6) is None
    assert _pdf_char_width(font_dict, 7) is None
    assert _pdf_char_width(font_dict, 8) == 421.5
    assert _pdf_char_width(font_dict, 3) is None
    assert _pdf_char_width(font_dict, 9) is None
    assert _pdf_char_width({}, 4) is None


@pytest.mark.corpus
def test_afii59728_59729_widths_regression_on_watsom_books() -> None:
    from thaipdftotext.extract import extract_pdf

    bodhi = Path("pdf/watsom/Bodhidharma.pdf")
    watch = Path("pdf/watsom/WatchAndKnow.pdf")
    if not (bodhi.is_file() and watch.is_file()):
        pytest.skip("watsom PDFs not present")

    b_pages, _ = extract_pdf(bodhi)
    p33 = b_pages[32]["decoded_text"]
    assert "พระพุทธเจ้าทั้งหลาย" in p33
    assert "และไม่ได้ประสบพุทธภาวะ" in p33
    assert "ปฏิเสธ" in p33
    assert "พรัพุทธเจ้า" not in p33
    assert "ทะ้งหลาย" not in p33

    w_pages, _ = extract_pdf(watch)
    w_txt = "".join(pg["decoded_text"] for pg in w_pages)
    assert "ทั้งหลาย" in w_txt
    assert "ประสบ" in w_txt
    assert "พรัพุทธเจ้า" not in w_txt
    assert "ทะ้งหลาย" not in w_txt
    assert "ปรัสบ" not in w_txt
