Status: ready-for-agent
Blocked by: 01, 02

# 03 — Phase A: Offline Outline Audit & Curation CLI / Diagnostics Tool

## Summary

Ship the Phase A offline audit tool (`thaipdftotext.outline.audit` + `scripts/verify_outlines.py`) that verifies embedded fonts across PDFs using Stages 0–4 without mutating `raw_text` or `decoded_text`, surfacing silent mismaps, `/Type1` MacThai verification, tofu boxes, Thai-numeral-in-ASCII fonts, and Top-3 diagnostic candidates for low-margin or abstained glyphs.

## Scope & Target Files

- **`src/thaipdftotext/outline/audit.py`**:
  - Analyze every embedded `/Type0`, `/TrueType`, and `/Type1` CFF font in a PDF:
    - Run Stage 0 `is_tofu_box`, Stage 1 `GeoCalib`, Stage 2 `int8` Multi-Script classification (`max_sim >= 0.76`), Stage 3 within-font adaptation / geometric-partitioned Hungarian assignment (`/Type1` CFF), and Stage 4 orthographic tie-breaking.
    - Compare each font's `/ToUnicode` (and `/Differences` where applicable) against outline predictions, classifying glyphs into `verified`, `mismap_suspected`, `pua_unmapped`, `thai_numeral_in_ascii`, `tofu_box`, or `abstained_ood`, attaching Top-3 `(char, prob)` candidates.
    - Summarize per-font status (`schema`-friendly JSON dict suitable for curation & review workflows).
- **`scripts/verify_outlines.py`**:
  - CLI entrypoint taking PDF path(s) and outputting structured JSON + concise tabular report of suspect/unverified glyphs, silently mismatched `/Type0` subsets, MacThai CFF consensus accuracy, and Thai-numeral-in-ASCII font alerts.
  - Define an optional `--oracle` interface hook (optional `OpenThai2.2-OCR-Text` ONNX integration boundary when installed out-of-band, without adding any runtime/core dependency to `pyproject.toml`).
- **`tests/test_outline_audit.py`**:
  - Test against synthetic PDFs covering clean Thai subsets, silent single-codepoint mismaps, `U+F71B` tofu boxes, `/Type1` MacThai glyphs, and Thai-numeral-in-ASCII fonts (`raw_text` untouched).

## Acceptance Criteria

- Running `scripts/verify_outlines.py` on synthetic PDFs and sample PDFs identifies injected mismaps, tofu boxes, and Thai-numeral-in-ASCII digits accurately without altering text extraction.
- Core `pyproject.toml` remains free of ML/ONNX dependencies.
- All unit tests, `ruff check`, and `mypy` pass cleanly, and running on Watsom corpus PDFs manually flags Bucket C / `DailyPrayer` / `UPCMNumeric` cleanly.

## Verification Commands

- `.venv/bin/pytest -q tests/test_outline_audit.py tests/test_core.py`
- `.venv/bin/ruff check src tests scripts`
- `.venv/bin/mypy`

## Comments
