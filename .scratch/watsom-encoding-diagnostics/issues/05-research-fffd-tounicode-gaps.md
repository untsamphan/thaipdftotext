Status: resolved
Type: research

# Research: Audit `U+FFFD` `ToUnicode` gaps in 5 Thai Dhamma PDFs

Blocked by: 04

## Question

Across `Book_Dhama in1hand_web.pdf`, `book_Saitrong_Luangta_web.pdf`, `Book_KaeFaoDoo_Web.pdf`, `KarnRooTham.pdf`, and `mindfulness-the-secret-to-introspection.pdf`, which specific glyphs in `ChulabhornLikitText-*`, `DBGillSiamX-Light`, `DBThaiTextX-*`, `JSJindara-*`, `CordiaNew-Bold`, etc. map to `U+FFFD` in their `ToUnicode` CMaps, and are they deterministically recoverable from embedded font outlines or glyph names?

## Definition of Done

1. A per-book / per-font table listing each `FFFD` source code (CID / byte), font `BaseFont`, occurrence count, and surrounding extracted context.
2. At least one embedded font outline / glyph-name inspection per distinct font family showing whether the glyph shape is consistent (e.g., `nikhahit` `ํ`, `sara aa` `า`, tone marks) or varies across subsets.
3. A clear recommendation (fixable via font-specific rule vs. unrecoverable without OCR/manual dictionary) recorded in `.scratch/watsom-encoding-diagnostics/` or `docs/knowledge/pitfalls/` if a reusable pitfall is confirmed.
4. No changes to `decode.py` or `normalize.py` in this ticket.

## Answer

Audited all **56 fonts / 95 `fffd_source_codes`** across the 5 books using `.tmp/diagnostics_v2/` and direct PDF font/stream inspection (no changes made to `decode.py` or `normalize.py`).

### 1. Per-Book Summary

| Book | Raw `U+FFFD` | Fonts w/ `FFFD` | Source Codes | Font Subtypes |
| --- | ---: | ---: | ---: | --- |
| `Book_Dhama in1hand_web.pdf` | 4,626 | 14 | 38 | 11 `/Type1` (`ChulabhornLikitText-*`, 32 codes) + 3 `/Type0` (`DBGillSiamX-Light`, 6 codes) |
| `book_Saitrong_Luangta_web.pdf` | — | 20 | 34 | `/Type0` (`CordiaNew*`, `DBKingKaan-Bold`, `DBMahaChaiX`, `DBThaiTextX*`, `JSJindara-*`) |
| `Book_KaeFaoDoo_Web.pdf` | 820 | 9 | 9 | `/Type0` (`DBBradleyCurvedX-Bold`, `DBMahaChaiX`, `DBPenThaiX`, `DBThaiTextX*`, `JSJindara-*`) |
| `KarnRooTham.pdf` | 1,036 | 7 | 8 | `/Type0` (`DBBradleyCurvedX-Bold`, `DBThaiTextX*`, `JSJindara-*`) |
| `mindfulness-the-secret-to-introspection.pdf` | 1,088 | 6 | 6 | `/Type0` (`DBArtivistX`, `DBBradleyAngularX-Bold`, `DBKingKaan-Medium`, `DBThaiTextX*`) |
| **Total** | | **56** | **95** | |

### 2. Two Distinct Root Causes & Embedded Font Evidence

#### A. `/Type1` `ChulabhornLikitText-*` (11 fonts / 32 codes in `Book_Dhama in1hand_web.pdf`)
- Embedded `/FontFile3` (`/Type1C`), `/Encoding` `/Differences` **explicitly contains exact Unicode glyph names** while `/ToUnicode` maps those codes to `<FFFD>`.
- Complete verified mapping across all 11 subsets:
  - `Bold` (p.4): `01=/uni0E49.small`, `05=/uni0E48.small`, `19=/uni0E32`
  - `Bold` (p.1): `19=/uni0E48`
  - `Bold` (p.2): `18=/uni0E49.small`
  - `Light` (p.108): `89=/uni0E49.small`, `A8=/uni0E4A.narrow`, `AA=/uni0E4C.small`, `AB=/uni0E4D0E49`
  - `Light` (p.54): `12=/uni0E48`, `86=/uni0E48.small`, `A0=/uni0E49.small`, `AC=/uni0E4C.small`, `AE=/uni0E4A.small`, `B5=/uni0E4D.narrow`
  - `Light` (p.42): `0D=/uni0E48.small`, `15=/uni0E49.small`, `19=/uni0E4B.small`, `89=/uni0E4D`, `A7=/uni0E4D0E48`, `A8=/uni0E4A.narrow`
  - `Light` (p.17): `99=/uni0E4D`, `A1=/uni0E4D0E49`
  - `Medium` (p.30): `19=/uni0E4D`, `8E=/uni0E4D0E48`, `97=/uni0E4D0E49`
  - `Medium` (p.11): `8B=/uni0E4D`
  - `Medium` (p.30): `81=/uni0E4D`
  - `Medium` (p.73): `14=/uni0E48.small`, `8F=/uni0E4D`, `9B=/uni0E4D0E49`, `9F=/uni0E4D0E48`
- **Verdict: 100% deterministically recoverable** directly from `/Encoding` `/Differences` (parse `/uniXXXX`, strip `.small`/`.narrow` variant suffix, expand ligatures like `/uni0E4D0E48` → `U+0E4D U+0E48`).

#### B. `/Type0` (`/CIDFontType2`, `/CIDToGIDMap /Identity`) (45 fonts / 63 codes across all 5 books)
- **Every inspected embedded `/FontFile2` TTF subset has stripped both `cmap` and `post` tables** (only `OS/2`, `cvt `, `fpgm`, `glyf`, `head`, `hhea`, `hmtx`, `loca`, `maxp`, `name`, `prep` remain).
- All inspected `glyf` outlines for the `FFFD` CIDs are zero-advance above-base combining marks (`xMin < 0`, high `yMin`):
  - **Small ring (`nc=2`, e.g., `JSJindara-*` `0x00CD` `y=470..586` / `DB*` `0x0056`, `0x006C`, `0x00B5` `y=1642..2555`)**: consistently **nikhahit `ํ` (`U+0E4D`)** in context (`ตาบล` → `ตำบล`, `อาเภอ` → `อำเภอ`, `จากัด` → `จำกัด`, `คาตอบ` → `คำตอบ`, `ลาดับ` → `ลำดับ`, `ทาตน` → `ทำตน`, `ซ้า` → `ซ้ำ`, `น้า` → `น้ำ`).
  - **Tall narrow stroke (`nc=1`, e.g., `JSJindara-*` `0x007D`/`0x00C8` `y=688..820`, `DB*` `0x004C`/`0x00B0`/`0x00F7`)** and **upper looped mark (`nc=2`, e.g., `JSJindara-*` `0x007E`/`0x00C9`, `DB*` `0x004D`/`0x0051`/`0x00B1`/`0x00B4`)**: above-base tone marks (`่` / `้` / `์`).
- **Important caveat (subset corruption beyond `U+FFFD`)**: In `Book_Dhama in1hand_web` (`DBGillSiamX-Light`) and `book_Saitrong_Luangta_web` (`CordiaNew*`, `DBThaiTextX*`, `JSJindara-*`), neighboring *non-`FFFD`* characters in the same runs are already mis-mapped (e.g., `ที่่`, `ผู้้`, `คำำถำม`, `นื้้อในื`, `ธิ์ิ`). Those entries cannot be fixed cleanly by overriding `U+FFFD` alone.

### 3. Recommendation

1. **High-value, zero-guesswork fix**: Add a `/Type1` `/Differences`-based fallback for `U+FFFD` (and missing `ToUnicode`) entries whose `/Differences` contain explicit `/uniXXXX` / `/uniXXXXYYYY` glyph names. This cleanly recovers all **32 codes in `ChulabhornLikitText-*`** (`Book_Dhama in1hand_web.pdf`) with zero guessing.
2. **Outline-verified subset fix (optional / scoped)**: For `Book_KaeFaoDoo_Web.pdf`, `KarnRooTham.pdf`, and `mindfulness-the-secret-to-introspection.pdf`, `DB*` (`0x0056`, `0x006C`, `0x00B5`) and `JSJindara-*` (`0x00CD`) consistently represent `U+0E4D` (*nikhahit*). Scope any override strictly to verified `(font family, CID, outline fingerprint)` matches—never globally across unverified subsets.
3. **Leave unrecovered / OCR**: Leave `DBGillSiamX-Light` (`004C`/`004D`/`0051`) and the mis-mapped `book_Saitrong_Luangta_web` subsets (`CordiaNew*`, `DBThaiTextX*` `00B0`/`00B1`/`00B4`/`00F7`/`00F8`, `JSJindara-*` `007B`/`007D`/`007E`/`00B4`/`00C8`/`00C9`) visibly flagged as `U+FFFD` unless full glyph-shape/CMap reconstruction or OCR is performed.
