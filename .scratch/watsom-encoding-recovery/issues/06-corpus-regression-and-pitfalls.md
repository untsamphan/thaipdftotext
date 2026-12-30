# 06: Run 13-book corpus regression gate

**What to build:** Execute the final local golden acceptance run across all 10 affected watsom books plus the 3 control books (`DailyPrayer.pdf`, `manualOfSelfAwareness.pdf`, `Book_Vimutidham.pdf`) and the committed sample (`samples/02_unknown_pua_f71b_mbu68_p925.pdf`), comparing every result against the fixed golden baseline table committed in Ticket `00`.

This ticket is strictly the final regression gate—pitfall documentation is captured incrementally in Tickets `01`–`05` while forensic evidence is fresh.

**Blocked by:** 00 (Add raw-byte decode seam, shared provenance field, and golden baseline table), 01 (Recover leaked glyph names from raw streams and `/Differences`), 02 (Recover `/Type1` `U+FFFD` codes via `/Differences` Unicode glyph names), 05 (Recover verified symbol-mapped `ToUnicode` text at page and `/Form` XObject scope). Note: if deferred Ticket `03` is executed before closeout, include its results here as well.

**Status:** done

- [x] Every book's `raw_text_sha256` matches the golden baseline table committed in Ticket `00`.
- [x] All 10 affected books are reconciled against the `diagnostics_v2` baseline, confirming expected warning-count drops and linking to each ticket's independent oracle / `## Comments` verification.
- [x] Remaining unrecoverable items (including Class 3 Bucket C `DBGillSiamX-Light` and mis-mapped `book_Saitrong_Luangta_web.pdf` subsets, plus any unrecoverable Class 1/2 items or deferred Ticket `03` items) remain visibly flagged and are listed verbatim.
- [x] The 3 control books (`DailyPrayer.pdf`, `manualOfSelfAwareness.pdf`, `Book_Vimutidham.pdf`) show zero regressions against the committed golden baseline table.
- [x] Committed sample `samples/02_unknown_pua_f71b_mbu68_p925.pdf` produces byte-identical `raw.txt` and `decoded.txt`.
- [x] The full automated test suite passes with no existing test removed or loosened and zero copyrighted third-party PDFs committed.
- [x] Final 13-book comparison table and pass/fail summary are appended under `## Comments`.

## Comments

### Overall Result: **PASS**

- **13/13** `raw_text_sha256` match `golden-baseline.json` (stock `pypdf` output completely unchanged).
- **13/13** `input_sha256` match `golden-baseline.json`.
- **3/3** control books (`Book_Vimutidham.pdf`, `DailyPrayer.pdf`, `manualOfSelfAwareness.pdf`) are byte-identical in both `raw_text_sha256` and `decoded_text_sha256`, with zero recovery runs and identical warnings.
- **10/10** affected books reconciled against `diagnostics_v2` baseline (including Ticket `03` `/Type0` *nikhahit* subsets).
- **Committed sample** `samples/02_unknown_pua_f71b_mbu68_p925.pdf`: byte-identical `raw.txt` (`a04cfa85b00db191c62cd643645e229065472fa8bb3e61fb433c5be20152af3c`) and `decoded.txt` (`a5ba517b67ed023b8d49e9fd0278d1e115807715b3324c1492aa8c5c3d13ad1c`), zero recovery runs.
- **Zero** copyrighted third-party PDFs tracked or staged in git (`git ls-files '*.pdf'` lists only the 5 `samples/*.pdf` files).
- **Diagnostics outputs**: kept under `.tmp/regression_gate_06/` (not committed).

### Final 13-Book Comparison Table

| Book | Group / Ticket | Pages / Fonts | `raw_text_sha256` Match | `decoded_text_sha256` (Before → After) | Key Metric Before → After | Warning Changes (Before → After) | `recovery_provenance` (`rules_applied`, runs, chars, pages) |
| --- | --- | ---: | :---: | --- | --- | --- | --- |
| `Bodhidharma.pdf` | Class 1 ([`01`](01-recover-leaked-glyph-names.md)) | 55 / 19 | **PASS** (`1c0ad15b…`) | `538107e8…` → `2c7f7585…` | `leaked_glyph_name_count`: 116,216 → **0**; `sym`: 92 → 92 | `leaked_glyph_name`: 53 → **0** | `leaked_glyph_name_differences: 121,200` (97,308 runs, 123,097 chars, 54 pp.) |
| `WatchAndKnow.pdf` | Class 1 ([`01`](01-recover-leaked-glyph-names.md)) | 48 / 13 | **PASS** (`10601388…`) | `10601388…` → `11823351…` | `leaked_glyph_name_count`: 9,590 → **0** | `leaked_glyph_name`: 46 → **0** | `leaked_glyph_name_differences: 84,061` (67,495 runs, 85,482 chars, 46 pp.) |
| `LuangTaHotline.pdf` | Class 2 ([`05`](05-recover-symbol-mapped-tounicode.md)) | 91 / 10 | **PASS** (`037052ed…`) | `037052ed…` → `b3cd8f88…` | `symbol_mapped_char_count`: 90,067 → **35** (`U+25CB`); `U+F8FF`: 46 → **0** | `symbol_mapped_text_suspected`: 91 → **0**; `unknown_private_use_characters`: 15 → **0** | `macthai_symbol_mapped_tounicode: 124,020` (25,281 runs, 130,344 chars, 91 pp.) |
| `MindfulnessHandbook.pdf` | Class 2 ([`05`](05-recover-symbol-mapped-tounicode.md)) | 56 / 7 | **PASS** (`d07918a5…`) | `d07918a5…` → `5d7c56c2…` | `symbol_mapped_char_count`: 22,998 → **0**; `U+F8FF`: 51 → **0** | `symbol_mapped_text_suspected`: 56 → **0**; `unknown_private_use_characters`: 15 → **0** | `macthai_symbol_mapped_tounicode: 32,113` (5,323 runs, 34,931 chars, 56 pp.) |
| `Satipattan.pdf` | Class 2 ([`05`](05-recover-symbol-mapped-tounicode.md)) | 73 / 24 | **PASS** (`56f5bddc…`) | `56f5bddc…` → `b3ef1918…` | `symbol_mapped_char_count`: 90,160 → **106** (`U+25CB`); `U+F8FF`: 48 → **0** | `symbol_mapped_text_suspected`: 72 → **0**; `unknown_private_use_characters`: 16 → **0** | `macthai_symbol_mapped_tounicode: 126,239` (18,142 runs, 134,697 chars, 72 pp.) |
| `Book_Dhama in1hand_web.pdf` | Class 3A ([`02`](02-recover-type1-fffd-differences.md)) | 290 / 45 | **PASS** (`1dacb44b…`) | `1dacb44b…` → `d714c1c6…` | `U+FFFD`: 4,626 → **28** (`DBGillSiamX-Light`) | `replacement_character`: 223 → **25**; `intracluster_space_detected`: 113 → 35 | `type1_fffd_differences: 4,598` (4,598 runs, 4,910 chars, 214 pp.) |
| `Book_KaeFaoDoo_Web.pdf` | Class 3B ([`03`](03-recover-type0-nikhahit-subsets.md)) | 218 / 21 | **PASS** (`5529871c…`) | `4b272769…` → `567a3458…` | `U+FFFD`: 820 → **0** | `replacement_character`: 180 → **0** | `type0_nikhahit_outline: 820` (820 runs, 1,910 chars, 180 pp.) |
| `KarnRooTham.pdf` | Class 3B ([`03`](03-recover-type0-nikhahit-subsets.md)) | 194 / 28 | **PASS** (`8c675793…`) | `e545b5d0…` → `401ad12b…` | `U+FFFD`: 1,036 → **0** | `replacement_character`: 175 → **0** | `type0_nikhahit_outline: 1,036` (1,036 runs, 3,448 chars, 175 pp.) |
| `mindfulness-the-secret-to-introspection.pdf` | Class 3B ([`03`](03-recover-type0-nikhahit-subsets.md)) | 170 / 22 | **PASS** (`c1e75860…`) | `c1e75860…` → `073375be…` | `U+FFFD`: 1,088 → **0** | `replacement_character`: 144 → **0** | `type0_nikhahit_outline: 1,088` (1,088 runs, 3,576 chars, 144 pp.) |
| `book_Saitrong_Luangta_web.pdf` | Class 3C (unrecovered) | 330 / 54 | **PASS** (`4f6efbae…`) | `9f741807…` (unchanged) | `U+FFFD`: 8,038 → **8,038** | `replacement_character`: 319 → **319** | `{}` (0 runs, 0 chars, 0 pp.) |
| `Book_Vimutidham.pdf` | Control (image-only) | 274 / 0 | **PASS** (`773b5de2…`) | `773b5de2…` (unchanged) | clean control | identical (`blank_extracted_page: 274`, `blank_page_with_xobject: 274`) | `{}` (0 runs, 0 chars, 0 pp.) |
| `DailyPrayer.pdf` | Control (clean Thai) | 263 / 20 | **PASS** (`b4f062a2…`) | `b4f062a2…` (unchanged) | clean control | identical (`content_stream_upward_jump: 211`, `used_font_without_to_unicode: 262`) | `{}` (0 runs, 0 chars, 0 pp.) |
| `manualOfSelfAwareness.pdf` | Control (clean English) | 51 / 2 | **PASS** (`aa57fad6…`) | `aa57fad6…` (unchanged) | clean control | identical (`blank_extracted_page: 1`, `blank_page_with_xobject: 1`, `content_stream_upward_jump: 9`, `used_font_without_to_unicode: 21`) | `{}` (0 runs, 0 chars, 0 pp.) |

Note: Each affected ticket (`01`, `02`, `03`, `05`) records its exact page-level spot-checks and independent oracle notes under its own `## Comments`.

### Remaining Unrecoverable / Excluded Items (Listed Verbatim)

1. **Class 3 Bucket C — `DBGillSiamX-Light` (`Book_Dhama in1hand_web.pdf`, 25 pages / 28 `U+FFFD` chars):**
   - Source codes `004C`, `004D`, `0051` left visibly flagged as `U+FFFD` (`replacement_character: 25`).
2. **Class 3 Bucket C — `book_Saitrong_Luangta_web.pdf` (319 pages / 8,038 `U+FFFD` chars, 0 overrides):**
   - Mis-mapped non-`FFFD` subsets left visibly flagged as `U+FFFD` (`replacement_character: 319`): `CordiaNew*`, `DBThaiTextX*` (`00B0`, `00B1`, `00B4`, `00F7`, `00F8`), `JSJindara-*` (`007B`, `007D`, `007E`, `00B4`, `00C8`, `00C9`), plus `DBKingKaan-Bold` (`0x0056`), `DBMahaChaiX` (`0x0056`), and `JSJindara-*` (`0x00CD`) excluded via Bucket C `/ToUnicode` CMap SHA-256s.
3. **Class 1 unmapped trailing-semicolon tokens — `Bodhidharma.pdf` (96 tokens total):**
   - `/ellipsis;`: 42
   - `/endash;`: 51
   - `/quoteright;`: 3
   - (`WatchAndKnow.pdf`: 0 leftover `/...;` tokens.)
4. **Class 2 excluded fonts (Tickets `04` & `05`):**
   - `/Type3` `/circle` bullet fonts: `LuangTaHotline.pdf` `obj:291:0` (35 remaining `U+25CB` `○` chars) and `Satipattan.pdf` `obj:2190:0` (106 remaining `U+25CB` `○` chars).
   - `/WinAnsiEncoding` numeric font: `MindfulnessHandbook.pdf` `obj:225:0` (`/LEACHK+UPCMNumeric`).

### Automated Verification Results

- `.venv/bin/pytest -q`: **27 passed** (no existing test removed or loosened).
- `.venv/bin/ruff check src/thaipdftotext/extract.py tests/test_core.py scripts/derive_nikhahit_fingerprints.py`: **All checks passed!**
- `.venv/bin/mypy src tests`: **Success: no issues found in 6 source files**.
- `git ls-files '*.pdf'`: only the 5 committed `samples/*.pdf` files (zero copyrighted third-party PDFs).

### 2026-12-30 — Superseded Snapshot Cross-Note (`a5fede5`)

The table above is the **historical Ticket `00`–`06` snapshot** (retained for audit traceability). Subsequent work in Tickets `07`–`12` plus the P0/P1 hardening commit (`a5fede5`) updated the post-recovery corpus state:

- **Pre-recovery baseline (unchanged):** [`golden-baseline.json`](../golden-baseline.json) — all 13 `raw_text_sha256` values continue to match verbatim.
- **Current post-recovery baseline:** [`golden-post-recovery.json`](../golden-post-recovery.json), enforced by the opt-in test [`tests/test_corpus.py`](../../../tests/test_corpus.py) (`THAIPDFTOTEXT_RUN_CORPUS=1 .venv/bin/pytest tests/test_corpus.py`, 13/13 passed).
- **Superseded items from above:**
  - `Book_Dhama in1hand_web.pdf` (`DBGillSiamX-Light`) and `book_Saitrong_Luangta_web.pdf` (Bucket C `/Type0` fonts): recovered in [`08`](08-recover-type0-outline-keyed-cmaps.md) (`U+FFFD: 0`, `replacement_character: 0`).
  - `Bodhidharma.pdf` (`/ellipsis;`, `/endash;`, `/quoteright;`): recovered in [`09`](09-recover-bodhidharma-punct-tokens.md) (`leaked_glyph_name_count: 0`).
  - `Book_Dhama in1hand_web.pdf` (`/Type1` `ChulabhornLikitText-*` non-`FFFD` overrides): recovered in [`11`](11-recover-type1-differences-override.md).
  - Single-pipeline layout fix (`a5fede5`): `decoded` now always uses `pypdf`'s own layout engine (no custom `recovered_parts` layout pipeline). As a result, `Book_Dhama in1hand_web.pdf` `intracluster_space_detected` returned from the earlier `35`/`23`/`22` custom-spacing values to `113` (matching stock `pypdf`'s baseline).
- **Current corpus totals:** 0 `U+FFFD` chars, 0 `leaked_glyph_name` pages, 0 `symbol_mapped_text_suspected` pages, 0 `unknown_private_use_characters` pages, and byte-identical control books (`Book_Vimutidham.pdf`, `DailyPrayer.pdf`, `manualOfSelfAwareness.pdf`).
- **Remaining excluded fonts:** `/Type3` `/circle` bullet fonts (`LuangTaHotline.pdf` `obj:291:0` = 35 chars; `Satipattan.pdf` `obj:2190:0` = 106 chars) and `/WinAnsiEncoding` numeric font (`MindfulnessHandbook.pdf` `obj:225:0`).
