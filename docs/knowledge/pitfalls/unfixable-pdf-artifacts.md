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
- **Why not auto-fixed:** Literal `Tj 0x20` spaces emitted inside Sara Am / combining clusters originate in the source layout stream; silently deleting spaces risks merging distinct tokens without downstream verification.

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
