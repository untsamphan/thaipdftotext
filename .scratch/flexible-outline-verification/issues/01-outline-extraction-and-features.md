Status: ready-for-agent

# 01 — Outline Extraction & Calibrated Hybrid Feature Module

## Summary

Add `fonttools` as a core runtime dependency and build the reusable `thaipdftotext.outline` extraction and feature-engineering foundation (`Stage 0` tofu gate, `Stage 1` per-font calibration, and `557`-dim Vector-HOG + `16x16` blurred scanline raster features).

## Scope & Target Files

- **`pyproject.toml`**:
  - Add `"fonttools>=4.50"` under `[project].dependencies` (per locked Decision `1C`).
- **`src/thaipdftotext/ttf.py`**:
  - Extend `/CIDToGIDMap` support to decode binary stream-based CID-to-GID tables (in addition to omitted `/Identity` and indirect `/Identity`).
- **`src/thaipdftotext/outline/__init__.py`**:
  - Export public outline extraction, calibration, tofu detection, and feature APIs cleanly.
- **`src/thaipdftotext/outline/extract.py`**:
  - Implement `FlattenContoursPen` (quadratic TrueType + cubic CFF flattening into normalized contours, supporting composite `glyf` recursion automatically via `fontTools` pen replay).
  - Wrap `TTFont` loading defensively to pad truncated PDF-subset `hmtx` tables (preventing `TTLibError: not enough 'hmtx' table data` seen in `Bodhidharma.pdf`), read `(1, 0)` / `(3, 0)` CMaps alongside `getBestCmap()`, treat wrapped negative `hmtx` advances (`> 32767`) as zero-width, and read CFF `/FontFile3` `T2CharString.width` **after** `draw(pen)` (`_resolve_cff_glyph_width`).
  - Extract per-glyph contour records for `/Type0` (`/CIDFontType2`), `/TrueType`, and `/Type1` CFF fonts.
- **`src/thaipdftotext/outline/features.py`**:
  - Port pure-Python stdlib Stage 0 `is_tofu_box`, Stage 1 `estimate_font_slant`, `estimate_font_vertical_metrics` (with `y0 < 0.35` unlabeled fallback), `is_geom_combining`, exact even-odd `16x16` scanline rasterizer + blur, and `557`-dim calibrated Hybrid feature extractor (`extract_calibrated_hybrid`, invariant to CCW contour winding).
- **`tests/test_outline.py`**:
  - Unit tests using synthetic simple/composite TrueType fonts, truncated `hmtx` TTFs, synthetic CFF `/Type1` fonts (including non-zero-width combining marks and post-draw width reading), CCW-reversed `JS` contour winding invariance (`max diff < 1e-7`), and `is_tofu_box` positive/negative cases (`U+F71B` vs real `น`/`ป`/`ฮ`).

## Acceptance Criteria

- `.venv/bin/pytest`, `ruff check`, and `mypy` pass with zero errors or untyped definitions.
- Truncated `hmtx` TTFs and CFF fonts extract accurate contours and `adv_zero` flags without crashing.
- CCW contour reversal produces identical `557`-dim feature vectors (`max_abs_diff < 1e-7`).

## Verification Commands

- `.venv/bin/pytest -q tests/test_outline.py tests/test_core.py`
- `.venv/bin/ruff check src tests`
- `.venv/bin/mypy`

## Comments
