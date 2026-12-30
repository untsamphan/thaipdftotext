---
type: Technical Concept
title: Glyph-Name Leaks and Symbol-Mapped ToUnicode Output
description: Detection rules for leaked /afii and /f7xx glyph-name tokens and fonts whose ToUnicode CMaps map Thai glyphs to Latin/math symbols.
tags: [pdf, encoding, afii, glyph-names, to-unicode, diagnostics]
status: draft
generated: { by: agent/gemini-helium, at: "2026-12-30T16:20:00Z" }
sources:
  - id: extract-py
    resource: src/thaipdftotext/extract.py
    title: Extraction and encoding anomaly detectors
  - id: watsom-spec
    resource: .scratch/watsom-encoding-diagnostics/spec.md
    title: Watsom Encoding Diagnostics Spec and Golden Table
---

# Glyph-Name Leaks and Symbol-Mapped ToUnicode Output

Observed across the 13-PDF `watsomphanas.com/books/` corpus while preserving `raw_text` and `decoded_text` byte-identically.[^watsom-spec]

## Leaked Glyph-Name Tokens (`leaked_glyph_name`)

- Some PDFs leak PostScript/Adobe Glyph List tokens directly into extracted text (e.g., `/afii59707;/f710;` and digit-mangled variants such as `/afii59(82;/f)0a;`).
- Detect general token classes rather than hardcoded book strings: `/afii[0-9()]+;` and `/f[0-9a-fA-F()]{2,4};`.[^extract-py]
- Emit `leaked_glyph_name` when count ≥ 1 on a page and record `leaked_glyph_name_count` in page and summary diagnostics without stripping or guessing the underlying characters.
- Corpus result: flagged `Bodhidharma.pdf` (53/55 pages, 116,216 tokens) and `WatchAndKnow.pdf` (46/48 pages, 9,590 tokens), with 0 hits on the other 11 books.

## Symbol-Mapped `ToUnicode` Output (`symbol_mapped_text_suspected`)

- Fonts in `LuangTaHotline.pdf` and `MindfulnessHandbook.pdf` (such as `UPCCBold`, `DBWittayu-Normal`, `PSL-ThaiCommon`, and `UPCDBold`) **do** carry `/ToUnicode` CMaps, with `/Differences` containing Mac symbol glyph names (`/nbspace`, `/notequal`, `/approxequal`, `/lozenge`, `/pi`, `/integral`, `/radical`, `/summation`, `/apple`).
- Do **not** label this "MacThai mojibake" until glyph outlines and CMaps are verified; describe it accurately as symbol-mapped `ToUnicode` output.
- Page-level detection counts non-whitespace characters in Latin-1 Supplement (`U+00A0`–`U+00FF`), Latin Extended (`U+0100`–`U+024F`), and symbol/math blocks (`U+2010`–`U+26FF`), excluding standard typographic punctuation (`‘’“”–—•…`), and emits `symbol_mapped_text_suspected` when all three hold:[^extract-py]
  - Non-whitespace characters ≥ 20
  - Thai Unicode ratio (`U+0E00`–`U+0E7F`) < 0.05 (5%)
  - Symbol/Latin-1 ratio ≥ 0.30 (30%)
- Corpus result: flagged `LuangTaHotline.pdf` (91/91 pages), `MindfulnessHandbook.pdf` (56/56 pages), and `Satipattan.pdf` (72/73 pages), with 0 false positives on the other 10 books.

[^extract-py]: `src/thaipdftotext/extract.py`
[^watsom-spec]: `.scratch/watsom-encoding-diagnostics/spec.md`
