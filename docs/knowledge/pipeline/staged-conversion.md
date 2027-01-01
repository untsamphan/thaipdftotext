---
type: Architecture
title: Staged Conversion Pipeline
description: Three-stage pipeline keeping raw extraction, PUA decoding, and Thai normalization strictly separate.
tags: [architecture, pipeline, pdf, thai]
status: draft
generated: { by: agent/gemini-helium, at: "2026-12-31T13:48:00Z" }
---

# Staged Conversion Pipeline

Keep each transformation stage isolated so any defect can be traced to its exact origin (font encoding vs. extractor vs. normalizer):

1. **Extract (`extract.py`, `cmap.py`, `ttf.py`)** — Read content stream with `pypdf`, preserve unmodified stock `pypdf` output in `raw_text`, recursively collect font dictionaries and `ToUnicode` CMaps (including inside nested `/Form` XObjects with cycle protection), and emit anomaly warnings. `cmap.py` handles `bfchar`/`bfrange` parsing with a bounded LRU cache (`CMAP_MAPS_CACHE_MAXSIZE = 256`); `ttf.py` provides stdlib `struct` TTF `glyf` slicing/outline inspection and `/CIDToGIDMap` decoding (omitted/indirect `/Identity` and binary streams) with bounded LRU caches (`TTF_CACHE_MAXSIZE = 4096`). A font-aware raw-byte decode seam (`FontContext`, `RawTextRun`, `RecoveryAction`, `RecoveryRule`) exposes raw source bytes, `/Encoding` `/Differences`, and `ToUnicode` CMaps without altering `raw_text`.
2. **Decode (`extract.py` + `recovery/` + `outline/` + `decode.py`)** — Run `DEFAULT_RECOVERY_RULES` in deterministic-first order (`leaked_glyph_name_differences`, `type1_fffd_differences`, `macthai_symbol_mapped_tounicode`, `type0_nikhahit_outline`, `type0_outline_cmap_recovery`, `type1_macthai_outline_verification`, `type0_outline_model_recovery`, `thai_numeral_in_ascii_converted` — first match wins, tested for ordering/overlap). In default runtime mode (`force_verify=False`), `type0_outline_model_recovery` only updates suspect tokens (`None`, `U+FFFD`, unmapped PUA, leaked multi-char Thai syllables, or `ำ`→`า`/`ํ` mismaps) and never overwrites a valid single Thai char with a non-Thai char; `thai_numeral_in_ascii_converted` triggers only under font-level consensus (`>= 3` ASCII digit glyphs `'0'–'9'`, `>= 80%` classified as `๐–๙` at `prob >= 0.55`, `max_sim >= 0.76`). Whenever a page has at least one recovered run, `_extract_with_recovered_runs()` replays the page under `_PYPDF_TEXT_OPERANDS_LOCK` by wrapping `pypdf._text_extraction._text_extractor.get_text_operands` so **only** recovered operands are substituted (returning `(override_text, True, widths)` to preserve original font widths) while unrecovered runs and all layout/spacing stay on `pypdf`'s single layout engine. `decode.py` then translates only documented Windows/Mac Thai PUA glyphs (`PUA_TO_THAI`). Unknown PUA codes, tofu boxes (`U+F71B`), and abstained/unverified glyphs remain visible (with Top-3 outline diagnostic candidates).
3. **Normalize (`normalize.py`)** — Always apply Thai Unicode normalization.

For a Type 0 glyph declared as a space, the outline rule can look ahead to Sara Aa, optionally preceded by a tone mark. The lookahead stays within one `TJ` array and crosses only small kerning adjustments. Recovery requires the Nikhahit outline candidate to pass the existing confidence gate. The extractor substitutes the affected operand during replay.

## Packaging & Reference Data

- Packaged reference tables (`src/thaipdftotext/nikhahit_fingerprints.json`, `src/thaipdftotext/type0_outline_map.json`) and packaged outline model files (`src/thaipdftotext/outline/model_tier12_k3_int8.bin`, `src/thaipdftotext/outline/MODEL_CARD.md`) are loaded by `src/thaipdftotext/recovery/data.py` and `src/thaipdftotext/outline/model.py` and declared under `[tool.setuptools.package-data]` in `pyproject.toml`. Runtime dependencies are `pypdf` and `fonttools` (zero ML runtime dependencies).
- `tests/test_core.py` enforces that every `src/thaipdftotext/*.json` file is declared in `pyproject.toml` (and includes a wheel-build smoke test when `setuptools` is installed).
- `tests/test_corpus.py` provides an opt-in 13-book corpus regression check (`THAIPDFTOTEXT_RUN_CORPUS=1`) against `.scratch/watsom-encoding-recovery/golden-baseline.json` (raw hashes) and `golden-post-recovery.json` (decoded hashes, counts, and `recovery_provenance`; zero copyrighted text).

## Diagnostic Artifacts

By default, the CLI emits all per-page anomaly warnings to `stderr` while keeping exit code `0` (pass `-q` / `--quiet` to suppress warnings on `stderr`). Fatal errors (such as a missing input PDF) still print to `stderr` and exit `1`.

Passing `--diagnostics-dir` writes five deterministic files:

| File | Contents |
| --- | --- |
| `raw.txt` | Unmodified `pypdf` output separated by `\f`. |
| `decoded.txt` | Output after deterministic `DEFAULT_RECOVERY_RULES` and `PUA_TO_THAI` decoding only. |
| `pages.jsonl` | Per-page hashes, warnings, `recovery_provenance`, code point counts for unknown PUA, unexpected C0 and C1 controls, and reserved Thai characters, plus glyph-name leaks, symbol-mapped characters, intracluster spaces, and upward jumps. |
| `fonts.json` | Deduplicated font inventory (including Form XObject fonts) with raw `ToUnicode` CMaps and parsed `bfchar`/`bfrange` summaries (including `fffd_source_codes`). |
| `summary.json` | Input PDF SHA-256, extractor version, page/font counts, aggregated warning totals, `recovery_provenance`, `leaked_glyph_name_count`, and `symbol_mapped_char_count`. |

## Related Concepts

- [Flexible Outline Verification](./outline-verification.md) - Implemented Phase A/B `int8` outline verification pipeline, tofu-box gate, and font-consensus Thai-numeral conversion.
- [Fonts and ToUnicode CMaps](../pitfalls/cmap-and-fonts.md) - Empirical pitfalls in embedded TTF/CFF outlines, `ToUnicode` CMaps, and recovery replay.
