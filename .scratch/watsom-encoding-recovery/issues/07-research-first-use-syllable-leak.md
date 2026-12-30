# 07: Forensic audit of the "first-use syllable leak" hypothesis in Bucket C `/Type0` fonts

**Type:** research

**Status:** resolved

**Scope:** `Book_Dhama in1hand_web.pdf` (29 unique `/Type0` fonts; 5 affected) and `book_Saitrong_Luangta_web.pdf` (42 unique `/Type0` fonts; 23 affected). Read-only audit using `.venv/bin/python3` (`pypdf` + dev-only `fontTools` 4.69.1); temporary scripts and outputs kept under `.tmp/first_use_leak_audit/`.

## Answer

### 1. Verdict: Hypothesis Holds 100% for Multi-Codepoint Entries — **With Critical Single-Codepoint Caveats**

- **106/106 multi-codepoint Thai `/ToUnicode` entries** across both books (16 in `Book_Dhama in1hand_web.pdf`, 90 in `book_Saitrong_Luangta_web.pdf`) are **NOT genuine ligatures** — every single one is a single-glyph entry whose first codepoint is correct and whose trailing codepoint(s) leaked from the glyph's first-use syllable cluster:
  - **104/106** are single base consonants (`adv > 0`), including 4 normal `ฏ` descender glyphs for `ฏิ` (`yMin/upm = -0.158..-0.242` in `CordiaNew` and `JSJindara-*`).
  - **2/106** are **combining marks (`adv == 0`) with a leaked trailing `U+0E33` (*sara am*)**:
    - `Book_Dhama in1hand_web.pdf` `/QMCKBB+DBGillSiamX-Light` (`e3bb9d31`) `CID 004D` → `U+0E49 U+0E33` (`้ำ`), `nc=1`, `adv=0`, `y=[0.665, 0.790]` (high *mai tho* `U+0E49`).
    - `book_Saitrong_Luangta_web.pdf` `/QGULBB+JSJindara-Bold` (`00b9f9c1`) `CID 00C8` → `U+0E48 U+0E33` (`่ำ`), `nc=1`, `adv=0`, `y=[0.690, 0.813]` (high *mai ek* `U+0E48`).
  - **Additional affected font discovered in `Book_Dhama in1hand_web.pdf`:** `/NDYSLH+DBBradleyCurvedX-Bold` (`5aa1c8e7`, p.290) has 3 leaked `thai_multi` entries (`นั`, `ป่`, `วั`) and 0 `U+FFFD`.
- **HOWEVER, stripping leaked trailing marks alone does NOT produce clean Thai.** The exact same PDF subsetter defect also **mis-maps single-codepoint Thai CIDs** to the wrong codepoint from their first-use cluster (most often `U+0E48` *mai ek* or `U+0E33` *sara am*). A naive `val[0]` strip therefore leaves corrupted words and drops vowels/marks (e.g. `ภาคที่` → `ภาคท่`, `ชีวิต` → `ช่วิต`, `คำถาม` → `คำถำม`, `กับ` → `ก่บ`, `ผู้` → `ผ้`).

### 2. Affected Font Scope

| Book | Unique `/Type0` Fonts | Affected Fonts | `thai_multi` CIDs | `U+FFFD` CIDs | `U+FFFD` Occurrences |
| --- | ---: | ---: | ---: | ---: | ---: |
| `Book_Dhama in1hand_web.pdf` | 29 | 5 (`4× DBGillSiamX-Light`, `1× DBBradleyCurvedX-Bold`) | 16 (15 base + 1 mark) | 6 | 28 |
| `book_Saitrong_Luangta_web.pdf` | 42 | 23 (`DBThaiTextX*`, `DBBradleyCurvedX-Bold`, `DBMahaChaiX`, `CordiaNew*`, `JSJindara-*`, `DBKingKaan-Bold`) | 90 (89 base + 1 mark) | 34 | 8,038 |

Note: `/PXKFND+DBKingKaan-Bold` and `/SBOXDX+DBKingKaan-Bold` share identical `/ToUnicode` CMap `944d36ef`.

### 3. Confirmed Mis-Mapped Single-Codepoint CIDs (Cross-Glyph Leakage)

| Book | Font(s) | CID | Current `/ToUnicode` | Actual Glyph | Example |
| --- | --- | --- | --- | --- | --- |
| `Book_Dhama in1hand_web.pdf` | `DBGillSiamX-Light` (`CSSEND+`, `ZKOMXJ+`, `NDYSLH+`) | `003C` | `U+0E48` (`่`) | `U+0E35` (`ี`) | `ภาคที่` → `ภาคท่`, `ชีวิต` → `ช่วิต` |
| `book_Saitrong_Luangta_web.pdf` | `DBKingKaan-Bold` (4 subsets), `DBMahaChaiX` (`PXKFND+`, `SBOXDX+`) | `003E` | `U+0E33` (`ำ`) | `U+0E32` (`า`) | `คำถาม` → `คำถำม` |
| `book_Saitrong_Luangta_web.pdf` | `XUMBVN+JSJindara-Normal`, `SBOXDX+JSJindara-Bold`, `QGULBB+JSJindara-Normal` | `00CD` | `U+0E33` (`ำ`) | `U+0E4D` (`ํ`, *nikhahit*, `adv=0`) | `ลำบาก` / `สำหรับ` / `คำถาม` |
| `book_Saitrong_Luangta_web.pdf` | `XUMBVN+JSJindara-Normal` | `00B3`, `00B7`, `00B9` | `U+0E48` (`่`) | `ั` (`U+0E31`), `ี` (`U+0E35`), `ื` (`U+0E37`) | `กับ` → `ก่บ`, `เกี่ยว` → `เก่ยว` |
| `book_Saitrong_Luangta_web.pdf` | `PXKFND+JSJindara-Bold` (`00B7`), `SBOXDX+JSJindara-Bold` (`00B6`) | `00B7`, `00B6` | `U+0E48` (`่`) | `ี` (`U+0E35`), `ิ` (`U+0E34`) | Same-shape diff-CP in `glyf` |
| `book_Saitrong_Luangta_web.pdf` | `XUMBVN+DBThaiTextX` | `00A0`, `00A2`, `00A4` | `่`, `ื`, `้` | Mis-assigned vowel/tone slots | `ผู้` → `ผ้` |
| `book_Saitrong_Luangta_web.pdf` | `XUMBVN+CordiaNew` | `0114`, `0118`/`011A` | `่`, `ี`/`้` | Mis-assigned vowel/tone slots | `ปฏิบัติ` → `ป็ฏิบ่ติ` |

### 4. What the 40 Remaining `U+FFFD` CIDs Actually Are (`glyf` + Contexts)

**`Book_Dhama in1hand_web.pdf` (6 CIDs, 28 occurrences):**
- **3× `004C`** (15 occurrences): high *mai ek* (`U+0E48`, `nc=1`, `adv=0`, `y=[0.665, 0.760]`, `w=0.039`).
- **1× `004D`** (`ZKOMXJ+`, 5 occurrences): high *mai tho* (`U+0E49`, `nc=1`, `adv=0`, `y=[0.665, 0.790]`, `w=0.185`).
- **2× `0051`** (`CSSEND+`, `ZKOMXJ+`, 8 occurrences): *nikhahit* (`U+0E4D`, `nc=2`, nested ring, `adv=0`, `y=[0.460, 0.606]`, `w=0.146`).

**`book_Saitrong_Luangta_web.pdf` (34 CIDs, 8,038 occurrences):**
- **1× base glyph (4,794 occurrences = 59.6% of all `U+FFFD` in the book):** `XUMBVN+JSJindara-Normal` `00B4` (`nc=1`, `adv=264`, `y=[0.000, 0.386]`, `w=0.209`) = *sara aa* (`า`, `U+0E32`).
- **12× *nikhahit* rings (`U+0E4D`, 1,304 occurrences):** `DBKingKaan-Bold` `0056` (4 subsets), `DBMahaChaiX` `0056` (2), `JSJindara-Normal` `00CD` (2), `JSJindara-Bold` `00CD` (3), `JSJindara-Italic` `00CD` (1).
- **1× low *mai tho* trap (`U+0E49`, 1 occurrence):** `XUMBVN+DBThaiTextX` `00F8` (`nc=2`, nested, `adv=0`, `y=[0.387, 0.554]`, `w=0.242`) passes a naive bbox ring check (`aspect=1.45`) but context `ผู้้[00F8=]ใฝ่่ธรร` proves it is *mai tho* (`U+0E49`), **not** *nikhahit*.
- **11× *mai tho* (`U+0E49`):** `DBThaiTextX*` `00B1`/`00B4`, `CordiaNew*` `0128`/`012B`/`0148`, `JSJindara-Normal` `007E`/`00C9`, `JSJindara-Bold` `00C9`.
- **9× *mai ek* (`U+0E48`):** `DBThaiTextX` `00B0`, `DBThaiTextX-Light` `00F7`, `CordiaNew` `0127`, `JSJindara-Normal` `007D`/`00C8`, `JSJindara-Italic` `00C8`, `JSJindara-Bold` `00C8`.

### 5. Simulation Spot-Check (Stripping `val[0]` Only)

Simulated stripping trailing leaked codepoints on pages `82, 109, 219, 269, 290` (`Book_Dhama in1hand_web.pdf`) and `1, 3, 6, 10, 15, 108, 270` (`book_Saitrong_Luangta_web.pdf`):
- **Cleanest wins:** `Book_Dhama in1hand_web.pdf` p.219 (`อุปาทานขันธ์ทังห้าเป็นตัวทุกข์`), p.290 (`วั ด ป่ า โ ส ม พ นั ส`); `book_Saitrong_Luangta_web.pdf` p.108 (`PXKFND+JSJindara-Normal`) and p.270 (`SBOXDX+JSJindara-Normal`) become mostly readable **except** `ทาไม` / `คำำถำม` headings.
- **Still broken without single-codepoint outline recovery:** `Book_Dhama` p.82 (`ท่`), p.269 (`อารมณ์ช่วิต`); `book_Saitrong` p.1 (`ผ้ใฝ่ธรรม`), p.6 (`หมวดคำถมท่วไป ... เก่ยวก่บกรปฏิบ่ติธรรม`), p.10 (`คำำถำมที่ ๑ อยู่ก่บสมมติ...`).

### 6. Recommended Next Step / Ticket Design

**Do NOT ship a standalone "strip trailing marks from multi-codepoint `/ToUnicode`" rule** — it silently hides the symptom while leaving wrong single-codepoint marks (`003C`, `003E`, `00B3`, `00B7`, `00CD`, etc.) in place.

Instead, design **one outline-keyed `/Type0` recovery ticket** scoped to verified Bucket C font families (using embedded `glyf` raw-outline SHA-256 fingerprints derived offline with `fontTools`, matching Ticket `03`'s zero-runtime-dep pattern):
1. Recover **every** affected CID (`U+FFFD`, `thai_multi`, **and** mis-mapped single-codepoint marks/vowels) strictly by matching its raw `glyf` outline SHA-256 against a verified family reference table (built from clean subsets of the same font family, e.g., `DBGillSiamX-Light`, `JSJindara-*`, `DBThaiTextX*`, `CordiaNew*`, `DBKingKaan-Bold`, `DBMahaChaiX`, `DBBradleyCurvedX-Bold`).
2. Keep `nikhahit` bbox checks strictly secondary to exact outline hashes (since `DBThaiTextX` `00F8` passes the bbox window despite being *mai tho*).
3. Leave any unmatched glyph visibly flagged as `U+FFFD` rather than guessing.
