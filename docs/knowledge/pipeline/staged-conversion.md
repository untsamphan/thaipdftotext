---
type: Architecture
title: Staged Conversion Pipeline
description: Three-stage pipeline keeping raw extraction, PUA decoding, and Thai normalization strictly separate.
tags: [architecture, pipeline, pdf, thai]
status: draft
generated: { by: agent/gemini-helium, at: "2026-12-29T14:16:00Z" }
---

# Staged Conversion Pipeline

Keep each transformation stage isolated so any defect can be traced to its exact origin (font encoding vs. extractor vs. normalizer):

1. **Extract (`extract.py`, `cmap.py`, `ttf.py`)** — Read content stream with `pypdf`, preserve unmodified stock `pypdf` output in `raw_text`, recursively collect font dictionaries and `ToUnicode` CMaps (including inside nested `/Form` XObjects with cycle protection), and emit anomaly warnings. `cmap.py` handles `bfchar`/`bfrange` parsing with a bounded LRU cache (`CMAP_MAPS_CACHE_MAXSIZE = 256`); `ttf.py` provides stdlib `struct` TTF `glyf` slicing/outline inspection with bounded LRU caches (`TTF_CACHE_MAXSIZE = 4096`). A font-aware raw-byte decode seam (`FontContext`, `RawTextRun`, `RecoveryAction`, `RecoveryRule`) exposes raw source bytes, `/Encoding` `/Differences`, and `ToUnicode` CMaps without altering `raw_text`.
2. **Decode (`extract.py` + `recovery/` + `decode.py`)** — Run verified deterministic `DEFAULT_RECOVERY_RULES` (`leaked_glyph_name_differences`, `type1_fffd_differences`, `macthai_symbol_mapped_tounicode`, `type0_nikhahit_outline`, `type0_outline_cmap_recovery` — first match wins, tested for ordering/overlap). Whenever a page has at least one recovered run, `_extract_with_recovered_runs()` replays the page under `_PYPDF_TEXT_OPERANDS_LOCK` by wrapping `pypdf._text_extraction._text_extractor.get_text_operands` so **only** recovered operands are substituted (returning `(override_text, True, widths)` to preserve original font widths) while unrecovered runs and all layout/spacing stay on `pypdf`'s single layout engine. `decode.py` then translates only documented Windows/Mac Thai PUA glyphs (`PUA_TO_THAI`). Unknown PUA codes and unverified glyphs remain visible.
3. **Normalize (`normalize.py`)** — Always apply Thai Unicode normalization.

## Packaging & Reference Data

- Packaged reference tables (`src/thaipdftotext/nikhahit_fingerprints.json` and `src/thaipdftotext/type0_outline_map.json`) are loaded by `src/thaipdftotext/recovery/data.py` and declared under `[tool.setuptools.package-data]` in `pyproject.toml`.
- `tests/test_core.py` enforces that every `src/thaipdftotext/*.json` file is declared in `pyproject.toml` (and includes a wheel-build smoke test when `setuptools` is installed).
- `tests/test_corpus.py` provides an opt-in 13-book corpus regression check (`THAIPDFTOTEXT_RUN_CORPUS=1`) against `.scratch/watsom-encoding-recovery/golden-baseline.json` (raw hashes) and `golden-post-recovery.json` (decoded hashes, counts, and `recovery_provenance`; zero copyrighted text).

## Diagnostic Artifacts

By default, the CLI emits all per-page anomaly warnings to `stderr` while keeping exit code `0` (pass `-q` / `--quiet` to suppress warnings on `stderr`). Fatal errors (such as a missing input PDF) still print to `stderr` and exit `1`.

Passing `--diagnostics-dir` writes five deterministic files:

| File | Contents |
| --- | --- |
| `raw.txt` | Unmodified `pypdf` output separated by `\f`. |
| `decoded.txt` | Output after deterministic `DEFAULT_RECOVERY_RULES` and `PUA_TO_THAI` decoding only. |
| `pages.jsonl` | Per-page hashes, warnings, `recovery_provenance`, unknown PUA counts, `leaked_glyph_name_count`, `symbol_mapped_char_count`, intracluster space matches, and upward-jump suspects. |
| `fonts.json` | Deduplicated font inventory (including Form XObject fonts) with raw `ToUnicode` CMaps and parsed `bfchar`/`bfrange` summaries (including `fffd_source_codes`). |
| `summary.json` | Input PDF SHA-256, extractor version, page/font counts, aggregated warning totals, `recovery_provenance`, `leaked_glyph_name_count`, and `symbol_mapped_char_count`. |

## Related Concepts

- [Flexible Outline Verification](./outline-verification.md) - Planned Phase A/B `int8` outline verification pipeline, tofu-box gate, and font-consensus Thai-numeral conversion.
- [Fonts and ToUnicode CMaps](../pitfalls/cmap-and-fonts.md) - Empirical pitfalls in embedded TTF/CFF outlines, `ToUnicode` CMaps, and recovery replay.
