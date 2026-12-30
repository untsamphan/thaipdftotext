Status: needs-triage
Type: research

# Research: Root cause of `/afii` and `/f7xx;` glyph-name leaks

## Question

Why do `Bodhidharma.pdf` and `WatchAndKnow.pdf` emit `/afii` and `/f7xx;` glyph-name tokens when extracted via `pypdf`? Start by testing the hypothesis that fonts *without* `ToUnicode` (8/19 in `Bodhidharma.pdf`, 8/13 in `WatchAndKnow.pdf`) and TrueType `/Differences` glyph-name arrays are responsible, vs. the fonts *with* `ToUnicode` (11/19 and 5/13).

## Definition of Done

1. Identification of the exact font(s) (by `BaseFont`, `Subtype`, `Encoding`, `has_to_unicode`) that emit the `/afii` and `/f7xx;` runs in both PDFs.
2. Raw content-stream snippet showing the source bytes vs. `pypdf`-extracted text for at least one affected run in each PDF, explaining why malformed tokens like `/afii59(82;` and `/f)0a;` occur.
3. Assessment of whether deterministic decoding is possible (e.g., via standard Adobe Glyph List + font CMap/encoding) without guessing.
4. No changes to `decode.py` or `normalize.py` in this ticket.
