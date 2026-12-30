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

## Architecture

```text
src/thaipdftotext/
  extract.py        # Page/PDF extraction, pypdf single-pipeline replay, diagnostics
  cmap.py           # ToUnicode CMap parsing + bounded LRU cache (CMAP_MAPS_CACHE_MAXSIZE)
  ttf.py            # Stdlib TTF glyf/outline helpers + bounded LRU caches (TTF_CACHE_MAXSIZE)
  recovery/         # Raw-byte recovery rules, data loaders, and DEFAULT_RECOVERY_RULES
    data.py         # Rule IDs, verified MacThai/non-Thai maps, packaged JSON loaders
    rules.py        # FontContext, RawTextRun, RecoveryAction, 5 recovery rules
  decode.py         # Documented Windows/Mac Thai PUA_TO_THAI mapping
  normalize.py      # Thai Unicode normalization and intracluster-space detection
  cli.py            # CLI entry point
```

Both `raw.txt` and `decoded.txt` flow through `pypdf`'s own layout engine: when one or more runs on a page match a rule in `DEFAULT_RECOVERY_RULES`, `_extract_with_recovered_runs()` replays the page substituting only those recovered operands (so unrecovered runs keep stock `pypdf` decoding, spacing, and line breaks). Packaged reference JSON files (`nikhahit_fingerprints.json`, `type0_outline_map.json`) are declared under `[tool.setuptools.package-data]` in `pyproject.toml`.

## Testing

```bash
# Fast unit, rule-ordering, and packaging tests
.venv/bin/pytest -q

# Opt-in 13-book Watsom corpus regression test (requires mounted corpus)
THAIPDFTOTEXT_RUN_CORPUS=1 .venv/bin/pytest tests/test_corpus.py -v
```

Pre-recovery and post-recovery corpus baselines (hashes and counts only, zero copyrighted text) live at `.scratch/watsom-encoding-recovery/golden-baseline.json` and `.scratch/watsom-encoding-recovery/golden-post-recovery.json`.

## Knowledge Base (OKF v0.2)

Technical know-how transferred from `thaipitaka` lives in [`docs/knowledge/`](./docs/knowledge/index.md) in Open Knowledge Format (OKF) v0.2.
