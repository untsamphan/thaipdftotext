# thaipdftotext

Small R&D command-line tool for converting poorly encoded Thai PDFs into plain text while preserving encoding evidence and diagnostics.

## Pipeline

1. **Extract** raw text, font dictionaries, `ToUnicode` CMaps, and text-position data (`pypdf`).
2. **Decode** documented legacy Windows/Mac Thai Private Use Area (PUA) positional glyphs. Unknown PUA characters are preserved visibly, never silently dropped.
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

## Knowledge Base (OKF v0.2)

Technical know-how transferred from `thaipitaka` lives in [`docs/knowledge/`](./docs/knowledge/index.md) in Open Knowledge Format (OKF) v0.2.
