# 12: Fix mid-word newlines from small `Td`/`Tm` shifts before Thai combining marks

**What to build:** Fix the `recovered_parts` line-break heuristic inside `extract_page`'s `before()` visitor so small vertical adjustments (`Td`/`TD`/`T*`/`Tm`) for raised Thai combining marks and micro-jitter do not split words with literal `\n` (e.g., `ให้รู\n้สึก` → `ให้รู้สึก`, `คู\n่มือ` → `คู่มือ`, `เรื\n่อยๆ` → `เรื่อยๆ`, `ตื\n่น` → `ตื่น`).

Root causes verified in `src/thaipdftotext/extract.py`:
1. Hard-coded unscaled text-space thresholds (`|dy| > 0.5` for `Td`/`TD`, `|new_y - last_y| > 1.0` for `Tm`) fire on small vertical nudges when font scaling lives inside `Tm`/`cm` (`fs=1.0`).
2. `cur_y = float(tm[5])` inside `before()` is read **before** `pypdf` applies `Td`/`TD`/`T*`.
3. `\n` is emitted before seeing the next decoded run, with no guard preventing a Thai combining mark (`U+0E31`, `U+0E34`–`U+0E3A`, `U+0E47`–`U+0E4E`) from starting a new line.

Fix scope (keep `TJ >= 190.0` untouched in this ticket; tracked-title spacing is separate):
1. Measure effective vertical delta and `effective_font_size` in rendered coordinates (accounting for `tm` and `cm` scaling) and trigger a line break only when `|dy_page| > 0.35 * effective_font_size`.
2. Replace immediate `_emit_newline()` on `Td`/`TD`/`T*`/`Tm` (and `Do`) with a `pending_break` flag, and suppress `\n` whenever the next decoded run starts with a Thai combining mark (`U+0E31`, `U+0E34`–`U+0E3A`, `U+0E47`–`U+0E4E`).

Keep `raw.txt` / `raw_text` strictly untouched (stock `pypdf` output). Follow the **Shared Definition of Done** in `spec.md`.

**Blocked by:** 00 (Add raw-byte decode seam, shared provenance field, and golden baseline table).

**Status:** done

- [x] Line breaks in `recovered_parts` use rendered-coordinate `|dy_page| > 0.35 * effective_font_size` (accounting for `tm` and `cm` scaling) instead of unscaled `0.5`/`1.0` thresholds.
- [x] A `pending_break` flag suppresses `\n` whenever the next non-empty decoded run starts with a Thai combining mark (`U+0E31`, `U+0E34`–`U+0E3A`, `U+0E47`–`U+0E4E`) and keeps `last_page_y` anchored to the baseline so the following base consonant doesn't trigger a spurious break.
- [x] Synthetic PDF tests cover: (a) small `Td`/`Tm` nudge before a Thai combining mark stays on the same line, (b) `Tm`-scaled font (`fs=1.0`) with micro-jitter stays on the same line, and (c) real line break (`|dy_page| > 0.35 * effective_font_size`) still emits `\n`.
- [x] Local verification across `LuangTaHotline.pdf`, `MindfulnessHandbook.pdf`, `Satipattan.pdf`, and `Book_Dhama in1hand_web.pdf` confirms `raw_text_sha256` matches `golden-baseline.json`, mid-word `\n<combining-mark>` drops to `0`, and spot-checked words (`ให้รู้สึก`, `คู่มือ`, `รู้สึก`, `ตื่น`) stay intact.
- [x] Zero regressions on `samples/02_unknown_pua_f71b_mbu68_p925.pdf` and all 13 watsom books (`13/13` `raw_text_sha256` match, zero new encoding warnings); before/after counts appended under `## Comments`.

## Comments

### Verification

| Book / Sample | `raw_text_sha256` Match | `\n<combining-mark>` | `decoded_text_sha256` (prefix) | Spot-check |
| --- | :---: | ---: | --- | --- |
| `LuangTaHotline.pdf` | **PASS** | **`0`** | `9a742d45b35d55b4…` | `'ให้รู้สึก': 1`, `'คู่มือ': 1` |
| `MindfulnessHandbook.pdf` | **PASS** | **`0`** | `601b787f216c53b3…` | `'คู่มือ': 2` |
| `Satipattan.pdf` | **PASS** | **`0`** | `5a521b8344520e4d…` | `p.72 'ให้รู้สึก': True`, `'คว่ำมือขวาลง': True` |
| `Book_Dhama in1hand_web.pdf` | **PASS** | **`0`** | `f9ac4360f3afff64…` | `'รู้สึก': 190`, `'ตื่น': 45` (`intracluster_space_detected: 113` matches baseline) |
| `samples/02_unknown_pua_f71b_mbu68_p925.pdf` | **PASS** | **`0`** | `a5ba517b67ed023b…` (unchanged) | byte-identical |

- Note: Restoring genuine baseline lines on `Book_Dhama in1hand_web.pdf` also restored `intracluster_space_detected` back to the exact original `golden-baseline.json` count (`113`), which spurious mid-word newlines had partially masked.
- `.venv/bin/pytest -q`: **32 passed**
- `.venv/bin/ruff check src/thaipdftotext/extract.py tests/test_core.py scripts/derive_nikhahit_fingerprints.py scripts/derive_type0_outline_map.py`: **All checks passed!**
- `.venv/bin/mypy src tests`: **Success: no issues found in 6 source files**

### 2026-12-30 — Superseded by Single-Pipeline Replay (`a5fede5`)

- The custom `recovered_parts` layout heuristic (`|dy_page| > 0.35 * effective_font_size`, `pending_break`, `_request_newline`, `_flush_pending_break`) was **removed** in `a5fede5` when `decoded_text` was unified onto `pypdf`'s own layout engine via `_extract_with_recovered_runs()` (substituting only recovered operands).
- Updated `test_recovered_line_breaks_suppress_combining_mark_and_micro_jitter` in [`tests/test_core.py`](../../../tests/test_core.py) to verify `"\n\u0e49" not in decoded` and `decoded == raw.replace("\ufffd", "\u0e49", 1)`.
- Under stock `pypdf`'s layout engine, `LuangTaHotline.pdf` (76) and `Satipattan.pdf` (47) still emit mid-word `\n<combining-mark>` breaks because those breaks already exist in `raw_text` itself. Updated hashes/counts are pinned in [`golden-post-recovery.json`](../golden-post-recovery.json).
