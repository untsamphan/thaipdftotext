"""Opt-in regression test against the local Watsom 13-book PDF corpus.

Run with:
    THAIPDFTOTEXT_RUN_CORPUS=1 .venv/bin/pytest tests/test_corpus.py
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest

from thaipdftotext.extract import extract_pdf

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

_CORPUS_SKIP_REASON = (
    "Set THAIPDFTOTEXT_RUN_CORPUS=1 with PDFs in pdf/watsom/ "
    "(or mounted /Volumes/Elements/watsom/book) to run corpus tests."
)
_LPTEEAN_SKIP_REASON = "Set THAIPDFTOTEXT_RUN_CORPUS=1 with PDFs in pdf/lpteean/ to run lpteean corpus tests."


def _corpus_enabled() -> bool:
    return os.environ.get("THAIPDFTOTEXT_RUN_CORPUS") == "1" and CORPUS_DIR.is_dir()


def _lpteean_corpus_enabled() -> bool:
    return os.environ.get("THAIPDFTOTEXT_RUN_CORPUS") == "1" and LPTEEAN_CORPUS_DIR.is_dir()


def _load_book_names(golden_path: Path = POST_RECOVERY_GOLDEN_PATH) -> list[str]:
    if not golden_path.is_file():
        return []
    data = json.loads(golden_path.read_text(encoding="utf-8"))
    return sorted(data["books"].keys())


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
