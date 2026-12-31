# Outline Model Card — `model_tier12_k3_int8.bin` (`Tier1+2_All_203f`)

## Overview

- **Artifact**: `src/thaipdftotext/outline/model_tier12_k3_int8.bin` (`523,063` bytes / `510.8 KiB`; format `THOL1`, per-row symmetric `int8` weights + `float32` row scales)
- **Architecture**: `557`-dim CCW-invariant calibrated Hybrid (`301`-dim Vector-HOG + `256`-dim blurred `16×16` even-odd scanline raster) → `0.50 × K=3 RBF` (`570` prototypes, `γ=18.0`) + `0.50 × MLP (557→256→190, ReLU)`
- **Classes**: `190` Unicode characters (Thai `U+0E01–U+0E5B` + ASCII printable + punctuation)
- **Runtime dependencies**: Pure Python stdlib (`math.sumprod` with fallback, `struct`, `json`, `importlib.resources`) — zero ML runtime dependencies
- **Default OOD gate**: `max_sim >= 0.76` (plus Stage 0 `is_tofu_box` gate)

## Training Provenance

- **Total training set**: `203` faces, `37,109` glyphs (swap-safe `GSUB` harvesting rejecting contextual `SingleSubst` mark-reordering swap subtables while keeping PUA `U+E000–U+F8FF` targets allowed; SIPA deduplicated against `Sarabun` at `cos > 0.995`).
- **Tier 1 (`SIL OFL 1.1` / `Apache-2.0`, `142` faces)**:
  - `30` Thai families (`92` faces: `11` looped, `11` loopless, `8` calligraphic/display)
  - `15` Latin/monospace/script families (`50` faces)
  - (`3` negative-only OOD symbol/math families evaluated strictly out-of-sample, never trained)
- **Tier 2 (`61` faces)**:
  - `fonts-tlwg` (`GPLv2+` Font Exception, `13` families, `40` faces)
  - SIPA National Fonts (`TH Sarabun New`, `TH Sarabun PSK`, `2` families, `6` faces, deduped vs. `Sarabun`)
  - JS Fonts (`10` Unicode-`cmap`-verified families, `15` faces)
- **Hard blocklist (`0` violations)**: `Angsana*`, `Cordia*`, `Browallia*`, `*UPC`, `Leelawadee*`, `Tahoma*`, `DB*`, `PSL*`, `JSJindara*`, `Chulabhorn*`, `TEPC*`, `UPCM*`.

## Verified Zero-Shot Benchmarks

> **Reproducibility & Licensing Note**: The benchmark table below is recorded from [`docs/benchmarks/step1_report.md`](../../../docs/benchmarks/step1_report.md) (including the `tau_sim` sweep table); the font bank breakdown is in [`docs/benchmarks/font_bank_audit.md`](../../../docs/benchmarks/font_bank_audit.md). The full training pipeline (`scripts/download_fonts.py`, `scripts/audit_font_bank.py`, `scripts/train_outline_model.py`, `scripts/trainer.py`, `scripts/trainer.c`) is committed — run those scripts to download the Tier 1 + Tier 2 font bank into `.tmp/font_bank/` and rebuild the weights. No font binaries are redistributed in this package; the shipped `int8` classifier weights trained on Tier 1 (`SIL OFL 1.1` / `Apache-2.0`) and Tier 2 (`fonts-tlwg` `GPLv2+` with Font Exception, SIPA National Fonts, and JS Fonts) are not treated as covered by the source fonts' GPL license.

From [`docs/benchmarks/step1_report.md`](../../../docs/benchmarks/step1_report.md) (`Tier1+2_All_203f`, `K=3`, `int8`, `2.7 ms/glyph`, `f64→int8` drift `+0.10 pp`):

| Benchmark | Metric |
|---|---|
| `T1` (950 unseen Watsom glyphs) | `97.05%` S2 → **`97.05%`** S3 (`98.95%` Top-3) |
| `T2` MBU `AngsanaNew` (193 glyphs) | `100.0%` S2 → **`100.0%`** S3 |
| `T2-PUA` (41 glyphs) | **`100.0%`** |
| `T3` Bucket C (144 glyphs) | `97.92%` S2 → **`97.92%`** S3 (`98.51%` after Stage 4) |
| `Silent-21` (21 glyphs) | **`100.0%` (`21/21`)** |
| `T4` MacThai CFF Hungarian (1,469 glyphs) | `96.66%` S2 → **`98.09%`** Hung (`97.93%` median font Top-1, `100.0%` median Top-3) |
| `T5` Watsom variants (32 glyphs) | **`100.0%`** |
| OOD leakage (`τ=0.76`) | `T6g` `0/27`, `EngPDF` `0/98`, `Lat618` `4/618 (0.65%)`, `F71B` `0/4`, `Wingdings` `0/3` |
| Thai-numeral-in-ASCII | `T6_30` `30/30`, `UPCM_10` `10/10` |
| Pali safety (Stage 4) | `DailyPrayer` Pali `100.0%` (`0` flips), `MBU Tipitaka` Pali `100.0%` (`0` flips, `0/16` `ฺ` flips) |
