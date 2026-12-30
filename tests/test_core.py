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
