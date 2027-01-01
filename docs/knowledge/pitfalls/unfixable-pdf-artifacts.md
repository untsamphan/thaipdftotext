---
type: Technical Concept
title: Unfixable PDF Artifacts (Notice, No Auto-Fix)
description: Living catalog of verified upstream PDF defects and benign layout anomalies that thaipdftotext intentionally detects and warns on without auto-fixing.
tags: [pdf, diagnostics, warnings, pua, unrecoverable, mbu, watsom]
status: draft
generated: { by: agent/gemini-helium, at: "2026-12-31T22:13:00Z" }
sources:
  - id: thai-pua-glyphs
    resource: docs/knowledge/pitfalls/thai-pua-glyphs.md
    title: Legacy Thai PUA Glyphs
  - id: mbu-samples
    resource: samples/README.md
    title: Sample Badly Encoded Thai PDFs (MBU)
  - id: watsom-log
    resource: docs/knowledge/log.md
    title: Knowledge Base Change Log
---

# Unfixable PDF Artifacts (Notice, No Auto-Fix)

Some extraction warnings reflect **genuine upstream PDF defects or benign layout facts** that cannot be recovered reliably from the PDF's bytes, `ToUnicode` CMap, or embedded font outlines. Under our project guidelines, `thaipdftotext` **never silently strips, guesses, or hides** these characters — it preserves them, emits a per-page warning, and records them here so future audits do not re-investigate or "fix" them blindly.

## Recorded Entries

### 1. MBU `U+F71B` Zero-Advance Solid Rectangle (`AngsanaNew` `CID 0x0062` / `GID 98`)

- **Warning:** `unknown_private_use_characters` (`U+F71B`), plus `outline_diagnostics.tofu_box_count: 1`
- **Status:** Notice only — unrecoverable from font/bytes
- **Evidence:**
  - `ToUnicode` explicitly maps `<0062> <F71B>` (immediately past the documented Windows Thai PUA range `U+F700–U+F71A`).
  - Embedded `glyf[98]` is a zero-advance, full-height solid rectangle (`nc=1`, no letter contours):
    - `samples/02` (`AngsanaNew-Bold`): `hmtx=(0, -1229)`, `bbox=(-1229, 0, 0, 2458)`
    - `samples/03` (`AngsanaNew`): `hmtx=(0, -967)`, `bbox=(-967, -16, -8, 2417)`
  - Content stream emits `<0062>Tj` in the same `0`-advance + `T*` pattern used for combining marks (such as *phinthu* `<00b7>`).
- **Observed occurrences:**
  - `samples/02_unknown_pua_f71b_mbu68_p925.pdf`: `ภิกฺขเ\uf71bว` (after leading vowel `เ`)
  - `samples/03_unknown_pua_f71b_lexical_mbu09_p536.pdf`: `นายบา\uf71bน` (missing tone mark `้` in `นายบ้าน`)
  - `tripitaka_25.pdf`: p.43 `ประโ\uf71bยชน์`, p.114 `ปรโ\uf71bลก`, p.195 `ในโ\uf71bลก`, p.331 `ก็โ\uf71bดยสมัยนั้นแล` (all after leading vowel `โ`)
  - `tripitaka_68.pdf`: 1 occurrence
- **Why not auto-fixed:** The font draws an identical rectangle for both real missing combining marks (`นายบ้าน`) and stray/misordered keystrokes after leading vowels (`เ`/`โ`), and `U+F71B` is **not** short-tail `ฎ`.[^thai-pua-glyphs]
- **Downstream handling:** Preserve `U+F71B` visibly; handle only via checksum-bound span patches or lexical review downstream (e.g., `thaipitaka`).

### 2. `Bodhidharma.pdf` Page 55 — Blank Page After `/space` Double-Map Fix

- **Warning:** `blank_extracted_page`, `text_operations_without_extracted_text`
- **Status:** Benign / expected — not a regression
- **Evidence:**
  - Page 55 `/Resources` has only `['/ProcSet', '/Font']` (no `/XObject`, no images, no vector drawing ops).
  - Content stream emits `(\x01)` 7 times via `/R12`, where `0x01` is `/space` double-mapped to `'T'` by `ToUnicode[0x20]` before commit `3e52818`.
  - After `3e52818`, `raw='T\nT\nT\nT\nT\nT\nT'` → `decoded=' \n \n \n \n \n \n '`.
- **Why not auto-fixed:** The page is genuinely blank; emitting the warnings accurately reports a blank page with text operators.

### 3. MBU Tipitaka `intracluster_space_detected` (Literal Space Inside Combining Cluster)

- **Warning:** `intracluster_space_detected`
- **Status:** Notice only — preserve spacing for review
- **Observed occurrences:**
  - `samples/04_intracluster_space_mbu03_p89.pdf`, `samples/05_intracluster_space_mbu02_p364.pdf`[^mbu-samples]
  - `tripitaka_25.pdf` (1 page), `tripitaka_45.pdf` (5 pages)
  - Starter corpus (newly surfaced after recovering Nikhahit `ํ`): `02_paisan_visalo_sukwam.pdf` (89 pages, e.g., `สํ าเร็จ`, `ทํ า`, `ลํ าบาก`), `06_lp_kamkhian_tathata.pdf` (25 pages, plus `๒๕๕ ๗`)
- **Why not auto-fixed:** Literal `Tj 0x20` spaces emitted inside Sara Am / combining clusters originate in the source layout stream; silently deleting spaces risks merging distinct tokens without downstream verification.

### 4. `PSL-ThaiCommon` `U+00D8` (`Ø`) Short-Tail `ฏ` Abstention (`การปØิบัติ`)

- **Warning:** `outline_glyph_abstained` (`U+00D8`, `reason: low_prob`)
- **Status:** Notice only — intentionally abstained to prevent wrong auto-fix
- **Evidence:**
  - In `/BCCPMN+PSL-ThaiCommon`, `/CNOCJF+PSL-ThaiCommon`, `/DLHGCB+PSL-ThaiCommon`, and `/BFPMHP+PSL-ThaiCommon`, the outline model scores `max_sim: 0.9128`, `prob: 0.5356`, `margin: 0.344` with top-3 `ฎ` (`0.5356`), `ฏ` (`0.1916`), `ฦ` (`0.0293`).
  - Page text context is `'ก า ร ป Øิ บั ติ '` (`ปฏิบัติ`, **`ฏ` `U+0E0F`**), **not** `ฎ` (`U+0E0E`).
- **Observed occurrences:**
  - `05_lp_pramote_collection.pdf`: pp. 4, 5, 7, 23, 66, 124 (6 pages)
- **Why not auto-fixed:** Accepting top-1 without higher confidence or `ฏ`/`ฎ` disambiguation would silently corrupt `ปฏิบัติ` into `ปฎิบัติ`.
- **Downstream handling:** Keep abstained and preserve `U+00D8` with warning until a font/lexical-verified rule exists.

### 5. Scanned Thai with English-Only ASCII OCR & Raw Control-Byte Garbage (`ocr_garbage_suspected`)

- **Warnings:** `ocr_garbage_suspected`, `c0_control_character` for unexpected C0 controls
- **Status:** Notice only — unrecoverable from embedded text layer
- **Evidence:**
  - The heuristic flags pages with at least 10 non-whitespace characters, zero Thai characters, and at least 35% punctuation, symbols, or controls. It excludes dot leaders between Latin text and page numbers. Batch 2 book `14_buddhadasa_pahimmapan_gmail_20180124_1241.pdf` page 3 is a verified English table of contents that previously triggered the heuristic.
- **Observed occurrences:**
  - `07_buddhadasa_phasa_khon_phasa_tham.pdf`: 73 pages (3,490 garbled ASCII chars, `0.0%` Thai)
  - `pdf/lpteean/tamroy_1_text.pdf`: 28 pages (e.g., `'#®#®®®#®##\n188 974-86603-9-7\n,\n,\n,\n( ).-\n.'`)
  - `pdf/lpteean/tamroy_2_text.pdf`: 28 pages (e.g., `'&(& ((((^\n16 974-87903-9-8\n,00\n( ).'`)
  - `pdf/lpteean/06_นิพพาน.pdf`: 3 pages (raw control-byte stream `\x01\x02\x03\x04...`)
  - Other batch 2 books with `ocr_garbage_suspected` flags include `01_chah_gunjaerbhavanaluangpoocha.pdf`, `03_mahabua_forestmonks.pdf`, `06_mun_2625200000unse.pdf`, `15_buddhadasa_unset0000unse_g8f7.pdf`, and `16_buddhadasa_unset0000unse_v2r0.pdf`.
  - `09_pramote_lppramote96.pdf` preserves 35 `U+0018` characters across 27 pages. Each affected page has a `c0_control_character` warning with the code point and count.
- **Downstream handling** — Inspect flagged pages to establish the cause. Thai OCR or a digital-born copy can help where inspection confirms a scan with a garbled text layer.

### 7. Image-Only & Stylized Display Font Abstentions (Batch 2)

- **Warning:** `blank_extracted_page` + `blank_page_with_xobject` (image-only); `outline_glyph_abstained` (`DBStick-Normal`)
- **Status:** Notice only — unrecoverable without OCR / intentionally abstained on stylized display glyphs
- **Observed occurrences:**
  - `11_kamkhian_dhammayatralampataoreports.pdf`: 60/60 pages image-only (`0` extracted chars).
  - `12_kamkhian_shortcuttoenlightenment.pdf`: 177/177 pages image-only (`0` extracted chars).
  - `08_pramote_pm_book.pdf` has 11 display-font abstention entries across 6 pages. Seven belong to `/JKFPCL+DBStick-Normal` and four to `/JKAHJF+DBStick-Normal` (`max_sim: 0.737–0.903`, `low_prob` / `ood_low_sim`).
- **Why not auto-fixed:** Image-only pages have no text operators; stylized display outlines fall below confidence/similarity thresholds and are kept abstained rather than guessed.

### 6. Explicit Alternate Glyph Name Encoding Source Typo (`UPC-Merremia` `uni0E0E.alt1`)

- **Warning:** `used_font_without_to_unicode` (note: `unknown_private_use_characters` and `c1_control_character` are cleared by `truetype_post_uni_glyph_name`)
- **Status:** Notice only — recovered strictly from embedded font metadata
- **Evidence:**
  - In `03_ajahn_mun_muttothai.pdf` (`/TYAFWN+UPC-Merremia`), the embedded TrueType `(1, 0)` `cmap` subtable explicitly names `cp:125 → uni0E2C.alt1` (`ฬ`), `cp:127 → uni0E0F.alt1` (`ฏ`), `cp:128 → uni0E3A.alt1` (`ฺ`), and `cp:129 → uni0E0E.alt1` (`ฎ`).
  - Page 63 emits `สมฺมาทิ` + `cp:129` (`uni0E0E.alt1` `ฎ`) + `cp:128` (`uni0E3A.alt1` `ฺ`) + `ฐิ`, yielding `สมฺมาทิฎฺฐิ` instead of `สมฺมาทิฏฺฐิ`.
- **Why not auto-fixed:** The font's own `cmap` explicitly assigns `uni0E0E.alt1` (`ฎ`) to that glyph; changing it to `ฏ` would override verified font metadata based on spelling.
- **Downstream handling:** Preserve font-declared `ฎ` for downstream Pali/lexical review.

## Entry Template (Copy for New Issues)

```markdown
### N. <Short Title>

- **Warning:** `<warning_id>` (`<codepoint or detail>`)
- **Status:** Notice only — <unrecoverable | benign / expected | needs downstream review>
- **Evidence:** <ToUnicode, outline, content-stream, or resource inspection findings>
- **Observed occurrences:** <PDF name, page number, short repr context>
- **Why not auto-fixed:** <why deterministic recovery from PDF bytes/outlines is impossible or unsafe>
- **Downstream handling:** <preserve verbatim / checksum-bound patch / human review>
```

[^thai-pua-glyphs]: `docs/knowledge/pitfalls/thai-pua-glyphs.md`
[^mbu-samples]: `samples/README.md`
