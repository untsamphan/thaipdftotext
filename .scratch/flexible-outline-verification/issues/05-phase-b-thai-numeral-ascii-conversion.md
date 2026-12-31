Status: ready-for-agent
Blocked by: 04

# 05 — Phase B: Font-Consensus Visual Thai-Numeral-in-ASCII Conversion

## Summary

Implement automatic font-level consensus detection and visual Thai-numeral (`๐–๙`) conversion in `decoded_text` when an embedded font maps ASCII `'0'–'9'` in `/ToUnicode` while rendering Thai numerals `๐–๙` (`UPCMNumeric`, `DBChuanPimPSU-Light`, `TEPCChulaNarak`, `TEPCCM-Prasanmit`, and unseen equivalents), per locked Decision `2B`.

## Scope & Target Files

- **`src/thaipdftotext/recovery/rules.py`** & **`src/thaipdftotext/extract.py`**:
  - Detect Thai-numeral-in-ASCII fonts using **font-level consensus**: only trigger when a font contains `>= 3` embedded ASCII digit glyphs (`'0'–'9'`) AND `>= 80%` of those glyphs classify as visual Thai numerals `U+0E50–U+0E59` with high confidence (`prob >= 0.55`, `max_sim >= 0.76`). This prevents false positives from single stylized ASCII `'0'` glyphs.
  - Replay matched digit glyphs `'0'–'9'` → `'๐'–'๙'` inside `_extract_with_recovered_runs()` so `decoded_text` matches user visual expectations while `raw_text` remains untouched.
  - Record `recovery_provenance` / font-level warning/diagnostic metadata (`thai_numeral_in_ascii_converted`) cleanly without breaking `schema_version: 1`.
- **`tests/test_core.py`** & **`tests/test_corpus.py`** (+ golden update review):
  - Add synthetic PDF unit tests for (a) true Thai-numeral-in-ASCII fonts (`>= 3` digits -> converted to `๐–๙`), (b) normal ASCII digit fonts (`0–9` -> never converted), and (c) sparse/single-digit stylized `'0'` (`< 3` digits -> not triggered).
  - Run `THAIPDFTOTEXT_RUN_CORPUS=1 .venv/bin/pytest tests/test_corpus.py`, inspect diffs across affected Watsom books (`MindfulnessHandbook.pdf` `UPCMNumeric`, `DBChuanPimPSU-Light`, `TEPCChulaNarak`, `TEPCCM-Prasanmit`), and update `.scratch/watsom-encoding-recovery/golden-post-recovery.json` (or current golden baseline) strictly after verifying every changed digit matches rendered visual Thai numerals.

## Acceptance Criteria

- Normal Latin/numeric fonts remain 100% ASCII `'0'–'9'`; sparse `< 3` digit subsets do not false-trigger.
- True Thai-numeral-in-ASCII fonts emit visual `'๐'–'๙'` in `decoded_text` with `raw_text` untouched and provenance recorded.
- All unit tests, `THAIPDFTOTEXT_RUN_CORPUS=1` corpus tests, `ruff check`, and `mypy` pass cleanly.

## Verification Commands

- `.venv/bin/pytest -q`
- `THAIPDFTOTEXT_RUN_CORPUS=1 .venv/bin/pytest tests/test_corpus.py`
- `.venv/bin/ruff check src tests && .venv/bin/mypy`

## Comments
