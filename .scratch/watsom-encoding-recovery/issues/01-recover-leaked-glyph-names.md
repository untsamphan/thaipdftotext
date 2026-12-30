# 01: Recover leaked glyph names from raw streams and `/Differences`

**What to build:** Using the Ticket `00` raw-byte decode seam, deterministically recover readable Thai Unicode for `/TrueType` fonts with sparse `/ToUnicode` CMaps and trailing-semicolon glyph names in `/Encoding` `/Differences` (such as `/afii59681;`–`/afii59771;` and `/f7xx;`). Never regex-patch already-corrupted extracted text, so `pypdf`'s digit double-substitution inside leaked tokens (e.g., `/afii59(82;`, `/afii59)30;`, `/afii5.723;`) is avoided completely.

`afii59681`–`afii59771` map directly to Thai Unicode `U+0E01 + (n - 59681)`. `f7xx` hex glyph names map to `U+F7XX` and pass through existing `PUA_TO_THAI` decoding. Map **only** the exact non-Thai names observed in audit `06` (`space`, `quotedblleft`, `quotedblright`, `parenleft`)—do not add a full AGL table. Unrecognised or ambiguous glyph names are preserved verbatim and remain counted under `leaked_glyph_name`.

Follow the **Shared Definition of Done** in `spec.md`.

**Blocked by:** 00 (Add raw-byte decode seam, shared provenance field, and golden baseline table).

**Status:** done

- [x] Decodes trailing-semicolon `/afii59681;`–`/afii59771;`, `/f7xx;` (via `PUA_TO_THAI`), and the four audit-`06` punctuation names (`space`, `quotedblleft`, `quotedblright`, `parenleft`) via the Ticket `00` seam without regex patching of extracted strings.
- [x] Unrecognised or ambiguous glyph names are preserved verbatim and continue to trigger `leaked_glyph_name`.
- [x] Synthetic PDF fixture reproduces `pypdf`'s digit mangling (`6→(`, `7→)`, `9→.`) in `raw_text` while recovering exact Thai in `decoded_text`, plus an unmapped/ambiguous negative control.
- [x] Local check on `Bodhidharma.pdf` and `WatchAndKnow.pdf` confirms `leaked_glyph_name` drops to `0` (or only explicitly documented unrecoverable tokens), verified by spot-check of readable Thai on exact pages (pages 3, 10, 30 of both books; no `pdftoppm`/`pdftotext` installed in environment—see caveat below).
- [x] Before/after counts table, exact page numbers, and `sha256` values are appended under `## Comments`, and newly confirmed pitfalls are recorded in `docs/knowledge/pitfalls/`.

## Comments

### Implementation Notes

- Implemented `recover_leaked_glyph_names` and `_resolve_leaked_glyph_name` in `src/thaipdftotext/extract.py`, wired via `DEFAULT_RECOVERY_RULES` in `extract_page` / `extract_pdf`.
- `raw` / `raw.txt` remains strictly stock `pypdf` output (`raw_text_sha256` unchanged against `golden-baseline.json`).
- **Confirmed corpus swap:** In both `Bodhidharma.pdf` and `WatchAndKnow.pdf`, `/afii59728;` is `U+0E31` (*mai han-akat* `ั`) and `/afii59729;` is `U+0E30` (*sara a* `ะ`) — swapped relative to `U+0E01 + (n - 59681)` (verified across Thai prose on pages 3, 10, 30: `หนังสือ`, `ทั้งหลาย`, `วัดป่าโสมพนัส`, `จะเป็น`, `ประโยชน์`, `และ`, `วาระ`, `พระอาจารย์`, `คณะ`).
- **Raw-byte decode vs. augmenting `/ToUnicode`:** Augmenting a font's `/ToUnicode` for `0x20` causes `pypdf`'s synthetic `TJ` space generator (`process_operation(b"Tj", [" "])`) to map kerning spaces into `ึ`/`ู`. Decoding directly from raw content-stream bytes avoids this completely.
- **Hidden `9→.` leaks in `WatchAndKnow.pdf`:** `pypdf`'s `'9'→'.'` double-substitution caused ~74k tokens (`/afii5.xxx;`, `/f.xx;`) to escape `LEAKED_GLYPH_NAME_RE` (`[0-9()]+`). Raw-byte recovery recovers all 84,061 trailing-semicolon tokens cleanly without altering detector regexes.
- **Independent oracle caveat:** `pdftotext`, `pdftoppm`, `gs`, and `mutool` are not installed in this environment, so verification used direct Thai prose spot-checks on pages 3, 10, and 30 plus full Thai codepoint frequency sanity checks across both books.
- **No full AGL table:** Only the 4 audit-06 non-Thai names (`space`, `quotedblleft`, `quotedblright`, `parenleft`) are mapped. In `Bodhidharma.pdf`, 96 unmapped trailing-semicolon tokens (e.g. `/endash;`, `/quoteright;`) and non-semicolon names like `/hyphen` (`Lo/hyphenRiver` on p.10) remain preserved verbatim. `WatchAndKnow.pdf` has 0 leftover `/...;` tokens.

### Before / After Counts & Hashes

| Metric | `Bodhidharma.pdf` (55 pp.) | `WatchAndKnow.pdf` (48 pp.) |
| --- | ---: | ---: |
| `raw_text_sha256` matches `golden-baseline.json` | **Yes** (`1c0ad15b6cf5e1294cab1fdd028134bc7c21bbb99cacf5f8cedb2ce5a58f0486`) | **Yes** (`10601388f99222a45648adb93aa50dfc67ece6931e917a87ac42305c54ff4857`) |
| `decoded_text_sha256` (before) | `538107e865216702a32861255f43e8da6438cafa9eb788cc5189ae49d992da65` | `10601388f99222a45648adb93aa50dfc67ece6931e917a87ac42305c54ff4857` |
| `decoded_text_sha256` (after) | `2c7f758558f5a80811b65f5d6609312afde9800d3c4ecd7299ec6cdffa3c9622` | `11823351f8de3a0b79e4582458fa33cb7250927915ba68e28095c1940ab5c904` |
| `leaked_glyph_name_count` | `116,216` → **`0`** | `9,590` → **`0`** |
| `warning_counts.leaked_glyph_name` | `53` → **`0`** | `46` → **`0`** |
| `recovery_provenance.rules_applied` | `leaked_glyph_name_differences: 121,200` | `leaked_glyph_name_differences: 84,061` |
| `recovery_provenance.recovered_runs` / `chars` | `97,308` / `123,097` | `67,495` / `85,482` |
| `recovery_provenance.pages_with_recovery` | `54` | `46` |
| Leftover unmapped `/...;` tokens in `decoded.txt` | `96` (`/endash;`, `/quoteright;`, …) | `0` |
| Other warnings unchanged? | Yes (`content_stream_upward_jump: 54`, `used_font_without_to_unicode: 19`) | Yes (`blank_extracted_page: 2`, `text_operations_without_extracted_text: 2`, `used_font_without_to_unicode: 10`) |

### Spot-Checked Pages

- `Bodhidharma.pdf`: pages **3**, **10**, **30** — clean readable Thai prose (minor unmapped `/hyphen` on p.10 inside `Lo/hyphenRiver` preserved verbatim).
- `WatchAndKnow.pdf`: pages **3**, **10**, **30** — clean readable Thai prose (`บอกกล่าว`, `หนังสือ “แค่เฝ้าดู และรู้ทัน”`, `วัดป่าโสมพนัส`, `พระอาจารย์สุริยา มหาปญฺโญ`, etc.).

### Regression & Tooling Checks

- `samples/02_unknown_pua_f71b_mbu68_p925.pdf`: byte-identical `raw.txt` and `decoded.txt` hashes verified by `test_sample_02_raw_and_decoded_byte_identical`.
- `.venv/bin/pytest -q`: **21 passed**.
- `.venv/bin/ruff check src/thaipdftotext/extract.py tests/test_core.py`: **All checks passed**.
- `.venv/bin/mypy src tests`: **Success: no issues found in 6 source files**.
