---
type: Technical Concept
title: Fonts and ToUnicode CMaps
description: Inspect ToUnicode bfchar/bfrange tables and embedded font outlines separately from extracted text.
tags: [pdf, fonts, cmap, to-unicode, identity-h]
status: draft
generated: { by: agent/gemini-helium, at: "2026-12-29T14:16:00Z" }
sources:
  - id: thaipitaka-pdf-audit
    resource: ../thaipitaka/docs/knowledge/sources/mbu-pdf-audit.md
    title: MBU PDF Extraction and Database Comparison (thaipitaka)
---

# Fonts and ToUnicode CMaps

## Rules

- **Audit `ToUnicode` CMap coverage independently of text extraction.** Parse explicit `bfchar` and `bfrange` blocks to confirm source codes have mappings, and flag `usecmap` (unresolved inherited CMaps) and missing ranges.[^thaipitaka-pdf-audit]
- **Mapping presence does not prove mapping correctness.** A font can explicitly map every used CID and still map a code point to the wrong Unicode value or a rectangle glyph.
- **Inspect embedded font outlines (CID → Unicode → GID)** whenever a character renders oddly or appears in the PUA. Compare it against standard glyphs in the same font before proposing a global rule.
- **Allow standard ASCII exceptions.** Single-byte `/Type1` or `/TrueType` fonts with `/WinAnsiEncoding` or `/StandardEncoding` can decode plain ASCII without a `/ToUnicode` stream. Flag all other unmapped fonts for review.
- **Deduplicate font inventories by content hash**, including the raw `ToUnicode` CMap bytes, so identical font subsets across hundreds of pages are stored once.

[^thaipitaka-pdf-audit]: MBU PDF Extraction and Database Comparison (`thaipitaka`)
