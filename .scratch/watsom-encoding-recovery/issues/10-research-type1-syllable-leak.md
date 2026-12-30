# 10: Forensic audit of the `/Type1` first-use syllable leak (`ChulabhornLikitText-*` and corpus scan)

**Type:** research

**Status:** resolved

**Scope:** All 13 PDFs in `/Volumes/Elements/watsom/book/` (5 contain `/Type1` fonts; 8 contain 0 `/Type1` fonts). Read-only audit using `.venv/bin/python3` (`pypdf` 6.21.4 + existing helpers in `src/thaipdftotext/extract.py`). Temporary scripts and JSON outputs are under `.tmp/type1_syllable_leak_audit/`.

## Answer

### 1. Verdict: `/Encoding` `/Differences` Is **100% Deterministic** and Completely Fixes the `/Type1` Syllable Leak

- **Affected corpus scope:** Out of 13 books in `/Volumes/Elements/watsom/book/`, **only `Book_Dhama in1hand_web.pdf`** has `/Type1` fonts whose `ToUnicode` CMap disagrees with `/Encoding` `/Differences` (or contains multi-codepoint Thai `ToUnicode` entries).
  - **5 books with `/Type1` fonts:**
    - `Book_Dhama in1hand_web.pdf`: **12** unique `/Type1` subsets (`11× QMCKBB+ChulabhornLikitText-{Light,Medium,Bold}`, `1× NDYSLH+ChulabhornLikitText-Regular`); **10 affected** (**73 disagreeing byte codes**, plus **32** `fffd_to_uni` codes already recovered by Ticket `02`).
    - `Bodhidharma.pdf`: 5 standard base-14 `/Type1` fonts (`Times-Roman`, `Times-Bold`, `Courier`, `Helvetica`, `ZapfDingbats`), no `ToUnicode`, 0 disagreements.
    - `WatchAndKnow.pdf`: 5 standard base-14 `/Type1` fonts, no `ToUnicode`, 0 disagreements.
    - `LuangTaHotline.pdf`: 9 `/Type1` fonts (`UPCC*`, `UPCD*`, `DBWittayu-*`, `DBJariyaTham-Bold`, `DBFongNam`, `PSL-ThaiCommon`), all non-`/uniXXXX` `/Differences` names, 0 `tu_only_thai_multi`.
    - `MindfulnessHandbook.pdf`: 7 `/Type1` fonts (`UPCD*`, `UPCMNumeric`, `SRFahMai9-Bold`, `PSL-Kittithada`, `DC-Palamongkol9-Bold`, `AksaramateeOS9-Bold`), all non-`/uniXXXX` `/Differences` names, 0 `tu_only_thai_multi`.
  - **8 books with 0 `/Type1` fonts:** `Book_KaeFaoDoo_Web.pdf`, `Book_Vimutidham.pdf`, `DailyPrayer.pdf`, `KarnRooTham.pdf`, `Satipattan.pdf`, `book_Saitrong_Luangta_web.pdf`, `manualOfSelfAwareness.pdf`, `mindfulness-the-secret-to-introspection.pdf`.

- **Why it currently leaks:** `recover_type1_fffd_differences()` in `src/thaipdftotext/extract.py` (lines 465–467) currently returns `tu_val` immediately whenever `tu_val is not None and "\ufffd" not in tu_val`, so it only consults `/Encoding` `/Differences` for `U+FFFD`/omitted codes and blindly trusts corrupted non-`FFFD` `ToUnicode` entries.

### 2. Breakdown of All 12 `/Type1` Subsets in `Book_Dhama in1hand_web.pdf`

| # | BaseFont | `ToUnicode` SHA8 | Pages | `match` | `fffd_to_uni` | `multi_tu_single_diff` | `single_tu_single_diff` | `single_tu_multi_diff` | Total Disagree |
| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | `/QMCKBB+ChulabhornLikitText-Light` | `0d668e97` | 54 | 67 | 6 | 13 | 3 | 2 | **18** |
| 2 | `/QMCKBB+ChulabhornLikitText-Bold` | `a10f8498` | 4 | 29 | 3 | 6 | 1 | 0 | **7** |
| 3 | `/QMCKBB+ChulabhornLikitText-Medium` | `079c482a` | 30 | 54 | 3 | 1 | 1 | 0 | **2** |
| 4 | `/QMCKBB+ChulabhornLikitText-Medium` | `9e3744f7` | 73 | 60 | 4 | 5 | 1 | 0 | **6** |
| 5 | `/QMCKBB+ChulabhornLikitText-Light` | `0fc9c208` | 108 | 83 | 4 | 5 | 1 | 1 | **7** |
| 6 | `/QMCKBB+ChulabhornLikitText-Bold` | `fc5ac753` | 1 | 19 | 1 | 3 | 1 | 0 | **4** |
| 7 | `/QMCKBB+ChulabhornLikitText-Medium` | `87f3dc33` | 30 | 56 | 1 | 5 | 1 | 0 | **6** |
| 8 | `/QMCKBB+ChulabhornLikitText-Light` | `718cc651` | 42 | 67 | 6 | 10 | 2 | 1 | **13** |
| 9 | `/QMCKBB+ChulabhornLikitText-Medium` | `5cdd4d4f` | 11 | 55 | 1 | 0 | 0 | 0 | **0** |
| 10 | `/QMCKBB+ChulabhornLikitText-Light` | `8c4126ee` | 17 | 74 | 2 | 3 | 1 | 0 | **4** |
| 11 | `/QMCKBB+ChulabhornLikitText-Bold` | `abdb4708` | 2 | 32 | 1 | 4 | 2 | 0 | **6** |
| 12 | `/NDYSLH+ChulabhornLikitText-Regular` | `a9fe13b6` | 1 | 0 | 0 | 0 | 0 | 0 | **0** |
| **Total** | | | | **596** | **32** | **55** | **14** | **4** | **73** |

#### Categories of the 73 Disagreements
1. **55 `multi_tu_single_diff` (first-use syllable leak on base consonants):** `/Encoding` `/Differences` holds the true single Unicode glyph name while `ToUnicode` leaked trailing marks from the glyph's first-use syllable cluster (e.g., `0x04 /uni0E0A` `ช` vs `ช้`; `0x16 /uni0E17` `ท` vs `ที่`; `0x1B /uni0E01` `ก` vs `กำ`; `0x9A /uni0E1D` `ฝ` vs `ฝั่`; `0xB8 /uni0E0D.less` `ญ` vs `ญุ`).
2. **14 `single_tu_single_diff_disagree` (wrong single codepoint in `ToUnicode`):** `/Encoding` `/Differences` holds the true mark/vowel while `ToUnicode` emitted a leaked vowel/tone mark from its first-use cluster:
   - `nikhahit` (`U+0E4D`) mis-mapped to `U+0E33` (`ำ`) in 4 subsets (`0d668e97:0x0B`, `a10f8498:0x1A`, `0fc9c208:0x84`, `abdb4708:0xA0`).
   - `sara aa` (`U+0E32`) mis-mapped to `U+0E33` (`ำ`) in `079c482a:0x18`.
   - `sara i/ii/ue/uu` (including `.narrower` variants) mis-mapped to `่`/`้`/`๋` in 9 codes (`0d668e97:0x13,0x9D`, `9e3744f7:0x15`, `fc5ac753:0x1A`, `87f3dc33:0x8A`, `718cc651:0x0A,0x1A`, `8c4126ee:0x94`, `abdb4708:0x19`).
3. **4 `single_tu_multi_diff` (legitimate multi-codepoint ligatures collapsed by `ToUnicode`):** `/uni0E4D0E48` (`ํ่`) and `/uni0E4D0E49` (`ํ้`) wrongly mapped to `<0E33>` (`ำ`) in `ToUnicode` (`0d668e97:0x8E,0xAA`, `0fc9c208:0xA4`, `718cc651:0x9B`). Together with 7 identical ligatures mapped to `U+FFFD` (already recovered by Ticket `02`), there are **11 legitimate multi-codepoint ligatures** in `/Differences` — all `/uni0E4D0E48` or `/uni0E4D0E49` — and **0** leaked multi-codepoint entries in `/Differences`.
4. **Variant suffixes:** `.less` and `.narrower` appear in disagreeing entries (`0xB8 /uni0E0D.less`, `0x0A /uni0E34.narrower`, `0x94 /uni0E37.narrower`). Existing `_UNI_GLYPH_NAME_RE = r"^uni((?:[0-9A-Fa-f]{4})+)(?:\.[A-Za-z0-9_]+)?$"` in `src/thaipdftotext/extract.py` already strips them cleanly.

### 3. Simulation Results (`Book_Dhama in1hand_web.pdf`, Preferring `/Differences` `/uniXXXX` Over `ToUnicode`)

Simulated by passing a custom rule into `extract_pdf(..., recovery_rules=...)` (no source modifications):
- **Pages changed:** `221 / 290`
- **`U+FFFD`:** `0 → 0`
- **Provenance:** `type1_fffd_differences` actions `4,598 → 20,999`; `recovered_runs` `4,817 → 19,685`; `recovered_chars` `5,277 → 23,753`; `pages_with_recovery` `237 → 242`.

#### Doubled-Mark Counts (Before vs After)

| Sequence | Before | After | Delta |
| --- | ---: | ---: | ---: |
| `ัั` | 609 | 0 | -609 |
| `้้` | 512 | 0 | -512 |
| `ำา` | 488 | 0 | -488 |
| `ิิ` | 344 | 0 | -344 |
| `่่` | 507 | 0 | -507 |
| `็็` | 208 | 0 | -208 |
| `ํา` | 175 | 641 | +466 |
| `๋๋` | 81 | 0 | -81 |
| `์์` | 49 | 0 | -49 |
| **Total** | **2,973** | **641** | **-2,332** |

Note: `ํา` (`U+0E4D U+0E32`, decomposed *sara am*) rises from `175` to `641` because `ToUnicode` had mis-mapped *nikhahit* (`U+0E4D`) to *sara am* (`U+0E33`). In the decoded text this is the exact glyph pair; `normalize.py` collapses `U+0E4D U+0E32` → `U+0E33` downstream.

#### Spot-Check Pages (`3, 8, 16, 19, 20`)

- **Page 3:**
  - Before: `“ธรรมะกำำามือเดีียว”  เป็็นกำารถอดีความจากำธรรมบรรยาย  หลััง | ทำาวัติริ  สวดสาธยายพริะส่ติริเช้้า-เย็น  เป็นการิให้้ข้้อคิดช้้้นำาช้้วิติ`
  - After: `“ธรรมะกํามือเดียว”  เป็นการถอดความจากธรรมบรรยาย  หลัง | ทําวัตร  สวดสาธยายพระสูตรเช้า-เย็น  เป็นการให้ข้อคิดชี้นําชีวิต`
- **Page 8:**
  - Before: `• คุณ์ภาพสติิ  (อ่อน) | • สติิริ่้อย่่กับกาย | • ริะลุึกริ่้  เฝั่้าด่กาย  ด่จิติ | • ริ่้ติัวแลุะทำาให้้ติ่อเนื่อง`
  - After: `• คุณภาพสติ  (อ่อน) | • สติรู้อยู่กับกาย | • ระลึกรู้  เฝ้าดูกาย  ดูจิต | • รู้ตัวและทําให้ต่อเนื่อง`
- **Page 16:**
  - Before: `ในขณะดำํำรงชีวิตอยู่เรำก็มีควำมแก่  มีควำมเจ็บไข้ไดำ้ป่วย  วิถีชีวิต | ปริะจำาวันเริาก็อย่่ในการิยื้อแย่งแข้่งด้`
  - After: `ในขณะดํารงชีวิตอยู่เราก็มีความแก่  มีความเจ็บไข้ได้ป่วย  วิถีชีวิต | ประจําวันเราก็อยู่ในการยื้อแย่งแข่งดี`
- **Page 19:**
  - Before: `รู้สึกว่ำแต่ละวันหนักใจ  ทุกข์ใจ  ปรุงแต่ง  อย่ำไปอยู่กับควำม | ห้นักอกห้นักใจเลุย  อย่าไปอย่่ในสิ่งท้่เริียกว่าโลุก`
  - After: `รู้สึกว่าแต่ละวันหนักใจ  ทุกข์ใจ  ปรุงแต่ง  อย่าไปอยู่กับความ | หนักอกหนักใจเลย  อย่าไปอยู่ในสิ่งที่เรียกว่าโลก`
- **Page 20:**
  - Before: `แติ่ถู้าสติิไม่ด้  ปัญญาไม่เกิด  จิติเริาก็แลุ่นไปในสังสาริวัฏท้่ | เริียกว่าวัฏสงสาริ  เข้้าไปในความคิดอาริมณ์์อย่่บ่อยๆ`
  - After: `แต่ถ้าสติไม่ดี  ปัญญาไม่เกิด  จิตเราก็แล่นไปในสังสารวัฏที่ | เรียกว่าวัฏสงสาร  เข้าไปในความคิดอารมณ์อยู่บ่อยๆ`

### 4. Recommended Ticket Design

1. **Extend existing `/Type1` recovery** (either update `recover_type1_fffd_differences()` or add a paired rule registered before/in place of it, e.g., `type1_differences_uni_override`) so that for any `/Type1` font whose `/Encoding` `/Differences` explicitly supplies a `/uniXXXX(.variant)` or `/uniXXXXXXXX` glyph name, the resolved `/Differences` value **overrides** `ToUnicode` whenever `tu_val != resolved` (keeping `U+FFFD` untouched for non-`/uni` or unmapped entries).
2. **Reuse existing `_UNI_GLYPH_NAME_RE` / `_resolve_uni_glyph_name()`** — no new regex or external dependency needed; `.less` / `.narrower` variants and `/uni0E4D0E48` / `/uni0E4D0E49` ligatures already resolve accurately.
3. **Add synthetic PDF unit tests** covering: (a) `multi_tu_single_diff` syllable leak (`ช` vs `ช้`), (b) `single_tu_single_diff` mis-mapped mark (`ี` vs `่` and `ํ` vs `ำ`), (c) legitimate `/uni0E4D0E48` ligature overriding `<0E33>`, and (d) `.narrower`/`.less` variant suffixes.
4. **Update golden/regression expectations** for `Book_Dhama in1hand_web.pdf` (221/290 pages change; zero impact on the other 12 books).
5. **Re-check `intracluster_space_detected` / `ํา` normalization** downstream — the `466` newly recovered `ํา` (`U+0E4D U+0E32`) pairs are genuine decomposed *sara am* sequences that `normalize.py` already handles.
