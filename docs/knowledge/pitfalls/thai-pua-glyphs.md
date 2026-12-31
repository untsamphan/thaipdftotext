---
type: Technical Concept
title: Legacy Thai PUA Glyphs
description: Windows and Mac Thai Private Use Area positional glyph mappings, the U+F70F Yo Ying bug, and the unrecoverable U+F71B rectangle trap.
tags: [thai, pdf, unicode, pua, fonts]
status: draft
generated: { by: agent/gemini-helium, at: "2026-12-29T14:16:00Z" }
sources:
  - id: tlwg-shaping
    resource: https://linux.thai.net/~thep/th-otf/shaping.html
    title: TLWG Windows and Mac Thai positional glyph mappings
  - id: f0nt-pua
    resource: https://forum.f0nt.com/index.php/topic,19655.0.html
    title: Thai font designer discussion of short-tail positional glyphs
  - id: thaipitaka-nyo-ying
    resource: ../thaipitaka/docs/knowledge/sources/mbu-nyo-ying-encoding.md
    title: MBU Nyo Ying Encoding and Upstream Text Loss (thaipitaka)
  - id: thaipitaka-f71b
    resource: ../thaipitaka/docs/knowledge/sources/mbu-pdf-recoveries.md
    title: MBU PDF F71B Occurrence Recoveries (thaipitaka)
---

# Legacy Thai PUA Glyphs

Legacy Thai PDF fonts (such as Angsana New) encode shifted or descender-less glyphs in the Unicode Private Use Area (PUA) instead of standard Thai code points.

## Documented Ranges

Use the TLWG positional glyph mappings implemented in `src/thaipdftotext/decode.py`:[^tlwg-shaping]

- **Windows range**: `U+F700`–`U+F71A`
  - `U+F700` → `ฐ` (`U+0E10`, descender-less Tho Than)
  - `U+F70F` → `ญ` (`U+0E0D`, descender-less Yo Ying)
  - `U+F701`–`U+F70E`, `U+F710`–`U+F71A` → positional upper/lower vowels, tones, Thanthakhat, Nikhahit, Maitaikhu, Phinthu
- **Mac range**: `U+F884`–`U+F89E`
  - `U+F89A` → `ญ` (`U+0E0D`)
  - `U+F89E` → `ฐ` (`U+0E10`)

## Rules Learned from Real Thai PDFs

- **Never delete unknown PUA characters.** Preserve them visibly and report their counts in diagnostics. In `thaipitaka`, an earlier normalizer mis-mapped `U+F70F` to `ู` (`U+0E39`), causing orthographic cleanup to delete both `ญ` characters in `อภิ<U+F70F>ฺเ<U+F70F>ยฺย`.[^thaipitaka-nyo-ying]
- **Never apply web PUA conventions without checking the embedded font.** Community discussions assign `U+F71B` to short-tail `ฎ` and `U+F71C` to short-tail `ฏ`.[^f0nt-pua] However, in MBU PDFs, `U+F71B` (`CID0062` / `GID98`) draws a filled rectangle with zero advance width — not a recoverable Thai letter.[^thaipitaka-f71b]
- **Do not add global maps for unrecoverable font glyphs.** Global replacement of `U+F71B → ฎ` corrupts normal words (`ไฎม่`, `ประโฎยชน์`); preserve such code points visibly for downstream review instead. The deterministic `is_tofu_box` geometric gate in [Flexible Outline Verification](../pipeline/outline-verification.md) catches `4/4` `U+F71B` boxes and `19/19` `.notdef` rectangles with `0/2,813` false positives. Track confirmed occurrences in [Unfixable PDF Artifacts](./unfixable-pdf-artifacts.md).

[^tlwg-shaping]: https://linux.thai.net/~thep/th-otf/shaping.html
[^f0nt-pua]: https://forum.f0nt.com/index.php/topic,19655.0.html
[^thaipitaka-nyo-ying]: MBU Nyo Ying Encoding and Upstream Text Loss (`thaipitaka`)
[^thaipitaka-f71b]: MBU PDF F71B Occurrence Recoveries (`thaipitaka`)
