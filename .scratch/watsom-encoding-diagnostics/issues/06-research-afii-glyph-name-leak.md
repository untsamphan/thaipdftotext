Status: resolved
Type: research

# Research: Root cause of `/afii` and `/f7xx;` glyph-name leaks

## Question

Why do `Bodhidharma.pdf` and `WatchAndKnow.pdf` emit `/afii` and `/f7xx;` glyph-name tokens when extracted via `pypdf`? Start by testing the hypothesis that fonts *without* `ToUnicode` (8/19 in `Bodhidharma.pdf`, 8/13 in `WatchAndKnow.pdf`) and TrueType `/Differences` glyph-name arrays are responsible, vs. the fonts *with* `ToUnicode` (11/19 and 5/13).

## Definition of Done

1. Identification of the exact font(s) (by `BaseFont`, `Subtype`, `Encoding`, `has_to_unicode`) that emit the `/afii` and `/f7xx;` runs in both PDFs.
2. Raw content-stream snippet showing the source bytes vs. `pypdf`-extracted text for at least one affected run in each PDF, explaining why malformed tokens like `/afii59(82;` and `/f)0a;` occur.
3. Assessment of whether deterministic decoding is possible (e.g., via standard Adobe Glyph List + font CMap/encoding) without guessing.
4. No changes to `decode.py` or `normalize.py` in this ticket.

## Answer

Investigated `Bodhidharma.pdf` (116,216 leaked tokens, 147 unique) and `WatchAndKnow.pdf` (9,590 leaked tokens, 80 unique) using `.tmp/diagnostics_v2/` and direct PDF object/stream inspection (no changes made to `decode.py` or `normalize.py`).

### 1. Root Cause (Original Hypothesis Refuted)

The leaks do **not** come from the fonts without `ToUnicode` (`8/19` in `Bodhidharma.pdf`, `8/13` in `WatchAndKnow.pdf`, which are mostly standard Type1 Latin fonts or single-glyph TrueType symbol subsets).

They come from the `/TrueType` fonts **with** sparse `/ToUnicode` CMaps:
- **`Bodhidharma.pdf`**: `/MQUJQC+TTE1052390t00`, `/XZCXIE+TTE130A630t00`, `/MHZYFC+TTE1398100t00`, `/EJJVUC+TTE1306390t00` (and `/INMMRW+TTE2017258t00`, `/JFTFGG+TTE2006F10t00`, `/ZVBUUH+TTE1212900t00`).
- **`WatchAndKnow.pdf`**: `/ZCDFRL+TTE1B27218t00`, `/LVXNDH+TTE24992B0t00`, `/CIYRPL+TTE18DDD68t00`, `/GOCSXU+TTE1B61420t00`, `/KUCEWB+TTE1B2C2D8t00`.

Three compounding mechanisms produce the garbled output:
1. **Trailing semicolons in `/Encoding` `/Differences`**: The PDF producer emitted malformed glyph names with literal trailing semicolons (e.g., `'/afii59707;'`, `'/f710;'`, `'/quotedblleft;'`).
2. **Sparse `/ToUnicode` CMaps**: For example, `/XZCXIE+TTE130A630t00` has only 3 `bfrange` entries (`<13>→ก`, `<1b>→.`, `<36>-<37>→( )`), and `/ZCDFRL+TTE1B27218t00` has only 8 (`ก`, `,`, `.`, `:`, `?`, `/`, etc.). Every other byte code falls back to the unrecognised `/Differences` glyph-name string verbatim.
3. **`pypdf` double-substitution corrupting digits inside leaked tokens**: When a sparse `/ToUnicode` CMap maps ASCII digit bytes (`0x36='6'`, `0x37='7'`, `0x39='9'`) to punctuation, `pypdf` applies that map onto the characters of the leaked glyph-name strings themselves:
   - In `/XZCXIE+TTE130A630t00` (`<36><37><0028>` maps `'6'→'('`, `'7'→')'`): `"/afii59730;"` becomes `"/afii59)30;"` and `"/afii59684;"` becomes `"/afii59(84;"`.
   - In `/ZCDFRL+TTE1B27218t00` (`<39><39><002e>` maps `'9'→'.'`): `"/afii59723;"` becomes `"/afii5.723;"` and `"/afii59687;"` becomes `"/afii5.687;"`.

### 2. Sample Content Stream vs. Extracted Text

- **`Bodhidharma.pdf` page 3** (`/XZCXIE+TTE130A630t00`):
  - Content stream uses single-byte strings: `)-0.615237( ,)0.842562(#)2.06886(&)]TJ`
  - Extracted text: `'/afii59(84;/afii59)19;/afii59)30;/afii59)13;/afii59)15;/afii59)3);/f)0b;/afii59)03;/afii59)33;/afii59)52;/afii59)13;...'`
- **`WatchAndKnow.pdf` page 3** (`/KUCEWB+TTE1B2C2D8t00` and `/ZCDFRL+TTE1B27218t00`):
  - `/KUCEWB+TTE1B2C2D8t00`: `'/afii59706;/afii59725;กก/afii59717;/f70a;/afii59730;/afii59719;'` → deterministically decodes to **`บอกกล่าว`**!
  - `/ZCDFRL+TTE1B27218t00`: `'/afii5.723;/afii5.705;/afii5.728;/afii5.687;/afii5.722;/afii5.735;/afii5.725;'` (with `'.'` actually `'9'`, i.e., `afii59723`, `afii59705`, `afii59728`, ...)

### 3. Deterministic Recoverability Verdict

**100% deterministically recoverable**—with zero guessing—by decoding directly from the **raw content-stream bytes + font `/Encoding` `/Differences`**, **not** by regex-patching `pypdf`'s already-double-substituted text string:
1. Strip any leading `/` and trailing `;` from each `/Differences` glyph name.
2. Map `afii59681`–`afii59771` directly to Thai Unicode `U+0E01 + (n - 59681)` (verified: `afii59706→บ`, `afii59725→อ`, `afii59717→ล`, `afii59730→า`, `afii59719→ว`, `afii59744→เ`, `afii59705→น`, `afii59735→ื`, `afii59752→่`).
3. Map `f7xx` hex glyph names to `U+F7XX` and pass through existing `PUA_TO_THAI` (`decode_glyphs`).
4. Map standard AGL names (e.g., `space`, `quotedblleft`, `quotedblright`, `parenleft`).
5. Keep any unrecognised glyph name intact and flagged under `leaked_glyph_name`.
