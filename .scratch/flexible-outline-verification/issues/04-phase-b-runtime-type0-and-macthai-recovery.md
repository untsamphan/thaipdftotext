Status: ready-for-agent
Blocked by: 02, 03

# 04 — Phase B: Runtime Gated `/Type0` & `/Type1` MacThai Outline Recovery

## Summary

Integrate confidence- and margin-gated Stage 0–4 outline verification into runtime `thaipdftotext.recovery` (`DEFAULT_RECOVERY_RULES`), generalizing `/Type1` MacThai verification and unseen `/Type0` Bucket C / `U+FFFD` / silent-mismap recovery while strictly preserving `raw_text`, `schema_version: 1`, `U+F71B` tofu boxes, and low-confidence abstained glyphs (emitting Top-3 diagnostic candidates).

## Scope & Target Files

- **`src/thaipdftotext/recovery/rules.py`** & **`src/thaipdftotext/recovery/data.py`**:
  - Keep deterministic fast-paths (`/Differences` `/uniXXXX`, verified SHA-256 maps) first at Stage 0.
  - Add confidence/margin-gated outline recovery rule(s) invoked when `/Type0` fonts have suspect/corrupted `/ToUnicode` or PUA/unmapped codes, or when `/Type1` CFF MacThai fonts fall outside legacy hardcoded CMap SHA-256 hashes (generalized via geometric-partitioned Hungarian verification).
  - Enforce Stage 0 `is_tofu_box` rejection (never guess/strip `U+F71B` or `.notdef`) and Stage 4 orthographic tie-breaking strictly on low-margin Top-3 ties after stripping intracluster spaces.
  - Enforce strict `(max_sim >= 0.76, prob, margin)` abstention gates so uncertain glyphs remain preserved in `decoded_text` and surface Top-3 diagnostic candidates in font diagnostics (`fonts.json` / `summary.json`) without breaking `schema_version: 1`.
- **`src/thaipdftotext/extract.py`**:
  - Route recovered outline overrides through the existing `pypdf` replay seam (`_extract_with_recovered_runs`) so layout, unrecovered runs, and `raw_text` stay untouched.
- **`tests/test_core.py`** & **`tests/test_corpus.py`**:
  - Add synthetic PDF runtime tests covering unseen `/Type0` Bucket C mismaps, unseen `/Type1` MacThai CFF subsets, tofu-box preservation, and Pali *phinthu* `ฺ` non-corruption.
  - Run full golden corpus regression suite (`THAIPDFTOTEXT_RUN_CORPUS=1`) to confirm zero regressions on all 13 Watsom books.

## Acceptance Criteria

- Unseen synthetic `/Type0` mismaps and unseen `/Type1` MacThai CFF fonts recover accurately via `extract_document()` / CLI while `raw_text` stays bit-for-bit identical to stock `pypdf`.
- `U+F71B` tofu boxes and low-confidence synthetic OOD glyphs are preserved (not silently guessed) with Top-3 diagnostic candidates recorded.
- `THAIPDFTOTEXT_RUN_CORPUS=1 .venv/bin/pytest tests/test_corpus.py` passes with zero regressions across all 13 Watsom books.

## Verification Commands

- `.venv/bin/pytest -q`
- `THAIPDFTOTEXT_RUN_CORPUS=1 .venv/bin/pytest tests/test_corpus.py`
- `.venv/bin/ruff check src tests && .venv/bin/mypy`

## Comments
