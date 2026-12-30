# 04: Forensic audit of symbol-mapped `ToUnicode` fonts

**Type:** research

**What to build:** Conduct an evidence-first forensic audit across the three symbol-mapped `ToUnicode` books—`LuangTaHotline.pdf` (91 pages, 10 fonts), `MindfulnessHandbook.pdf` (56 pages, 7 fonts, 1 missing `ToUnicode`), and `Satipattan.pdf` (73 pages, 24 fonts collected inside `/Form` XObjects)—without modifying extraction behavior yet.

Produce a font-level inventory comparing each font's `ToUnicode` CMap, `/Encoding`/`/Differences` Mac symbol glyph names (such as `/nbspace`, `/notequal`, `/approxequal`, `/lozenge`, `/pi`, `/integral`, `/radical`, `/summation`, `/apple`), raw content-stream bytes, and embedded font outlines. Determine whether the encoding follows a consistent deterministic mapping across fonts/subsets or varies per font, and list the exact proposed verified-font list and mapping rules (plus any unrecoverable fonts) for human approval before Ticket `05` starts.

Record findings under `## Answer` in this file and set `Status: resolved` when complete (per `docs/agents/issue-tracker.md`).

**Blocked by:** None (can start immediately).

**Status:** resolved

- [x] A font-level inventory covers every font across `LuangTaHotline.pdf`, `MindfulnessHandbook.pdf`, and `Satipattan.pdf` (including all 24 `/Form` XObject fonts), recording `BaseFont`, `Subtype`, `Encoding`/`Differences`, `has_to_unicode`, and embedded font outline availability.
- [x] Representative raw content-stream runs are compared side-by-side with `ToUnicode` outputs and embedded outlines to verify exact code-to-Thai mappings (describing the defect accurately as symbol-mapped `ToUnicode`, not unverified "MacThai mojibake").
- [x] The audit determines whether a single deterministic rule applies across all fonts or if recovery must be scoped per font/subset/outline hash, and proposes an explicit verified-font list for human sign-off.
- [x] Any font lacking verifiable evidence (inconsistent `ToUnicode` or missing embedded outlines) is explicitly listed as unrecoverable without manual mapping or OCR.
- [x] Full audit report is appended under `## Answer`, confirmed reusable pitfalls are captured in `docs/knowledge/pitfalls/`, and `Status:` is updated to `resolved`.

## Answer

Audited all **41 unique font objects** across `LuangTaHotline.pdf` (91 pages, 10 fonts), `MindfulnessHandbook.pdf` (56 pages, 7 fonts), and `Satipattan.pdf` (73 pages, 24 fonts—all inside `/Form` XObjects) using `.venv/bin/python3` and `.tmp/audit_symbol_mapped.py` / `.tmp/analyze_symbol_mappings.py` / `.tmp/test_macthai_hypothesis.py` (no changes made to `src/` or `tests/`). Full JSON inventory saved at `.tmp/symbol_audit/font_inventory.json`.

### 1. Root Cause & Key Finding

These three books exhibit **symbol-mapped `ToUnicode` output caused by MacRoman-reencoded MacThai `/Type1` fonts** (38 of 41 fonts):

1. Every affected font is a `/Type1` subset embedding a CFF stream (`/FontFile3`) with a custom `/Encoding` `/Differences` array (no `/BaseEncoding`) and a matching `/ToUnicode` CMap.
2. The PDF producer/subsetter assigned **arbitrary compact subset byte codes** (including control bytes `0x02..0x1F`) to glyphs, so **raw content-stream bytes vary per font subset and MUST NOT be decoded directly as TIS-620/MacThai**.
3. However, the **glyph names** in `/Encoding` `/Differences` and the **destination code points** in `/ToUnicode` are **100% MacRoman-encoded names/values for the underlying MacThai bytes**:
   - Standard Thai + digits: MacRoman bytes `0xA1..0xFB` map directly to TIS-620 / `cp874` (`U+0E01..U+0E5B`), including `/apple` (`U+F8FF`, MacRoman `0xF0`) → `๐` (`U+0E50`) and `/nbspace` (`U+00A0`, MacRoman `0xCA`) → `ส` (`U+0E2A`).
   - One Greek/Math Unicode alias appears in `/ToUnicode`: `/mu` emits `U+03BC` (Greek small mu) rather than `U+00B5` (micro sign); it maps to MacRoman `0xB5` → `ต` (`U+0E15`).
   - Extended/positional MacThai slots in `0x83..0x9F`, `0xDD`, `0xFE` hold shifted tone marks, vowels, descless consonants, and punctuation (verified in context below).
4. **Embedded font outline caveat:** `fontTools` is not installed in `.venv`, so CFF charstring outlines inside `/FontFile3` were not parsed geometrically in this audit. Every font's `/FontFile3` availability, length, and SHA-256 prefix are recorded below; visual rendering spot-checks are requested for the 3 punctuation/rare edge cases (`0x82`, `0x8D`/`0x8E`, `0xDD`) before enabling Ticket `05`.

### 2. Determinism Verdict: Single Rule (Not Per-Font Table) — Scoped to Verified Fonts

- Across all **41 font objects**, there are **161 distinct `(glyph_name, ToUnicode)` pairs**: **56 ASCII** (identity) and **105 non-ASCII**.
- **104 of 105 non-ASCII pairs** map **1-to-1 with zero conflicts** to a unique MacRoman byte `0x82..0xFE`.
- The remaining **1 pair** is `/circle` → `U+25CB` (`○`), belonging solely to the 2 `/Type3` bullet fonts (`LuangTaHotline.pdf` `obj:291:0` and `Satipattan.pdf` `obj:2190:0`).
- Therefore, **a single deterministic recovery rule** applies to all verified MacRoman-reencoded MacThai fonts—**keyed on each character's `/ToUnicode` value (or `/Differences` glyph name), NOT on raw content-stream bytes**.
- To avoid false positives on normal English/symbol/Thai PDFs, Ticket `05` **must** scope activation to fonts explicitly confirmed as symbol-mapped MacRoman-reencoded MacThai (e.g., via verified font hash/list or strict font-level `/Differences` Mac symbol signature, never as a global plain-text post-process).

### 3. Side-by-Side Raw Stream vs. `ToUnicode` vs. Decoded Thai

| Book (Page / Font) | Raw Content Stream (`BT..ET`) | `ToUnicode` / Extracted | MacRoman Bytes | Decoded Thai |
| --- | --- | --- | --- | --- |
| `LuangTaHotline.pdf` p.1 (`/T1_0`, `obj:365:0`) | `(\221\245\254)Tj` (`91 A5 AC`) | `‚¥¬` (`U+201A U+00A5 U+00AC`) | `E2 B4 C2` | `โดย` |
| `LuangTaHotline.pdf` p.1 (`/T1_1`, `obj:368:0`) | `(\002. \241 \300 \215 \252)Tj` | `\xa0. ¡ À “ ª` | `CA . C1 CB D2 BB` | `ส. มหาป` |
| `MindfulnessHandbook.pdf` p.1 (`/F1`, `obj:215:0`) | `(\xc0)Tj ... (\x02)Tj ... (\xab)Tj ... (\xdf)Tj ... (\xe6\xe0)Tj` | `À ≈ « ß æà` | `CB C5 C7 A7 BE E0` | `หลวงพ่อเท` |
| `MindfulnessHandbook.pdf` p.2 (`/F1`, `obj:215:0`) | ISBN digits | `˘˜¯-ˆÒˆ-˜\uf8ffÙ˘-ÒÙ-Ù` | `F9 F7 F8-F6 F1 F6-F7 F0 F4 F9-F1 F4-F4` | `๙๗๘-๖๑๖-๗๐๔๙-๑๔-๔` |
| `Satipattan.pdf` p.1 (`/Xf1` `/F1`, `obj:239:0`) | `(\x02)Tj (\xf1)Tj ( \xb0 \x8c \xae)Tj` | `Ωñ ° „ ®` | `BD F1 A1 E3 A8` | `ฝึกใจ` |

### 4. Exact Verified Mapping Rules (Proposed for Human Approval)

1. **ASCII `0x20..0x7E`**: Identity (zero conflicts across all 41 fonts).
2. **MacRoman → TIS-620 (`cp874`) for bytes `0xA1..0xFB`**:
   - Convert `ToUnicode` char → MacRoman byte (`mac_roman` codec, plus explicit alias `U+03BC` `/mu` → `0xB5`).
   - Decode MacRoman byte via `cp874` (`U+0E01..U+0E5B`).
3. **Extended / Positional MacThai Slots (`0x83..0x9F`, `0xDD`, `0xFE`)**:

| MacRoman Byte | Glyph Name | `ToUnicode` | Count | Sample Context | Proposed Thai Unicode | Confidence |
| --- | --- | --- | ---: | --- | --- | --- |
| `0x82` | `/Ccedilla` | `U+00C7` (`Ç`) | 1 | `Satip:p72` `ที่ขาขวา<82>\nให้รู้` | **UNVERIFIED (leave flagged)** | Needs visual check |
| `0x83` | `/Eacute` | `U+00C9` (`É`) | 56 | `ใฝ<83>ธรรม` | `U+0E48` (`่`, low-left *mai ek*) | High |
| `0x84` | `/Ntilde` | `U+00D1` (`Ñ`) | 123 | `เป<84>าหมาย`, `ป<84>องกัน` | `U+0E49` (`้`, low-left *mai tho*) | High |
| `0x85` | `/Odieresis` | `U+00D6` (`Ö`) | 25 | `แป<85>ปเดียว`, `ปุ<85>บ` | `U+0E4A` (`๊`, low-left *mai tri*) | High |
| `0x86` | `/Udieresis` | `U+00DC` (`Ü`) | 1 | `ใส<88>ปุ<86>ย` | `U+0E4B` (`๋`, low-left *mai chattawa*) | High |
| `0x88` | `/agrave` | `U+00E0` (`à`) | 8,529 | `กลุ<88>ม`, `แห<88>ง` | `U+0E48` (`่`, low *mai ek*) | High |
| `0x89` | `/acircumflex` | `U+00E2` (`â`) | 8,358 | `ผู<89>`, `ข<89>อมูล` | `U+0E49` (`้`, low *mai tho*) | High |
| `0x8A` | `/adieresis` | `U+00E4` (`ä`) | 22 | `กรุ<8A>ป`, `แว<8A>บ` | `U+0E4A` (`๊`, low *mai tri*) | High |
| `0x8B` | `/atilde` | `U+00E3` (`ã`) | 4 | `อ<8B>อ`, `เต<8B>า`, `จ<8B>อม` | `U+0E4B` (`๋`, low *mai chattawa*) | High |
| `0x8C` | `/aring` | `U+00E5` (`å`) | 1,338 | `พิมพ<8C>`, `แลนด<8C>` | `U+0E4C` (`์`, *thanthakhat*) | High |
| `0x8D` | `/ccedilla` | `U+00E7` (`ç`) | 233 | `<8D>คาใจ<8E>` | `U+201C` (`“`, left double quote) | Confirm visually |
| `0x8E` | `/eacute` | `U+00E9` (`é`) | 233 | `<8D>คาใจ<8E>` | `U+201D` (`”`, right double quote) | Confirm visually |
| `0x90` | `/ecircumflex` | `U+00EA` (`ê`) | 3 | `อินฺทป<90>ฺโญ`, `ป<90>ฺญา` | `U+0E0D` (`ญ`, descless *yo ying*) | High |
| `0x92` | `/iacute` | `U+00ED` (`í`) | 920 | `ป<92>ญโญ`, `ป<92>ญหา` | `U+0E31` (`ั`, left *mai han-akat*) | High |
| `0x93` | `/igrave` | `U+00EC` (`ì`) | 1,586 | `เป<93>น` | `U+0E47` (`็`, left *maitaikhu*) | High |
| `0x94` | `/icircumflex` | `U+00EE` (`î`) | 63 | `เป<94>ด`, `อิติป<94>โส` | `U+0E34` (`ิ`, left *sara i*) | High |
| `0x95` | `/idieresis` | `U+00EF` (`ï`) | 93 | `ป<95>ติ`, `๔๐ ป<95>` | `U+0E35` (`ี`, left *sara ii*) | High |
| `0x96` | `/ntilde` | `U+00F1` (`ñ`) | 200 | `ฝ<96>ก` | `U+0E36` (`ึ`, left *sara ue*) | High |
| `0x97` | `/oacute` | `U+00F3` (`ó`) | 15 | `ฝ<97>น` | `U+0E37` (`ื`, left *sara uee*) | High |
| `0x98` | `/ograve` | `U+00F2` (`ò`) | 24 | `ฝ<92><98>ง` (`ฝั่ง`) | `U+0E48` (`่`, high-left *mai ek*) | High |
| `0x99` | `/ocircumflex` | `U+00F4` (`ô`) | 5 | `ป<92><99>น`, `แฮปป<95><99>แลนด<8C>` | `U+0E49` (`้`, high-left *mai tho*) | High |
| `0x9A` | `/odieresis` | `U+00F6` (`ö`) | 9 | `ป<92><9A>บ` (`ปั๊บ`) | `U+0E4A` (`๊`, high-left *mai tri*) | High |
| `0x9F` | `/udieresis` | `U+00FC` (`ü`) | 4 | `สุฏ<9F>ุ`, `ทิฏ<9F>ุชุกรรม` | `U+0E10` (`ฐ`, descless *tho than*) | High |
| `0xDD` | `/guilsinglright` | `U+203A` (`›`) | 6 | `๐๒ <DD> ๗๒๙ <DD> ๔๓๘๒` | `U+2013` (`–`, en-dash) | Confirm visually |
| `0xFE` | `/ogonek` | `U+02DB` (`˛`) | 2 | `สุฏ<FE><9F>ุ` (`สุฏฺฐุ`) | `U+0E3A` (`ฺ`, *phinthu*) | High |

### 5. Complete Font-Level Inventory (41 Unique Font Objects)

Summary: **37 verified MacThai `/Type1` fonts**, **1 verified except `0x82` (`/DGBDFN+UPCDLight` in `Satipattan.pdf`)**, **2 non-Thai `/Type3` circle-bullet fonts**, **1 non-Thai `/Type1` `/WinAnsiEncoding` numeric font (missing `ToUnicode`)**, **0 unrecoverable/unknown fonts**.

#### `LuangTaHotline.pdf` (91 pages, 10 page-level fonts)
| Ref | `BaseFont` | `Subtype` | Enc / Diffs | `ToUnicode` (entries / sha) | Embedded Outline | Pages | Status |
| --- | --- | --- | --- | --- | --- | ---: | --- |
| `obj:365:0` | `/AIJNPA+UPCCLight` | `/Type1` | custom / 150 | Yes (150 / `e2d30b2f9c998559`) | `/FontFile3` (15,532 B) | 87 | Verified (98 non-ASCII) |
| `obj:368:0` | `/AIJPCN+UPCCBold` | `/Type1` | custom / 116 | Yes (116 / `7000e67c16a09e6c`) | `/FontFile3` (12,367 B) | 86 | Verified (91 non-ASCII) |
| `obj:371:0` | `/AIJPJC+DBWittayu-Normal` | `/Type1` | custom / 46 | Yes (46 / `80e43c6f3f291e34`) | `/FontFile3` (3,697 B) | 6 | Verified (44 non-ASCII) |
| `obj:374:0` | `/AIKABJ+DBJariyaTham-Bold` | `/Type1` | custom / 20 | Yes (20 / `ac867c08e7ca959d`) | `/FontFile3` (2,449 B) | 1 | Verified (18 non-ASCII) |
| `obj:282:0` | `/AIKJJL+DBFongNam` | `/Type1` | custom / 48 | Yes (48 / `70534144f6bbcf99`) | `/FontFile3` (4,211 B) | 1 | Verified (47 non-ASCII) |
| `obj:285:0` | `/AILCMK+DBWittayu-Medium` | `/Type1` | custom / 30 | Yes (30 / `7da6dbd2a752119b`) | `/FontFile3` (2,535 B) | 1 | Verified (30 non-ASCII) |
| `obj:284:0` | `/AILDJD+DBWittayu-Bold` | `/Type1` | custom / 3 | Yes (3 / `4e90fe15b750d2e4`) | `/FontFile3` (463 B) | 1 | Verified (ASCII-only) |
| `obj:286:0` | `/AIPDAO+UPCDLight` | `/Type1` | custom / 10 | Yes (10 / `b2f92c26675e1198`) | `/FontFile3` (864 B) | 85 | Verified (ASCII-only) |
| `obj:292:0` | `/AOCCKK+PSL-ThaiCommon` | `/Type1` | custom / 36 | Yes (36 / `0a9951f1d300db07`) | `/FontFile3` (3,503 B) | 1 | Verified (35 non-ASCII) |
| `obj:291:0` | `(none)` | `/Type3` | custom / 1 | Yes (1 / `26c3c930ef2231c6`) | None | 1 | Leave untouched (`/circle` bullet) |

#### `MindfulnessHandbook.pdf` (56 pages, 7 page-level fonts)
| Ref | `BaseFont` | `Subtype` | Enc / Diffs | `ToUnicode` (entries / sha) | Embedded Outline | Pages | Status |
| --- | --- | --- | --- | --- | --- | ---: | --- |
| `obj:215:0` | `/LEACDJ+UPCDLight` | `/Type1` | custom / 105 | Yes (105 / `c7bb2e80458358ee`) | `/FontFile3` (11,716 B) | 56 | Verified (91 non-ASCII) |
| `obj:224:0` | `/LEACFK+SRFahMai9-Bold` | `/Type1` | custom / 1 | Yes (1 / `ab108ddfebb59886`) | `/FontFile3` (238 B) | 28 | Verified (ASCII-only) |
| `obj:233:0` | `/LEACOI+PSL-Kittithada` | `/Type1` | custom / 17 | Yes (17 / `063e71e670d25dfc`) | `/FontFile3` (1,338 B) | 1 | Verified (17 non-ASCII) |
| `obj:199:0` | `/LEADCI+DC-Palamongkol9-Bold` | `/Type1` | custom / 1 | Yes (1 / `9e796dba7f9df692`) | `/FontFile3` (206 B) | 28 | Verified (ASCII-only) |
| `obj:187:0` | `/LEADDI+AksaramateeOS9-Bold` | `/Type1` | custom / 1 | Yes (1 / `a6a22acb1d93a568`) | `/FontFile3` (233 B) | 28 | Verified (ASCII-only) |
| `obj:188:0` | `/LEADEJ+UPCDBold` | `/Type1` | custom / 60 | Yes (60 / `7ec9c2f64726779c`) | `/FontFile3` (6,281 B) | 21 | Verified (56 non-ASCII) |
| `obj:225:0` | `/LEACHK+UPCMNumeric` | `/Type1` | `/WinAnsiEncoding` / 0 | No (0) | `/FontFile3` (1,664 B) | 56 | Leave untouched (digits 0–9 only) |

#### `Satipattan.pdf` (73 pages, 24 `/Form` XObject fonts)
| Ref | `BaseFont` | `Subtype` | Enc / Diffs | `ToUnicode` (entries / sha) | Embedded Outline | Pages | Status |
| --- | --- | --- | --- | --- | --- | ---: | --- |
| `obj:239:0` | `/DABIBP+PSL-ThaiCommon` | `/Type1` | custom / 52 | Yes (52 / `e896e0ef6fcd5a80`) | `/FontFile3` (5,775 B) | 6 | Verified (51 non-ASCII) |
| `obj:238:0` | `/DABKBE+PSL-Display` | `/Type1` | custom / 38 | Yes (38 / `c8642b016e3e53ed`) | `/FontFile3` (2,647 B) | 35 | Verified (26 non-ASCII) |
| `obj:1966:0` | `/DABKGI+UPCCBold` | `/Type1` | custom / 41 | Yes (41 / `b8c17656ab2c9867`) | `/FontFile3` (4,367 B) | 2 | Verified (39 non-ASCII) |
| `obj:283:0` | `/DABNKL+UPCCLight` | `/Type1` | custom / 108 | Yes (108 / `dc48f0e7e5633b44`) | `/FontFile3` (10,722 B) | 2 | Verified (66 non-ASCII) |
| `obj:1965:0` | `/DABOEC+DBFongNam` | `/Type1` | custom / 47 | Yes (47 / `238228c6ba7c1263`) | `/FontFile3` (4,142 B) | 1 | Verified (46 non-ASCII) |
| `obj:249:0` | `/DACONN+UPCDLight` | `/Type1` | custom / 105 | Yes (105 / `a99fe7531aa34684`) | `/FontFile3` (11,751 B) | 31 | Verified (91 non-ASCII) |
| `obj:241:0` | `/DACPEC+UPCDBold` | `/Type1` | custom / 106 | Yes (106 / `c504df64ae505706`) | `/FontFile3` (11,305 B) | 32 | Verified (88 non-ASCII) |
| `obj:248:0` | `/DAGDCG+PSL-ThaiCommonBold` | `/Type1` | custom / 58 | Yes (58 / `6152a7b2d974f55c`) | `/FontFile3` (6,289 B) | 26 | Verified (57 non-ASCII) |
| `obj:1924:0` | `/DAGDDI+UPCABold` | `/Type1` | custom / 5 | Yes (5 / `b2a491ce4558b9fb`) | `/FontFile3` (547 B) | 3 | Verified (1 non-ASCII) |
| `obj:240:0` | `/DAGIDM+PSL-DisplayBold` | `/Type1` | custom / 29 | Yes (29 / `055f2bd096d86318`) | `/FontFile3` (2,256 B) | 32 | Verified (17 non-ASCII) |
| `obj:2168:0` | `/DGAMBA+PSL-Display` | `/Type1` | custom / 37 | Yes (37 / `e482bc8f7a06b20f`) | `/FontFile3` (2,489 B) | 35 | Verified (31 non-ASCII) |
| `obj:2222:0` | `/DGAMLH+UPCABold` | `/Type1` | custom / 5 | Yes (5 / `aa79c2d49bcca17c`) | `/FontFile3` (752 B) | 4 | Verified (2 non-ASCII) |
| `obj:2171:0` | `/DGBCFC+PSL-DisplayBold` | `/Type1` | custom / 29 | Yes (29 / `d7498b614fdde30b`) | `/FontFile3` (2,256 B) | 33 | Verified (17 non-ASCII) |
| `obj:2188:0` | `/DGBDFN+UPCDLight` | `/Type1` | custom / 107 | Yes (107 / `b77b9a218559f14b`) | `/FontFile3` (11,715 B) | 34 | Verified **except `0x82` (1 hit, p.72)** |
| `obj:2201:0` | `/DGBDND+UPCDBold` | `/Type1` | custom / 108 | Yes (108 / `aacd0d0f309275cc`) | `/FontFile3` (11,507 B) | 33 | Verified (89 non-ASCII) |
| `obj:2170:0` | `/DGBEKN+PSL-ThaiCommon` | `/Type1` | custom / 66 | Yes (66 / `c6ae842f896dc531`) | `/FontFile3` (7,309 B) | 10 | Verified (63 non-ASCII) |
| `obj:2187:0` | `/DGBIPK+PSL-ThaiCommonBold` | `/Type1` | custom / 64 | Yes (64 / `71a929e89f101ea7`) | `/FontFile3` (6,814 B) | 22 | Verified (62 non-ASCII) |
| `obj:2239:0` | `/DGBJPF+DBSteel-Normal` | `/Type1` | custom / 9 | Yes (9 / `f34ddb740130dc1e`) | `/FontFile3` (776 B) | 16 | Verified (ASCII-only) |
| `obj:2186:0` | `/DJKMIL+UPCCLight` | `/Type1` | custom / 67 | Yes (67 / `e1d395c21c0dea92`) | `/FontFile3` (7,146 B) | 2 | Verified (56 non-ASCII) |
| `obj:2169:0` | `/DJKNCC+UPCCBold` | `/Type1` | custom / 29 | Yes (29 / `3de2aa488cd17c93`) | `/FontFile3` (3,300 B) | 3 | Verified (27 non-ASCII) |
| `obj:2206:0` | `/DJLBKB+DBThaiTextBold` | `/Type1` | custom / 28 | Yes (28 / `6dc3bb34bae0dbee`) | `/FontFile3` (2,659 B) | 1 | Verified (24 non-ASCII) |
| `obj:2185:0` | `/DJMGPN+PSL-KittithadaBold` | `/Type1` | custom / 14 | Yes (14 / `8878767d55e9ec02`) | `/FontFile3` (1,059 B) | 1 | Verified (13 non-ASCII) |
| `obj:2189:0` | `/DJMHOH+PSL-ChalalaiClassic` | `/Type1` | custom / 3 | Yes (3 / `6f044c8dc342aeb7`) | `/FontFile3` (411 B) | 1 | Verified (1 non-ASCII) |
| `obj:2190:0` | `(none)` | `/Type3` | custom / 1 | Yes (1 / `26c3c930ef2231c6`) | None | 2 | Leave untouched (`/circle` bullet) |

### 6. Unrecoverable / Excluded / Needs-Human-Check List

- **Unrecoverable fonts:** **0** of 41.
- **Excluded (non-symbol-mapped, leave untouched):**
  - `LuangTaHotline.pdf` `obj:291:0` (`/Type3`, `/circle` → `○` bullet)
  - `Satipattan.pdf` `obj:2190:0` (`/Type3`, `/circle` → `○` bullet)
  - `MindfulnessHandbook.pdf` `obj:225:0` (`/LEACHK+UPCMNumeric`, `/WinAnsiEncoding`, digits 0–9 only, no `ToUnicode`)
- **Single unverified glyph requiring visual check before Ticket `05`:**
  - `Satipattan.pdf` `obj:2188:0` (`/DGBDFN+UPCDLight`), MacRoman byte `0x82` (`/Ccedilla` → `U+00C7`), 1 occurrence on page 72 (`ที่ขาขวา<82>`). Preserve/flag verbatim until verified visually.
- **Visual sign-off recommended in Ticket `05`:** Confirm `0x8D`/`0x8E` (`“`/`”` vs `‘`/`’`) and `0xDD` (`–` vs `—`).

## Comments

### 2026-12-30 — CFF `/FontFile3` outline verification (`fontTools` 4.69.1)

Inspected embedded CFF glyph outlines across `LuangTaHotline.pdf`, `MindfulnessHandbook.pdf`, and `Satipattan.pdf` using `.tmp/inspect_cff_outlines.py` and `.tmp/verify_details.py` (no changes to `src/`, `tests/`, or `pyproject.toml`).

- **`0x82 /Ccedilla` (`U+00C7`) — `Satipattan.pdf` `obj:2188:0` (`/DGBDFN+UPCDLight`):** **Verified as `U+2026` (`…`, horizontal ellipsis).** CFF outline contains 3 evenly spaced baseline dots (`contours=3`, `x=[40..117]`, `[199..276]`, `[357..437]`, `y=[0..65]`, total bounds `(50.0, 0, 427.0, 65)`, `adv=475` ≈ `3 × /period` `adv=159`), matching page 72 context `ที่ขาขวา…\nให้รู้`.
- **`0x8D /ccedilla` (`U+00E7`) & `0x8E /eacute` (`U+00E9`):** **Verified as `U+201C` (`“`) and `U+201D` (`”`)** (paired curly double quotes at `y=302..488` across `UPCCLight`, `UPCCBold`, `UPCDLight`; 2 contours each).
- **`0xDD /guilsinglright` (`U+203A`):** **Verified as `U+2013` (`–`, en-dash).** Single horizontal bar (`contours=1`, `bounds=(30, 193, 333, 245)`, `w=303`, `h=52`, `adv=357`) in both fonts containing it (`LuangTaHotline.pdf` `obj:365:0` `/AIJNPA+UPCCLight` and `Satipattan.pdf` `obj:283:0` `/DABNKL+UPCCLight`), ~2× `/hyphen` (`w=148`, `adv=163`).
- **Extended MacThai slots (`0x83..0x9F`, `0xFE`):** All remaining proposed mappings confirmed by CFF shape and vertical placement (`0x83..0x86` low-left tones, `0x88..0x8B` low tones, `0x8C` *thanthakhat*, `0x90` descless `ญ`, `0x92..0x97` left upper vowels/*mai han-akat*/*maitaikhu*, `0x98..0x9A` high-left tones, `0x9F` descless `ฐ`, `0xFE` *phinthu* dot below baseline at `y=-282..-216`, `adv=0`).
- **Spot-check across the 38 MacThai `/Type1` fonts:** 35/38 CFF `/FontFile3` streams decompiled cleanly; the 3 that raised `KeyError: 'charset'` in `fontTools` are 1-glyph `/space`-only ASCII subsets in `MindfulnessHandbook.pdf` (`obj:224:0`, `obj:199:0`, `obj:187:0`; `diffs=[32, '/space']`, 206–238 B). Representative glyphs visually confirmed via outline rasterization and cross-font IoU: `/nbspace` (`0xCA`) → `ส` (`U+0E2A`, 29 fonts), `/apple` (`0xF0`) → `๐` (`U+0E50`, 8 fonts, `min IoU=0.664`, `avg IoU=0.831`), `/mu` (`0xB5`) → `ต` (`U+0E15`, 25 fonts).
- **Ticket `05` readiness:** **0 remaining unverified glyphs.** All **38** MacThai `/Type1` fonts (including `Satipattan.pdf` `obj:2188:0` with `0x82 → U+2026`) are verified and approved for deterministic mapping; the 3 non-MacThai fonts (`LuangTaHotline.pdf` `obj:291:0` `/Type3`, `Satipattan.pdf` `obj:2190:0` `/Type3`, and `MindfulnessHandbook.pdf` `obj:225:0` `/LEACHK+UPCMNumeric`) remain excluded.

### 2026-12-30 — Human Approval Gate Record (backfilled during review P2)

- **Approval status:** Approved by the human reviewer via explicit in-chat confirmation ("yes") prior to proceeding with Ticket `05` implementation. (Backfilled here following code review of `02cd96f..11f1cdf`, which noted the approval had not been written down in this ticket.)
- **Approved scope:** The 38 verified MacRoman-reencoded MacThai `/Type1` `ToUnicode` CMap SHA-256 hashes (including `0x82 → U+2026`, `0x8D → U+201C`, `0x8E → U+201D`, `0xDD → U+2013`, `0x83..0x9F`, and `0xFE`), with the 3 non-MacThai fonts (`LuangTaHotline.pdf` `obj:291:0`, `Satipattan.pdf` `obj:2190:0`, `MindfulnessHandbook.pdf` `obj:225:0`) excluded.
- **Related ticket:** [`05-recover-symbol-mapped-tounicode.md`](05-recover-symbol-mapped-tounicode.md).
