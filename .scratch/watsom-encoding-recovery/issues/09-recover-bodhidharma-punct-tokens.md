# 09: Recover remaining `/ellipsis;`, `/endash;`, and `/quoteright;` tokens in `Bodhidharma.pdf`

**What to build:** Extend the existing `leaked_glyph_name_differences` recovery rule (Ticket `01`) to map the three remaining observed trailing-semicolon Adobe Glyph List punctuation names in `Bodhidharma.pdf` (`96` tokens total):

- `/ellipsis;` (`42` tokens) → `U+2026` (`…`)
- `/endash;` (`51` tokens) → `U+2013` (`–`)
- `/quoteright;` (`3` tokens) → `U+2019` (`’`)

Keep the allowlist strictly scoped to these observed names (do **not** add a full AGL table). Leave any other unrecognised glyph name preserved verbatim and counted under `leaked_glyph_name`. Follow the **Shared Definition of Done** in `spec.md`.

**Blocked by:** 01 (Recover leaked glyph names from raw streams and `/Differences`).

**Status:** done

- [x] `leaked_glyph_name_differences` decodes `ellipsis` → `U+2026`, `endash` → `U+2013`, and `quoteright` → `U+2019` (alongside the 4 existing names from Ticket `01`), with no full AGL table added.
- [x] Unrecognised/ambiguous glyph names remain preserved verbatim and still trigger `leaked_glyph_name`.
- [x] Synthetic PDF test verifies `/ellipsis;`, `/endash;`, and `/quoteright;` recovery while leaving an unmapped token verbatim.
- [x] Local check on `Bodhidharma.pdf` confirms `raw_text_sha256` matches `golden-baseline.json`, leftover `/...;` trailing-semicolon tokens drop from `96` to `0`, and spot-checked pages read cleanly.
- [x] Zero regressions on `WatchAndKnow.pdf` and `samples/02_unknown_pua_f71b_mbu68_p925.pdf`; before/after counts and `sha256` values appended under `## Comments`.

## Comments

### Verification

| Book / Sample | `raw_text_sha256` Match | `decoded_text_sha256` (Before → After) | Leftover `/...;` | `leaked_glyph_name_differences` |
| --- | :---: | --- | ---: | ---: |
| `Bodhidharma.pdf` | **PASS** (`1c0ad15b6cf5e129…`) | `2c7f7585…` → `a69f9a27b6ba5adac64bc1d218cf43f938c34fd3922398cd7e669d8f82043c81` | `96` → **`0`** | `121,200` → **`121,296`** (+96) |
| `WatchAndKnow.pdf` | **PASS** (`10601388f99222a4…`) | `11823351f8de3a0b79e4582458fa33cb7250927915ba68e28095c1940ab5c904` (unchanged) | **`0`** | `84,061` (unchanged) |
| `samples/02_unknown_pua_f71b_mbu68_p925.pdf` | **PASS** (`a04cfa85b00db191…`) | `a5ba517b67ed023b8d49e9fd0278d1e115807715b3324c1492aa8c5c3d13ad1c` (unchanged) | **`0`** | `0` |

- `.venv/bin/pytest -q`: **30 passed**
- `.venv/bin/ruff check src/thaipdftotext/extract.py tests/test_core.py scripts/derive_nikhahit_fingerprints.py`: **All checks passed!**
- `.venv/bin/mypy src tests`: **Success: no issues found in 6 source files**
