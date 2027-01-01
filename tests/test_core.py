"""Regression tests based on real Thai PDF encoding defects."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import struct
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path

import pytest
from pypdf import PdfWriter
from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, NameObject, NumberObject

from thaipdftotext.cli import main
from thaipdftotext.decode import decode_glyphs, is_pua
from thaipdftotext.extract import (
    DEFAULT_RECOVERY_RULES,
    RawTextRun,
    RecoveryAction,
    _extract_type0_fontfile2_bytes,
    extract_pdf,
    make_macthai_symbol_recovery_rule,
    make_type0_nikhahit_recovery_rule,
    make_type0_outline_recovery_rule,
    parse_cmap_source_ranges,
)
from thaipdftotext.normalize import find_intracluster_spaces, normalize_thai_text
from thaipdftotext.recovery import (
    LEAKED_GLYPH_NAME_RULE_ID,
    MACTHAI_SYMBOL_MAPPED_RULE_ID,
    THAI_NUMERAL_ASCII_RULE_ID,
    TYPE0_NIKHAHIT_RULE_ID,
    TYPE0_OUTLINE_MAP_RULE_ID,
    TYPE0_OUTLINE_MODEL_RULE_ID,
    TYPE1_FFFD_DIFFERENCES_RULE_ID,
    TYPE1_MACTHAI_OUTLINE_RULE_ID,
    recover_leaked_glyph_names,
    recover_macthai_symbol_mapped,
    recover_thai_numeral_ascii,
    recover_type0_nikhahit,
    recover_type0_outline_map,
    recover_type0_outline_model,
    recover_type1_fffd_differences,
    recover_type1_macthai_outline,
)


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


def test_parse_cmap_source_ranges_fffd_inventory() -> None:
    cmap_with_fffd = """
    4 beginbfchar
    <006f> <FFFD>
    <006F> <fffd>
    <0a> <fffd>
    <0070> <0E01FFFD>
    endbfchar
    5 beginbfrange
    <0010> <0015> <FFFB>
    <0020> <0022> <fffd>
    <0030> <0032> [<0041> <FFFD> <0E01fffd>]
    <0040> <0042> <0E01FFFC>
    <0050> <0051> <FFFD0041>
    endbfrange
    """
    result = parse_cmap_source_ranges(cmap_with_fffd)
    assert result["parse_errors"] == []
    assert result["source_code_widths"] == [1, 2]
    assert result["fffd_source_codes"] == [
        "0012",
        "0020",
        "0031",
        "0032",
        "0041",
        "0050",
        "0051",
        "006F",
        "0070",
        "0A",
    ]

    cmap_without_fffd = """
    1 beginbfchar
    <006F> <F70B>
    endbfchar
    2 beginbfrange
    <0001> <0003> <0041>
    <0010> <0011> [<0044> <0045>]
    endbfrange
    """
    clean_result = parse_cmap_source_ranges(cmap_without_fffd)
    assert clean_result["parse_errors"] == []
    assert clean_result["fffd_source_codes"] == []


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


def _escape_pdf_string(text: str) -> bytes:
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    return escaped.encode("latin-1")


def _add_text_page(writer: PdfWriter, lines: list[str], *, thai_text: str | None = None) -> None:
    page = writer.add_blank_page(width=400, height=400)
    font_ref = writer._add_object(_make_font_dict("/Helvetica"))
    fonts = DictionaryObject({NameObject("/F1"): font_ref})

    content_parts = [b"BT /F1 12 Tf 72 350 Td 14 TL"]
    for line in lines:
        content_parts.append(b"(" + _escape_pdf_string(line) + b") Tj T*")

    if thai_text is not None:
        bfchar_entries = [f"<{idx:02X}> <{ord(ch):04X}>" for idx, ch in enumerate(thai_text, start=1)]
        cmap_data = (
            "/CIDInit /ProcSet findresource begin 12 dict begin begincmap\n"
            "1 begincodespacerange\n<00> <FF>\nendcodespacerange\n"
            f"{len(bfchar_entries)} beginbfchar\n"
            + "\n".join(bfchar_entries)
            + "\nendbfchar\nendcmap\n"
        ).encode("ascii")
        cmap_stream = DecodedStreamObject()
        cmap_stream.set_data(cmap_data)
        cmap_ref = writer._add_object(cmap_stream)
        thai_font = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/ThaiTestFont"),
                NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
                NameObject("/ToUnicode"): cmap_ref,
            }
        )
        fonts[NameObject("/F2")] = writer._add_object(thai_font)
        hex_codes = "".join(f"{idx:02X}" for idx in range(1, len(thai_text) + 1)).encode("ascii")
        content_parts.append(b"/F2 12 Tf <" + hex_codes + b"> Tj")

    content_parts.append(b"ET")
    stream = DecodedStreamObject()
    stream.set_data(b"\n".join(content_parts))
    page[NameObject("/Contents")] = writer._add_object(stream)
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): fonts})


def test_extract_pdf_detects_leaked_glyph_names_standard_and_mangled(tmp_path: Path) -> None:
    writer = PdfWriter()
    _add_text_page(writer, ["/afii59707;/f710;"])
    _add_text_page(writer, ["/afii59(82;/f)0a;"])
    pdf_path = tmp_path / "leaked.pdf"
    with pdf_path.open("wb") as handle:
        writer.write(handle)

    out_dir = tmp_path / "diag"
    pages, summary = extract_pdf(pdf_path, diagnostics_dir=out_dir)

    assert pages[0]["leaked_glyph_name_count"] == 2
    assert "leaked_glyph_name" in pages[0]["warnings"]
    assert "/afii59707;/f710;" in pages[0]["raw_text"]
    assert "/afii59707;/f710;" in pages[0]["decoded_text"]

    assert pages[1]["leaked_glyph_name_count"] == 2
    assert "leaked_glyph_name" in pages[1]["warnings"]
    assert "/afii59(82;/f)0a;" in pages[1]["raw_text"]
    assert "/afii59(82;/f)0a;" in pages[1]["decoded_text"]

    assert summary["leaked_glyph_name_count"] == 4
    assert summary["warning_counts"]["leaked_glyph_name"] == 2

    disk_summary = json.loads((out_dir / "summary.json").read_text(encoding="utf-8"))
    assert disk_summary["leaked_glyph_name_count"] == 4
    page_rows = [json.loads(line) for line in (out_dir / "pages.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [row["leaked_glyph_name_count"] for row in page_rows] == [2, 2]


def test_extract_pdf_leaked_glyph_names_zero_on_clean_content(tmp_path: Path) -> None:
    writer = PdfWriter()
    _add_text_page(
        writer,
        [
            "https://example.com/files/report;version=2",
            "/usr/local/share/fonts/noto/thai.ttf",
            "Plain English prose with semicolon; and slash /a/b.",
        ],
        thai_text="สวัสดีครับ",
    )
    pdf_path = tmp_path / "clean.pdf"
    with pdf_path.open("wb") as handle:
        writer.write(handle)

    pages, summary = extract_pdf(pdf_path)

    assert "สวัสดีครับ" in pages[0]["decoded_text"]
    assert pages[0]["leaked_glyph_name_count"] == 0
    assert "leaked_glyph_name" not in pages[0]["warnings"]
    assert summary["leaked_glyph_name_count"] == 0
    assert "leaked_glyph_name" not in summary["warning_counts"]


def test_cli_reports_leaked_glyph_name_and_respects_quiet(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    writer = PdfWriter()
    _add_text_page(writer, ["/afii59707;/f710; /afii59(82;/f)0a;"])
    pdf_path = tmp_path / "leaked_cli.pdf"
    with pdf_path.open("wb") as handle:
        writer.write(handle)

    exit_code = main([str(pdf_path)])
    captured = capsys.readouterr()
    assert exit_code == 0
    assert f"warning: {pdf_path.name}: page 1: leaked_glyph_name (4)" in captured.err

    exit_code_quiet = main([str(pdf_path), "--quiet"])
    captured_quiet = capsys.readouterr()
    assert exit_code_quiet == 0
    assert captured_quiet.err == ""


def test_extract_pdf_detects_symbol_mapped_text_without_apple_logo(tmp_path: Path) -> None:
    symbol_text = "≠≈◊∫√∑∂∆∏∞≤≥±×÷µ¢£¥§©®™°"
    writer = PdfWriter()
    _add_text_page(writer, [], thai_text=symbol_text)
    pdf_path = tmp_path / "symbol_mapped.pdf"
    with pdf_path.open("wb") as handle:
        writer.write(handle)

    out_dir = tmp_path / "diag"
    pages, summary = extract_pdf(pdf_path, diagnostics_dir=out_dir)

    assert "\uf8ff" not in pages[0]["decoded_text"]
    assert pages[0]["symbol_mapped_char_count"] == len(symbol_text)
    assert "symbol_mapped_text_suspected" in pages[0]["warnings"]
    assert pages[0]["raw_text"] == pages[0]["decoded_text"]
    assert summary["symbol_mapped_char_count"] == len(symbol_text)
    assert summary["warning_counts"]["symbol_mapped_text_suspected"] == 1

    disk_summary = json.loads((out_dir / "summary.json").read_text(encoding="utf-8"))
    assert disk_summary["symbol_mapped_char_count"] == len(symbol_text)
    page_rows = [json.loads(line) for line in (out_dir / "pages.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [row["symbol_mapped_char_count"] for row in page_rows] == [len(symbol_text)]


def test_extract_pdf_symbol_mapped_text_zero_hits_on_clean_and_short_pages(tmp_path: Path) -> None:
    writer = PdfWriter()
    # Page 1: clean Thai prose
    _add_text_page(writer, [], thai_text="สวัสดีครับวันนี้เป็นวันที่ดีมากสำหรับการอ่านหนังสือธรรมะ")
    # Page 2: clean English prose including standard typographic punctuation
    _add_text_page(
        writer,
        ["Hello world, this is a test with clean prose."],
        thai_text="“quoted” ‘single’ – — • …",
    )
    # Page 3: short page (< 20 non-whitespace characters) even if all symbols
    _add_text_page(writer, [], thai_text="≠≈◊∫√∑∂∆∏∞≤≥±×÷µ¢£¥")
    pdf_path = tmp_path / "symbol_clean.pdf"
    with pdf_path.open("wb") as handle:
        writer.write(handle)

    pages, summary = extract_pdf(pdf_path)

    for page in pages:
        assert "symbol_mapped_text_suspected" not in page["warnings"]
    assert pages[0]["symbol_mapped_char_count"] == 0
    assert pages[1]["symbol_mapped_char_count"] == 0
    assert pages[2]["symbol_mapped_char_count"] == 19
    assert summary["symbol_mapped_char_count"] == 19
    assert "symbol_mapped_text_suspected" not in summary["warning_counts"]


def test_cli_reports_symbol_mapped_text_and_respects_quiet(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    symbol_text = "≠≈◊∫√∑∂∆∏∞≤≥±×÷µ¢£¥§©®™°"
    writer = PdfWriter()
    _add_text_page(writer, [], thai_text=symbol_text)
    pdf_path = tmp_path / "symbol_cli.pdf"
    with pdf_path.open("wb") as handle:
        writer.write(handle)

    exit_code = main([str(pdf_path)])
    captured = capsys.readouterr()
    assert exit_code == 0
    assert f"warning: {pdf_path.name}: page 1: symbol_mapped_text_suspected ({len(symbol_text)})" in captured.err

    exit_code_quiet = main([str(pdf_path), "--quiet"])
    captured_quiet = capsys.readouterr()
    assert exit_code_quiet == 0
    assert captured_quiet.err == ""


def _make_differences_cmap_font(
    writer: PdfWriter,
    base_font: str,
    differences: list[int | str],
    cmap_text: str | None = None,
) -> DictionaryObject:
    diff_array = ArrayObject(
        [NumberObject(item) if isinstance(item, int) else NameObject(item) for item in differences]
    )
    encoding = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Encoding"),
            NameObject("/BaseEncoding"): NameObject("/WinAnsiEncoding"),
            NameObject("/Differences"): diff_array,
        }
    )
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/TrueType"),
            NameObject("/BaseFont"): NameObject(base_font),
            NameObject("/Encoding"): encoding,
        }
    )
    if cmap_text is not None:
        cmap_stream = DecodedStreamObject()
        cmap_stream.set_data(cmap_text.encode("ascii"))
        font[NameObject("/ToUnicode")] = writer._add_object(cmap_stream)
    return font


def test_raw_byte_decode_seam_page_and_nested_form_xobject(tmp_path: Path) -> None:
    writer = PdfWriter()
    page = writer.add_blank_page(width=400, height=400)

    page_cmap = (
        "/CIDInit /ProcSet findresource begin 12 dict begin begincmap\n"
        "1 begincodespacerange\n<00> <FF>\nendcodespacerange\n"
        "1 beginbfchar\n<41> <0041>\nendbfchar\nendcmap\n"
    )
    form_cmap = (
        "/CIDInit /ProcSet findresource begin 12 dict begin begincmap\n"
        "1 begincodespacerange\n<00> <FF>\nendcodespacerange\n"
        "1 beginbfchar\n<61> <0E01>\nendbfchar\nendcmap\n"
    )

    page_font_ref = writer._add_object(
        _make_differences_cmap_font(writer, "/PageTestFont", [0x41, "/afii59681;", "/f710;"], page_cmap)
    )
    inner_font_ref = writer._add_object(
        _make_differences_cmap_font(writer, "/InnerFormFont", [0x61, "/uni0E01"], form_cmap)
    )

    inner_stream = DecodedStreamObject()
    inner_stream.set_data(b"BT /F9 10 Tf [<61> -20 <62>] TJ ET")
    inner_stream[NameObject("/Type")] = NameObject("/XObject")
    inner_stream[NameObject("/Subtype")] = NameObject("/Form")
    inner_stream[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F9"): inner_font_ref})}
    )
    inner_ref = writer._add_object(inner_stream)

    outer_stream = DecodedStreamObject()
    outer_stream.set_data(b"/InnerForm Do")
    outer_stream[NameObject("/Type")] = NameObject("/XObject")
    outer_stream[NameObject("/Subtype")] = NameObject("/Form")
    outer_stream[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/XObject"): DictionaryObject({NameObject("/InnerForm"): inner_ref})}
    )
    outer_ref = writer._add_object(outer_stream)

    content = DecodedStreamObject()
    content.set_data(b"BT /F1 12 Tf q <4142> Tj Q /OuterForm Do <41> Tj ET")
    page[NameObject("/Contents")] = writer._add_object(content)
    page[NameObject("/Resources")] = DictionaryObject(
        {
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): page_font_ref}),
            NameObject("/XObject"): DictionaryObject({NameObject("/OuterForm"): outer_ref}),
        }
    )

    pdf_path = tmp_path / "seam_nested.pdf"
    with pdf_path.open("wb") as handle:
        writer.write(handle)

    observed: list[RawTextRun] = []
    pages, summary = extract_pdf(pdf_path, recovery_rules=(), run_observer=observed.append)
    baseline_pages, baseline_summary = extract_pdf(pdf_path, recovery_rules=())

    # Zero behavior change when observing runs or when no recovery rule is registered.
    assert pages == baseline_pages
    assert summary == baseline_summary
    assert summary["schema_version"] == 1
    assert summary["recovery_provenance"] == {
        "rules_applied": {},
        "recovered_runs": 0,
        "recovered_chars": 0,
        "pages_with_recovery": 0,
    }
    assert pages[0]["recovery_provenance"] == {
        "rules_applied": {},
        "recovered_runs": 0,
        "recovered_chars": 0,
    }

    # Verify page-level, nested /Form XObject, and post-form restored scopes.
    assert len(observed) == 4
    first, inner_a, inner_b, after_form = observed

    assert first.scope_path == ()
    assert first.operator == "Tj"
    assert first.raw_bytes == b"\x41\x42"
    assert first.font is not None
    assert first.font.base_font == "/PageTestFont"
    assert first.font.subtype == "/TrueType"
    assert first.font.encoding == "/WinAnsiEncoding"
    assert first.font.differences == {0x41: "/afii59681;", 0x42: "/f710;"}
    assert first.font.to_unicode_cmap == page_cmap
    assert first.font.to_unicode_sha256 == hashlib.sha256(page_cmap.encode("ascii")).hexdigest()
    assert first.font.font_dict.get("/BaseFont") == "/PageTestFont"

    for run, expected_bytes in ((inner_a, b"\x61"), (inner_b, b"\x62")):
        assert run.scope_path == ("/OuterForm", "/InnerForm")
        assert run.operator == "TJ"
        assert run.raw_bytes == expected_bytes
        assert run.font is not None
        assert run.font.base_font == "/InnerFormFont"
        assert run.font.differences == {0x61: "/uni0E01"}
        assert run.font.to_unicode_cmap == form_cmap
        assert run.font.scope_path == ("/OuterForm", "/InnerForm")

    assert after_form.scope_path == ()
    assert after_form.raw_bytes == b"\x41"
    assert after_form.font is not None
    assert after_form.font.base_font == "/PageTestFont"


def test_raw_byte_decode_seam_records_provenance_without_altering_raw(tmp_path: Path) -> None:
    writer = PdfWriter()
    _add_text_page(writer, ["Hello"])
    pdf_path = tmp_path / "provenance.pdf"
    with pdf_path.open("wb") as handle:
        writer.write(handle)

    baseline_pages, _ = extract_pdf(pdf_path)

    def dummy_rule(run: RawTextRun) -> RecoveryAction | None:
        if run.raw_bytes == b"Hello":
            return RecoveryAction(rule_id="test_rule", recovered_text="สวัสดี", count=1)
        return None

    pages, summary = extract_pdf(pdf_path, recovery_rules=[dummy_rule])
    assert pages[0]["raw_text"] == baseline_pages[0]["raw_text"]
    assert pages[0]["raw_text_sha256"] == baseline_pages[0]["raw_text_sha256"]
    assert pages[0]["recovery_provenance"] == {
        "rules_applied": {"test_rule": 1},
        "recovered_runs": 1,
        "recovered_chars": len("สวัสดี"),
    }
    assert summary["recovery_provenance"] == {
        "rules_applied": {"test_rule": 1},
        "recovered_runs": 1,
        "recovered_chars": len("สวัสดี"),
        "pages_with_recovery": 1,
    }


def test_cli_diagnostics_include_default_recovery_provenance(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    sample = Path("samples/02_unknown_pua_f71b_mbu68_p925.pdf")
    diag_dir = tmp_path / "diag"
    exit_code = main([str(sample), "--diagnostics-dir", str(diag_dir)])
    captured = capsys.readouterr()
    assert exit_code == 0
    assert "unknown_private_use_characters (U+F71B: 1)" in captured.err

    summary = json.loads((diag_dir / "summary.json").read_text(encoding="utf-8"))
    assert summary["schema_version"] == 1
    assert summary["recovery_provenance"] == {
        "rules_applied": {},
        "recovered_runs": 0,
        "recovered_chars": 0,
        "pages_with_recovery": 0,
    }
    page_rows = [json.loads(line) for line in (diag_dir / "pages.jsonl").read_text(encoding="utf-8").splitlines()]
    assert page_rows
    for row in page_rows:
        assert row["recovery_provenance"] == {
            "rules_applied": {},
            "recovered_runs": 0,
            "recovered_chars": 0,
        }


def test_recover_leaked_afii_name_without_semicolon(tmp_path: Path) -> None:
    writer = PdfWriter()
    font = writer._add_object(_make_differences_cmap_font(
        writer, "/TEST+BareAFII", [0x41, "/afii59681", "/parenright"], _macthai_cmap({0x42: ord(")")})
    ))
    page = writer.add_blank_page(width=400, height=400)
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 72 350 Td <4142> Tj ET")
    page[NameObject("/Contents")] = writer._add_object(stream)
    pdf = tmp_path / "bare_afii.pdf"
    with pdf.open("wb") as handle:
        writer.write(handle)

    pages, summary = extract_pdf(pdf)

    assert pages[0]["raw_text"] == "/afii59681)"
    assert pages[0]["decoded_text"] == "ก)"
    assert summary["recovery_provenance"]["rules_applied"] == {LEAKED_GLYPH_NAME_RULE_ID: 1}


def test_recover_leaked_glyph_names_positive_with_digit_mangling(tmp_path: Path) -> None:
    writer = PdfWriter()
    page = writer.add_blank_page(width=400, height=400)

    # Sparse ToUnicode reproducing pypdf's digit double-substitution:
    # 0x36 ('6') -> '(', 0x37 ('7') -> ')', 0x39 ('9') -> '.'
    cmap_text = (
        "/CIDInit /ProcSet findresource begin 12 dict begin begincmap\n"
        "1 begincodespacerange\n<00> <FF>\nendcodespacerange\n"
        "4 beginbfrange\n"
        "<13> <13> <0E01>\n"
        "<1B> <1B> <002E>\n"
        "<36> <37> <0028>\n"
        "<39> <39> <002E>\n"
        "endbfrange\nendcmap\n"
    )
    differences: list[int | str] = [
        0x01,
        "/afii59706;",  # บ
        "/afii59725;",  # อ
        "/afii59717;",  # ล
        "/f70a;",  # ่ (via PUA_TO_THAI)
        "/afii59730;",  # า
        "/afii59719;",  # ว
        "/afii59723;",  # ห
        "/afii59705;",  # น
        "/afii59728;",  # ั (confirmed corpus swap)
        "/afii59687;",  # ง
        "/afii59722;",  # ส
        "/afii59735;",  # ื
        "/afii59745;",  # แ
        "/afii59729;",  # ะ (confirmed corpus swap)
        "/quotedblleft;",  # “
        "/quotedblright;",  # ”
        "/space;",  # ' '
        "/parenleft;",  # '('
    ]
    font_ref = writer._add_object(
        _make_differences_cmap_font(writer, "/TEST+LeakedThai", differences, cmap_text)
    )
    # "บอกกล่าว หนังสือและ “ก”(" using raw byte codes:
    # บ(01) อ(02) ก(13) ก(13) ล(03) ่(04) า(05) ว(06) ' '(11)
    # ห(07) น(08) ั(09) ง(0A) ส(0B) ื(0C) อ(02) แ(0D) ล(03) ะ(0E) ' '(11)
    # “(0F) ก(13) ”(10) ((12)
    hex_payload = b"0102131303040506110708090A0B0C020D030E110F131012"
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 72 350 Td <" + hex_payload + b"> Tj ET")
    page[NameObject("/Contents")] = writer._add_object(stream)
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_ref})}
    )

    pdf_path = tmp_path / "leaked_positive.pdf"
    with pdf_path.open("wb") as handle:
        writer.write(handle)

    pages, summary = extract_pdf(pdf_path)
    raw_text = pages[0]["raw_text"]
    decoded_text = pages[0]["decoded_text"]

    # Raw text must remain unmodified stock pypdf output including digit mangling (6->(, 7->), 9->.).
    assert "/afii5.)0(;" in raw_text  # /afii59706; with 9->., 7->), 6->(
    assert "/afii5.)1.;" in raw_text  # /afii59719; with 9->., 7->)
    assert "/afii5.(8);" in raw_text  # /afii59687; with 9->., 6->(, 7->)
    assert "/f)0a;" in raw_text  # /f70a; with 7->)
    assert "/quotedblleft;" in raw_text
    assert "/quotedblright;" in raw_text
    assert "/space;" in raw_text
    assert "/parenleft;" in raw_text

    # Decoded text must recover exact Thai + audit-06 punctuation.
    assert decoded_text == "บอกกล่าว หนังสือและ “ก”("
    assert pages[0]["leaked_glyph_name_count"] == 0
    assert "leaked_glyph_name" not in pages[0]["warnings"]
    assert summary["leaked_glyph_name_count"] == 0
    assert summary["recovery_provenance"]["rules_applied"] == {
        "leaked_glyph_name_differences": 21
    }
    assert summary["recovery_provenance"]["recovered_runs"] == 1
    assert summary["recovery_provenance"]["pages_with_recovery"] == 1


def test_recover_leaked_glyph_names_preserves_unmapped_and_warns(tmp_path: Path) -> None:
    writer = PdfWriter()
    page = writer.add_blank_page(width=400, height=400)

    cmap_text = (
        "/CIDInit /ProcSet findresource begin 12 dict begin begincmap\n"
        "1 begincodespacerange\n<00> <FF>\nendcodespacerange\n"
        "1 beginbfchar\n<13> <0E01>\nendbfchar\nendcmap\n"
    )
    differences: list[int | str] = [
        0x01,
        "/afii59706;",  # บ (valid)
        "/afii99999;",  # unrecognised afii code (must stay verbatim + trigger warning)
        "/customglyph;",  # unrecognised AGL name (must stay verbatim)
    ]
    font_ref = writer._add_object(
        _make_differences_cmap_font(writer, "/TEST+PartialLeak", differences, cmap_text)
    )
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 72 350 Td <01020313> Tj ET")
    page[NameObject("/Contents")] = writer._add_object(stream)
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_ref})}
    )

    pdf_path = tmp_path / "leaked_negative.pdf"
    with pdf_path.open("wb") as handle:
        writer.write(handle)

    pages, summary = extract_pdf(pdf_path)
    assert pages[0]["decoded_text"] == "บ/afii99999;/customglyph;ก"
    assert pages[0]["leaked_glyph_name_count"] == 1
    assert "leaked_glyph_name" in pages[0]["warnings"]
    assert summary["leaked_glyph_name_count"] == 1
    assert summary["recovery_provenance"]["rules_applied"] == {
        "leaked_glyph_name_differences": 1
    }


def test_recover_leaked_glyph_names_bodhidharma_punct_tokens(tmp_path: Path) -> None:
    writer = PdfWriter()
    page = writer.add_blank_page(width=400, height=400)

    cmap_text = (
        "/CIDInit /ProcSet findresource begin 12 dict begin begincmap\n"
        "1 begincodespacerange\n<00> <FF>\nendcodespacerange\n"
        "1 beginbfchar\n<13> <0E01>\nendbfchar\nendcmap\n"
    )
    differences: list[int | str] = [
        0x01,
        "/ellipsis;",  # …
        "/endash;",  # –
        "/quoteright;",  # ’
        "/unknownpunct;",  # must stay verbatim
    ]
    font_ref = writer._add_object(
        _make_differences_cmap_font(writer, "/TEST+BodhidharmaPunct", differences, cmap_text)
    )
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 72 350 Td <1301020304> Tj ET")
    page[NameObject("/Contents")] = writer._add_object(stream)
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_ref})}
    )

    pdf_path = tmp_path / "leaked_bodhidharma_punct.pdf"
    with pdf_path.open("wb") as handle:
        writer.write(handle)

    pages, summary = extract_pdf(pdf_path)
    assert "/ellipsis;" in pages[0]["raw_text"]
    assert "/endash;" in pages[0]["raw_text"]
    assert "/quoteright;" in pages[0]["raw_text"]
    assert pages[0]["decoded_text"] == "ก\u2026\u2013\u2019/unknownpunct;"
    assert summary["recovery_provenance"]["rules_applied"] == {
        "leaked_glyph_name_differences": 3
    }


def _make_type1_differences_cmap_font(
    writer: PdfWriter,
    base_font: str,
    differences: list[int | str],
    cmap_text: str | None = None,
) -> DictionaryObject:
    font = _make_differences_cmap_font(writer, base_font, differences, cmap_text)
    font[NameObject("/Subtype")] = NameObject("/Type1")
    return font


def test_recover_type1_fffd_differences_positive_variant_and_ligature(tmp_path: Path) -> None:
    writer = PdfWriter()
    page = writer.add_blank_page(width=400, height=400)

    cmap_text = (
        "/CIDInit /ProcSet findresource begin 12 dict begin begincmap\n"
        "1 begincodespacerange\n<00> <FF>\nendcodespacerange\n"
        "5 beginbfchar\n"
        "<01> <0E01>\n"
        "<02> <FFFD>\n"
        "<03> <FFFD>\n"
        "<04> <FFFD>\n"
        "<06> <0E19>\n"
        "endbfchar\nendcmap\n"
    )
    differences: list[int | str] = [
        0x01,
        "/uni0E01",
        "/uni0E32",  # า (mapped to U+FFFD in ToUnicode)
        "/uni0E48.small",  # ่ variant suffix (mapped to U+FFFD)
        "/uni0E4D0E48",  # ่ำ ligature (mapped to U+FFFD)
        "/uni0E4A.narrow",  # ๊ variant suffix (omitted from ToUnicode)
    ]
    font_ref = writer._add_object(
        _make_type1_differences_cmap_font(writer, "/TEST+ChulabhornLikitText-Light", differences, cmap_text)
    )
    stream = DecodedStreamObject()
    stream.set_data(b"BT /T1_0 12 Tf 72 350 Td <010203040506> Tj ET")
    page[NameObject("/Contents")] = writer._add_object(stream)
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/T1_0"): font_ref})}
    )

    pdf_path = tmp_path / "type1_fffd_positive.pdf"
    with pdf_path.open("wb") as handle:
        writer.write(handle)

    pages, summary = extract_pdf(pdf_path)
    assert "\ufffd" in pages[0]["raw_text"]
    assert pages[0]["decoded_text"] == "\u0e01\u0e32\u0e48\u0e4d\u0e48\u0e4a\u0e19"
    assert "\ufffd" not in pages[0]["decoded_text"]
    assert "replacement_character" not in pages[0]["warnings"]
    assert summary["recovery_provenance"]["rules_applied"] == {"type1_fffd_differences": 4}
    assert summary["recovery_provenance"]["recovered_runs"] == 1
    assert summary["recovery_provenance"]["pages_with_recovery"] == 1


def test_recover_type1_fffd_differences_preserves_unverified_fffd(tmp_path: Path) -> None:
    writer = PdfWriter()
    page = writer.add_blank_page(width=400, height=400)

    cmap_text = (
        "/CIDInit /ProcSet findresource begin 12 dict begin begincmap\n"
        "1 begincodespacerange\n<00> <FF>\nendcodespacerange\n"
        "3 beginbfchar\n"
        "<01> <0E01>\n"
        "<02> <FFFD>\n"
        "<03> <FFFD>\n"
        "endbfchar\nendcmap\n"
    )
    differences: list[int | str] = [
        0x01,
        "/uni0E01",
        "/customglyph",  # non-Unicode glyph name for code 0x02 (0x03 has no /Differences entry)
    ]
    font_ref = writer._add_object(
        _make_type1_differences_cmap_font(writer, "/TEST+UnverifiedType1", differences, cmap_text)
    )
    stream = DecodedStreamObject()
    stream.set_data(b"BT /T1_0 12 Tf 72 350 Td <010203> Tj ET")
    page[NameObject("/Contents")] = writer._add_object(stream)
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/T1_0"): font_ref})}
    )

    pdf_path = tmp_path / "type1_fffd_negative.pdf"
    with pdf_path.open("wb") as handle:
        writer.write(handle)

    pages, summary = extract_pdf(pdf_path)
    assert pages[0]["decoded_text"] == "\u0e01\ufffd\ufffd"
    assert "replacement_character" in pages[0]["warnings"]
    assert summary["warning_counts"]["replacement_character"] == 1
    assert summary["recovery_provenance"]["rules_applied"] == {}
    assert summary["recovery_provenance"]["recovered_runs"] == 0


def test_recover_type1_differences_overrides_corrupted_non_fffd_tounicode(tmp_path: Path) -> None:
    writer = PdfWriter()
    page = writer.add_blank_page(width=400, height=400)

    cmap_text = (
        "/CIDInit /ProcSet findresource begin 12 dict begin begincmap\n"
        "1 begincodespacerange\n<00> <FF>\nendcodespacerange\n"
        "6 beginbfchar\n"
        "<01> <0E0A0E49>\n"  # multi_tu_single_diff: ช้ -> ช
        "<02> <0E33>\n"  # single_tu_single_diff_disagree: ำ -> ํ
        "<03> <0E33>\n"  # single_tu_multi_diff: ำ -> ํ่ (legitimate ligature)
        "<04> <0E48>\n"  # .narrower variant disagrees with ToUnicode
        "<05> <0E01>\n"  # clean agreement (must not count as recovered)
        "<06> <0E02>\n"  # non-/uniXXXX /Differences entry (must keep ToUnicode)
        "endbfchar\nendcmap\n"
    )
    differences: list[int | str] = [
        0x01,
        "/uni0E0A",
        "/uni0E4D",
        "/uni0E4D0E48",
        "/uni0E34.narrower",
        "/uni0E01",
        "/customglyph",
    ]
    font_ref = writer._add_object(
        _make_type1_differences_cmap_font(writer, "/TEST+CorruptType1", differences, cmap_text)
    )
    stream = DecodedStreamObject()
    stream.set_data(b"BT /T1_0 12 Tf 72 350 Td <010203040506> Tj ET")
    page[NameObject("/Contents")] = writer._add_object(stream)
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/T1_0"): font_ref})}
    )

    pdf_path = tmp_path / "type1_non_fffd_override.pdf"
    with pdf_path.open("wb") as handle:
        writer.write(handle)

    pages, summary = extract_pdf(pdf_path)
    # raw_text stays unmodified stock pypdf output
    assert "\u0e0a\u0e49" in pages[0]["raw_text"]
    # decoded_text overrides all 4 disagreeing /uniXXXX entries, keeps 0x05 clean & 0x06 untouched
    assert pages[0]["decoded_text"] == "\u0e0a\u0e4d\u0e4d\u0e48\u0e34\u0e01\u0e02"
    assert summary["recovery_provenance"]["rules_applied"] == {"type1_fffd_differences": 4}
    assert summary["recovery_provenance"]["recovered_runs"] == 1
    assert summary["recovery_provenance"]["pages_with_recovery"] == 1


def _macthai_cmap(entries: dict[int, int]) -> str:
    bfchar = "\n".join(f"<{code:02X}> <{uni:04X}>" for code, uni in sorted(entries.items()))
    return (
        "/CIDInit /ProcSet findresource begin 12 dict begin begincmap\n"
        "1 begincodespacerange\n<00> <FF>\nendcodespacerange\n"
        f"{len(entries)} beginbfchar\n{bfchar}\nendbfchar\nendcmap\n"
    )


def _make_macthai_type1_font(
    writer: PdfWriter,
    base_font: str,
    differences: list[int | str],
    cmap_text: str,
) -> DictionaryObject:
    diff_array = ArrayObject(
        [NumberObject(item) if isinstance(item, int) else NameObject(item) for item in differences]
    )
    encoding = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Encoding"),
            NameObject("/Differences"): diff_array,
        }
    )
    cmap_stream = DecodedStreamObject()
    cmap_stream.set_data(cmap_text.encode("ascii"))
    return DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject(base_font),
            NameObject("/Encoding"): encoding,
            NameObject("/ToUnicode"): writer._add_object(cmap_stream),
        }
    )


def test_recover_macthai_symbol_mapped_page_and_nested_form_xobject(tmp_path: Path) -> None:
    writer = PdfWriter()
    page = writer.add_blank_page(width=400, height=400)

    # Page-level verified MacThai /Type1 font covering:
    # 0x01: /nbspace (U+00A0 -> 0xCA -> ส)
    # 0x02: /mu (U+03BC -> 0xB5 -> ต)
    # 0x03: /apple (U+F8FF -> 0xF0 -> ๐)
    # 0x04: /Ccedilla (U+00C7 -> 0x82 -> …)
    # 0x05: /ccedilla (U+00E7 -> 0x8D -> “)
    # 0x06: /eacute (U+00E9 -> 0x8E -> ”)
    # 0x07: /guilsinglright (U+203A -> 0xDD -> –)
    # 0x08: /ogonek (U+02DB -> 0xFE -> ฺ)
    # 0x09: /agrave (U+00E0 -> 0x88 -> ่)
    page_cmap = _macthai_cmap(
        {
            0x01: 0x00A0,
            0x02: 0x03BC,
            0x03: 0xF8FF,
            0x04: 0x00C7,
            0x05: 0x00E7,
            0x06: 0x00E9,
            0x07: 0x203A,
            0x08: 0x02DB,
            0x09: 0x00E0,
        }
    )
    page_font_ref = writer._add_object(
        _make_macthai_type1_font(
            writer,
            "/TEST+UPCCLight",
            [
                0x01,
                "/nbspace",
                "/mu",
                "/apple",
                "/Ccedilla",
                "/ccedilla",
                "/eacute",
                "/guilsinglright",
                "/ogonek",
                "/agrave",
            ],
            page_cmap,
        )
    )

    # Nested /Form XObject font covering /Omega (U+03A9 -> 0xBD -> ฝ),
    # /ntilde (U+00F1 -> 0x96 -> ึ), /degree (U+00B0 -> 0xA1 -> ก).
    form_cmap = _macthai_cmap({0x01: 0x03A9, 0x02: 0x00F1, 0x03: 0x00B0})
    form_font_ref = writer._add_object(
        _make_macthai_type1_font(
            writer,
            "/TEST+PSL-ThaiCommon",
            [0x01, "/Omega", "/ntilde", "/degree"],
            form_cmap,
        )
    )
    form_stream = DecodedStreamObject()
    form_stream.set_data(b"BT /F9 12 Tf 72 300 Td <010203> Tj ET")
    form_stream[NameObject("/Type")] = NameObject("/XObject")
    form_stream[NameObject("/Subtype")] = NameObject("/Form")
    form_stream[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F9"): form_font_ref})}
    )
    form_ref = writer._add_object(form_stream)

    content = DecodedStreamObject()
    content.set_data(b"BT /F1 12 Tf 72 350 Td <010203040506070809> Tj ET\n/Xf1 Do")
    page[NameObject("/Contents")] = writer._add_object(content)
    page[NameObject("/Resources")] = DictionaryObject(
        {
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): page_font_ref}),
            NameObject("/XObject"): DictionaryObject({NameObject("/Xf1"): form_ref}),
        }
    )

    pdf_path = tmp_path / "macthai_positive.pdf"
    with pdf_path.open("wb") as handle:
        writer.write(handle)

    verified = frozenset(
        {
            hashlib.sha256(page_cmap.encode("ascii")).hexdigest(),
            hashlib.sha256(form_cmap.encode("ascii")).hexdigest(),
        }
    )
    pages, summary = extract_pdf(pdf_path, recovery_rules=[make_macthai_symbol_recovery_rule(verified)])

    # Raw text must preserve stock pypdf symbol output.
    assert "\u00a0" in pages[0]["raw_text"]
    assert "\u03bc" in pages[0]["raw_text"]
    assert "\uf8ff" in pages[0]["raw_text"]

    # Decoded text recovers exact Thai + fontTools-verified punctuation across both scopes.
    assert pages[0]["decoded_text"] == "สต๐…“”–\u0e3a\u0e48\nฝึก"
    assert "symbol_mapped_text_suspected" not in pages[0]["warnings"]
    assert "unknown_private_use_characters" not in pages[0]["warnings"]
    assert summary["recovery_provenance"]["rules_applied"] == {
        "macthai_symbol_mapped_tounicode": 12
    }
    assert summary["recovery_provenance"]["recovered_runs"] == 2
    assert summary["recovery_provenance"]["pages_with_recovery"] == 1


def test_recover_macthai_symbol_mapped_negative_controls_untouched(tmp_path: Path) -> None:
    writer = PdfWriter()
    # Page 1: unverified symbol-mapped /Type1 font (NOT in allowlist) -> must stay untouched & warned
    page1 = writer.add_blank_page(width=400, height=400)
    unverified_chars = "≠≈◊∫√∑∂∆∏∞≤≥±×÷µ¢£¥§©®™°"
    unverified_cmap = _macthai_cmap({idx: ord(ch) for idx, ch in enumerate(unverified_chars, start=1)})
    unverified_font_ref = writer._add_object(
        _make_macthai_type1_font(
            writer,
            "/TEST+UnverifiedSymbolFont",
            [1, *("/notequal" for _ in unverified_chars)],
            unverified_cmap,
        )
    )
    hex_codes = "".join(f"{idx:02X}" for idx in range(1, len(unverified_chars) + 1)).encode("ascii")
    s1 = DecodedStreamObject()
    s1.set_data(b"BT /F1 12 Tf 72 350 Td <" + hex_codes + b"> Tj ET")
    page1[NameObject("/Contents")] = writer._add_object(s1)
    page1[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): unverified_font_ref})}
    )

    # Page 2: clean Thai prose
    _add_text_page(writer, [], thai_text="สวัสดีครับวันนี้เป็นวันที่ดีมากสำหรับการอ่านหนังสือธรรมะ")
    # Page 3: clean English + genuine math/symbol passage
    _add_text_page(writer, ["Hello world: clean English prose."], thai_text="≠≈◊∫√∑")

    pdf_path = tmp_path / "macthai_negative.pdf"
    with pdf_path.open("wb") as handle:
        writer.write(handle)

    pages, summary = extract_pdf(pdf_path)

    # Unverified font stays untouched and flagged.
    assert pages[0]["decoded_text"] == unverified_chars
    assert "symbol_mapped_text_suspected" in pages[0]["warnings"]
    # Clean Thai untouched.
    assert pages[1]["decoded_text"] == "สวัสดีครับวันนี้เป็นวันที่ดีมากสำหรับการอ่านหนังสือธรรมะ"
    assert "symbol_mapped_text_suspected" not in pages[1]["warnings"]
    # Clean English + genuine math symbols untouched.
    assert "Hello world: clean English prose." in pages[2]["decoded_text"]
    assert "≠≈◊∫√∑" in pages[2]["decoded_text"]
    assert "symbol_mapped_text_suspected" not in pages[2]["warnings"]
    assert summary["recovery_provenance"]["rules_applied"] == {}
    assert summary["recovery_provenance"]["recovered_runs"] == 0


def _encode_simple_glyph(contours: list[list[tuple[int, int]]]) -> bytes:
    """Encode a minimal simple TrueType glyph (all points on-curve, signed 16-bit deltas)."""
    xs = [pt[0] for contour in contours for pt in contour]
    ys = [pt[1] for contour in contours for pt in contour]
    end_pts: list[int] = []
    acc = -1
    for contour in contours:
        acc += len(contour)
        end_pts.append(acc)
    header = struct.pack(">hhhhh", len(contours), min(xs), min(ys), max(xs), max(ys))
    ends = struct.pack(f">{len(end_pts)}H", *end_pts)
    ins_len = struct.pack(">H", 0)
    flags = bytes([0x01] * len(xs))  # on-curve, 16-bit signed x and y deltas
    cur_x = 0
    x_parts: list[bytes] = []
    for x in xs:
        x_parts.append(struct.pack(">h", x - cur_x))
        cur_x = x
    cur_y = 0
    y_parts: list[bytes] = []
    for y in ys:
        y_parts.append(struct.pack(">h", y - cur_y))
        cur_y = y
    return header + ends + ins_len + flags + b"".join(x_parts) + b"".join(y_parts)


def _build_minimal_ttf(upm: int, glyphs: list[tuple[int, bytes]]) -> bytes:
    """Build a minimal sfnt/TTF binary with head, hhea, hmtx, loca, maxp, glyf tables."""
    head = bytearray(54)
    struct.pack_into(">H", head, 18, upm)
    struct.pack_into(">h", head, 50, 1)  # long loca format (uint32)

    hhea = bytearray(36)
    struct.pack_into(">H", hhea, 34, len(glyphs))

    maxp = bytearray(6)
    struct.pack_into(">H", maxp, 4, len(glyphs))

    hmtx = b"".join(struct.pack(">Hh", adv, 0) for adv, _ in glyphs)

    glyf_parts: list[bytes] = []
    offsets: list[int] = [0]
    cursor = 0
    for _adv, gbytes in glyphs:
        padded = gbytes + (b"\x00" * ((4 - len(gbytes) % 4) % 4))
        glyf_parts.append(padded)
        cursor += len(padded)
        offsets.append(cursor)
    glyf = b"".join(glyf_parts)
    loca = struct.pack(f">{len(offsets)}I", *offsets)

    raw_tables: dict[bytes, bytes] = {
        b"glyf": glyf,
        b"head": bytes(head),
        b"hhea": bytes(hhea),
        b"hmtx": hmtx,
        b"loca": loca,
        b"maxp": bytes(maxp),
    }
    num_tables = len(raw_tables)
    directory = bytearray(struct.pack(">IHHHH", 0x00010000, num_tables, 0, 0, 0))
    body_offset = 12 + 16 * num_tables
    body_parts: list[bytes] = []
    for tag in sorted(raw_tables):
        data = raw_tables[tag]
        directory.extend(struct.pack(">4sIII", tag, 0, body_offset, len(data)))
        padded = data + (b"\x00" * ((4 - len(data) % 4) % 4))
        body_parts.append(padded)
        body_offset += len(padded)
    return bytes(directory) + b"".join(body_parts)


def _make_type0_cid_font(
    writer: PdfWriter,
    base_font: str,
    cmap_text: str,
    ttf_bytes: bytes | None,
) -> DictionaryObject:
    cmap_stream = DecodedStreamObject()
    cmap_stream.set_data(cmap_text.encode("ascii"))
    fdesc = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/FontDescriptor"),
            NameObject("/FontName"): NameObject(base_font),
        }
    )
    if ttf_bytes is not None:
        ff2 = DecodedStreamObject()
        ff2.set_data(ttf_bytes)
        ff2[NameObject("/Length1")] = NumberObject(len(ttf_bytes))
        fdesc[NameObject("/FontFile2")] = writer._add_object(ff2)
    cid_font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/CIDFontType2"),
            NameObject("/BaseFont"): NameObject(base_font),
            NameObject("/CIDToGIDMap"): NameObject("/Identity"),
            NameObject("/FontDescriptor"): writer._add_object(fdesc),
        }
    )
    return DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type0"),
            NameObject("/BaseFont"): NameObject(base_font),
            NameObject("/Encoding"): NameObject("/Identity-H"),
            NameObject("/DescendantFonts"): ArrayObject([writer._add_object(cid_font)]),
            NameObject("/ToUnicode"): writer._add_object(cmap_stream),
        }
    )


def _type0_cmap(entries: dict[int, int]) -> str:
    bfchar = "\n".join(f"<{code:04X}> <{uni:04X}>" for code, uni in sorted(entries.items()))
    return (
        "/CIDInit /ProcSet findresource begin 12 dict begin begincmap\n"
        "1 begincodespacerange\n<0000> <FFFF>\nendcodespacerange\n"
        f"{len(entries)} beginbfchar\n{bfchar}\nendbfchar\nendcmap\n"
    )


def test_recover_type0_nikhahit_positive(tmp_path: Path) -> None:
    # Closed small ring above baseline (upm=1000, y=470..586, w=116, h=116, adv=0).
    ring_glyph = _encode_simple_glyph(
        [
            [(-167, 470), (-51, 470), (-51, 586), (-167, 586)],
            [(-140, 497), (-140, 559), (-78, 559), (-78, 497)],
        ]
    )
    ring_sha = hashlib.sha256(ring_glyph).hexdigest()
    ttf_bytes = _build_minimal_ttf(1000, [(0, b""), (500, b""), (0, ring_glyph)])

    cmap_text = _type0_cmap({0x0001: 0x0E19, 0x0002: 0xFFFD, 0x0003: 0x0E32})
    writer = PdfWriter()
    page = writer.add_blank_page(width=400, height=400)
    font_ref = writer._add_object(_make_type0_cid_font(writer, "/TEST+JSJindara-Normal", cmap_text, ttf_bytes))
    content = DecodedStreamObject()
    content.set_data(b"BT /C2_0 12 Tf 72 350 Td <000100020003> Tj ET")
    page[NameObject("/Contents")] = writer._add_object(content)
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/C2_0"): font_ref})}
    )

    pdf_path = tmp_path / "type0_nikhahit_pos.pdf"
    with pdf_path.open("wb") as handle:
        writer.write(handle)

    rule = make_type0_nikhahit_recovery_rule(frozenset({ring_sha}))
    pages, summary = extract_pdf(pdf_path, recovery_rules=[rule])

    assert "\ufffd" in pages[0]["raw_text"]
    assert pages[0]["decoded_text"] == "\u0e19\u0e4d\u0e32"
    assert "replacement_character" not in pages[0]["warnings"]
    assert summary["recovery_provenance"]["rules_applied"] == {"type0_nikhahit_outline": 1}
    assert summary["recovery_provenance"]["recovered_runs"] == 1
    assert summary["recovery_provenance"]["pages_with_recovery"] == 1


def test_recover_type0_nikhahit_negative_mismatch_and_missing_fontfile2(tmp_path: Path) -> None:
    # Wide/high tone-mark-like nc=2 outline (fails geometric bounds).
    tall_tone_glyph = _encode_simple_glyph(
        [
            [(-250, 677), (20, 677), (20, 844), (-250, 844)],
            [(-200, 710), (-200, 800), (-100, 800), (-100, 710)],
        ]
    )
    ring_glyph = _encode_simple_glyph(
        [
            [(-167, 470), (-51, 470), (-51, 586), (-167, 586)],
            [(-140, 497), (-140, 559), (-78, 559), (-78, 497)],
        ]
    )
    ring_sha = hashlib.sha256(ring_glyph).hexdigest()
    tone_sha = hashlib.sha256(tall_tone_glyph).hexdigest()
    tone_ttf = _build_minimal_ttf(1000, [(0, b""), (500, b""), (0, tall_tone_glyph)])
    ring_ttf = _build_minimal_ttf(1000, [(0, b""), (500, b""), (0, ring_glyph)])

    cmap_text = _type0_cmap({0x0001: 0x0E19, 0x0002: 0xFFFD, 0x0003: 0x0E32})
    cmap_sha = hashlib.sha256(cmap_text.encode("ascii")).hexdigest()

    writer = PdfWriter()
    # Page 1: non-matching outline (even if its hash were listed, geometry rejects it)
    p1 = writer.add_blank_page(width=400, height=400)
    f1 = writer._add_object(_make_type0_cid_font(writer, "/TEST+ToneFont", cmap_text, tone_ttf))
    s1 = DecodedStreamObject()
    s1.set_data(b"BT /C2_0 12 Tf 72 350 Td <000100020003> Tj ET")
    p1[NameObject("/Contents")] = writer._add_object(s1)
    p1[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/C2_0"): f1})})

    # Page 2: missing /FontFile2
    p2 = writer.add_blank_page(width=400, height=400)
    f2 = writer._add_object(_make_type0_cid_font(writer, "/TEST+NoFontFile2", cmap_text, None))
    s2 = DecodedStreamObject()
    s2.set_data(b"BT /C2_0 12 Tf 72 350 Td <000100020003> Tj ET")
    p2[NameObject("/Contents")] = writer._add_object(s2)
    p2[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/C2_0"): f2})})

    # Page 3: matching outline, but CMap excluded (Bucket C corrupted subset)
    p3 = writer.add_blank_page(width=400, height=400)
    f3 = writer._add_object(_make_type0_cid_font(writer, "/TEST+BucketCSubset", cmap_text, ring_ttf))
    s3 = DecodedStreamObject()
    s3.set_data(b"BT /C2_0 12 Tf 72 350 Td <000100020003> Tj ET")
    p3[NameObject("/Contents")] = writer._add_object(s3)
    p3[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/C2_0"): f3})})

    pdf_path = tmp_path / "type0_nikhahit_neg.pdf"
    with pdf_path.open("wb") as handle:
        writer.write(handle)

    rule = make_type0_nikhahit_recovery_rule(
        frozenset({ring_sha, tone_sha}),
        excluded_to_unicode_sha256=frozenset({cmap_sha}),
    )
    pages, summary = extract_pdf(pdf_path, recovery_rules=[rule])

    for page in pages:
        assert page["decoded_text"] == "\u0e19\ufffd\u0e32"
        assert "replacement_character" in page["warnings"]
    assert summary["warning_counts"]["replacement_character"] == 3
    assert summary["recovery_provenance"]["rules_applied"] == {}
    assert summary["recovery_provenance"]["recovered_runs"] == 0


def _type0_cmap_str(entries: dict[int, str]) -> str:
    bfchar = "\n".join(
        f"<{code:04X}> <{''.join(f'{ord(ch):04X}' for ch in val)}>" for code, val in sorted(entries.items())
    )
    return (
        "/CIDInit /ProcSet findresource begin 12 dict begin begincmap\n"
        "1 begincodespacerange\n<0000> <FFFF>\nendcodespacerange\n"
        f"{len(entries)} beginbfchar\n{bfchar}\nendbfchar\nendcmap\n"
    )


def test_recover_type0_outline_map_positive(tmp_path: Path) -> None:
    # Distinct minimal outlines for:
    # gid 1: thai_multi leaked syllable ("คำ" -> "ค")
    # gid 2: U+FFFD mark (nikhahit -> "ํ")
    # gid 3: mis-mapped single-codepoint mark ("ำ" -> "า")
    # gid 4: clean consonant ("ถ" -> untouched)
    g_kho = _encode_simple_glyph([[(0, 0), (300, 0), (300, 400), (0, 400)]])
    g_nik = _encode_simple_glyph(
        [
            [(-150, 460), (-30, 460), (-30, 580), (-150, 580)],
            [(-120, 490), (-120, 550), (-60, 550), (-60, 490)],
        ]
    )
    g_aa = _encode_simple_glyph([[(0, 0), (200, 0), (200, 380), (0, 380)]])
    g_tho = _encode_simple_glyph([[(0, 0), (310, 0), (310, 410), (0, 410)]])
    ttf_bytes = _build_minimal_ttf(1000, [(0, b""), (350, g_kho), (0, g_nik), (250, g_aa), (350, g_tho)])

    cmap_text = _type0_cmap_str(
        {
            0x0001: "\u0e04\u0e33",  # leaked syllable "คำ" -> true "ค"
            0x0002: "\ufffd",  # U+FFFD -> true "ํ"
            0x0003: "\u0e33",  # mis-mapped "ำ" -> true "า"
            0x0004: "\u0e16",  # clean "ถ"
        }
    )
    cmap_sha = hashlib.sha256(cmap_text.encode("ascii")).hexdigest()
    def _pad4(data: bytes) -> bytes:
        return data + (b"\x00" * ((4 - len(data) % 4) % 4))

    outline_map = {
        hashlib.sha256(_pad4(g_kho)).hexdigest(): "\u0e04",
        hashlib.sha256(_pad4(g_nik)).hexdigest(): "\u0e4d",
        hashlib.sha256(_pad4(g_aa)).hexdigest(): "\u0e32",
    }

    writer = PdfWriter()
    page = writer.add_blank_page(width=400, height=400)
    font_ref = writer._add_object(_make_type0_cid_font(writer, "/TEST+DBMahaChaiX", cmap_text, ttf_bytes))
    content = DecodedStreamObject()
    content.set_data(b"BT /C2_0 12 Tf 72 350 Td <00010002000300040003> Tj ET")
    page[NameObject("/Contents")] = writer._add_object(content)
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/C2_0"): font_ref})}
    )

    pdf_path = tmp_path / "type0_outline_pos.pdf"
    with pdf_path.open("wb") as handle:
        writer.write(handle)

    rule = make_type0_outline_recovery_rule(outline_map, affected_to_unicode_sha256=frozenset({cmap_sha}))
    pages, summary = extract_pdf(pdf_path, recovery_rules=[rule])

    assert "\ufffd" in pages[0]["raw_text"]
    assert pages[0]["decoded_text"] == "\u0e04\u0e4d\u0e32\u0e16\u0e32"  # คำถา (no doubled marks)
    assert "replacement_character" not in pages[0]["warnings"]
    assert summary["recovery_provenance"]["rules_applied"] == {"type0_outline_cmap_recovery": 4}
    assert summary["recovery_provenance"]["recovered_runs"] == 1
    assert summary["recovery_provenance"]["pages_with_recovery"] == 1


def test_recover_type0_outline_map_negative_unmatched_preserved(tmp_path: Path) -> None:
    g_unknown = _encode_simple_glyph([[(0, 0), (180, 0), (180, 180), (0, 180)]])
    ttf_bytes = _build_minimal_ttf(1000, [(0, b""), (350, b""), (0, g_unknown)])
    cmap_text = _type0_cmap_str({0x0001: "\u0e01", 0x0002: "\ufffd"})
    cmap_sha = hashlib.sha256(cmap_text.encode("ascii")).hexdigest()

    writer = PdfWriter()
    page = writer.add_blank_page(width=400, height=400)
    font_ref = writer._add_object(_make_type0_cid_font(writer, "/TEST+UnmatchedType0", cmap_text, ttf_bytes))
    content = DecodedStreamObject()
    content.set_data(b"BT /C2_0 12 Tf 72 350 Td <00010002> Tj ET")
    page[NameObject("/Contents")] = writer._add_object(content)
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/C2_0"): font_ref})}
    )

    pdf_path = tmp_path / "type0_outline_neg.pdf"
    with pdf_path.open("wb") as handle:
        writer.write(handle)

    rule = make_type0_outline_recovery_rule({}, affected_to_unicode_sha256=frozenset({cmap_sha}))
    pages, summary = extract_pdf(pdf_path, recovery_rules=[rule])

    assert pages[0]["decoded_text"] == "\u0e01\ufffd"
    assert "replacement_character" in pages[0]["warnings"]
    assert summary["warning_counts"]["replacement_character"] == 1
    assert summary["recovery_provenance"]["rules_applied"] == {}
    assert summary["recovery_provenance"]["recovered_runs"] == 0


def test_recovered_line_breaks_suppress_combining_mark_and_micro_jitter(tmp_path: Path) -> None:
    writer = PdfWriter()
    page = writer.add_blank_page(width=400, height=400)

    cmap_text = (
        "/CIDInit /ProcSet findresource begin 12 dict begin begincmap\n"
        "1 begincodespacerange\n<00> <FF>\nendcodespacerange\n"
        "4 beginbfchar\n"
        "<01> <0E23>\n"  # ร
        "<02> <0E39>\n"  # ู
        "<03> <FFFD>\n"  # ้ via /Differences
        "<04> <0E01>\n"  # ก
        "endbfchar\nendcmap\n"
    )
    differences: list[int | str] = [0x01, "/uni0E23", "/uni0E39", "/uni0E49", "/uni0E01"]
    font_ref = writer._add_object(
        _make_type1_differences_cmap_font(writer, "/TEST+LineBreakType1", differences, cmap_text)
    )
    # Tm-scaled font (fs=1.0, scale=12.0):
    # 1) รู at y=350
    # 2) Td nudge dy=0.6 (page delta 7.2 > 4.2, yet next run starts with combining mark ้ -> NO newline)
    # 3) Tm micro-jitter y=350.6 (delta 0.6 <= 4.2 -> NO newline) before ก
    # 4) Real line break Tm y=334.0 (delta 16.6 > 4.2) before ก -> MUST emit newline
    content = DecodedStreamObject()
    content.set_data(
        b"BT /T1_0 1 Tf "
        b"12 0 0 12 72 350 Tm <0102> Tj "
        b"0 0.6 Td <03> Tj "
        b"12 0 0 12 100 350.6 Tm <04> Tj "
        b"12 0 0 12 72 334 Tm <04> Tj "
        b"ET"
    )
    page[NameObject("/Contents")] = writer._add_object(content)
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/T1_0"): font_ref})}
    )

    pdf_path = tmp_path / "line_breaks_combining.pdf"
    with pdf_path.open("wb") as handle:
        writer.write(handle)

    pages, _ = extract_pdf(pdf_path)
    raw = pages[0]["raw_text"]
    decoded = pages[0]["decoded_text"]
    # Single-pipeline pypdf layout: no mid-word newline before combining mark or micro-jitter,
    # real line break preserved, and horizontal gap matches stock pypdf raw_text identically.
    assert "\n\u0e49" not in decoded
    assert decoded == raw.replace("\ufffd", "\u0e49", 1)


def test_pyproject_declares_all_package_json_data() -> None:
    pyproject = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))
    declared = set(pyproject["tool"]["setuptools"]["package-data"]["thaipdftotext"])
    on_disk = {path.name for path in Path("src/thaipdftotext").glob("*.json")}
    assert on_disk
    assert on_disk <= declared


@pytest.mark.skipif(
    importlib.util.find_spec("setuptools") is None,
    reason="setuptools is not installed in this environment",
)
def test_wheel_includes_package_json_data(tmp_path: Path) -> None:
    on_disk = {f"thaipdftotext/{path.name}" for path in Path("src/thaipdftotext").glob("*.json")}
    result = subprocess.run(
        [sys.executable, "-m", "pip", "wheel", "--no-deps", "--no-build-isolation", "-w", str(tmp_path), "."],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    wheels = list(tmp_path.glob("*.whl"))
    assert len(wheels) == 1
    with zipfile.ZipFile(wheels[0]) as archive:
        names = set(archive.namelist())
    assert on_disk <= names


def test_unrecovered_run_on_recovered_page_keeps_pypdf_pipeline(tmp_path: Path) -> None:
    # Regression test for single-pipeline decoded extraction:
    # When one run on a page is recovered, an unrecovered run on the same page
    # MUST keep stock pypdf decoding and layout (not fall back to _decode_unrecovered_run
    # or a separate newline/spacing heuristic).
    writer = PdfWriter()
    page = writer.add_blank_page(width=400, height=400)

    cmap_text = (
        "/CIDInit /ProcSet findresource begin 12 dict begin begincmap\n"
        "1 begincodespacerange\n<00> <FF>\nendcodespacerange\n"
        "2 beginbfchar\n"
        "<01> <FFFD>\n"  # recovered to ก via /Differences /uni0E01
        "<02> <0041>\n"  # unrecovered 'A' mapped in ToUnicode
        "endbfchar\nendcmap\n"
    )
    # Byte 0x03 is absent from ToUnicode and carries /Differences /uF70B, which the old
    # _decode_unrecovered_run passed through _resolve_leaked_glyph_name and emitted raw
    # glyph names when unrecognised; stock pypdf decodes it identically in raw and decoded.
    font_a_ref = writer._add_object(
        _make_type1_differences_cmap_font(writer, "/TEST+RecoverOne", [0x01, "/uni0E01", "/space"], cmap_text)
    )
    font_b_cmap = (
        "/CIDInit /ProcSet findresource begin 12 dict begin begincmap\n"
        "1 begincodespacerange\n<00> <FF>\nendcodespacerange\n"
        "1 beginbfchar\n"
        "<02> <0042>\n"  # unrecovered 'B'
        "endbfchar\nendcmap\n"
    )
    font_b_ref = writer._add_object(
        _make_type1_differences_cmap_font(writer, "/TEST+Unrecovered", [0x03, "/uF70B"], font_b_cmap)
    )
    content = DecodedStreamObject()
    content.set_data(b"BT /F1 12 Tf 72 350 Td <01> Tj /F2 12 Tf 0 -14 Td [<02> -250 <03>] TJ ET")
    page[NameObject("/Contents")] = writer._add_object(content)
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_a_ref, NameObject("/F2"): font_b_ref})}
    )

    pdf_path = tmp_path / "mixed_single_pipeline.pdf"
    with pdf_path.open("wb") as handle:
        writer.write(handle)

    pages, summary = extract_pdf(pdf_path)
    raw = pages[0]["raw_text"]
    decoded = pages[0]["decoded_text"]

    assert summary["recovery_provenance"]["recovered_runs"] == 1
    assert "\ufffd" in raw
    assert "\ufffd" not in decoded
    assert "/uF70B" not in decoded
    # Exact same pypdf layout/spacing/unrecovered output, with only the recovered run swapped.
    assert decoded == decode_glyphs(raw.replace("\ufffd", "\u0e01", 1))


def test_recovery_rule_first_match_wins_and_records_only_winner(tmp_path: Path) -> None:
    writer = PdfWriter()
    page = writer.add_blank_page(width=400, height=400)
    cmap_text = (
        "/CIDInit /ProcSet findresource begin 12 dict begin begincmap\n"
        "1 begincodespacerange\n<00> <FF>\nendcodespacerange\n"
        "1 beginbfchar\n<01> <0041>\nendbfchar\nendcmap\n"
    )
    font_ref = writer._add_object(_make_type1_differences_cmap_font(writer, "/TEST+Overlap", [0x01, "/A"], cmap_text))
    content = DecodedStreamObject()
    content.set_data(b"BT /F1 12 Tf 72 350 Td <01> Tj ET")
    page[NameObject("/Contents")] = writer._add_object(content)
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_ref})}
    )

    pdf_path = tmp_path / "rule_overlap.pdf"
    with pdf_path.open("wb") as handle:
        writer.write(handle)

    calls: list[str] = []

    def rule_first(run: RawTextRun) -> RecoveryAction | None:
        calls.append("first")
        return RecoveryAction(rule_id="rule_first", recovered_text="\u0e01", count=2)

    def rule_second(run: RawTextRun) -> RecoveryAction | None:
        calls.append("second")
        return RecoveryAction(rule_id="rule_second", recovered_text="\u0e02", count=5)

    pages, summary = extract_pdf(pdf_path, recovery_rules=[rule_first, rule_second])

    assert calls == ["first"]
    assert pages[0]["decoded_text"] == "\u0e01"
    assert pages[0]["recovery_provenance"] == {
        "rules_applied": {"rule_first": 2},
        "recovered_runs": 1,
        "recovered_chars": 1,
    }
    assert summary["recovery_provenance"] == {
        "rules_applied": {"rule_first": 2},
        "recovered_runs": 1,
        "recovered_chars": 1,
        "pages_with_recovery": 1,
    }


def test_default_recovery_rules_order_contract() -> None:
    from thaipdftotext.recovery import (
        TRUETYPE_POST_UNI_RULE_ID,
        TYPE0_WINGDINGS_GLYF_RULE_ID,
        TYPE1_GID_OUTLINE_RULE_ID,
        ZAPFDINGBATS_UNASSIGNED_RULE_ID,
        recover_truetype_post_uni,
        recover_type0_wingdings,
        recover_type1_gid_outline,
        recover_zapfdingbats_unassigned,
    )

    assert DEFAULT_RECOVERY_RULES == (
        recover_leaked_glyph_names,
        recover_type1_fffd_differences,
        recover_macthai_symbol_mapped,
        recover_type0_nikhahit,
        recover_type0_outline_map,
        recover_type1_macthai_outline,
        recover_type1_gid_outline,
        recover_type0_outline_model,
        recover_thai_numeral_ascii,
        recover_zapfdingbats_unassigned,
        recover_truetype_post_uni,
        recover_type0_wingdings,
    )
    assert TYPE1_GID_OUTLINE_RULE_ID == "type1_gid_outline_recovery"
    assert TRUETYPE_POST_UNI_RULE_ID == "truetype_post_uni_glyph_name"
    assert ZAPFDINGBATS_UNASSIGNED_RULE_ID == "zapfdingbats_unassigned_c1_dropped"
    assert TYPE0_WINGDINGS_GLYF_RULE_ID == "type0_wingdings_glyf_fingerprint"
    assert LEAKED_GLYPH_NAME_RULE_ID == "leaked_glyph_name_differences"
    assert TYPE1_FFFD_DIFFERENCES_RULE_ID == "type1_fffd_differences"
    assert MACTHAI_SYMBOL_MAPPED_RULE_ID == "macthai_symbol_mapped_tounicode"
    assert TYPE0_NIKHAHIT_RULE_ID == "type0_nikhahit_outline"
    assert TYPE0_OUTLINE_MAP_RULE_ID == "type0_outline_cmap_recovery"
    assert TYPE1_MACTHAI_OUTLINE_RULE_ID == "type1_macthai_outline_verification"
    assert THAI_NUMERAL_ASCII_RULE_ID == "thai_numeral_in_ascii_converted"
    assert TYPE0_OUTLINE_MODEL_RULE_ID == "type0_outline_model_recovery"


def test_type1_differences_rule_wins_over_macthai_when_both_match(tmp_path: Path) -> None:
    writer = PdfWriter()
    page = writer.add_blank_page(width=400, height=400)
    # 0x01 maps to U+00A1 (inverted exclamation -> cp874 0xA1 = ก in MacThai),
    # while /Differences explicitly declares /uni0E02 (ข).
    cmap_text = (
        "/CIDInit /ProcSet findresource begin 12 dict begin begincmap\n"
        "1 begincodespacerange\n<00> <FF>\nendcodespacerange\n"
        "1 beginbfchar\n<01> <00A1>\nendbfchar\nendcmap\n"
    )
    cmap_sha = hashlib.sha256(cmap_text.encode("ascii")).hexdigest()
    font_ref = writer._add_object(
        _make_type1_differences_cmap_font(writer, "/TEST+Type1Overlap", [0x01, "/uni0E02"], cmap_text)
    )
    content = DecodedStreamObject()
    content.set_data(b"BT /F1 12 Tf 72 350 Td <01> Tj ET")
    page[NameObject("/Contents")] = writer._add_object(content)
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_ref})}
    )

    pdf_path = tmp_path / "type1_rule_overlap.pdf"
    with pdf_path.open("wb") as handle:
        writer.write(handle)

    macthai_rule = make_macthai_symbol_recovery_rule(frozenset({cmap_sha}))
    pages, summary = extract_pdf(pdf_path, recovery_rules=[recover_type1_fffd_differences, macthai_rule])
    assert pages[0]["decoded_text"] == "\u0e02"
    assert summary["recovery_provenance"]["rules_applied"] == {TYPE1_FFFD_DIFFERENCES_RULE_ID: 1}


def test_type0_nikhahit_rule_wins_over_outline_map_when_both_match(tmp_path: Path) -> None:
    def _pad4(data: bytes) -> bytes:
        return data + (b"\x00" * ((4 - len(data) % 4) % 4))

    g_nik = _encode_simple_glyph(
        [
            [(-150, 460), (-30, 460), (-30, 580), (-150, 580)],
            [(-120, 490), (-120, 550), (-60, 550), (-60, 490)],
        ]
    )
    g_sha = hashlib.sha256(_pad4(g_nik)).hexdigest()
    ttf_bytes = _build_minimal_ttf(1000, [(0, b""), (0, g_nik)])
    cmap_text = _type0_cmap_str({0x0001: "\ufffd"})
    cmap_sha = hashlib.sha256(cmap_text.encode("ascii")).hexdigest()

    writer = PdfWriter()
    page = writer.add_blank_page(width=400, height=400)
    font_ref = writer._add_object(_make_type0_cid_font(writer, "/TEST+Type0Overlap", cmap_text, ttf_bytes))
    content = DecodedStreamObject()
    content.set_data(b"BT /C2_0 12 Tf 72 350 Td <0001> Tj ET")
    page[NameObject("/Contents")] = writer._add_object(content)
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/C2_0"): font_ref})}
    )

    pdf_path = tmp_path / "type0_rule_overlap.pdf"
    with pdf_path.open("wb") as handle:
        writer.write(handle)

    nik_rule = make_type0_nikhahit_recovery_rule(frozenset({g_sha}), excluded_to_unicode_sha256=frozenset())
    outline_rule = make_type0_outline_recovery_rule(
        {g_sha: "\u0e48"}, affected_to_unicode_sha256=frozenset({cmap_sha})
    )
    pages, summary = extract_pdf(pdf_path, recovery_rules=[nik_rule, outline_rule])
    assert pages[0]["decoded_text"] == "\u0e4d"
    assert summary["recovery_provenance"]["rules_applied"] == {TYPE0_NIKHAHIT_RULE_ID: 1}
    assert TYPE0_OUTLINE_MAP_RULE_ID not in summary["recovery_provenance"]["rules_applied"]


def test_extract_type0_fontfile2_cidtogidmap_default_and_guards() -> None:
    def _build_type0_dict(
        *,
        subtype: str = "/CIDFontType2",
        cid_to_gid_map: object | None = None,
        include_cid_to_gid: bool = False,
        ttf_bytes: bytes = b"TTFDATA",
    ) -> DictionaryObject:
        writer = PdfWriter()
        ff2 = DecodedStreamObject()
        ff2.set_data(ttf_bytes)
        fdesc = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/FontDescriptor"),
                NameObject("/FontName"): NameObject("/TEST+CID"),
                NameObject("/FontFile2"): writer._add_object(ff2),
            }
        )
        cid_font = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject(subtype),
                NameObject("/BaseFont"): NameObject("/TEST+CID"),
                NameObject("/FontDescriptor"): writer._add_object(fdesc),
            }
        )
        if include_cid_to_gid:
            cid_font[NameObject("/CIDToGIDMap")] = cid_to_gid_map  # type: ignore[assignment]
        return DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type0"),
                NameObject("/BaseFont"): NameObject("/TEST+CID"),
                NameObject("/Encoding"): NameObject("/Identity-H"),
                NameObject("/DescendantFonts"): ArrayObject([writer._add_object(cid_font)]),
            }
        )

    # PDF 1.7 §9.7.4.2: omitted /CIDToGIDMap defaults to /Identity on /CIDFontType2.
    assert _extract_type0_fontfile2_bytes(_build_type0_dict(include_cid_to_gid=False)) == b"TTFDATA"

    # Explicit /Identity (direct and indirect) is accepted.
    assert (
        _extract_type0_fontfile2_bytes(
            _build_type0_dict(include_cid_to_gid=True, cid_to_gid_map=NameObject("/Identity"))
        )
        == b"TTFDATA"
    )
    indirect_writer = PdfWriter()
    ff2 = DecodedStreamObject()
    ff2.set_data(b"INDIRECT")
    fdesc = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/FontDescriptor"),
            NameObject("/FontFile2"): indirect_writer._add_object(ff2),
        }
    )
    cid_font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/CIDFontType2"),
            NameObject("/CIDToGIDMap"): indirect_writer._add_object(NameObject("/Identity")),
            NameObject("/FontDescriptor"): indirect_writer._add_object(fdesc),
        }
    )
    type0_indirect = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type0"),
            NameObject("/DescendantFonts"): ArrayObject([indirect_writer._add_object(cid_font)]),
        }
    )
    assert _extract_type0_fontfile2_bytes(type0_indirect) == b"INDIRECT"

    # Stream-based /CIDToGIDMap tables and non-/CIDFontType2 descendants are rejected.
    map_stream = DecodedStreamObject()
    map_stream.set_data(b"\x00\x00\x00\x01")
    assert (
        _extract_type0_fontfile2_bytes(_build_type0_dict(include_cid_to_gid=True, cid_to_gid_map=map_stream)) is None
    )
    assert _extract_type0_fontfile2_bytes(_build_type0_dict(subtype="/CIDFontType0", include_cid_to_gid=False)) is None


def test_is_reserved_thai_codepoint() -> None:
    from thaipdftotext.decode import is_reserved_thai_codepoint

    for cp in (0x0E3B, 0x0E3C, 0x0E3D, 0x0E3E, 0x0E5C, 0x0E7F):
        assert is_reserved_thai_codepoint(chr(cp)) is True
    for cp in (0x0E01, 0x0E38, 0x0E3A, 0x0E3F, 0x0E48, 0x0E5B, 0x0041):
        assert is_reserved_thai_codepoint(chr(cp)) is False


def test_reserved_thai_codepoint_warning(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    writer = PdfWriter()
    page = writer.add_blank_page(width=400, height=400)
    cmap_text = (
        "/CIDInit /ProcSet findresource begin 12 dict begin begincmap\n"
        "1 begincodespacerange\n<00> <FF>\nendcodespacerange\n"
        "2 beginbfchar\n<01> <0E3D>\n<02> <0E3E>\nendbfchar\nendcmap\n"
    )
    font_ref = writer._add_object(
        _make_type1_differences_cmap_font(writer, "/TEST+ReservedThai", [0x01, "/a", "/b"], cmap_text)
    )
    content = DecodedStreamObject()
    content.set_data(b"BT /F1 12 Tf 72 350 Td <0102> Tj ET")
    page[NameObject("/Contents")] = writer._add_object(content)
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_ref})}
    )

    pdf_path = tmp_path / "reserved_thai.pdf"
    with pdf_path.open("wb") as fh:
        writer.write(fh)

    pages, summary = extract_pdf(pdf_path)
    assert "reserved_thai_codepoint" in pages[0]["warnings"]
    assert pages[0]["reserved_thai_counts"] == {"U+0E3D": 1, "U+0E3E": 1}
    assert summary["reserved_thai_counts"] == {"U+0E3D": 1, "U+0E3E": 1}
    assert main([str(pdf_path)]) == 0
    assert capsys.readouterr().err == (
        "warning: reserved_thai.pdf: page 1: reserved_thai_codepoint (U+0E3D: 1, U+0E3E: 1)\n"
    )


def test_unexpected_c0_controls_are_preserved_and_warned_per_page(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    writer = PdfWriter()
    cmap_text = (
        "/CIDInit /ProcSet findresource begin 12 dict begin begincmap\n"
        "1 begincodespacerange\n<00> <FF>\nendcodespacerange\n"
        "3 beginbfchar\n<01> <0018>\n<02> <0009>\n<03> <0E01>\nendbfchar\nendcmap\n"
    )
    font = _make_type1_differences_cmap_font(writer, "/TEST+Control", [0x01, "/a", "/b", "/c"], cmap_text)
    font_ref = writer._add_object(font)
    for stream in (b"<01020103>", b"<0203>"):
        page = writer.add_blank_page(width=400, height=400)
        content = DecodedStreamObject()
        content.set_data(b"BT /F1 12 Tf 72 350 Td " + stream + b" Tj ET")
        page[NameObject("/Contents")] = writer._add_object(content)
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_ref})}
        )
    pdf_path = tmp_path / "c0-controls.pdf"
    with pdf_path.open("wb") as fh:
        writer.write(fh)

    assert main([str(pdf_path)]) == 0
    captured = capsys.readouterr()
    assert captured.out == "\x18\t\x18ก\f\tก"
    assert captured.err == "warning: c0-controls.pdf: page 1: c0_control_character (U+0018: 2)\n"

    pages, summary = extract_pdf(pdf_path)
    assert pages[0]["raw_text"] == pages[0]["decoded_text"] == "\x18\t\x18ก"
    assert [page["c0_control_counts"] for page in pages] == [{"U+0018": 2}, {}]
    assert summary["c0_control_counts"] == {"U+0018": 2}
    assert summary["warning_counts"]["c0_control_character"] == 1


@pytest.mark.parametrize(
    ("text", "suspected"),
    [
        (b"1*5 * . 9 .0 . ; ,, ?? /^ ^^", True),
        (b"I Looking at Buddhism .......................................................................1", False),
    ],
    ids=["punctuation-noise", "contents-with-dot-leader"],
)
def test_ocr_garbage_suspected_warning(tmp_path: Path, text: bytes, suspected: bool) -> None:
    writer = PdfWriter()
    page = writer.add_blank_page(width=400, height=400)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Courier"),
            NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
        }
    )
    font_ref = writer._add_object(font)
    content = DecodedStreamObject()
    content.set_data(b"BT /F1 12 Tf 72 350 Td (" + text + b") Tj ET")
    page[NameObject("/Contents")] = writer._add_object(content)
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_ref})}
    )

    pdf_path = tmp_path / "ocr_garbage.pdf"
    with pdf_path.open("wb") as fh:
        writer.write(fh)

    pages, summary = extract_pdf(pdf_path)
    assert pages[0]["decoded_text"] == text.decode("ascii")
    assert ("ocr_garbage_suspected" in pages[0]["warnings"]) == suspected
    assert summary["warning_counts"].get("ocr_garbage_suspected", 0) == int(suspected)


def test_is_suspect_type0_cmap_triggers_for_reserved_sara_am_and_space_aa() -> None:
    from thaipdftotext.recovery.rules import _is_suspect_type0_cmap

    # Reserved Thai codepoint triggers outline verification.
    assert _is_suspect_type0_cmap({0x0160: "\u0e3d"}, {}, b"\x01\x60") is True
    # U+0E33 without U+0E4D triggers outline verification even without U+FFFD.
    assert _is_suspect_type0_cmap({0x00B7: "\u0e33"}, {}, b"\x00\xb7") is True
    # Clean font with both U+0E33 and U+0E4D stays fast/unsuspect.
    assert _is_suspect_type0_cmap({0x00B7: "\u0e33", 0x00B8: "\u0e4d"}, {}, b"\x00\xb7") is False
    # Space immediately before Sara Aa (e.g., Word 2010 0x011E -> U+0020) triggers verification.
    assert _is_suspect_type0_cmap({0x011E: " ", 0x0107: "\u0e32"}, {}, b"\x01\x1e\x01\x07") is True
    # Clean Thai text without anomalies stays fast/unsuspect.
    assert _is_suspect_type0_cmap({0x00D6: "\u0e01", 0x0107: "\u0e32"}, {}, b"\x00\xd6\x01\x07") is False


def test_resolve_uni_glyph_name_alt_suffix() -> None:
    from thaipdftotext.recovery.rules import _resolve_uni_glyph_name

    assert _resolve_uni_glyph_name("uni0E0E.alt1") == "\u0e0e"
    assert _resolve_uni_glyph_name("uni0E0F.alt1") == "\u0e0f"
    assert _resolve_uni_glyph_name("uni0E2C.alt1") == "\u0e2c"
    assert _resolve_uni_glyph_name("uni0E3A.alt1") == "\u0e3a"


def test_teacher_candidates_manifest_is_valid_and_synced() -> None:
    repo_root = Path(__file__).resolve().parent.parent
    candidates_path = repo_root / "docs" / "knowledge" / "pipeline" / "teacher-candidates.json"
    corpus_path = repo_root / "docs" / "knowledge" / "pipeline" / "teacher-corpus.json"
    candidates = json.loads(candidates_path.read_text(encoding="utf-8"))
    corpus = json.loads(corpus_path.read_text(encoding="utf-8"))

    books = candidates["books"]
    assert candidates["schema_version"] == 1
    assert candidates["book_count"] == len(books)
    urls = [b["url"] for b in books]
    assert len(urls) == len(set(urls)), "Duplicate URLs in teacher-candidates.json"

    verified_urls = {b["url"]: f"{b['corpus']}/{b['filename']}" for b in corpus["books"]}
    in_corpus = 0
    for b in books:
        assert b["teachers"] and isinstance(b["teachers"], list)
        assert b["title"].strip()
        assert b["url"].startswith(("http://", "https://"))
        assert b["status"] in ("candidate", "in_teacher_corpus")
        if b["url"] in verified_urls:
            assert b["status"] == "in_teacher_corpus"
            assert b["corpus_ref"] == verified_urls[b["url"]]
            in_corpus += 1
        else:
            assert b["status"] == "candidate"
            assert "corpus_ref" not in b
    assert candidates["in_teacher_corpus_count"] == in_corpus
    assert candidates["candidate_count"] == len(books) - in_corpus
