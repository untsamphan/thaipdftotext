# thaipdftotext

Small R&D command-line tool for converting poorly encoded Thai PDFs into plain text while preserving encoding evidence and diagnostics.

## Pipeline

1. **Extract** raw text (strictly stock `pypdf` output in `raw.txt`), font dictionaries, `ToUnicode` CMaps, and text-position data via a font-aware raw-byte decode seam.
2. **Decode** deterministic font-verified recovery rules (`DEFAULT_RECOVERY_RULES`), zero-ML-dependency `int8` outline verification/recovery (`thaipdftotext.outline`), font-consensus Thai-numeral-in-ASCII conversion (`0–9` → `๐–๙`), plus documented legacy Windows/Mac Thai Private Use Area (PUA) positional glyphs into `decoded.txt`. Unknown PUA characters, tofu boxes (`U+F71B`), and unverified/low-confidence glyphs are preserved visibly (with Top-3 outline diagnostic candidates), never silently dropped.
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

- `unknown_private_use_characters` — unmapped PUA code points preserved verbatim (prints codepoints/counts on `stderr`).
- `c0_control_character` — Unexpected C0 controls (`U+0000–U+001F`, excluding tab, line feed, form feed, and carriage return). The extractor preserves them and reports code point counts in diagnostics and on `stderr`.
- `c1_control_character` — C1 control characters (`U+0080–U+009F`) preserved verbatim (prints codepoints/counts on `stderr`).
- `reserved_thai_codepoint` — Unassigned Thai code points (`U+0E3B–U+0E3E`, `U+0E5C–U+0E7F`) reported in `reserved_thai_counts` and on `stderr`.
- `replacement_character` — `U+FFFD` characters in extracted text (prints `U+FFFD` count on `stderr`).
- `outline_glyph_abstained` — glyphs abstained during outline verification on that page (prints codepoint/code key and reason on `stderr`).
- `leaked_glyph_name` — leaked PostScript/AGL glyph-name tokens (`/afii...;`, `/f7xx;`).
- `symbol_mapped_text_suspected` — high density of Latin-1/symbol/math characters with near-zero Thai Unicode (common when `ToUnicode` CMaps use Mac symbol glyph names).
- `ocr_garbage_suspected` — At least 10 non-whitespace characters, zero Thai characters, and at least 35% punctuation, symbols, or control characters. The heuristic excludes dots that link a Latin title to its page number.
- `thai_numeral_in_ascii_converted` — font-level consensus (`>= 3` ASCII digit glyphs `'0'–'9'`, `>= 80%` matching visual Thai numerals `๐–๙`) triggered automatic conversion in `decoded.txt` (`raw.txt` stays untouched).
- `used_font_without_to_unicode`, `intracluster_space_detected`, `content_stream_upward_jump`, `blank_extracted_page`, `text_operations_without_extracted_text`, `blank_page_with_xobject`.

Abstained or tofu (`U+F71B`) glyphs recorded during outline verification retain their original text in `decoded.txt` and attach Top-3 diagnostic candidates in `fonts.json` / `summary.json` without breaking `schema_version: 1`.

For offline font-by-font auditing without mutating extracted text, use:

```bash
.venv/bin/python3 scripts/verify_outlines.py input.pdf
```

## Architecture

```text
src/thaipdftotext/
  extract.py        # Page/PDF extraction, pypdf single-pipeline replay, diagnostics
  cmap.py           # ToUnicode CMap parsing + bounded LRU cache (CMAP_MAPS_CACHE_MAXSIZE)
  ttf.py            # Stdlib/fontTools TTF glyf & CIDToGIDMap helpers + LRU caches
  outline/          # Zero-ML-dependency int8 hybrid outline verification (Stages 0–4)
    extract.py      # Unified TTF/CFF polyline extraction (fontTools, truncated hmtx)
    features.py     # Tofu gate, slant/scale calibration, 557-dim VHOG + 16x16 raster
    model.py        # Pure-Python math.sumprod int8 RBF+MLP, MLLR, Hungarian, ortho rules
    audit.py        # Offline PDF font audit & diagnostic classification
    model_tier12_k3_int8.bin  # Packaged Tier 1+2 K=3 int8 weights (~511 KiB)
    MODEL_CARD.md   # Training provenance & verified zero-shot benchmarks
  recovery/         # Raw-byte recovery rules, data loaders, and DEFAULT_RECOVERY_RULES
    data.py         # Rule IDs, verified MacThai/non-Thai maps, packaged JSON loaders
    rules.py        # FontContext, RawTextRun, RecoveryAction, 10 recovery rules
  decode.py         # Documented Windows/Mac Thai PUA_TO_THAI mapping
  normalize.py      # Thai Unicode normalization and intracluster-space detection
  cli.py            # CLI entry point
scripts/
  verify_outlines.py         # Offline Phase A outline audit CLI
  download_fonts.py          # Download Tier 1 + Tier 2 open-licensed font bank
  audit_font_bank.py         # Audit font bank & write manifest.json
  train_outline_model.py     # Reproducible offline Tier 1+2 int8 model trainer
  trainer.py / trainer.c     # C-accelerated offline AdamW trainer (runtime stays pure Python)
  sweep_outline_thresholds.py # Reproducible gate threshold sweep (tau_sim, min_prob, min_margin)
```

Both `raw.txt` and `decoded.txt` flow through `pypdf`'s own layout engine: when one or more runs on a page match a rule in `DEFAULT_RECOVERY_RULES`, `_extract_with_recovered_runs()` replays the page substituting only those recovered operands (so unrecovered runs keep stock `pypdf` decoding, spacing, and line breaks). Packaged reference JSON files (`nikhahit_fingerprints.json`, `type0_outline_map.json`) and outline model files (`model_tier12_k3_int8.bin`, `MODEL_CARD.md`) are declared under `[tool.setuptools.package-data]` in `pyproject.toml`. Runtime dependencies are `pypdf` and `fonttools` (no ML runtime dependencies).

## Testing

```bash
# Fast unit, outline verification, rule-ordering, and packaging tests
.venv/bin/pytest -q -m 'not corpus'

# Opt-in Watsom, LP Teean, and teacher-corpus tests
THAIPDFTOTEXT_RUN_CORPUS=1 .venv/bin/pytest tests/test_corpus.py -v
```

Pre-recovery and post-recovery corpus baselines (hashes and counts only, zero copyrighted text) live at `.scratch/watsom-encoding-recovery/golden-baseline.json`, `.scratch/watsom-encoding-recovery/golden-post-recovery.json`, and `.scratch/lpteean-encoding-recovery/golden-post-recovery.json`.

The [teacher corpus provenance guide](docs/knowledge/pipeline/teacher-corpus.md) lists verified editions and explains how to enable checks for all 24 teacher PDFs and the Thai and English clean controls.

GitHub Actions runs Ruff, mypy, and the unit and wheel-packaging tests on pushes. The separate corpus job runs on pushes to `main`. It verifies the PDF checksums before running the full suite and fails on any skipped test. See [corpus CI setup](docs/knowledge/pipeline/teacher-corpus.md#corpus-ci).

## Knowledge Base (OKF v0.2)

Technical know-how transferred from `thaipitaka` lives in [`docs/knowledge/`](./docs/knowledge/index.md) in Open Knowledge Format (OKF) v0.2 (including [Unfixable PDF Artifacts](./docs/knowledge/pitfalls/unfixable-pdf-artifacts.md) for verified "notice, no auto-fix" issues).
