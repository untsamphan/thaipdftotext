# thaipdftotext

Small R&D command-line tool for converting poorly encoded Thai PDFs into plain text while preserving encoding evidence and diagnostics.

## Pipeline

1. **Extract** raw text, font dictionaries, `ToUnicode` CMaps, and text-position data (`pypdf`).
2. **Decode** documented legacy Windows/Mac Thai Private Use Area (PUA) positional glyphs. Unknown PUA characters are preserved visibly, never silently dropped.
3. **Patch** (optional) checksum-bound, span-level overrides for unrecoverable glyphs (for example, font-specific rectangles like `U+F71B`).
4. **Normalize** (optional) Thai Unicode sequences: decomposed Sara Am, misordered tone marks, and double Sara E (`เเ` → `แ`).

## Usage

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"

# Extract plain text to stdout or a file
thaipdftotext input.pdf
thaipdftotext input.pdf -o output.txt --normalize

# Write full diagnostics (raw.txt, decoded.txt, pages.jsonl, fonts.json, summary.json)
thaipdftotext input.pdf --diagnostics-dir .tmp/run1

# Apply optional reviewed span patches
thaipdftotext input.pdf --patches patches.json --normalize -o output.txt
```

## Knowledge Base (OKF v0.2)

Technical know-how transferred from `thaipitaka` lives in [`docs/knowledge/`](./docs/knowledge/index.md) in Open Knowledge Format (OKF) v0.2.
