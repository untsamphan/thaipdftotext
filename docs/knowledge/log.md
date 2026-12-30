# Update Log

## 2026-12-29
- **Initialization**: Scaffolded OKF v0.2 knowledge bundle transferring Thai PDF encoding and extraction know-how from `thaipitaka`.
- **Pipeline simplification**: Updated the staged conversion pipeline to three stages (Extract, Decode, Normalize).
- **CLI warnings**: Documented `stderr` anomaly warning output and the `-q`/`--quiet` flag.

## 2026-12-30
- **Watsom encoding diagnostics**: Added `pitfalls/glyph-leaks-and-symbol-cmaps.md` documenting `leaked_glyph_name` and `symbol_mapped_text_suspected` detection rules and corpus verification results.
- **Form XObject fonts & `U+FFFD` CMap inventory**: Updated `pitfalls/cmap-and-fonts.md` and `pipeline/staged-conversion.md` to cover recursive `/Form` XObject font collection (with cycle protection) and `fffd_source_codes` (including multi-code-unit UTF-16BE destinations).
