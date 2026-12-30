Status: ready-for-agent

# Spec: Encoding Recovery & Verification for Watsom 10-PDF Corpus

## Problem Statement

After adding encoding anomaly detectors and recursive `/Form` XObject font collection, diagnostics across the 13-book `watsomphanas.com/books/` corpus isolate **10 books** into three distinct unreadable or partially corrupted text classes (the remaining 3 books are clean Thai, clean English, and an image-only PDF):

1. **Leaked glyph names (2 books)** — `Bodhidharma.pdf` (53/55 pages, 116,216 tokens, 147 unique) and `WatchAndKnow.pdf` (46/48 pages, 9,590 tokens, 80 unique) emit PostScript/Adobe Glyph List (AGL) tokens such as `/afii...;` and `/f7xx;` (including digit-mangled variants like `/afii59(82;`, `/afii59)30;`, and `/afii5.723;`) instead of readable Thai. Forensic audit (`06`) proved this comes from `/TrueType` fonts **with sparse `/ToUnicode` CMaps**, trailing semicolons in `/Encoding` `/Differences`, and `pypdf` double-substituting ASCII digits inside leaked glyph-name strings—**not** from the fonts lacking `ToUnicode`.
2. **Symbol-mapped `ToUnicode` text (3 books)** — `LuangTaHotline.pdf` (91/91 pages, 10 fonts, 0 missing `ToUnicode`), `MindfulnessHandbook.pdf` (56/56 pages, 7 fonts, 1 missing `ToUnicode`), and `Satipattan.pdf` (72/73 pages, 24 fonts collected inside `/Form` XObjects, 0 missing `ToUnicode`) emit Latin-1, Latin Extended, and math/symbol characters instead of Thai Unicode. Their fonts carry `ToUnicode` CMaps with Mac symbol glyph names (such as `/nbspace`, `/notequal`, `/approxequal`, `/lozenge`, `/pi`, `/integral`, `/radical`, `/summation`, `/apple`).
3. **Broken `ToUnicode` emitting `U+FFFD` (5 books)** — `Book_Dhama in1hand_web.pdf` (14 fonts / 38 codes across 223 pages), `book_Saitrong_Luangta_web.pdf` (20 fonts / 34 codes across 319 pages), `Book_KaeFaoDoo_Web.pdf` (9 fonts / 9 codes across 180 pages), `KarnRooTham.pdf` (7 fonts / 8 codes across 175 pages), and `mindfulness-the-secret-to-introspection.pdf` (6 fonts / 6 codes across 144 pages). Total scope narrowed by `fffd_source_codes`: **56 fonts / 95 source codes**. Forensic audit (`05`) split these into three distinct buckets:
   - **11 `/Type1` `ChulabhornLikitText-*` fonts / 32 codes** (`Book_Dhama in1hand_web.pdf`): `/Encoding` `/Differences` explicitly lists exact Unicode glyph names (`/uniXXXX`, variants, ligatures)—**100% deterministically recoverable**.
   - **Outline-verifiable `/Type0` *nikhahit* subsets** (`DB*` `0x0056`/`0x006C`/`0x00B5`, `JSJindara-*` `0x00CD` in clean surrounding runs): embedded TTF subsets have stripped `cmap` and `post` tables, leaving only `glyf` outlines (all small-ring above-base `nc=2` marks corresponding to `U+0E4D` *nikhahit*).
   - **Corrupted non-`FFFD` subsets** (`DBGillSiamX-Light` in `Book_Dhama in1hand_web.pdf` and `CordiaNew*`, `DBThaiTextX*` `00B0`/`00B1`/`00B4`/`00F7`/`00F8`, `JSJindara-*` `007B`/`007D`/`007E`/`00B4`/`00C8`/`00C9` in `book_Saitrong_Luangta_web.pdf`): neighboring non-`FFFD` characters are already mis-mapped (e.g., `ที่่`, `ผู้้`, `คำำถำม`, `นื้้อในื`), so overriding `U+FFFD` alone cannot produce clean text.

Users need an evidence-backed, non-destructive recovery pipeline that turns deterministically recoverable text in these 10 books into readable Thai Unicode—while strictly preserving `raw_text`, never guessing unverified glyphs, and clearly marking anything that remains unrecoverable without OCR or human review.

## Solution

Deliver a phased, evidence-gated remediation workflow for all three failure classes:

1. **Forensic audit before mapping**: Inspect raw content streams, font `/Differences`, `ToUnicode` CMaps, and embedded font outlines for each failure class so every proposed mapping rule is proven deterministic from font data rather than guessed from surrounding prose.
2. **Scoped, opt-in/verified font-aware recovery in extraction**: Where a class is proven deterministically recoverable (e.g., exact AGL/hex glyph-name decoding, verified symbol-mapped font encoding reversal, or verified font-specific `U+FFFD` glyph override), apply it transparently during extraction **without modifying `raw.txt`**, and record exact provenance in diagnostics so auditors can distinguish raw extractor output from recovered output.
3. **Explicit unrecoverable classification**: For any font or glyph whose embedded outline or encoding cannot be verified deterministically, preserve the original character/token visibly and document it as requiring manual mapping or OCR rather than guessing.
4. **Corpus regression verification**: Verify all 10 affected books plus the 3 control books (`DailyPrayer.pdf`, `manualOfSelfAwareness.pdf`, `Book_Vimutidham.pdf`) against a local golden acceptance table while keeping CI tests based strictly on committed synthetic PDFs.

## User Stories

### Class 1: Leaked Glyph Names (`Bodhidharma.pdf`, `WatchAndKnow.pdf`)
1. As a corpus auditor, I want to know which exact fonts (by `BaseFont`, `Subtype`, `Encoding`, and `has_to_unicode`) emit `/afii...;` and `/f7xx;` tokens in `Bodhidharma.pdf` and `WatchAndKnow.pdf`, so that I can target the real root cause.
2. As a corpus auditor, I want to inspect raw content-stream bytes alongside extracted text for representative affected runs (including digit-mangled tokens like `/afii59(82;` and `/f)0a;`), so that I understand why the extractor emits malformed glyph names.
3. As a reader, I want leaked `/afii...;` and `/f7xx;` tokens decoded back to Thai Unicode when their source font encoding and glyph names map deterministically, so that `Bodhidharma.pdf` and `WatchAndKnow.pdf` become readable.
4. As a tool maintainer, I want any unmappable or ambiguous glyph-name token preserved verbatim and still counted under `leaked_glyph_name`, so that no text is silently lost or hallucinated.
5. As a tool maintainer, I want `raw.txt` to continue containing the unmodified extractor output even when glyph-name recovery succeeds, so that forensic evidence stays intact.

### Class 2: Symbol-Mapped `ToUnicode` Text (`LuangTaHotline.pdf`, `MindfulnessHandbook.pdf`, `Satipattan.pdf`)
6. As a corpus auditor, I want a font-level inventory across all 3 books (including the 24 `/Form` XObject fonts in `Satipattan.pdf`) comparing each font's `ToUnicode` CMap, `/Encoding`/`/Differences`, and embedded font outlines, so that I can confirm whether the mapping follows a consistent legacy Thai-in-Mac-symbol encoding or varies per font subset.
7. As a reader, I want symbol-mapped Thai pages decoded back into readable Thai Unicode when the font's encoding table or embedded glyph outlines prove a deterministic mapping, so that `LuangTaHotline.pdf`, `MindfulnessHandbook.pdf`, and `Satipattan.pdf` are usable.
8. As a corpus auditor, I want fonts whose `ToUnicode` tables are inconsistent or lack embedded outlines to remain visibly symbol-mapped and flagged with `symbol_mapped_text_suspected`, so that I do not mistake guessed text for ground truth.
9. As a corpus auditor, I want clean English, clean Thai, and genuine math/symbol passages never to be accidentally transformed by a symbol-mapping recovery rule, so that false-positive corruption cannot occur.
10. As a corpus auditor, I want to verify that recovery works identically for fonts inside nested `/Form` XObjects (as in `Satipattan.pdf`) as for top-level page fonts.

### Class 3: Broken `ToUnicode` Emitting `U+FFFD` (5 Books, 56 Fonts / 95 Source Codes)
11. As a corpus auditor, I want a consolidated table across the 5 books listing every unique `(font family, BaseFont, source code)` entry from `fffd_source_codes` with its occurrence count and surrounding extracted context, so that I can review all 95 broken entries systematically instead of ad hoc.
12. As a corpus auditor, I want embedded font outline / glyph-name inspection for each distinct font family in the 56 affected fonts, so that I can confirm whether each `U+FFFD` source code consistently represents a specific Thai character (such as *nikhahit* `ํ`, *sara aa* `า`, or a tone mark) or varies across subsets.
13. As a reader, I want verified `U+FFFD` source codes recovered to their true Thai Unicode characters during extraction, so that `Book_Dhama in1hand_web.pdf`, `book_Saitrong_Luangta_web.pdf`, `Book_KaeFaoDoo_Web.pdf`, `KarnRooTham.pdf`, and `mindfulness-the-secret-to-introspection.pdf` lose their spurious replacement characters.
14. As a tool maintainer, I want `U+FFFD` recovery to apply **only** to verified `(font, source code)` matches backed by embedded glyph evidence—never by language-model or regex guessing over surrounding Thai text—so that rare words, Pali spellings, and proper nouns remain exact.
15. As a corpus auditor, I want fonts or source codes whose outlines cannot be verified to continue emitting `U+FFFD` and triggering `replacement_character` and `fffd_source_codes`, so that remaining defects stay visible.
16. As a corpus auditor, I want `Book_Dhama in1hand_web.pdf`'s intracluster space warnings (`113` pages) kept cleanly separated from `U+FFFD` recovery, so that encoding fixes and normalization/spacing fixes are audited independently.

### Diagnostics, Provenance & Regression Safety
17. As a tool maintainer, I want every recovery mechanism to record what it changed in diagnostics (without breaking `schema_version: 1` compatibility for existing consumers), so that `raw.txt`, `decoded.txt`, and final normalized output can always be reconciled.
18. As a tool maintainer, I want existing committed sample outputs (such as `samples/02_unknown_pua_f71b_mbu68_p925.pdf`) to remain unchanged in `raw.txt` and `decoded.txt`, so that verified regressions stay green.
19. As a tool maintainer, I want automated tests to use only minimal synthetic PDFs (no copyrighted third-party books committed to the repo), so that CI stays fast, legal, and reproducible.
20. As a maintainer of the project knowledge base, I want any newly confirmed, reusable PDF encoding pitfalls recorded in `docs/knowledge/pitfalls/` once verified by evidence, so that future books benefit from this audit.

## Implementation Decisions

- **Preserve staged separation and raw evidence**:
  - `raw` (`raw.txt` / `raw_text`) is strictly stock `pypdf` output (`page.extract_text(...)`) and must never be modified by recovery. Its immutability is checked via `raw_text_sha256` against a committed golden baseline table (counts and hashes only, zero copyrighted text).
  - Documented universal PUA decoding (`PUA_TO_THAI`) remains isolated and strictly untouched for unverified PUA codes.
  - All font-aware recovery operates through a single shared raw-byte decode seam (Ticket `00`) feeding `decoded` (`decoded.txt` / `decoded_text`), where font dictionaries, `ToUnicode` CMaps, `/Differences`, and source byte codes are available—never as blind post-processing string replacement on plain text.
  - A single shared recovery-provenance field in `schema_version: 1`-compatible diagnostics records every recovery action (no per-class invented schemas).
- **Evidence-first gating for all three classes**:
  - No mapping table or rewrite rule may be enabled until a forensic report confirms the exact mapping against the PDF's own font dictionary, content stream, or embedded font outlines.
  - If a class turns out to be only partially recoverable (for example, subset-specific `U+FFFD` glyphs that vary across books), scope the recovery strictly to the verified subset/font-hash or `(font family, outline hash)` keys and leave the rest flagged.
- **Per-class recovery architecture**:
  - **Class 1 (Leaked glyph names — root cause resolved, 100% deterministic)**: Affected `/TrueType` fonts have sparse `/ToUnicode` CMaps, trailing semicolons in `/Encoding` `/Differences` (e.g., `'/afii59707;'`, `'/f710;'`), and suffer `pypdf` double-substitution where ASCII digits inside leaked tokens are re-mapped to punctuation (`'6'→'('`, `'7'→')'`, `'9'→'.'`). Recover directly from raw content-stream bytes + `/Encoding` `/Differences` via the shared Ticket `00` seam (never by regex-patching already-corrupted text strings):
    - Strip leading `/` and trailing `;` from each `/Differences` glyph name.
    - Map `afii59681`–`afii59771` directly to Thai Unicode `U+0E01 + (n - 59681)`.
    - Map `f7xx` hex glyph names to `U+F7XX` and pass through existing `PUA_TO_THAI` decoding.
    - Map only the exact non-Thai names observed in audit `06` (`space`, `quotedblleft`, `quotedblright`, `parenleft`); do **not** add a full AGL table.
    - Preserve any unrecognised glyph name intact and keep it counted under `leaked_glyph_name`.
  - **Class 2 (Symbol-mapped `ToUnicode` — audit pending)**: Compare `ToUnicode` CMaps, `/Differences` Mac symbol glyph names, and embedded font outlines across `LuangTaHotline.pdf`, `MindfulnessHandbook.pdf`, and `Satipattan.pdf` (including `/Form` XObjects). Describe the defect accurately as symbol-mapped `ToUnicode` output (never "MacThai mojibake" unless confirmed). Do not apply a global character substitution unless proven invariant per font/encoding. Recovery (Ticket `05`) is gated on human approval of Ticket `04`'s verified-font list.
  - **Class 3 (`U+FFFD` source codes — root cause resolved, split into 3 buckets)**:
    - **Bucket A (zero-guesswork `/Type1` `/Differences` recovery)**: For `/Type1` fonts whose `ToUnicode` maps a byte code to `U+FFFD` (or omits it) while `/Encoding` `/Differences` carries an explicit Unicode glyph name, parse `/uniXXXX` (stripping `.small`/`.narrow` variant suffixes) and expand ligatures such as `/uni0E4D0E48` → `U+0E4D U+0E48`. This recovers all 11 `ChulabhornLikitText-*` subsets (32/95 codes) in `Book_Dhama in1hand_web.pdf`.
    - **Bucket B (outline-verified `/Type0` *nikhahit* subsets, deferred/scoped)**: Embedded `/FontFile2` subsets strip both `cmap` and `post` tables, leaving only `glyf` outlines. Small-ring above-base `nc=2` marks (`DB*` `0x0056`/`0x006C`/`0x00B5`, `JSJindara-*` `0x00CD`) consistently represent `U+0E4D` (*nikhahit*) in `Book_KaeFaoDoo_Web.pdf`, `KarnRooTham.pdf`, and `mindfulness-the-secret-to-introspection.pdf`. Defer until after `01`, `02`, and `05` land; derive fingerprints via a reproducible script enforcing geometric criteria (`nc=2`, small closed ring above baseline) without adding `fontTools` as a runtime dependency in `pyproject.toml`.
    - **Bucket C (explicitly unrecovered by single-code override)**: Leave `DBGillSiamX-Light` (`004C`/`004D`/`0051`) and the mis-mapped `book_Saitrong_Luangta_web.pdf` subsets (`CordiaNew*`, `DBThaiTextX*` `00B0`/`00B1`/`00B4`/`00F7`/`00F8`, `JSJindara-*` `007B`/`007D`/`007E`/`00B4`/`00C8`/`00C9`) visibly flagged as `U+FFFD` because neighboring non-`FFFD` characters in the same fonts are already mis-mapped; fixing them requires full CMap/glyph-shape reconstruction or OCR.
- **Diagnostics & schema discipline**:
  - Keep `schema_version: 1` backwards-compatible; preserve all existing warning codes (`leaked_glyph_name`, `symbol_mapped_text_suspected`, `replacement_character`, `unknown_private_use_characters`, `used_font_without_to_unicode`, `intracluster_space_detected`, `content_stream_upward_jump`) and `fffd_source_codes`.
  - Record any recovery actions as explicit, inspectable counts or metadata in the shared provenance field alongside existing diagnostics so zero silent rewrites happen.
- **CLI compatibility**:
  - Existing CLI flags, exit code behavior (`0` on anomaly warnings, `1` on fatal errors), stderr formatting, and `--quiet` suppression remain consistent.
- **Knowledge capture**:
  - Record confirmed root causes and reusable pitfalls in the OKF v0.2 knowledge bundle (`docs/knowledge/pitfalls/`) within each ticket while forensic evidence is fresh, leaving unverified hypotheses clearly marked as drafts or in `.scratch/`.

## Shared Definition of Done

Every implementation ticket under `.scratch/watsom-encoding-recovery/issues/` must satisfy:

- `raw` (`raw.txt` / `raw_text`) remains strictly stock `pypdf` output; `raw_text_sha256` for affected books matches the committed golden baseline table created in Ticket `00`.
- Detector code and thresholds (`LEAKED_GLYPH_NAME_RE`, `SYMBOL_MAPPED_*`, `"\ufffd" in decoded`, `unknown_pua`) are unchanged.
- No existing test is removed or loosened; automated tests use only minimal synthetic PDFs (zero copyrighted third-party PDFs committed).
- `schema_version: 1` compatibility, existing warning codes, and CLI stderr/`--quiet` behavior are preserved.
- Recovery actions are recorded through the single shared recovery-provenance field defined in Ticket `00`.
- Before/after counts table, exact page numbers checked, and `sha256` values are appended under `## Comments` in the ticket, alongside an independent oracle check (rendered glyph comparison, second extractor, or explicit `ready-for-human` spot-check gate).
- Any newly confirmed, reusable pitfall discovered in the ticket is recorded in `docs/knowledge/pitfalls/`.

## Priority Order

Recommended execution sequence by impact and dependency:

1. `00` — Raw-byte decode seam, shared provenance schema, and committed golden baseline table.
2. `01` (Class 1, ~125k leaked tokens) and `04` (Class 2 forensic audit) in parallel.
3. `02` (Class 3 Bucket A, 32 deterministic `/Type1` codes).
4. `05` (Class 2, 3 full books) — after human approval of `04`'s verified-font list.
5. `03` (Class 3 Bucket B, deferred lower-ROI *nikhahit* subsets).
6. `06` (final 13-book corpus regression gate).

## Testing Decisions

- **Primary test seam**: Test through `extract_pdf` as the single highest seam (checking returned `pages`, `summary`, and written diagnostic artifacts including `raw.txt`, `decoded.txt`, `pages.jsonl`, `fonts.json`, and `summary.json`). Keep a thin CLI test verifying stderr formatting and `--quiet` suppression for any new warning or recovery diagnostics.
- **Good test properties**:
  - Assert external behavior only: recovered readable Thai output, preserved `raw_text`, updated warning counts dropping only for recovered defects, and unverified/ambiguous glyphs still preserved and warned.
  - Never couple tests to internal helper names or private regex implementations.
- **Synthetic CI fixtures**:
  - Commit zero copyrighted books. Construct minimal synthetic PDFs in tests covering:
    - A leaked glyph-name font/stream (positive recovery case) and an unmapped/ambiguous glyph name (preserved + warned negative case).
    - A symbol-mapped `ToUnicode` font both at page level and inside a nested `/Form` XObject (positive case), plus clean Thai and clean English/symbol negative controls that must remain untouched.
    - A font with an explicit `<FFFD>` `ToUnicode` destination (verified override positive case vs. unverified font/code left as `U+FFFD` + warned negative case).
- **Local golden corpus acceptance**:
  - Manually re-run diagnostics against all 13 downloaded PDFs after each phase:
    - `Bodhidharma.pdf` and `WatchAndKnow.pdf`: `leaked_glyph_name` drops to `0` (or only explicitly documented unrecoverable tokens), with readable Thai verified by spot-check.
    - `LuangTaHotline.pdf`, `MindfulnessHandbook.pdf`, and `Satipattan.pdf`: `symbol_mapped_text_suspected` drops to `0` for all verified fonts (including `/Form` XObject fonts in `Satipattan.pdf`), with readable Thai verified by spot-check.
    - The 5 `U+FFFD` books: `replacement_character` and remaining `fffd_source_codes` drop to `0` for all verified entries across the 56 fonts / 95 codes; any unrecoverable entries are documented verbatim.
    - Control books (`DailyPrayer.pdf`, `manualOfSelfAwareness.pdf`, `Book_Vimutidham.pdf`) and committed sample (`samples/02_unknown_pua_f71b_mbu68_p925.pdf`): zero regressions and byte-identical `raw.txt` / `decoded.txt`.
- **Prior art**: Follow the existing `pytest` + `pypdf` writer + `capsys` conventions in the test suite.

## Out of Scope

- OCR for image-only PDFs (`Book_Vimutidham.pdf`) or unrecoverable bitmap/outlined glyphs.
- Heuristic, dictionary-based, or LLM-based guessing of missing Thai characters from surrounding context.
- Fixing intracluster spacing (`Book_Dhama in1hand_web.pdf`) or content-stream upward-jump ordering (`content_stream_upward_jump`) unless separately requested.
- Changing `PUA_TO_THAI` for unverified PUA code points such as `U+F71B` or `U+F8FF`.
- Committing any third-party copyrighted PDF books to the repository.
- Changing the composite "overall extraction quality" policy score (not needed here).

## Further Notes

### Current Baseline (`diagnostics_v2`)

| Group | PDF | Pages | Fonts | No `ToUnicode` | Key Diagnostic Baseline |
| --- | --- | ---: | ---: | ---: | --- |
| Leaked glyph names | `Bodhidharma.pdf` | 55 | 19 | 8 | `leaked_glyph_name`: 53/55 pages (116,216 tokens) |
| Leaked glyph names | `WatchAndKnow.pdf` | 48 | 13 | 8 | `leaked_glyph_name`: 46/48 pages (9,590 tokens) |
| Symbol-mapped `ToUnicode` | `LuangTaHotline.pdf` | 91 | 10 | 0 | `symbol_mapped_text_suspected`: 91/91 pages (90,067 chars) |
| Symbol-mapped `ToUnicode` | `MindfulnessHandbook.pdf` | 56 | 7 | 1 | `symbol_mapped_text_suspected`: 56/56 pages (22,998 chars) |
| Symbol-mapped `ToUnicode` | `Satipattan.pdf` | 73 | 24 (all in `/Form` XObjects) | 0 | `symbol_mapped_text_suspected`: 72/73 pages (90,160 chars) |
| `U+FFFD` in `ToUnicode` | `Book_Dhama in1hand_web.pdf` | 290 | 45 | 1 | `replacement_character`: 223 pages; 14 fonts / 38 `fffd_source_codes` |
| `U+FFFD` in `ToUnicode` | `book_Saitrong_Luangta_web.pdf` | 330 | 54 | 5 | `replacement_character`: 319 pages; 20 fonts / 34 `fffd_source_codes` |
| `U+FFFD` in `ToUnicode` | `Book_KaeFaoDoo_Web.pdf` | 218 | 21 | 0 | `replacement_character`: 180 pages; 9 fonts / 9 `fffd_source_codes` |
| `U+FFFD` in `ToUnicode` | `KarnRooTham.pdf` | 194 | 28 | 1 | `replacement_character`: 175 pages; 7 fonts / 8 `fffd_source_codes` |
| `U+FFFD` in `ToUnicode` | `mindfulness-the-secret-to-introspection.pdf` | 170 | 22 | 0 | `replacement_character`: 144 pages; 6 fonts / 6 `fffd_source_codes` |

### Related Existing Research Tickets

This spec incorporates the resolved forensic audits in `.scratch/watsom-encoding-diagnostics/issues/`:
- `05-research-fffd-tounicode-gaps.md` (`resolved` — Class 3: 32 `/Type1` codes via `/Differences`, outline-verifiable `/Type0` *nikhahit* subsets, and corrupted non-`FFFD` subsets left flagged)
- `06-research-afii-glyph-name-leak.md` (`resolved` — Class 1: sparse `/ToUnicode` + trailing `;` in `/Differences` + `pypdf` digit double-substitution, 100% deterministic from raw bytes + `/Differences`)
- A matching forensic audit for Class 2 (symbol-mapped `ToUnicode` across `LuangTaHotline.pdf`, `MindfulnessHandbook.pdf`, and `Satipattan.pdf`) should be added when slicing this spec into implementation tickets (e.g., via `/to-tickets`).
