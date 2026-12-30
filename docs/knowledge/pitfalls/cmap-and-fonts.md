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
- **Collect fonts recursively inside `/Form` XObjects.** Some PDFs (e.g., `Satipattan.pdf`, which jumped from `0` to `24` fonts) place fonts only inside nested Form XObject `/Resources`. Guard recursion with per-page visited `IndirectObject` references `(idnum, generation)`.
- **Inventory explicit `U+FFFD` destinations in `ToUnicode` CMaps.** `parse_cmap_source_ranges` records `fffd_source_codes` across `bfchar`, `bfrange` array form, and `bfrange` range form—including multi-code-unit UTF-16BE destinations such as `<0E01FFFD>`—so broken fonts can be audited without manually scanning raw CMaps.
- **`/Type1` `U+FFFD` codes may still be recoverable via `/Encoding` `/Differences`.** All 11 `ChulabhornLikitText-*` subsets (32/95 codes) in `Book_Dhama in1hand_web.pdf` map codes to `<FFFD>` in `/ToUnicode` while `/Encoding` `/Differences` explicitly gives `/uniXXXX`, variant-suffixed (`/uni0E48.small`, `/uni0E4A.narrow`), and ligature (`/uni0E4D0E48`, `/uni0E4D0E49`) glyph names. Recover only from explicit Unicode glyph names; leave non-Unicode or unmapped entries as `U+FFFD`.
- **Mixed `/Type1` + `/Type0` pages require 2-byte CMap decoding in the fallback path.** In `Book_Dhama in1hand_web.pdf`, 220 of 221 pages containing `ChulabhornLikitText-*` `U+FFFD` codes also contain `/Type0` 2-byte CID fonts. Any page-level `recovered_parts` reconstruction must decode 2-byte `/Type0` CMaps (not only 1-byte CMaps) for unrecovered runs on the same page.
- **Note on `TJ` spacing vs. `pypdf` `extract_text`.** Rebuilding `decoded_text` from `recovered_parts` uses a fixed `TJ` displacement threshold (`>= 190.0`) rather than `pypdf`'s `space_width` heuristic; on `Book_Dhama in1hand_web.pdf` this drops `intracluster_space_detected` warnings from `113` to `35` (mostly running-header `'ํ า'` gaps) and can occasionally insert a newline on `Tm`/`Td` baseline shifts within a run.
- **Hash raw embedded `glyf` table slices, not `fontTools` re-compiled glyph bytes.** `fontTools`'s `glyph.compile(glyf)` re-encodes TrueType point flags (repeat/short-vector compression), so its SHA-256 differs from the raw slice extracted via `loca` offsets in a stdlib runtime parser. Always fingerprint the exact bytes stored in `glyf` between `loca[gid]` and `loca[gid + 1]`.
- **Outline-identical `/Type0` *nikhahit* glyphs can still sit inside corrupted subsets.** In `book_Saitrong_Luangta_web.pdf`, `DBMahaChaiX` `0x0056` and `JSJindara-*` `0x00CD` share byte-identical `glyf` outlines with the clean *nikhahit* subsets in `Book_KaeFaoDoo_Web.pdf` and `KarnRooTham.pdf`, yet neighboring non-`FFFD` characters in the same runs are already mis-mapped (e.g., `คำำถำม`, `ทำาไม`). Gate *nikhahit* recovery on both verified geometric/hash outline fingerprints and an explicit exclusion list of known Bucket C `/ToUnicode` CMap SHA-256s.
- **First-use syllable leakage in `/Type0` subsets corrupts single-codepoint CIDs, not just multi-codepoint entries.** Stripping `val[0]` from `thai_multi` `/ToUnicode` entries alone hides the symptom while leaving wrong single-codepoint vowels and tone marks (e.g., `DBGillSiamX-Light` `003C`=`ี` mapped to `่`, `DBMahaChaiX`/`DBKingKaan-Bold` `003E`=`า` mapped to `ำ`, `CordiaNew`/`DBThaiTextX` below-base `ู` mapped to `้`). Always recover affected subsets via exact raw-`glyf` SHA-256 lookup scoped to affected `/ToUnicode` CMap SHA-256s.
- **Low *mai tho* (`U+0E49`) can pass naive *nikhahit* (`U+0E4D`) bbox checks, and *thanthakhat* (`U+0E4C`) can look like *mai tho* without contour inspection.** In `book_Saitrong_Luangta_web.pdf`, `XUMBVN+DBThaiTextX` `00F8` (`nc=2`, nested ring, `aspect=1.45`) is a low *mai tho* (`U+0E49`, `"ผู้ใฝ่ธรรม"`), not *nikhahit*. Likewise, `DBThaiTextX-Bold`/`-Light` `00B4` and `CordiaNew` `012B` are *thanthakhat* (`U+0E4C`, `"ลิขสิทธิ์"`, `"บริสุทธิ์"`), not *mai tho*. Always verify ambiguous outlines directly from rendered contours and prose context rather than bbox heuristics alone.
- **Systematic cross-subset mis-mapping hides from conflict voting.** When all subsets of a font family in a corpus share the same broken mapping (e.g., all 4 `DBKingKaan-Bold` subsets in `book_Saitrong_Luangta_web.pdf` map `003E`=`า` to `ำ`), cross-subset majority voting cannot detect the error. Combine cross-subset conflict checks with spot-check prose inspection and below-base/advance-width sanity checks.

- **`/Type1` non-`FFFD` first-use syllable leaks (Ticket `10`/`11`)**: The same subsetter defect affects `/Type1` `ChulabhornLikitText-*` fonts in `Book_Dhama in1hand_web.pdf` (`10/12` subsets, `73` non-`FFFD` disagreeing byte codes: `55` `multi_tu_single_diff`, `14` `single_tu_single_diff_disagree`, `4` legitimate `/uni0E4D0E48`/`/uni0E4D0E49` ligatures collapsed to `ำ`). Unlike stripped `/Type0` fonts, `/Type1` `/Encoding` `/Differences` `/uniXXXX(.variant)` names are 100% deterministic; prefer them over `ToUnicode` whenever `tu_val != resolved` (not just on `U+FFFD`), clearing all `8` doubled-mark patterns to `0` while keeping `raw_text` untouched.

[^thaipitaka-pdf-audit]: MBU PDF Extraction and Database Comparison (`thaipitaka`)
