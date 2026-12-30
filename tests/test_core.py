"""Regression tests based on real Thai PDF encoding defects."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from thaipdftotext.cli import main
from thaipdftotext.decode import decode_glyphs, is_pua
from thaipdftotext.extract import extract_pdf, parse_cmap_source_ranges
from thaipdftotext.normalize import find_intracluster_spaces, normalize_thai_text


def test_decode_windows_and_mac_yo_ying() -> None:
    assert decode_glyphs("อภิ\uf70fฺเ\uf70fยฺย") == "อภิญฺเญยฺย"
    assert decode_glyphs("อภิ\uf89aฺเ\uf89aยฺย") == "อภิญฺเญยฺย"


def test_decode_preserves_unknown_pua() -> None:
    text = "ไ\uf71bด้"
    assert decode_glyphs(text) == text
    assert is_pua("\uf71b") is True
    assert is_pua("ก") is False


def test_normalize_thai_edge_cases() -> None:
    assert normalize_thai_text("ดําเนิน") == "ดำเนิน"
    assert normalize_thai_text("นํ้า") == "น้ำ"
    assert normalize_thai_text("เเปลก") == "แปลก"
    assert normalize_thai_text("ก่ิ") == "กิ่"
    assert normalize_thai_text("อภิ\uf70fฺเ\uf70fยฺย") == "อภิญฺเญยฺย"
    assert normalize_thai_text("ไ\uf71bด้") == "ไ\uf71bด้"
    assert normalize_thai_text("ภิกฺขเว") == "ภิกฺขเว"


def test_find_intracluster_spaces() -> None:
    hits = find_intracluster_spaces("น\u0e4d  \u0e49า")
    assert len(hits) == 1
    assert hits[0]["text"] == "\u0e4d  \u0e49า"
    assert find_intracluster_spaces("น้ำ") == []


def test_parse_cmap_source_ranges() -> None:
    cmap = """
    2 beginbfchar
    <006F> <F70B>
    <0073> <F70F>
    endbfchar
    1 beginbfrange
    <0001> <0003> <0041>
    endbfrange
    """
    result = parse_cmap_source_ranges(cmap)
    assert result["parse_errors"] == []
    assert result["source_code_widths"] == [2]
    assert len(result["source_code_ranges"]) == 3


def test_cli_reports_warnings_to_stderr_and_respects_quiet(capsys: pytest.CaptureFixture[str]) -> None:
    sample = Path("samples/02_unknown_pua_f71b_mbu68_p925.pdf")
    exit_code = main([str(sample)])
    captured = capsys.readouterr()
    assert exit_code == 0
    assert "\uf71b" in captured.out
    assert "unknown_private_use_characters (U+F71B: 1)" in captured.err

    exit_code_quiet = main([str(sample), "--quiet"])
    captured_quiet = capsys.readouterr()
    assert exit_code_quiet == 0
    assert "\uf71b" in captured_quiet.out
    assert captured_quiet.err == ""


def _make_font_dict(base_font: str = "/Helvetica") -> DictionaryObject:
    return DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject(base_font),
            NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
        }
    )


def _make_form_xobject(resources: DictionaryObject) -> DecodedStreamObject:
    form = DecodedStreamObject()
    form[NameObject("/Type")] = NameObject("/XObject")
    form[NameObject("/Subtype")] = NameObject("/Form")
    form[NameObject("/Resources")] = resources
    form.set_data(b"")
    return form


def test_extract_pdf_collects_fonts_in_nested_form_xobject(tmp_path: Path) -> None:
    writer = PdfWriter()
    page = writer.add_blank_page(width=200, height=200)

    font_ref = writer._add_object(_make_font_dict("/NestedFormFont"))
    inner_resources = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F9"): font_ref})})
    inner_form = _make_form_xobject(inner_resources)
    inner_ref = writer._add_object(inner_form)

    outer_resources = DictionaryObject(
        {NameObject("/XObject"): DictionaryObject({NameObject("/InnerForm"): inner_ref})}
    )
    outer_form = _make_form_xobject(outer_resources)
    outer_ref = writer._add_object(outer_form)

    page[NameObject("/Resources")] = writer._add_object(
        DictionaryObject({NameObject("/XObject"): DictionaryObject({NameObject("/OuterForm"): outer_ref})})
    )

    pdf_path = tmp_path / "nested_form.pdf"
    with pdf_path.open("wb") as handle:
        writer.write(handle)

    out_dir = tmp_path / "diag"
    pages, summary = extract_pdf(pdf_path, diagnostics_dir=out_dir)

    assert summary["fonts"] == 1
    fonts = json.loads((out_dir / "fonts.json").read_text(encoding="utf-8"))
    assert len(fonts) == 1
    key, entry = next(iter(fonts.items()))
    assert entry["base_font"] == "/NestedFormFont"
    assert entry["resources"] == ["/F9"]
    assert entry["pdf_pages"] == [1]
    assert pages[0]["font_keys"] == [key]


def test_extract_pdf_handles_cyclic_form_xobject(tmp_path: Path) -> None:
    writer = PdfWriter()
    page = writer.add_blank_page(width=200, height=200)

    font_ref = writer._add_object(_make_font_dict("/CycleFormFont"))

    form_a_xobjects = DictionaryObject()
    form_a = _make_form_xobject(DictionaryObject({NameObject("/XObject"): form_a_xobjects}))
    form_a_ref = writer._add_object(form_a)

    form_b_xobjects = DictionaryObject({NameObject("/BackToA"): form_a_ref})
    form_b = _make_form_xobject(
        DictionaryObject(
            {
                NameObject("/Font"): DictionaryObject({NameObject("/Fc"): font_ref}),
                NameObject("/XObject"): form_b_xobjects,
            }
        )
    )
    form_b_ref = writer._add_object(form_b)
    form_a_xobjects[NameObject("/ToB")] = form_b_ref

    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/XObject"): DictionaryObject({NameObject("/FormA"): form_a_ref})}
    )

    pdf_path = tmp_path / "cyclic_form.pdf"
    with pdf_path.open("wb") as handle:
        writer.write(handle)

    out_dir = tmp_path / "diag"
    pages, summary = extract_pdf(pdf_path, diagnostics_dir=out_dir)

    assert summary["fonts"] == 1
    fonts = json.loads((out_dir / "fonts.json").read_text(encoding="utf-8"))
    entry = next(iter(fonts.values()))
    assert entry["base_font"] == "/CycleFormFont"
    assert entry["pdf_pages"] == [1]
    assert len(pages[0]["font_keys"]) == 1


def test_sample_02_raw_and_decoded_byte_identical(tmp_path: Path) -> None:
    sample = Path("samples/02_unknown_pua_f71b_mbu68_p925.pdf")
    out_dir = tmp_path / "sample02"
    extract_pdf(sample, diagnostics_dir=out_dir)

    raw_bytes = (out_dir / "raw.txt").read_bytes()
    decoded_bytes = (out_dir / "decoded.txt").read_bytes()
    assert hashlib.sha256(raw_bytes).hexdigest() == "a04cfa85b00db191c62cd643645e229065472fa8bb3e61fb433c5be20152af3c"
    assert (
        hashlib.sha256(decoded_bytes).hexdigest() == "a5ba517b67ed023b8d49e9fd0278d1e115807715b3324c1492aa8c5c3d13ad1c"
    )
