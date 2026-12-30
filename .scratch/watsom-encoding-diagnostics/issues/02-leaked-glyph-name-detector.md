Status: resolved
Type: task

# Add leaked glyph-name detector (`leaked_glyph_name`)

## Problem

`Bodhidharma.pdf` (107,225 `/afii`, 8,948 `/f7xx;`) and `WatchAndKnow.pdf` (77,795 `/afii`, 5,827 `/f7xx;`) leak PostScript/AGL glyph-name tokens straight into extracted text without a dedicated diagnostic warning.

## Requirements

- Match general token classes (not hardcoded sample strings):
  - `/afii[0-9()]+;`
  - `/f[0-9a-fA-F()]{2,4};`
- Emit warning `leaked_glyph_name` on a page when match count ≥ 1.
- Record a single integer count field per page (e.g., `leaked_glyph_name_count`) and aggregate total in `summary.json`.
- Format `leaked_glyph_name (<count>)` in CLI stderr output and suppress with `--quiet`.
- Preserve `raw.txt` and `decoded.txt` byte-identically (do not strip or decode leaked tokens).

## Acceptance Criteria

- Automated test through `extract_pdf` confirms positive detection on both standard (`/afii59707;/f710;`) and digit-mangled (`/afii59(82;/f)0a;`) tokens, and zero hits on clean URLs, paths, Thai prose, and English prose.
- Single CLI smoke test confirms stderr formatting and `--quiet` suppression.
- Existing committed sample `samples/02_unknown_pua_f71b_mbu68_p925.pdf` produces byte-identical `raw.txt` and `decoded.txt`.
- Local corpus verification: `Bodhidharma.pdf` and `WatchAndKnow.pdf` emit `leaked_glyph_name`; the other 11 PDFs emit 0.

## Comments

- Resolved in commit `14150ef`.
