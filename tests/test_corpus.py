"""Opt-in regression checks for the local Watsom, LP Teean, and teacher PDF corpora.

Run with:
    THAIPDFTOTEXT_RUN_CORPUS=1 .venv/bin/pytest tests/test_corpus.py
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pytest
from pypdf import PdfReader

from thaipdftotext.extract import extract_page, extract_pdf
from thaipdftotext.normalize import normalize_thai_text

REPO_ROOT = Path(__file__).resolve().parent.parent
LOCAL_CORPUS_DIR = REPO_ROOT / "pdf" / "watsom"
EXTERNAL_CORPUS_DIR = Path("/Volumes/Elements/watsom/book")
CORPUS_DIR = (
    Path(os.environ["THAIPDFTOTEXT_CORPUS_DIR"])
    if os.environ.get("THAIPDFTOTEXT_CORPUS_DIR")
    else (LOCAL_CORPUS_DIR if LOCAL_CORPUS_DIR.is_dir() else EXTERNAL_CORPUS_DIR)
)
BASELINE_GOLDEN_PATH = REPO_ROOT / ".scratch" / "watsom-encoding-recovery" / "golden-baseline.json"
POST_RECOVERY_GOLDEN_PATH = REPO_ROOT / ".scratch" / "watsom-encoding-recovery" / "golden-post-recovery.json"
LPTEEAN_CORPUS_DIR = REPO_ROOT / "pdf" / "lpteean"
LPTEEAN_GOLDEN_PATH = REPO_ROOT / ".scratch" / "lpteean-encoding-recovery" / "golden-post-recovery.json"
TEACHER_MANIFEST_PATH = REPO_ROOT / "docs" / "knowledge" / "pipeline" / "teacher-corpus.json"
TEACHER_CORPUS_DIR = Path(os.environ.get("THAIPDFTOTEXT_TEACHER_CORPUS_DIR", REPO_ROOT / ".tmp"))
TEACHER_BOOKS = json.loads(TEACHER_MANIFEST_PATH.read_text(encoding="utf-8"))["books"]

_CORPUS_SKIP_REASON = (
    "Set THAIPDFTOTEXT_RUN_CORPUS=1 with PDFs in pdf/watsom/ "
    "(or mounted /Volumes/Elements/watsom/book) to run corpus tests."
)
_LPTEEAN_SKIP_REASON = "Set THAIPDFTOTEXT_RUN_CORPUS=1 with PDFs in pdf/lpteean/ to run lpteean corpus tests."
_TEACHER_SKIP_REASON = (
    "Set THAIPDFTOTEXT_RUN_CORPUS=1 and provide the teacher corpus PDFs as described in teacher-corpus.md."
)


def _corpus_enabled() -> bool:
    return os.environ.get("THAIPDFTOTEXT_RUN_CORPUS") == "1" and CORPUS_DIR.is_dir()


def _lpteean_corpus_enabled() -> bool:
    return os.environ.get("THAIPDFTOTEXT_RUN_CORPUS") == "1" and LPTEEAN_CORPUS_DIR.is_dir()


def _teacher_corpus_enabled() -> bool:
    return os.environ.get("THAIPDFTOTEXT_RUN_CORPUS") == "1" and (
        "THAIPDFTOTEXT_TEACHER_CORPUS_DIR" in os.environ
        or any((TEACHER_CORPUS_DIR / book["corpus"]).is_dir() for book in TEACHER_BOOKS)
    )


requires_teacher_corpus = pytest.mark.skipif(not _teacher_corpus_enabled(), reason=_TEACHER_SKIP_REASON)


def _load_book_names(golden_path: Path = POST_RECOVERY_GOLDEN_PATH) -> list[str]:
    if not golden_path.is_file():
        return []
    data = json.loads(golden_path.read_text(encoding="utf-8"))
    return sorted(data["books"].keys())


@pytest.mark.corpus
@pytest.mark.skipif(not _corpus_enabled(), reason=_CORPUS_SKIP_REASON)
@pytest.mark.parametrize("book_name", _load_book_names())
def test_watsom_corpus_matches_post_recovery_golden(book_name: str) -> None:
    baseline = json.loads(BASELINE_GOLDEN_PATH.read_text(encoding="utf-8"))
    golden = json.loads(POST_RECOVERY_GOLDEN_PATH.read_text(encoding="utf-8"))
    expected = golden["books"][book_name]
    baseline_entry = baseline["books"][book_name]

    pdf_path = CORPUS_DIR / book_name
    assert pdf_path.is_file(), f"Missing corpus PDF: {pdf_path}"

    pages, summary = extract_pdf(pdf_path)
    raw_joined = "\f".join(page["raw_text"] for page in pages)
    decoded_joined = "\f".join(page["decoded_text"] for page in pages)
    raw_sha = hashlib.sha256(raw_joined.encode("utf-8")).hexdigest()
    decoded_sha = hashlib.sha256(decoded_joined.encode("utf-8")).hexdigest()

    assert summary["input_sha256"] == expected["input_sha256"]
    assert raw_sha == baseline_entry["raw_text_sha256"]
    assert raw_sha == expected["raw_text_sha256"]
    assert decoded_sha == expected["decoded_text_sha256"]
    assert summary["pages"] == expected["pages"]
    assert summary["fonts"] == expected["fonts"]
    assert decoded_joined.count("\ufffd") == expected["fffd_count"]
    assert summary["leaked_glyph_name_count"] == expected["leaked_glyph_name_count"]
    assert summary["symbol_mapped_char_count"] == expected["symbol_mapped_char_count"]
    assert summary["unknown_pua_counts"] == expected["unknown_pua_counts"]
    assert summary["warning_counts"] == expected["warning_counts"]
    assert summary["recovery_provenance"] == expected["recovery_provenance"]


@pytest.mark.corpus
@pytest.mark.skipif(not _lpteean_corpus_enabled(), reason=_LPTEEAN_SKIP_REASON)
@pytest.mark.parametrize("book_name", _load_book_names(LPTEEAN_GOLDEN_PATH))
def test_lpteean_corpus_matches_post_recovery_golden(book_name: str) -> None:
    golden = json.loads(LPTEEAN_GOLDEN_PATH.read_text(encoding="utf-8"))
    expected = golden["books"][book_name]

    pdf_path = LPTEEAN_CORPUS_DIR / book_name
    assert pdf_path.is_file(), f"Missing lpteean corpus PDF: {pdf_path}"

    pages, summary = extract_pdf(pdf_path)
    raw_joined = "\f".join(page["raw_text"] for page in pages)
    decoded_joined = "\f".join(page["decoded_text"] for page in pages)
    raw_sha = hashlib.sha256(raw_joined.encode("utf-8")).hexdigest()
    decoded_sha = hashlib.sha256(decoded_joined.encode("utf-8")).hexdigest()

    assert summary["input_sha256"] == expected["input_sha256"]
    assert raw_sha == expected["raw_text_sha256"]
    assert decoded_sha == expected["decoded_text_sha256"]
    assert summary["pages"] == expected["pages"]
    assert summary["fonts"] == expected["fonts"]
    assert decoded_joined.count("\ufffd") == expected["fffd_count"]
    assert summary["leaked_glyph_name_count"] == expected["leaked_glyph_name_count"]
    assert summary["symbol_mapped_char_count"] == expected["symbol_mapped_char_count"]
    assert summary["unknown_pua_counts"] == expected["unknown_pua_counts"]
    assert summary["warning_counts"] == expected["warning_counts"]
    assert summary["recovery_provenance"] == expected["recovery_provenance"]


def test_teacher_manifest_records_provenance_and_clean_controls() -> None:
    assert {book["corpus"] for book in TEACHER_BOOKS} == {"teachers_starter", "teachers_batch2"}
    assert len({(book["corpus"], book["filename"]) for book in TEACHER_BOOKS}) == len(TEACHER_BOOKS)
    for book in TEACHER_BOOKS:
        assert book["subject"] and book["title"] and book["metadata_evidence"] and book["coverage"]
        assert isinstance(book["author"], list) and all(name.strip() for name in book["author"])
        assert book["languages"] and all(re.fullmatch(r"[a-z]{2,3}", lang) for lang in book["languages"])
        source = urlsplit(book["url"])
        assert source.scheme == "https" and source.hostname
        verification = book["download_verification"]
        assert verification["http_status"] == 200 and verification["response_host"]
        assert re.fullmatch(r"[a-f\d]{64}", verification["sha256"])
        assert verification["bytes"] > 0 and verification["pages"] > 0
        if control := book.get("control"):
            assert 1 <= control["pdf_page"] <= verification["pages"]
            assert re.fullmatch(r"[a-f\d]{64}", control["text_sha256"])
    control_languages = {lang for book in TEACHER_BOOKS if book.get("control") for lang in book["languages"]}
    assert {"th", "en"} <= control_languages


def _teacher_book_id(book: dict[str, Any]) -> str:
    return f"{book['corpus']}/{book['filename']}"


@pytest.mark.corpus
@requires_teacher_corpus
@pytest.mark.parametrize("book", TEACHER_BOOKS, ids=_teacher_book_id)
def test_teacher_pdf_matches_verified_download(book: dict[str, Any]) -> None:
    path = TEACHER_CORPUS_DIR / book["corpus"] / book["filename"]
    assert path.is_file(), f"Missing teacher corpus PDF: {path}"
    data = path.read_bytes()
    expected = book["download_verification"]
    assert data.startswith(b"%PDF-") and len(data) == expected["bytes"]
    assert hashlib.sha256(data).hexdigest() == expected["sha256"]
    assert len(PdfReader(path).pages) == expected["pages"]


@pytest.mark.corpus
@requires_teacher_corpus
@pytest.mark.parametrize("book", [book for book in TEACHER_BOOKS if book.get("control")], ids=_teacher_book_id)
def test_teacher_clean_control_preserves_text(book: dict[str, Any]) -> None:
    reader = PdfReader(TEACHER_CORPUS_DIR / book["corpus"] / book["filename"])
    control = book["control"]
    page_num = control["pdf_page"]
    page = extract_page(reader.pages[page_num - 1], page_num, {})
    assert page["raw_text"].strip() and page["decoded_text"] == page["raw_text"]
    assert page["raw_text_sha256"] == control["text_sha256"]
    assert page["recovery_provenance"]["recovered_runs"] == 0
    assert page["warnings"] == control["warnings"]


@pytest.mark.corpus
@requires_teacher_corpus
@pytest.mark.parametrize(
    "book_path",
    [
        pytest.param("teachers_starter/01_ajahn_chah_key_to_mind_power.pdf", id="starter-01"),
        pytest.param("teachers_batch2/02_chah_dhammaluangpoocha.pdf", id="batch2-02"),
        pytest.param("teachers_batch2/04_mahabua_jaiplormdhammaluangtamahabua.pdf", id="batch2-04"),
        pytest.param("teachers_batch2/05_mahabua_dhammaluangtamahabua.pdf", id="batch2-05"),
    ],
)
def test_teacher_split_tj_recovers_nikhahit(book_path: str) -> None:
    reader = PdfReader(TEACHER_CORPUS_DIR / book_path)
    page = extract_page(reader.pages[1], 2, {})
    # These four PDFs map the same embedded Nikhahit outline to a space before a TJ split.
    assert "จัดท าขึ้น" in page["raw_text"]
    normalized = normalize_thai_text(page["decoded_text"])
    assert "จัดทำขึ้น" in normalized
    assert "จัดท าขึ้น" not in normalized


@pytest.mark.corpus
@requires_teacher_corpus
def test_teacher_biography_preserves_parentheses_and_reports_unresolved_glyphs() -> None:
    pdf = TEACHER_CORPUS_DIR / "teachers_batch2/07_mun_biography_ajahn_mun_bhuridatto_by_ajahn_.pdf"
    pages, summary = extract_pdf(pdf)
    page_four_text = " ".join(pages[3]["decoded_text"].split())
    assert "ผู้เขียน (ท่านอาจารย์พระมหาบัว ญาณสัมปันโน)" in page_four_text

    unresolved_count = 0
    for page in pages:
        names = re.findall(r"/G[0-9]+", page["decoded_text"])
        reported = {item["glyph_name"] for item in page["outline_abstained_glyphs"] if "glyph_name" in item}
        assert set(names) == reported, f"PDF page {page['pdf_page']}"
        assert len(names) == page["leaked_glyph_name_count"]
        if names:
            assert {"outline_glyph_abstained", "leaked_glyph_name"} <= set(page["warnings"])
            for item in page["outline_abstained_glyphs"]:
                if "glyph_name" in item:
                    assert item["font_base_font"] and re.fullmatch(r"byte:[0-9]+", item["code_key"])
        unresolved_count += len(names)
    assert summary["leaked_glyph_name_count"] == unresolved_count == 3499


@pytest.mark.corpus
@requires_teacher_corpus
def test_teacher_legacy_controls_are_preserved_and_warned_per_page() -> None:
    pdf = TEACHER_CORPUS_DIR / "teachers_batch2/09_pramote_lppramote96.pdf"
    pages, summary = extract_pdf(pdf)
    for page in pages:
        count = page["raw_text"].count("\x18")
        assert page["decoded_text"].count("\x18") == count, f"PDF page {page['pdf_page']}"
        assert page["c0_control_counts"] == ({"U+0018": count} if count else {})
        assert ("c0_control_character" in page["warnings"]) == bool(count)
    assert summary["c0_control_counts"] == {"U+0018": 35}
    assert summary["warning_counts"]["c0_control_character"] == 27


@pytest.mark.corpus
@requires_teacher_corpus
def test_teacher_afii_names_without_semicolons_recover_to_thai() -> None:
    pdf = TEACHER_CORPUS_DIR / "teachers_batch2/10_pramote_lppramote95.pdf"
    pages, summary = extract_pdf(pdf)
    assert any(re.search(r"/afii59681(?![0-9;])", page["raw_text"]) for page in pages)
    assert summary["leaked_glyph_name_count"] == 0
    normalized = "\f".join(normalize_thai_text(page["decoded_text"]) for page in pages)
    # Reference: ce126aa output after replacing exactly the 2,931 leaked /afii59681 tokens with ก.
    assert hashlib.sha256(normalized.encode("utf-8")).hexdigest() == (
        "c0c1a4d07ff8b92567a1a4984bcadb2af78b5130f7ae5a432e9e74f4480a57f1"
    )
