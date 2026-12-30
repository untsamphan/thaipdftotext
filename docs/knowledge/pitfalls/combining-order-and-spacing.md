---
type: Technical Concept
title: Combining Order, Spacing and Superscripts
description: Why standard Unicode NFC/NFD fails on Thai PDFs, how spaces break combining clusters, and how to flag superscript jumps.
tags: [thai, unicode, normalization, whitespace, layout]
status: draft
generated: { by: agent/gemini-helium, at: "2026-12-29T14:16:00Z" }
sources:
  - id: thaipitaka-normalize
    resource: ../thaipitaka/docs/knowledge/computations/normalize-thai-text.md
    title: Normalize Thai & Pāli Canonical Text (thaipitaka)
  - id: thaipitaka-spacing
    resource: ../thaipitaka/docs/knowledge/sources/mbu-pdf-spacing-repairs.md
    title: MBU PDF Combining-Sequence Spacing Repairs (thaipitaka)
  - id: thaipitaka-pdf-audit
    resource: ../thaipitaka/docs/knowledge/sources/mbu-pdf-audit.md
    title: MBU PDF Extraction and Database Comparison (thaipitaka)
---

# Combining Order, Spacing and Superscripts

## Why Standard Unicode NFC/NFD Fails on Thai

Apply explicit Thai normalization (`src/thaipdftotext/normalize.py`) after decoding PUA glyphs:[^thaipitaka-normalize]

- **Decomposed Sara Am**: Convert `ํ` (`U+0E4D`) + `า` (`U+0E32`) to `ำ` (`U+0E33`), and reorder tone marks (`นํ้า` → `น้ำ`).
- **Double Sara E**: Merge `เ` + `เ` into `แ` (`U+0E41`).
- **Misordered tone marks**: Move tone marks after upper/lower vowels (`ก่ิ` → `กิ่`).
- **Illegal marks on leading/following vowels**: Strip stray marks attached to `เ แ โ ใ ไ` or tone marks attached to `ะ า ๅ` (after Sara Am normalization).
- **Preserve authentic diacritics**: Do not strip Phinthu (`ฺ`), Nikhahit (`ํ`), or Yamakkan (`๎`).

## Intracluster Spaces

Some Thai PDFs contain a literal space operand (`Tj` byte `0x20`) or extractor-inferred whitespace inside a combining sequence — for example, `ํ  ้า` instead of `ํ้า`.[^thaipitaka-spacing]

- Detect and warn about `\u0e4d[ \t]+[\u0e48-\u0e4b]?\u0e32` during extraction.
- Do **not** apply blind global whitespace removal. Record exact spans if repaired.

## Upward Text-Position Jumps

When consecutive text runs jump upward (`current.tm[5] - prev.tm[5] > max(font_size) * 1.5`), flag `content_stream_upward_jump` as a review trigger. In audited Thai PDFs, these jumps were typically superscripts or footnote callouts rather than broken reading order.[^thaipitaka-pdf-audit] Never reorder text automatically based only on this threshold.

## Mid-Word Newlines Before Raised Thai Combining Marks (Ticket `12`, superseded by `a5fede5`)

PDF writers that place font scaling inside `Tm`/`cm` (`Tf` size `1.0`) emit small vertical `Td`/`TD`/`Tm` nudges to raise Thai combining marks (`่`, `้`, `ิ`, `ึ`, `ั`, especially stacked above `ู`/`ื` as in `รู้`, `คู่มือ`, `เรื่อยๆ`, `ตื่น`). Unscaled text-space thresholds (`|dy| > 0.5` / `1.0`) turn those nudges into mid-word `\n` splits (`ให้รู\n้สึก`).

- **Historical approach (Ticket `12`, removed in `a5fede5`):** A custom `recovered_parts` line-break heuristic measured `|dy_page| > 0.35 * effective_font_size` and deferred breaks with `pending_break` before Thai combining marks.
- **Current approach (`a5fede5`):** `decoded_text` no longer uses a separate layout pipeline. `_extract_with_recovered_runs()` replays recovered pages through `pypdf`'s own layout engine, substituting only recovered operands (so spacing and line breaks match stock `pypdf` identically for unrecovered runs).
- **Remaining corpus artifacts:** `LuangTaHotline.pdf` (76) and `Satipattan.pdf` (47) still exhibit mid-word `\n<combining-mark>` breaks that originate directly in stock `pypdf` `raw_text` itself. Do not silently mix spacing/layout rewrites into encoding-recovery rules.

[^thaipitaka-normalize]: Normalize Thai & Pāli Canonical Text (`thaipitaka`)
[^thaipitaka-spacing]: MBU PDF Combining-Sequence Spacing Repairs (`thaipitaka`)
[^thaipitaka-pdf-audit]: MBU PDF Extraction and Database Comparison (`thaipitaka`)
