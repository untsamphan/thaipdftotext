Status: resolved
Type: task

# Add symbol-mapped text detector (`symbol_mapped_text_suspected`)

## Problem

`LuangTaHotline.pdf`, `MindfulnessHandbook.pdf`, and `Satipattan.pdf` extract 0.0% Thai Unicode and ~82–85% Latin-1/symbol/math characters because their fonts' `ToUnicode` CMaps map Thai glyphs to Mac symbol glyph names (`/nbspace`, `/notequal`, `/approxequal`, `/lozenge`, `/pi`, `/integral`, `/radical`, `/summation`, `/apple`, etc.). Pages without `U+F8FF` currently emit no encoding warning.

## Requirements

- Count non-whitespace characters in Latin-1 Supplement (`U+00A0`–`U+00FF`), Latin Extended (`U+0100`–`U+024F`), and symbol/math blocks (`U+2010`–`U+26FF`), excluding standard typographic punctuation (`‘’“”–—•…`).
- Emit `symbol_mapped_text_suspected` on a page when ALL hold:
  - Non-whitespace char count ≥ 20
  - Thai Unicode ratio (`U+0E00`–`U+0E7F`) < 0.05
  - Symbol/Latin-1 ratio ≥ 0.30
- Record a single integer count field per page (e.g., `symbol_mapped_char_count`) and aggregate total in `summary.json`.
- Format `symbol_mapped_text_suspected (<count>)` in CLI stderr output and suppress with `--quiet`.
- Preserve `raw.txt` and `decoded.txt` byte-identically (do not attempt to decode).

## Acceptance Criteria

- Automated test through `extract_pdf` confirms positive detection on synthetic symbol-mapped text without `U+F8FF`, and zero hits on clean Thai prose, clean English prose (including curly quotes/dashes), and short (< 20 non-whitespace chars) pages.
- Single CLI smoke test confirms stderr formatting and `--quiet` suppression.
- Existing committed sample `samples/02_unknown_pua_f71b_mbu68_p925.pdf` produces byte-identical `raw.txt` and `decoded.txt`.
- Local corpus verification: `LuangTaHotline.pdf`, `MindfulnessHandbook.pdf`, and `Satipattan.pdf` emit `symbol_mapped_text_suspected`; the other 10 PDFs emit 0.

## Comments

- Resolved in commit `1ae654d`.
