# 03: Recover outline-verified `/Type0` *nikhahit* (`U+0E4D`) `U+FFFD` subsets

**What to build:** Using the Ticket `00` raw-byte decode seam, add strictly scoped recovery for `/Type0` fonts whose embedded `/FontFile2` subsets strip `cmap` and `post` tables and emit `U+FFFD` for a small-ring above-base `nc=2` *nikhahit* (`U+0E4D`) glyph outline (such as `DB*` `0x0056`/`0x006C`/`0x00B5` and `JSJindara-*` `0x00CD` in clean surrounding runs).

**Priority note:** Deferred until after `01`, `02`, and `05` land due to lower ROI relative to font-parsing cost. Do **not** add `fontTools` as a runtime dependency in `pyproject.toml`; choose up front between a dev/optional `fontTools` script producing a committed fingerprint table or a minimal stdlib `glyf` check.

Gate every override on reproducible geometric criteria (`nc=2`, small closed ring above baseline) derived from the embedded `glyf` outline—never hard-coded `(font, code)` pairs posing as fingerprints. Leave Bucket C corrupted non-`FFFD` subsets (`DBGillSiamX-Light` and mis-mapped `CordiaNew*`, `DBThaiTextX*`, and `JSJindara-*` codes in `book_Saitrong_Luangta_web.pdf`) visibly untouched as `U+FFFD` and flagged.

Follow the **Shared Definition of Done** in `spec.md`.

**Blocked by:** 00 (Add raw-byte decode seam, shared provenance field, and golden baseline table); deferred until after 01, 02, and 05 land.

**Status:** done

- [x] A reproducible script derives outline fingerprints from embedded `glyf` data using explicit geometric criteria (`nc=2`, small closed ring above baseline), with no new runtime dependency added to `pyproject.toml`.
- [x] Extraction verifies the outline match before overriding candidate `/Type0` `U+FFFD` source codes to `U+0E4D` (*nikhahit*).
- [x] Non-matching outlines, different font families, or Bucket C corrupted non-`FFFD` subsets remain `U+FFFD` and continue to trigger `replacement_character` and `fffd_source_codes`.
- [x] Synthetic PDF tests cover a matching outline-verified override (positive case) and a mismatched/unverified font or outline (negative case).
- [x] Local checks on `Book_KaeFaoDoo_Web.pdf`, `KarnRooTham.pdf`, and `mindfulness-the-secret-to-introspection.pdf` confirm *nikhahit* recovery with zero unintended overrides on `book_Saitrong_Luangta_web.pdf` or `DBGillSiamX-Light`, verified by an independent oracle.
- [x] Before/after counts table, exact page numbers, and `sha256` values are appended under `## Comments`, and newly confirmed pitfalls are recorded in `docs/knowledge/pitfalls/`.

## Comments

### Implementation Summary
- Offline script: `scripts/derive_nikhahit_fingerprints.py` (uses `fontTools.ttLib` 4.69.1 as a dev/offline tool only; `pyproject.toml` untouched).
- Committed derived fingerprint table: `src/thaipdftotext/nikhahit_fingerprints.json` (14 unique raw `glyf` SHA-256 hashes covering all 23 `/Type0` *nikhahit* subsets across the 3 Bucket B books).
- Runtime recovery: `make_type0_nikhahit_recovery_rule` / `recover_type0_nikhahit` in `src/thaipdftotext/extract.py` (registered in `DEFAULT_RECOVERY_RULES`), using a minimal stdlib `struct` TrueType `glyf` parser (no `fontTools` runtime import). Enforces both geometric ring criteria (`numberOfContours == 2`, strict nested contour containment, `advanceWidth == 0`, `0.38 <= yMin/upm <= 0.52`, `0.50 <= yMax/upm <= 0.65`, `0.09 <= w/upm, h/upm <= 0.17`, `0.80 <= w/h <= 1.45`) and raw `glyf` SHA-256 fingerprint match, excluding Bucket C `/ToUnicode` CMap SHA-256s.
- Bucket C negative checks in derivation script (40 codes across `Book_Dhama in1hand_web.pdf` and `book_Saitrong_Luangta_web.pdf`): 26 rejected by geometry, 6 passed geometry but not in derived fingerprint set (`DBGillSiamX-Light` `0x0051` x2, `DBKingKaan-Bold` `0x0056` x4), 8 shared exact `glyf` outlines (`DBMahaChaiX` `0x0056`, `JSJindara-*` `0x00CD` in `book_Saitrong_Luangta_web.pdf`) and excluded via Bucket C `/ToUnicode` CMap SHA-256s.

### Before / After Counts (5 `U+FFFD` Books + Sample 02)

| PDF | `raw_text_sha256` match | `replacement_character` pages (before → after) | `U+FFFD` chars (raw → decoded) | `type0_nikhahit_outline` count | `pages_with_recovery` | `decoded_text_sha256` |
| --- | :---: | :---: | :---: | ---: | ---: | --- |
| `Book_KaeFaoDoo_Web.pdf` | True (`5529871c1791a5ba...`) | 180 → 0 | 820 → 0 | 820 | 180 | `567a34586c2f6342f8ef9b2a643a1facf41e2c16a48aed61d4f0fd2201fc2a7e` |
| `KarnRooTham.pdf` | True (`8c6757933bcd98f1...`) | 175 → 0 | 1036 → 0 | 1036 | 175 | `401ad12b972eefd57ea613e54486f2036ab3cd3287f7d03ee3b5476c43f35ec6` |
| `mindfulness-the-secret-to-introspection.pdf` | True (`c1e758609427f863...`) | 144 → 0 | 1088 → 0 | 1088 | 144 | `073375be3a8fe3a99a8967841f69f2a8327467513594e5cf39982d64ced58007` |
| `Book_Dhama in1hand_web.pdf` | True (`1dacb44bfb66ff5d...`) | 223 → 25 | 4626 → 28 | 0 | 214 (`type1_fffd_differences`: 4598) | `d714c1c6acf958f16efb8401263f7622708d89b9a711d1a8d0119d7f2baa3f85` |
| `book_Saitrong_Luangta_web.pdf` | True (`4f6efbae95874ed3...`) | 319 → 319 | 8038 → 8038 | 0 | 0 | `9f741807d728773900efc10f44aa1ff517a26e6a49f53cedd24e02d55489729b` |

- `samples/02_unknown_pua_f71b_mbu68_p925.pdf`: `raw_text_sha256` (`a04cfa85...`) and `decoded_text_sha256` (`a5ba517b...`) byte-identical; `recovery_provenance` empty.

### Spot-Checked Recovered Pages (Oracle Comparison: Raw `pypdf` vs Recovered)
- `Book_KaeFaoDoo_Web.pdf` (pages 3..218, 180 recovered): p.10 `'ทาให้'` → `'ทําให้'`.
- `KarnRooTham.pdf` (pages 1..194, 175 recovered): p.10 `'พุทธทานาย'` → `'พุทธทํานาย'`.
- `mindfulness-the-secret-to-introspection.pdf` (pages 4..169, 144 recovered): p.10 `'การทาลายอาสวะ'` → `'การทําลายอาสวะ'`.
- `book_Saitrong_Luangta_web.pdf` (pages 1..330): 0 overrides; p.10 (`DBKingKaan-Bold`), p.12 (`JSJindara-Bold`), p.15 (`JSJindara-Italic`), p.106 (`DBMahaChaiX`), p.108 (`JSJindara-Normal`) remain visibly flagged with `U+FFFD`.
- `Book_Dhama in1hand_web.pdf`: 0 `type0_nikhahit_outline` overrides; remaining 25 pages / 28 `U+FFFD` chars are exclusively `DBGillSiamX-Light`.

### Verification
- `.venv/bin/pytest -q`: 27 passed.
- `.venv/bin/ruff check src/thaipdftotext/extract.py tests/test_core.py scripts/derive_nikhahit_fingerprints.py`: All checks passed.
- `.venv/bin/mypy src tests`: Success: no issues found in 6 source files.
- Pre-existing note: `src/thaipdftotext/cli.py:8:1` reports `UP035` under full `ruff check` (untouched, out of scope).
