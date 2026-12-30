# 05: Recover verified symbol-mapped `ToUnicode` text at page and `/Form` XObject scope

**What to build:** Using the Ticket `00` raw-byte decode seam, implement extraction-boundary recovery for the **human-approved verified-font list** produced by Ticket `04`, operating identically for top-level page fonts and nested `/Form` XObject fonts (as in `Satipattan.pdf`).

Never transform clean Thai, clean English, or genuine math/symbol passages. Leave any font not on the approved verified-font list visibly symbol-mapped and flagged with `symbol_mapped_text_suspected`.

Follow the **Shared Definition of Done** in `spec.md`.

**Blocked by:** 00 (Add raw-byte decode seam, shared provenance field, and golden baseline table), 04 (Forensic audit of symbol-mapped `ToUnicode` fonts — requires explicit human approval of the verified-font list before moving this ticket to `ready-for-agent`).

**Status:** done

- [x] Ticket `04`'s verified-font list and mapping rules have been approved by a human reviewer (recorded in `04`'s `## Comments` or this ticket's `## Comments`).
- [x] Approved symbol-mapped `ToUnicode` fonts are deterministically recovered to readable Thai Unicode at both page level and nested `/Form` XObject scope via the Ticket `00` seam.
- [x] Clean Thai, clean English, and genuine math/symbol negative-control passages remain completely untouched.
- [x] Fonts not on the approved list remain visibly unchanged and continue to trigger `symbol_mapped_text_suspected`.
- [x] Synthetic PDF tests cover page-level recovery, `/Form` XObject recovery, clean Thai, and clean English/symbol negative controls.
- [x] Local checks on `LuangTaHotline.pdf`, `MindfulnessHandbook.pdf`, and `Satipattan.pdf` confirm `symbol_mapped_text_suspected` drops to `0` for every font on the approved list (including `/Form` XObject fonts in `Satipattan.pdf`), verified by an independent oracle (rendered glyph comparison, second extractor, or human spot-check gate).
- [x] Before/after counts table, exact page numbers, and `sha256` values are appended under `## Comments`, and newly confirmed pitfalls are recorded in `docs/knowledge/pitfalls/`.

## Comments

### 2026-12-30 — Implementation & Verification

Implemented `make_macthai_symbol_recovery_rule` / `recover_macthai_symbol_mapped` in `src/thaipdftotext/extract.py` (registered in `DEFAULT_RECOVERY_RULES`, rule id `macthai_symbol_mapped_tounicode`), strictly scoped to the **38 verified MacRoman-reencoded MacThai `/Type1` `ToUnicode` SHA-256 hashes** from Ticket `04` (including the `fontTools`-verified extended slots: `0x82` → `U+2026`, `0x8D` → `U+201C`, `0x8E` → `U+201D`, `0xDD` → `U+2013`, `0x83..0x9F`, `0xFE`, plus `cp874` `0xA1..0xFB`, `/mu` `U+03BC` → `0xB5` → `ต`, `/nbspace` `U+00A0` → `0xCA` → `ส`, and `/apple` `U+F8FF` → `0xF0` → `๐`). The 2 `/Type3` `/circle` bullet fonts (`LuangTaHotline.pdf` `obj:291:0`, `Satipattan.pdf` `obj:2190:0`) and `/WinAnsiEncoding` numeric font (`MindfulnessHandbook.pdf` `obj:225:0` `/LEACHK+UPCMNumeric`) remain excluded.

#### Before / After Corpus Counts

| Book | `raw_text_sha256` Match | `decoded_text_sha256` (Before → After) | `symbol_mapped_text_suspected` | `symbol_mapped_char_count` | `unknown_private_use_characters` (`U+F8FF`) | `recovery_provenance` |
| --- | --- | --- | --- | --- | --- | --- |
| `LuangTaHotline.pdf` | Yes (`037052edd04ed497…`) | `037052edd04ed497…` → `b3cd8f88ad2ba517…` | 91 → **0** | 90,067 → **35** (all `U+25CB` `○` bullets) | 15 (46) → **0** (0) | 124,020 chars / 25,281 runs / 91 pages |
| `MindfulnessHandbook.pdf` | Yes (`d07918a5e3fda62a…`) | `d07918a5e3fda62a…` → `5d7c56c23ba3e349…` | 56 → **0** | 22,998 → **0** | 15 (51) → **0** (0) | 32,113 chars / 5,323 runs / 56 pages |
| `Satipattan.pdf` | Yes (`56f5bddc6d48a6fc…`) | `56f5bddc6d48a6fc…` → `b3ef191880c2e2c0…` | 72 → **0** | 90,160 → **106** (all `U+25CB` `○` bullets) | 16 (48) → **0** (0) | 126,239 chars / 18,142 runs / 72 pages |

- `samples/02_unknown_pua_f71b_mbu68_p925.pdf`: **byte-identical** (`raw_text_sha256`: `a04cfa85b00db191c62cd643645e229065472fa8bb3e61fb433c5be20152af3c`, `decoded_text_sha256`: `a5ba517b67ed023b8d49e9fd0278d1e115807715b3324c1492aa8c5c3d13ad1c`).

#### Spot-Checked Pages

- `LuangTaHotline.pdf` p.1: `'โดย\nส. ม ห า ปั ญ โ ญ ภิ ก ขุ\nกลุ่ม\nปั ญ ห า ค า ใ จ\nผู้ ใ ฝ่ ธ ร ร ม\n๑\n0\n๘\n'`
- `MindfulnessHandbook.pdf` p.2: `'ISBN  ๙๗๘-๖๑๖-๗๐๔๙-๑๔-๔\nคู\n่มือการทำความรู\n้สึกตัว\nหลวงพ่อเทียน จิตฺตสุ\nโภ (พันธ์ อินทผิว)\nพิมพ์ครั้งที่ ๘  สิงหาคม ๒๕๕๓\nจำนวน ๕,๐๐๐ เล่ม'`
- `Satipattan.pdf` p.1 (`/Form` XObject): `'ฝึ\n ก ใ จ\nให้\nรู\n้\nแจ้\nง\nตามหลั\nกสติ\nปั\nฏฐาน…'`
- `Satipattan.pdf` p.72 (`0x82` `/Ccedilla` → `U+2026` `…`): `'คว่ำมือขวาลงที่ขาขวา…\nให้รู\n้สึก\n“ดู\nกาย'`

#### Automated Verification

- `.venv/bin/pytest -q`: `25 passed in 0.16s`
- `.venv/bin/ruff check src/thaipdftotext/extract.py tests/test_core.py`: `All checks passed!`
- `.venv/bin/mypy src tests`: `Success: no issues found in 6 source files`

#### Caveat

- Recovered output retains existing Ticket `00` `Td`/`Tm` newline-emission breaks inside a few visually spaced/raised glyph runs (e.g., `ให้รู\n้สึก`, `คู\n่มือ`, `ฝึ\n ก ใ จ`). This is a layout/line-break artifact in the shared seam, not an encoding error.

### 2026-12-30 — Approval Gate & Post-Recovery Update (`a5fede5`)

- **Gate record:** Human approval of Ticket `04`'s 38 verified MacThai `/Type1` fonts and mapping rules is backfilled in [`04-research-symbol-mapped-tounicode.md`](04-research-symbol-mapped-tounicode.md) (`## Comments`).
- **Single-pipeline update (`a5fede5`):** Replaced the custom `recovered_parts` layout pipeline with `pypdf`'s own layout engine (with `get_text_operands` substitution for recovered runs only). Code moved to [`src/thaipdftotext/recovery/`](../../../src/thaipdftotext/recovery/rules.py). Current hashes and counts are pinned in [`golden-post-recovery.json`](../golden-post-recovery.json) and verified by [`tests/test_corpus.py`](../../../tests/test_corpus.py):
  - `LuangTaHotline.pdf`: `decoded_text_sha256` → `eaadee46adf8e52dc78bce93d2d6ed8207580e00fa3bbe87ea2f497d237c0654` (`symbol_mapped_text_suspected: 0`, `symbol_mapped_char_count: 35`, `U+F8FF: 0`).
  - `MindfulnessHandbook.pdf`: `decoded_text_sha256` → `b595a72d5a3dfbdd10fee421c7680ea2f097dac43c3f71330be66f3fb2d3269d` (`symbol_mapped_text_suspected: 0`, `symbol_mapped_char_count: 0`, `U+F8FF: 0`).
  - `Satipattan.pdf`: `decoded_text_sha256` → `5c94fa2cf76a506a5a88c2d837f91f459912edee46c1092974daebd95cfe6a0e` (`symbol_mapped_text_suspected: 0`, `symbol_mapped_char_count: 106`, `U+F8FF: 0`).
- **Remaining layout note:** Mid-word `\n<combining-mark>` breaks still present in `LuangTaHotline.pdf` (76) and `Satipattan.pdf` (47) originate in stock `pypdf` `raw_text` itself.
