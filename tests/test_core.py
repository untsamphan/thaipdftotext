"""Regression tests based on real Thai PDF encoding defects."""

from __future__ import annotations

import hashlib

import pytest

from thaipdftotext.decode import decode_glyphs, is_pua
from thaipdftotext.extract import parse_cmap_source_ranges
from thaipdftotext.normalize import find_intracluster_spaces, normalize_thai_text
from thaipdftotext.patches import apply_patches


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


def test_apply_patches_valid_and_guard_mismatch() -> None:
    decoded = "ทดสอบ ไ\uf71bด้ จริง"
    decoded_hash = hashlib.sha256(decoded.encode("utf-8")).hexdigest()
    registry = {
        "schema_version": 1,
        "operations": [
            {
                "id": "p-1",
                "source": {
                    "pdf_sha256": "abc123",
                    "pdf_page": 1,
                    "decoded_sha256": decoded_hash,
                },
                "span": {"start": 6, "end": 10, "before": "ไ\uf71bด้", "after": "ได้"},
            }
        ],
    }
    res = apply_patches(decoded, pdf_sha256="abc123", pdf_page=1, registry=registry)
    assert res.text == "ทดสอบ ได้ จริง"
    assert len(res.edits) == 1
    assert res.edits[0].original_span == (6, 10)
    assert res.edits[0].patched_span == (6, 9)

    with pytest.raises(ValueError, match="fingerprint mismatch"):
        apply_patches(decoded + "!", pdf_sha256="abc123", pdf_page=1, registry=registry)
