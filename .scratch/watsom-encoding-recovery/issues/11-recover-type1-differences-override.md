# 11: Prefer `/Type1` `/Encoding` `/Differences` `/uniXXXX` over corrupted non-`FFFD` `ToUnicode`

**What to build:** Extend `recover_type1_fffd_differences()` (or add a paired rule ahead of it in `DEFAULT_RECOVERY_RULES`) so that for `/Type1` fonts, whenever `/Encoding` `/Differences` resolves via `_resolve_uni_glyph_name()` (stripping `.less`/`.narrower`/`.small`/`.narrow` variants and expanding legitimate ligatures like `/uni0E4D0E48` and `/uni0E4D0E49`), it overrides the font's `ToUnicode` entry whenever `tu_val != resolved`—not only when `tu_val` contains `U+FFFD` or is missing.

Ticket `10` proved this is 100% deterministic across all 13 watsom books and affects only `Book_Dhama in1hand_web.pdf` (`10/12` `ChulabhornLikitText-*` subsets, `73` disagreeing byte codes: `55` `multi_tu_single_diff`, `14` `single_tu_single_diff_disagree`, `4` `single_tu_multi_diff` legitimate ligatures collapsed to `ำ`). Follow the **Shared Definition of Done** in `spec.md`.

**Blocked by:** 02 (Recover `/Type1` `U+FFFD` codes via `/Differences` Unicode glyph names), 10 (Forensic audit of `/Type1` first-use syllable leak).

**Status:** done

- [x] `/Type1` recovery overrides `ToUnicode` whenever `/Encoding` `/Differences` resolves via `_resolve_uni_glyph_name()` and `tu_val != resolved` (covering `multi_tu_single_diff`, `single_tu_single_diff_disagree`, and `single_tu_multi_diff` ligatures).
- [x] Synthetic PDF tests cover `multi_tu_single_diff`, `single_tu_single_diff_disagree`, legitimate `/uni0E4D0E48` ligature override, `.less`/`.narrower` variants, and a negative control leaving non-`/uniXXXX` entries untouched.
- [x] Local check on `Book_Dhama in1hand_web.pdf` confirms `raw_text_sha256` matches `golden-baseline.json`, `U+FFFD` remains `0`, doubled marks drop to `0` (`ัั`, `้้`, `ำา`, `ิิ`, `่่`, `็็`, `๋๋`, `์์`), and spot-checked pages `3`, `8`, `16`, `19`, `20` read cleanly.
- [x] Zero regressions on the other 12 watsom books (verified in Ticket `10`: 0 `/Type1` `/uniXXXX` disagreements in all other books) and byte-identical `raw.txt`/`decoded.txt` on `samples/02_unknown_pua_f71b_mbu68_p925.pdf`.
- [x] Before/after counts table and `sha256` values appended under `## Comments`, and newly confirmed pitfall recorded in `docs/knowledge/pitfalls/cmap-and-fonts.md`.

## Comments

### Verification (`Book_Dhama in1hand_web.pdf`)

- `raw_text_sha256`: **PASS** (`1dacb44bfb66ff5d…`, matches `golden-baseline.json`)
- `decoded_text_sha256`: `38f43b22…` → `e52406a92b9c92391ba4fb42852edbd3b2d278dac86f9941833abf2b4005b9d8`
- `U+FFFD`: `0` → **`0`** (`replacement_character`: `0`)
- `intracluster_space_detected`: `23` → **`22`**
- `recovery_provenance`: `type1_fffd_differences: 4,598 → 20,999`, `type0_outline_cmap_recovery: 246` (`19,685` runs, `23,753` chars, `242` pages)

| Pattern | Before | After |
| --- | ---: | ---: |
| `ัั` (`U+0E31`×2) | 609 | **0** |
| `้้` (`U+0E49`×2) | 512 | **0** |
| `ำา` (`U+0E33`+`U+0E32`) | 488 | **0** |
| `ิิ` (`U+0E34`×2) | 344 | **0** |
| `่่` (`U+0E48`×2) | 507 | **0** |
| `็็` (`U+0E47`×2) | 208 | **0** |
| `๋๋` (`U+0E4B`×2) | 81 | **0** |
| `์์` (`U+0E4C`×2) | 49 | **0** |
| `ํา` (`U+0E4D`+`U+0E32`, genuine decomposed) | 175 | 641 (composed to `ำ` by `normalize.py`) |

- **Spot-checks:**
  - `p.3`: `คําปรารภ | “ธรรมะกํามือเดียว”  เป็นการถอดความจากธรรมบรรยาย  หลัง | ทําวัตร  สวดสาธยายพระสูตรเช้า-เย็น  เป็นการให้ข้อคิดช...`
  - `p.8`: `• คุณภาพสติ  (อ่อน) | • สติรู้อยู่กับกาย | • ระลึกรู้  เฝ้าดูกาย  ดูจิต | • รู้ตัวและทํา...`
  - `p.16`: `ในขณะดํารงชีวิตอยู่เราก็มีคว...`
  - `p.19`: `รู้สึกว่าแต่ละวันหนักใจ  ทุกข์ใจ  ปรุงแต่ง  อย่าไปอยู่กับค...`
  - `p.20`: `แต่ถ้าสติไม่ดี  ปัญญาไม่เกิด  จิตเราก็แล่นไปในสังสารวัฏที่ | เรียกว่าวัฏสงสาร  เข้าไปใน...`
- **Sample** `samples/02_unknown_pua_f71b_mbu68_p925.pdf`: byte-identical `raw.txt` and `decoded.txt`.
- **Checks:** `.venv/bin/pytest -q`: **31 passed**; `.venv/bin/ruff check`: All checks passed; `.venv/bin/mypy src tests`: Success (6 source files).
