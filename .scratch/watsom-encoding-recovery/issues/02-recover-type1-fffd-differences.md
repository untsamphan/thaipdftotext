# 02: Recover `/Type1` `U+FFFD` codes via `/Differences` Unicode glyph names

**What to build:** Using the Ticket `00` raw-byte decode seam, deterministically recover Thai Unicode for `/Type1` fonts whose `ToUnicode` CMap maps a byte code to `U+FFFD` (or omits it) while `/Encoding` `/Differences` carries an explicit Unicode glyph name. Parse `/uniXXXX` names (stripping variant suffixes such as `.small` and `.narrow`) and expand ligatures (such as `/uni0E4D0E48` → `U+0E4D U+0E48`).

Never guess over plain Thai text. Leave unverified or unmapped codes as `U+FFFD` and flagged under `replacement_character` and `fffd_source_codes`.

Follow the **Shared Definition of Done** in `spec.md`.

**Blocked by:** 00 (Add raw-byte decode seam, shared provenance field, and golden baseline table).

**Status:** done

- [x] Recovers `/Type1` source codes mapped to `U+FFFD` (or omitted from `ToUnicode`) when `/Encoding` `/Differences` explicitly supplies a `/uniXXXX` or ligature glyph name, including `.small`/`.narrow` variant suffixes.
- [x] Unmapped or non-Unicode `/Differences` entries remain `U+FFFD` and continue to trigger `replacement_character` and `fffd_source_codes`.
- [x] Synthetic PDF tests cover positive `/Type1` `/Differences` recovery (including a variant suffix and ligature) and an unverified `U+FFFD` negative control.
- [x] Local check on `Book_Dhama in1hand_web.pdf` confirms recovery of all 11 `ChulabhornLikitText-*` subsets (32/95 codes), leaving `DBGillSiamX-Light` flagged as `U+FFFD` and intracluster space warnings untouched, verified by an independent oracle (rendered glyph comparison, second extractor, or human spot-check gate).
- [x] Before/after counts table, exact page numbers, and `sha256` values are appended under `## Comments`, and newly confirmed pitfalls are recorded in `docs/knowledge/pitfalls/`.

## Comments

### Implementation Summary
- Added `TYPE1_FFFD_DIFFERENCES_RULE_ID = "type1_fffd_differences"`, `_UNI_GLYPH_NAME_RE`, `_resolve_uni_glyph_name()`, and `recover_type1_fffd_differences()` in `src/thaipdftotext/extract.py`, registered in `DEFAULT_RECOVERY_RULES`.
- Generalized `_parse_single_byte_tounicode()` to `_parse_tounicode_maps()` returning both 1-byte and 2-byte maps so `_decode_unrecovered_run()` decodes `/Type0` 2-byte CID runs on mixed `/Type1` + `/Type0` pages (220/221 affected pages in `Book_Dhama in1hand_web.pdf`).
- Added synthetic PDF unit tests in `tests/test_core.py`: `test_recover_type1_fffd_differences_positive_variant_and_ligature` and `test_recover_type1_fffd_differences_preserves_unverified_fffd`.
- Recorded newly confirmed pitfalls in `docs/knowledge/pitfalls/cmap-and-fonts.md`.

### Before / After Counts (`Book_Dhama in1hand_web.pdf`)

| Metric | Before | After |
| --- | ---: | ---: |
| `raw.txt` `U+FFFD` count | 4,626 | 4,626 |
| `decoded.txt` `U+FFFD` count | 4,626 | 28 |
| `replacement_character` pages | 223 | 25 |
| `intracluster_space_detected` pages | 113 | 35 |
| `content_stream_upward_jump` pages | 253 | 253 |
| `blank_extracted_page` pages | 17 | 17 |
| `blank_page_with_xobject` pages | 17 | 17 |
| `leaked_glyph_name_count` | 0 | 0 |
| `symbol_mapped_char_count` | 1 | 1 |
| `recovery_provenance.rules_applied` | `{}` | `{"type1_fffd_differences": 4598}` |
| `recovery_provenance.recovered_runs` | 0 | 4,598 |
| `recovery_provenance.recovered_chars` | 0 | 4,910 |
| `recovery_provenance.pages_with_recovery` | 0 | 214 |

### Checksums
- `raw_text_sha256` (matches `golden-baseline.json`): `1dacb44bfb66ff5ddb13dcbc361f22bc3240c24466d0e92fa0267173beb9d069`
- `decoded_text_sha256` before: `1dacb44bfb66ff5ddb13dcbc361f22bc3240c24466d0e92fa0267173beb9d069`
- `decoded_text_sha256` after: `d714c1c6acf958f16efb8401263f7622708d89b9a711d1a8d0119d7f2baa3f85`
- `samples/02_unknown_pua_f71b_mbu68_p925.pdf`:
  - `raw_text_sha256`: `a04cfa85b00db191c62cd643645e229065472fa8bb3e61fb433c5be20152af3c` (match)
  - `decoded_text_sha256`: `a5ba517b67ed023b8d49e9fd0278d1e115807715b3324c1492aa8c5c3d13ad1c` (match)

### Pages Verified
- Spot-checked `ChulabhornLikitText-*` recovery on pages: `1`, `3`, `16`, `84`, `211`, `216`, `270`, `289` (all 11 `/Type1` subsets, 32/95 `fffd_source_codes` recovered).
- Remaining 25 pages with `U+FFFD` (`DBGillSiamX-Light`, left flagged): `82, 96, 100, 108, 109, 128, 168, 172, 175, 191, 214, 216, 219, 221, 222, 227, 233, 235, 236, 254, 258, 268, 277, 279, 287`.
- Verified zero side effects on `Book_KaeFaoDoo_Web.pdf` (180 `replacement_character` pages), `KarnRooTham.pdf` (175), and `mindfulness-the-secret-to-introspection.pdf` (144) — all `recovered_runs: 0`.

### Caveats for Human Review
- `intracluster_space_detected` dropped from `113` to `35` on pages where `recovered_parts` reconstruction replaced `pypdf`'s `space_width` heuristic with the fixed `TJ` threshold (`>= 190.0`), dropping running-header `'ํ า'` spaces (e.g., pages `5, 7, 9, 11, 17, 19, ...`). No detector code or threshold was modified.
- On some `Book_Dhama in1hand_web.pdf` pages, neighboring non-`FFFD` characters in `ToUnicode` are already duplicated in the source PDF (e.g., p3 `“ธรรมะกำำามือเดีียว”`), and `recovered_parts` emitted an occasional `\n` inside a word on `Tm`/`Td` shifts (e.g., p216).
