# thaipdftotext

Small R&D command-line tool for converting poorly encoded Thai PDFs into plain text while preserving encoding evidence and diagnostics.

## Pipeline

1. **Extract** raw text (strictly stock `pypdf` output in `raw.txt`), font dictionaries, `ToUnicode` CMaps, and text-position data via a font-aware raw-byte decode seam.
2. **Decode** deterministic font-verified recovery rules (`DEFAULT_RECOVERY_RULES`) plus documented legacy Windows/Mac Thai Private Use Area (PUA) positional glyphs into `decoded.txt`. Unknown PUA characters and unverified/corrupted glyphs are preserved visibly, never silently dropped.
3. **Normalize** Thai Unicode sequences: decomposed Sara Am, misordered tone marks, and double Sara E (`เเ` → `แ`).

## Usage

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"

# Extract plain text to stdout or a file (warnings go to stderr)
thaipdftotext input.pdf
thaipdftotext input.pdf -o output.txt

# Suppress warnings on stderr
thaipdftotext input.pdf --quiet -o output.txt

# Write full diagnostics (raw.txt, decoded.txt, pages.jsonl, fonts.json, summary.json)
thaipdftotext input.pdf --diagnostics-dir .tmp/run1
```

## Diagnostics

`thaipdftotext` recursively collects fonts from both page `/Resources` and nested `/Form` XObjects (with cycle protection), inventories `U+FFFD` destination source codes in `ToUnicode` CMaps (`fffd_source_codes` in `fonts.json`), records every deterministic recovery action in `recovery_provenance` (`pages.jsonl`/`summary.json`), and emits per-page anomaly warnings on `stderr` (and in `pages.jsonl`/`summary.json`):

- `unknown_private_use_characters` — unmapped PUA code points preserved verbatim.
- `replacement_character` — `U+FFFD` characters in extracted text.
- `leaked_glyph_name` — leaked PostScript/AGL glyph-name tokens (`/afii...;`, `/f7xx;`).
- `symbol_mapped_text_suspected` — high density of Latin-1/symbol/math characters with near-zero Thai Unicode (common when `ToUnicode` CMaps use Mac symbol glyph names).
- `used_font_without_to_unicode`, `intracluster_space_detected`, `content_stream_upward_jump`, `blank_extracted_page`, `text_operations_without_extracted_text`, `blank_page_with_xobject`.

## Knowledge Base (OKF v0.2)

Technical know-how transferred from `thaipitaka` lives in [`docs/knowledge/`](./docs/knowledge/index.md) in Open Knowledge Format (OKF) v0.2.
