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

1. **Extract (`extract.py`)** — Read content stream with `pypdf`, preserve `raw_text`, recursively collect font dictionaries and `ToUnicode` CMaps (including inside nested `/Form` XObjects with cycle protection), and emit anomaly warnings.
2. **Decode (`decode.py`)** — Translate only documented Windows/Mac Thai PUA glyphs (`PUA_TO_THAI`). Leave unknown PUA codes visible.
3. **Normalize (`normalize.py`)** — Always apply Thai Unicode normalization.

## Diagnostic Artifacts

By default, the CLI emits all per-page anomaly warnings to `stderr` while keeping exit code `0` (pass `-q` / `--quiet` to suppress warnings on `stderr`). Fatal errors (such as a missing input PDF) still print to `stderr` and exit `1`.

Passing `--diagnostics-dir` writes five deterministic files:

| File | Contents |
| --- | --- |
| `raw.txt` | Unmodified `pypdf` output separated by `\f`. |
| `decoded.txt` | Output after `PUA_TO_THAI` decoding only. |
| `pages.jsonl` | Per-page hashes, warnings, unknown PUA counts, `leaked_glyph_name_count`, `symbol_mapped_char_count`, intracluster space matches, and upward-jump suspects. |
| `fonts.json` | Deduplicated font inventory (including Form XObject fonts) with raw `ToUnicode` CMaps and parsed `bfchar`/`bfrange` summaries (including `fffd_source_codes`). |
| `summary.json` | Input PDF SHA-256, extractor version, page/font counts, aggregated warning totals, `leaked_glyph_name_count`, and `symbol_mapped_char_count`. |
