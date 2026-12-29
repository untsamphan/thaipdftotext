---
type: Architecture
title: Staged Conversion Pipeline
description: Four-stage pipeline keeping raw extraction, PUA decoding, span patches, and Thai normalization strictly separate.
tags: [architecture, pipeline, pdf, thai]
status: draft
generated: { by: agent/gemini-helium, at: "2026-12-29T14:16:00Z" }
---

# Staged Conversion Pipeline

Keep each transformation stage isolated so any defect can be traced to its exact origin (font encoding vs. extractor vs. normalizer):

1. **Extract (`extract.py`)** — Read content stream with `pypdf`, preserve `raw_text`, collect font dictionaries and `ToUnicode` CMaps, and emit anomaly warnings.
2. **Decode (`decode.py`)** — Translate only documented Windows/Mac Thai PUA glyphs (`PUA_TO_THAI`). Leave unknown PUA codes visible.
3. **Patch (`patches.py`, optional)** — Apply [checksum-bound span overrides](./checksum-bound-patches.md) for unrecoverable glyphs.
4. **Normalize (`normalize.py`, optional)** — Apply Thai Unicode normalization (`--normalize`).

## Diagnostic Artifacts

Passing `--diagnostics-dir` writes five deterministic files:

| File | Contents |
| --- | --- |
| `raw.txt` | Unmodified `pypdf` output separated by `\f`. |
| `decoded.txt` | Output after `PUA_TO_THAI` decoding only. |
| `pages.jsonl` | Per-page hashes, warnings, unknown PUA counts, intracluster space matches, and upward-jump suspects. |
| `fonts.json` | Deduplicated font inventory with raw `ToUnicode` CMaps and parsed `bfchar`/`bfrange` summaries. |
| `summary.json` | Input PDF SHA-256, extractor version, page/font counts, and aggregated warning totals. |
