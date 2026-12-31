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
- **Confirmed recovery pitfalls (Ticket `01`):**
  - **`afii59728` / `afii59729` per-font swap (fixed via `/Widths`, `867dd5f`):** Different font subsets within `Bodhidharma.pdf` and `WatchAndKnow.pdf` assign `/afii59728;` and `/afii59729;` in **opposite** directions (verified across all 11 subsets: 6 in `Bodhidharma.pdf`, 5 in `WatchAndKnow.pdf`, each with one `0.0` width and one `332–476` width; e.g., `/R42` `/MHZYFC+TTE1398100t00` in `Bodhidharma.pdf` maps `afii59728;` to `w=358` `ะ` and `afii59729;` to `w=0` `ั`, causing `พระพุทธเจ้าทั้งหลาย` → `พรัพุทธเจ้าทะ้งหลาย`). `_resolve_leaked_glyph_name` now disambiguates both via the PDF `/Widths` advance width (`width == 0` → `U+0E31` `ั`, `width > 0` → `U+0E30` `ะ`, assuming valid font widths), falling back to the legacy default only when `/Widths` is absent.
  - **Dot-mangled tokens escape `LEAKED_GLYPH_NAME_RE`:** When a sparse `/ToUnicode` maps `'9'` → `'.'`, `pypdf` rewrites `/afii59723;` → `/afii5.723;` and `/f70b;` → `/f.0b;`. Because `LEAKED_GLYPH_NAME_RE` matches `[0-9()]+`, `WatchAndKnow.pdf` actually contained **84,061** trailing-semicolon tokens even though `leaked_glyph_name_count` reported only `9,590`.
  - **Do not augment `/ToUnicode` for `0x20`:** `pypdf` emits synthetic `TJ` kerning spaces by passing `" "` (`0x20`) through the active font's `/ToUnicode`. If `0x20` in the font's raw encoding represents a Thai vowel (e.g., `ึ` or `ู`), augmenting `/ToUnicode` turns every kerning space into that vowel. Decoding directly from raw content-stream bytes avoids this bug.
  - **Standalone `/space` double-mapping (fixed in `3e52818`):** When `/Encoding /Differences` maps a non-`0x20` byte to `/space` omitted from `ToUnicode` and `ToUnicode[0x20]` is non-space (e.g. `'T'` or `'5'` in `Bodhidharma.pdf`), `pypdf` double-maps `/space` into that visible character. `recover_leaked_glyph_names` now detects `space_doublemap` and recovers those runs to `' '` (`Bodhidharma.pdf` p.33 `'T'` `268 → 0`, `'5'` `2,902 → 2`; p.55 is genuinely blank — see [Unfixable PDF Artifacts](./unfixable-pdf-artifacts.md)).

## Symbol-Mapped `ToUnicode` Output (`symbol_mapped_text_suspected`)

- Fonts in `LuangTaHotline.pdf` and `MindfulnessHandbook.pdf` (such as `UPCCBold`, `DBWittayu-Normal`, `PSL-ThaiCommon`, and `UPCDBold`) **do** carry `/ToUnicode` CMaps, with `/Differences` containing Mac symbol glyph names (`/nbspace`, `/notequal`, `/approxequal`, `/lozenge`, `/pi`, `/integral`, `/radical`, `/summation`, `/apple`).
- Do **not** assume "MacThai mojibake" before verifying glyph names, CMaps, and corpus context; describe it accurately as symbol-mapped `ToUnicode` output until confirmed (as done in Ticket `04` below).
- Page-level detection counts non-whitespace characters in Latin-1 Supplement (`U+00A0`–`U+00FF`), Latin Extended (`U+0100`–`U+024F`), and symbol/math blocks (`U+2010`–`U+26FF`), excluding standard typographic punctuation (`‘’“”–—•…`), and emits `symbol_mapped_text_suspected` when all three hold:[^extract-py]
  - Non-whitespace characters ≥ 20
  - Thai Unicode ratio (`U+0E00`–`U+0E7F`) < 0.05 (5%)
  - Symbol/Latin-1 ratio ≥ 0.30 (30%)
- Corpus result: flagged `LuangTaHotline.pdf` (91/91 pages), `MindfulnessHandbook.pdf` (56/56 pages), and `Satipattan.pdf` (72/73 pages), with 0 false positives on the other 10 books.
- **Confirmed root cause (Ticket `04` audit across all 41 font objects):** All 38 `/Type1` fonts (CFF `/FontFile3`) are **MacRoman-reencoded MacThai subsets**:
  - Do **not** decode raw content-stream bytes directly as TIS-620/MacThai; subsetters assign arbitrary compact byte codes (including `0x02..0x1F`) per font.
  - Decode via each character's **`/ToUnicode` value (or `/Differences` MacRoman glyph name) → MacRoman byte → MacThai**:
    - `0xA1..0xFB` maps 1-to-1 to TIS-620/`cp874` (`U+0E01..U+0E5B`), including `/apple` (`U+F8FF`, `0xF0` → `๐`) and `/nbspace` (`U+00A0`, `0xCA` → `ส`).
    - `/mu` emits Greek `U+03BC` instead of `U+00B5`; alias it to MacRoman `0xB5` (`ต`).
    - Extended/positional MacThai slots `0x82` (`U+2026` `…`), `0x83..0x9F`, `0xDD` (`U+2013` `–`), and `0xFE` (`U+0E3A` `ฺ`) carry shifted tone marks, vowels, descless `ญ`/`ฐ`, *phinthu*, and typographic punctuation (confirmed by `fontTools` CFF `/FontFile3` outline inspection in Ticket `04`, including `0x82` on `Satipattan.pdf` p.72 as 3 baseline dots, `0x8D`/`0x8E` as `“`/`”`, and `0xDD` as en-dash `–`).
    - `/Omega` in these CMaps emits Greek capital Omega `U+03A9` (which encodes cleanly via `mac_roman` to `0xBD` → `ฝ`), **not** Ohm sign `U+2126`.
  - Non-MacThai fonts in the same books (`/Type3` `/circle` bullets emitting `U+25CB` `○` and `/WinAnsiEncoding` `UPCMNumeric`) must be left untouched; Ticket `05` scopes recovery strictly to the 38 verified `/Type1` `ToUnicode` CMap SHA-256 hashes. See [Flexible Outline Verification](../pipeline/outline-verification.md) for the planned Phase B generalization of `/Type1` MacThai verification via geometric-partitioned Hungarian assignment (`98.09%` Top-1) and font-consensus visual `๐–๙` digit conversion (`UPCMNumeric`, etc.) while keeping `raw_text` unmodified.

[^extract-py]: `src/thaipdftotext/extract.py`
[^watsom-spec]: `.scratch/watsom-encoding-diagnostics/spec.md`
