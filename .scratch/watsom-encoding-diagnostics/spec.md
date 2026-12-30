Status: ready-for-agent

# Spec: Encoding Anomaly Detectors & Form XObject Font Collection

## Problem Statement

Running the extractor against a real-world corpus of 13 Thai Dhamma book PDFs revealed four gaps in diagnostic coverage:

1. **Missed fonts inside Form XObjects**: `Satipattan.pdf` reports `fonts: 0` despite extracting 73 pages of text, because its fonts live inside nested `/Form` XObject resource dictionaries (24 unique `(BaseFont, ToUnicode)` entries, e.g., page 5 contains `/DABKBE+PSL-Display`, `/DAGDDI+UPCABold`, and `/DAGIDM+PSL-DisplayBold`).
2. **Undetected leaked glyph names**: `Bodhidharma.pdf` (107,225 `/afii` tokens, 8,948 `/f7xx;` tokens) and `WatchAndKnow.pdf` (77,795 `/afii`, 5,827 `/f7xx;`) leak PostScript/AGL glyph-name tokens straight into extracted text without a dedicated warning.
3. **Mischaracterized / undetected symbol-mapped `ToUnicode` output**: `LuangTaHotline.pdf`, `MindfulnessHandbook.pdf`, and `Satipattan.pdf` extract 0.0% Thai Unicode with ~82–85% Latin-1/symbol/math characters. Their fonts (e.g., `UPCCBold`, `DBWittayu-Normal`, `PSL-ThaiCommon`, `UPCDBold`) *do* have `ToUnicode` CMaps, with `/Differences` containing Mac symbol glyph names (`/nbspace`, `/notequal`, `/approxequal`, `/lozenge`, `/pi`, `/integral`, `/radical`, `/summation`, `/apple`). Previously only `U+F8FF` was flagged, missing pages without `U+F8FF`.
4. **No per-font `U+FFFD` source-code inventory**: Five books (`book_Saitrong_Luangta_web.pdf`, `Book_Dhama in1hand_web.pdf`, `mindfulness-the-secret-to-introspection.pdf`, `KarnRooTham.pdf`, `Book_KaeFaoDoo_Web.pdf`) contain 15,608 `U+FFFD` replacement characters whose `ToUnicode` CMaps explicitly map source codes to `FFFD`. Page-level `replacement_character` alone does not tell an auditor which fonts or source codes are broken.

## Solution

Add targeted, threshold-specified diagnostic detectors and recursive Form XObject font collection at the extraction layer—preserving raw and decoded text byte-identically—and split open-ended forensic investigations into separate research tickets.

## User Stories

1. As a corpus auditor, I want fonts inside nested Form XObjects (with cycle protection) collected and deduplicated alongside page-level fonts, so that `fonts.json` and `summary.json` reflect every font used by a page.
2. As a corpus auditor, I want a `leaked_glyph_name` warning with a per-page count whenever extracted text contains leaked `/afii` or `/f7xx` glyph-name tokens, so that unreadable glyph-name leaks are surfaced clearly.
3. As a corpus auditor, I want a `symbol_mapped_text_suspected` warning (with per-page count) when a page has high density of non-ASCII Latin-1/math/symbol characters and near-zero Thai Unicode, so that fonts whose `ToUnicode` maps Thai glyphs to Latin/math symbols are caught even on pages without `U+F8FF`.
4. As a corpus auditor, I want clean Thai prose and clean English/ASCII prose not to trigger `leaked_glyph_name` or `symbol_mapped_text_suspected`, so that warning counts stay high-signal.
5. As a corpus auditor, I want the `ToUnicode` CMap parser to inventory source codes that explicitly map to `U+FFFD`, so that broken fonts can be audited directly without manually scanning raw CMaps.
6. As a tool maintainer, I want `raw.txt` and `decoded.txt` preserved byte-identically with no guessing, stripping, or silent rewriting of unknown glyphs, so that downstream forensic audits retain exact source evidence.
7. As a tool maintainer, I want CLI stderr formatting and `--quiet` suppression to include the new warning types consistently with existing warnings.

## Implementation Decisions

- **Keep changes minimal and schema-compatible (`schema_version: 1`)**:
  - Preserve all existing warning codes and keys.
  - Follow the existing single-count-field pattern (`unknown_pua_counts`) for each new page-level warning: add one count field per warning in per-page diagnostics and aggregate totals in the summary where appropriate. No speculative `ratio` or `sample` fields.
- **Recursive Form XObject font collection**:
  - Traverse page `/Resources` → `/Font` and recursively descend into `/Resources` → `/XObject` entries with `/Subtype` `/Form`.
  - Track visited indirect object references per page to prevent infinite recursion on cyclic Form XObject graphs.
  - Tolerate missing or indirect `/Resources`, `/Font`, and `/XObject` objects.
  - Reuse the existing content-hash deduplication and `pdf_pages` tracking.
- **Leaked glyph-name detector (`leaked_glyph_name`)**:
  - Match general token classes (not hardcoded sample strings):
    - Adobe glyph-name tokens: `/afii[0-9()]+;` (allows corrupted digit-like punctuation seen when PDF font encodings mangle ASCII digits, while staying general to any `/afii` code).
    - Private/hex glyph-name tokens: `/f[0-9a-fA-F()]{2,4};`
  - Trigger `leaked_glyph_name` on a page when total match count ≥ 1; store the integer count in the page diagnostics (and total in summary).
- **Symbol-mapped `ToUnicode` detector (`symbol_mapped_text_suspected`)**:
  - Character set: non-whitespace characters in Latin-1 Supplement (`U+00A0`–`U+00FF`), Latin Extended (`U+0100`–`U+024F`), General Punctuation/Currency/Letterlike/Arrows/Math Operators/Misc Technical/Geometric Shapes symbols (`U+2010`–`U+26FF`), excluding standard curly quotes/dashes/bullets/ellipsis (`‘’“”–—•…`) that appear normally in English and Thai typography.
  - Fixed page-level trigger thresholds (chosen to separate symbol-mapped Thai ~82–85% / 0% Thai from clean Thai 96–99% and clean English 95% ASCII / <1% symbol):
    - Non-whitespace character count on the page ≥ 20 (prevents firing on blank/page-number-only pages).
    - Thai Unicode ratio (`U+0E00`–`U+0E7F`) < 0.05 (5%).
    - Symbol/Latin-1 ratio ≥ 0.30 (30%).
  - Trigger `symbol_mapped_text_suspected` with the count of matching symbol/Latin-1 characters recorded per page.
  - Note: Do **not** describe this as "MacThai mojibake" in code/docs; fonts in the affected books *have* `ToUnicode` CMaps with Mac symbol glyph names (`/nbspace`, `/notequal`, `/approxequal`, `/pi`, `/apple`, etc.).
- **Per-font `U+FFFD` source-code inventory**:
  - Extend the existing `ToUnicode` CMap range parser to record any source codes whose destination resolves to `U+FFFD` (`<FFFD>`).
  - Do **not** guess or rewrite `U+FFFD` destinations.
- **No text modification policy**:
  - `decode_policy` remains `"documented PUA_TO_THAI only; unknown codes preserved"`.

## Golden Corpus Acceptance Table (Local / Manual Verification)

Automated CI tests run against committed synthetic PDFs/samples. Local corpus verification against the 13 downloaded PDFs must satisfy:

| PDF | `fonts` | `leaked_glyph_name` | `symbol_mapped_text_suspected` | Notes |
|-----|--------:|:-------------------:|:------------------------------:|-------|
| `Satipattan.pdf` | **24** (page 5 includes `c8642b016e3e`, `b2a491ce4558`, `055f2bd096d8`) | 0 | > 0 | Previously reported `fonts: 0` |
| `LuangTaHotline.pdf` | 10 | 0 | > 0 | Symbol-mapped `ToUnicode` |
| `MindfulnessHandbook.pdf` | 7 | 0 | > 0 | Symbol-mapped `ToUnicode` |
| `Bodhidharma.pdf` | 19 | > 0 | 0 | `/afii` + `/f7xx;` leak |
| `WatchAndKnow.pdf` | 13 | > 0 | 0 | `/afii` + `/f7xx;` leak |
| `DailyPrayer.pdf` | 20 | **0** | **0** | Clean Thai negative control |
| `manualOfSelfAwareness.pdf` | 2 | **0** | **0** | Clean English negative control |
| `KarnRooTham.pdf` | 28 | **0** | **0** | Thai with `U+FFFD` negative control for new warnings |
| `Book_KaeFaoDoo_Web.pdf` | 19 | **0** | **0** | Thai with `U+FFFD` |
| `Book_Dhama in1hand_web.pdf` | 37 | **0** | **0** | Thai with `U+FFFD` + intracluster spaces |
| `book_Saitrong_Luangta_web.pdf` | 46 | **0** | **0** | Thai with `U+FFFD` |
| `mindfulness-the-secret-to-introspection.pdf` | 22 | **0** | **0** | Thai with `U+FFFD` |
| `Book_Vimutidham.pdf` | 0 | **0** | **0** | Image-only PDF (all blank) |

## Testing Decisions

- **Primary seam**: Test through `extract_pdf` (checking returned `pages`, `summary`, and written diagnostics), with one thin CLI test verifying stderr formatting and `--quiet` suppression for the new warnings.
- **Byte-identical preservation**: Assert `raw.txt` and `decoded.txt` are byte-identical before and after changes on an existing committed sample (`samples/02_unknown_pua_f71b_mbu68_p925.pdf`).
- **CI fixtures**: Commit zero copyrighted third-party books; build minimal synthetic PDFs in tests (using `pypdf` writer) covering:
  - Nested `/Form` XObject font discovery and cyclic `/XObject` reference termination.
  - Leaked `/afii` and `/f7xx;` positive cases and clean URL/Thai/English negative cases.
  - Symbol-mapped Latin-1/math positive cases (without `U+F8FF`) and clean Thai, clean English (with curly quotes/dashes), and short (< 20 chars) negative cases.
  - `ToUnicode` CMap containing explicit `<FFFD>` destinations.
- **Prior art**: Follow `pytest` + `capsys` style in the existing test suite.

## Out of Scope

- Automatically decoding symbol-mapped `ToUnicode` text back to Thai Unicode.
- Automatically decoding `/afii...;` or `/f7xx;` glyph names into Thai characters.
- Adding unverified `U+FFFD` or `U+F8FF` character mappings.
- Composite "overall extraction quality" verdict field in `summary.json` (deferred until a consumer needs a policy-driven score).
- OCR for image-only PDFs (`Book_Vimutidham.pdf`).
- Open-ended forensic investigations (tracked separately as `needs-triage` research tickets).

## Tickets

1. `issues/01-form-xobject-font-collection.md` (`ready-for-agent`)
2. `issues/02-leaked-glyph-name-detector.md` (`ready-for-agent`)
3. `issues/03-symbol-mapped-text-detector.md` (`ready-for-agent`)
4. `issues/04-cmap-fffd-source-inventory.md` (`ready-for-agent`)
5. `issues/05-research-fffd-tounicode-gaps.md` (`needs-triage`)
6. `issues/06-research-afii-glyph-name-leak.md` (`needs-triage`)
