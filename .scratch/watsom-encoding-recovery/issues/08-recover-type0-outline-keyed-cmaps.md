# 08: Outline-keyed `/Type0` recovery for first-use syllable leaks and mis-mapped CIDs

**What to build:** Recover the remaining Bucket C `/Type0` fonts in `Book_Dhama in1hand_web.pdf` (5 fonts: 4× `DBGillSiamX-Light` + `NDYSLH+DBBradleyCurvedX-Bold`) and `book_Saitrong_Luangta_web.pdf` (23 fonts across `DBThaiTextX*`, `DBBradleyCurvedX-Bold`, `DBMahaChaiX`, `CordiaNew*`, `JSJindara-*`, `DBKingKaan-Bold`) using the same offline `fontTools`-derived raw `glyf` SHA-256 + stdlib runtime pattern established in Ticket `03` (zero new runtime dependencies in `pyproject.toml`).

Do **not** ship a standalone `val[0]` strip rule—Ticket `07` proved the same subsetter defect also mis-maps single-codepoint CIDs and includes a low *mai tho* ring trap (`XUMBVN+DBThaiTextX` `00F8`). Derive a reproducible offline outline-fingerprint table mapping verified raw `glyf` SHA-256 outlines (matched against verified family reference subsets from clean `/Type0` fonts in the same corpus or geometric + contour verification) to their true single Thai Unicode codepoint, covering:
1. All `thai_multi` leaked-syllable CIDs (106 CIDs across both books).
2. All mis-mapped single-codepoint marks/vowels inside those affected fonts (e.g., `DBGillSiamX-Light` `003C` = `ี`, `DBKingKaan-Bold`/`DBMahaChaiX` `003E` = `า`, `JSJindara-*` `00CD` = `ํ`, `XUMBVN+JSJindara-Normal` `00B3`/`00B7`/`00B9`).
3. All remaining `U+FFFD` CIDs (6 CIDs / 28 occ in `Book_Dhama in1hand_web.pdf`; 34 CIDs / 8,038 occ in `book_Saitrong_Luangta_web.pdf`, incl. `XUMBVN+JSJindara-Normal` `00B4` = `า` and the `XUMBVN+DBThaiTextX` `00F8` *mai tho* trap).

Leave any unmatched glyph untouched and visibly flagged. Follow the **Shared Definition of Done** in `spec.md`.

**Blocked by:** 00, 03, 07 (Forensic audit of first-use syllable leaks).

**Status:** done

- [x] An offline `fontTools` derivation script produces a committed raw-`glyf` SHA-256 lookup table (no runtime `fontTools` dependency in `pyproject.toml`), with provenance documenting how each glyph outline was verified (clean reference subset match vs. explicit contour/context verification).
- [x] Runtime recovery in `extract.py` uses stdlib `struct` TTF `glyf` parsing through the Ticket `00` raw-byte decode seam and records counts in `recovery_provenance`.
- [x] Low *mai tho* trap (`XUMBVN+DBThaiTextX` `00F8`) maps to `U+0E49` (`้`), never `U+0E4D` (`ํ`).
- [x] Synthetic PDF tests cover positive outline-keyed recovery (including a `thai_multi` leaked syllable, a mis-mapped single-codepoint mark, and a `U+FFFD` mark) and a negative control (unmatched outline left untouched and warned).
- [x] Local checks on `Book_Dhama in1hand_web.pdf` and `book_Saitrong_Luangta_web.pdf` confirm `raw_text_sha256` matches `golden-baseline.json`, `U+FFFD` drops to `0` (or only explicitly documented unverified CIDs), and spot-checked Thai prose reads cleanly with no doubled marks (`คำำ`, `ภูู`, `ผู้้`, `ที่่`).
- [x] Full 13-book corpus check confirms zero regressions on the other 11 books and byte-identical `raw.txt`/`decoded.txt` on `samples/02_unknown_pua_f71b_mbu68_p925.pdf`.
- [x] Before/after counts table, exact spot-check pages, and `sha256` values are appended under `## Comments`, and newly confirmed pitfalls are recorded in `docs/knowledge/pitfalls/cmap-and-fonts.md`.

## Comments

### Implementation Summary

- Added offline derivation script [`scripts/derive_type0_outline_map.py`](../../../scripts/derive_type0_outline_map.py) (uses `fontTools.ttLib` offline only; zero new runtime dependencies in `pyproject.toml`).
- Committed [`src/thaipdftotext/type0_outline_map.json`](../../../src/thaipdftotext/type0_outline_map.json): **28 affected `/Type0` fonts** (**27 unique `/ToUnicode` CMap SHA-256s**) and **134 unique raw-`glyf` SHA-256 entries** (`fffd: 28`, `single_mismapped: 21`, `thai_multi: 89`, with 4 overlapping across categories).
- Added stdlib `struct` raw-`glyf` SHA-256 parser (`_raw_ttf_glyf_sha256`) and `make_type0_outline_recovery_rule` (`type0_outline_cmap_recovery`) in [`src/thaipdftotext/extract.py`](../../../src/thaipdftotext/extract.py), scoped strictly to the 27 affected `/ToUnicode` CMap SHA-256s and registered in `DEFAULT_RECOVERY_RULES`.
- Verified `XUMBVN+DBThaiTextX` `00F8` (`c92145496d...`) maps to **`U+0E49` (*mai tho*)**, never `U+0E4D` (*nikhahit*).
- Caught and corrected three additional defects beyond Ticket `07`'s summary via ASCII contour rendering + cross-subset/below-base checks:
  - `DBThaiTextX-Bold:00B4` (`245ee64fbb...`), `DBThaiTextX-Light:00B4` (`aab9d99e52...`), and `CordiaNew:012B` (`6db2c870cb...`) are **`U+0E4C` (*thanthakhat*)**, not *mai tho*.
  - `DBKingKaan-Bold:003E` (`d9b18e10ef...`) is mis-mapped to `ำ` (`U+0E33`) across all 4 subsets with no clean peer in the corpus; explicitly mapped to **`U+0E32` (*sara aa*)**.
  - Below-base marks `CordiaNew:011C` and `CordiaNew-Bold:011C` (and `CordiaNew:0114`=`ั`, `CordiaNew:011A`=`ื`) are mis-mapped to `U+0E49`/`U+0E48`; explicitly mapped to **`U+0E39` (*sara uu*)**, `U+0E31`, and `U+0E37`.

### Before / After Comparison Table (vs. Ticket `06`)

| Book | `raw_text_sha256` Match | `decoded_text_sha256` (Ticket `06` → Ticket `08`) | `U+FFFD` Count | `replacement_character` Warnings | `recovery_provenance` (`rules_applied`, runs, chars, pages) |
| --- | :---: | --- | ---: | ---: | --- |
| `Book_Dhama in1hand_web.pdf` | **PASS** (`1dacb44bfb66ff5ddb13dcbc361f22bc3240c24466d0e92fa0267173beb9d069`) | `d714c1c6…` → `38f43b22fbc2af0823f9d7dd88b407b8cc62d2bd48cbcb08b19f373a85f1dbd4` | 28 → **0** | 25 → **0** (`intracluster_space_detected`: 35 → **23**) | `type0_outline_cmap_recovery: 246`, `type1_fffd_differences: 4,598` (4,817 runs, 5,277 chars, 237 pp.) |
| `book_Saitrong_Luangta_web.pdf` | **PASS** (`4f6efbae95874ed327e870420a25b89233ade3389aa7984a9f59cbeb432ba11f`) | `9f741807…` → `3128cebee9d0a2e70b299178190fa7ccca2066391da7977c63c2b6b4c424fa18` | 8,038 → **0** | 319 → **0** | `type0_outline_cmap_recovery: 26,903` (22,787 runs, 30,466 chars, 321 pp.) |

### Spot-Checked Pages

- **`Book_Dhama in1hand_web.pdf`:**
  - `p.82`: `๒ ภ า ค ที่` (clean; `003C` recovered to `ี`).
  - `p.109`: `ธ ร ร ม ะ | กํ า มื อ เ ดี ย ว | 108 | ดอกบัวอยู่กับนํ้า | แต่อยู่เหนือนํ้า`.
  - `p.219`: `อุปาทานขันธ์ทั้งห้าเป็นตัวทุกข์ I ๑`.
  - `p.269`: `อารมณ์ชีวิต I ๑`.
  - `p.290`: `วั ด ป่ า โ ส ม พ นั ส`.
  - Remaining non-zero doubled-mark counts in `Book_Dhama in1hand_web.pdf` (`ที่่: 43`, `ทำา: 277`, and `ราบร่่น` on `p.290`) originate in **clean `/Type1` `ChulabhornLikitText-*` fonts** (no `U+FFFD` / `thai_multi`; present verbatim in `raw.txt` and outside Ticket `08` scope).
- **`book_Saitrong_Luangta_web.pdf`:**
  - `p.1`: `๑๐๘ ปัญหาคาใจ | ผู้ใฝ่ธรรม | ส. มหาปัญโญภิกขุ` (`DBThaiTextX:00F8` = `้`).
  - `p.3`: `จัดพิมพ์โดย | วัดป่าโสมพนัส บ้านภูเพ็ก หมู่ ๑๒ ตำบลนาหัวบ่อ | ...` (`ลิขสิทธิ์` clean via `DBThaiTextX-Bold/Light:00B4 = U+0E4C`).
  - `p.5`: `ความรู้ธรรมะนั้น นับว่าประเสริฐสุดกว่าสรรพวิชาหรือ ...` (`บริสุทธิ์` clean via `CordiaNew:012B = U+0E4C`).
  - `p.6`: `หมวดคําถามทั่วไป | หมวดคําถามเกี่ยวกับการปฏิบัติธรรม | หมวดคําถามเกี่ยวกับชีวิต`.
  - `p.10`: `คําถามที่ ๑ | อยู่กับสมมติอย่างไรไม่ให้หลงสมมติคะ | สําหรับผู้มีจิตที่ผ่านการฝึกฝน...`.
  - `p.108`: `คําถาม ๑ | กราบนมัสการครับ การปลงอสุภะ ทําไมต้องปลงด้วยการ...`.
  - `p.270`: `คําถาม ๑ | โยมรู้สึกมีความสุขมากขึ้นตั้งแต่ปฏิบัติแบบหลวงพ่อเทียน...`.
  - Doubled-mark counts across entire `book_Saitrong_Luangta_web.pdf`: `'คำำ': 0`, `'ภูู': 0`, `'ผู้้': 0`, `'ที่่': 0`, `'ทำา': 0`, `'คํำ': 0`.

### Regression Status (Other 11 Books & Sample)

- **11/11 other books:** `PASS` — identical `raw_text_sha256` and identical `decoded_text_sha256` prefixes vs. Ticket `06` (`Bodhidharma.pdf`, `WatchAndKnow.pdf`, `LuangTaHotline.pdf`, `MindfulnessHandbook.pdf`, `Satipattan.pdf`, `Book_KaeFaoDoo_Web.pdf`, `KarnRooTham.pdf`, `mindfulness-the-secret-to-introspection.pdf`, `Book_Vimutidham.pdf`, `DailyPrayer.pdf`, `manualOfSelfAwareness.pdf`).
- **`samples/02_unknown_pua_f71b_mbu68_p925.pdf`:** `PASS` — byte-identical `raw.txt` (`a04cfa85b00db191...`) and `decoded.txt` (`a5ba517b67ed023b...`).

### Automated Verification

- `.venv/bin/pytest -q`: **29 passed** (includes new positive & negative synthetic outline-map tests).
- `.venv/bin/ruff check src/thaipdftotext/extract.py tests/test_core.py scripts/derive_type0_outline_map.py`: **All checks passed!**
- `.venv/bin/mypy src tests`: **Success: no issues found in 6 source files**.

### 2026-12-30 — Post-Recovery Cross-Note (`a5fede5`)

- **Refactored layout:** The stdlib TTF parser moved to [`src/thaipdftotext/ttf.py`](../../../src/thaipdftotext/ttf.py) (with shared `_raw_ttf_glyf_slice` and bounded LRU caches), and `make_type0_outline_recovery_rule` moved to [`src/thaipdftotext/recovery/rules.py`](../../../src/thaipdftotext/recovery/rules.py). `src/thaipdftotext/type0_outline_map.json` is unchanged (134 entries, 27 CMap SHA-256s) and explicitly declared in `pyproject.toml` `package-data`.
- **Single-pipeline update (`a5fede5`):** `decoded` now always runs through `pypdf`'s own layout engine. Updated hashes/counts in [`golden-post-recovery.json`](../golden-post-recovery.json) (provenance counts and `raw_text_sha256` unchanged; `U+FFFD` remains `0`):
  - `Book_Dhama in1hand_web.pdf`: `decoded_text_sha256` → `934f2fbd1eee0dc0795a249548b5a2141d9c87e0d8121613071c057f6e0651fd` (`intracluster_space_detected: 113`, restored to stock `pypdf` spacing baseline; `type0_outline_cmap_recovery: 246`, `type1_fffd_differences: 20,999`).
  - `book_Saitrong_Luangta_web.pdf`: `decoded_text_sha256` → `0bac0594f372008afad167ac613cdd893920ffc9e8ccd06f95ed9492955b889c` (`intracluster_space_detected: 9`; `type0_outline_cmap_recovery: 26,903`).
- **Oracle caveat:** `type0_outline_map.json` entries were verified via contour/context checks and cross-subset matches; no external renderer (`pdftotext`/`pdftoppm`/`mutool`/`gs`) is installed in this environment for pixel-level oracle verification.
