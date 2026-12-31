---
type: Architecture Decision
title: Flexible Outline Verification
description: Zero-dependency hybrid vector/raster glyph recognition, per-font calibration, multi-script OOD gating, and 0-KB orthographic tie-breaking.
tags: [architecture, outline-verification, fonts, thai, pdf, ttf, cff]
status: draft
generated: { by: agent/gemini-neon, at: "2026-12-31T03:02:00Z" }
sources:
  - id: src-ttf
    resource: src/thaipdftotext/ttf.py
    title: Stdlib TrueType glyf slicing and outline helpers
  - id: src-recovery-rules
    resource: src/thaipdftotext/recovery/rules.py
    title: Font-aware raw-byte recovery rules
  - id: src-recovery-data
    resource: src/thaipdftotext/recovery/data.py
    title: Verified MacThai CMap hashes and packaged outline tables
  - id: pipeline-staged
    resource: ./staged-conversion.md
    title: Staged Conversion Pipeline
  - id: pitfalls-cmap
    resource: ../pitfalls/cmap-and-fonts.md
    title: Fonts and ToUnicode CMaps
---

# Flexible Outline Verification

## 1. Problem & Limitations of Geometry and Hashing

Hardcoded `glyf` SHA-256 maps (`nikhahit_fingerprints.json`, `type0_outline_map.json`), hardcoded MacThai CMap SHA-256 allowlists (`recovery/data.py`), and bounding-box heuristics cannot generalize to unseen Thai fonts or minor glyph variations:[^src-recovery-data][^pitfalls-cmap]

- **Bounding-box heuristics are ambiguous**: low *mai tho* (`U+0E49`) passes naive `nc=2` *nikhahit* (`U+0E4D`) ring checks, and *thanthakhat* (`U+0E4C`) resembles *mai tho* without contour inspection.[^pitfalls-cmap]
- **Exact hashing breaks on unseen fonts and subtle redraws**: even deterministic canonical geometric hashing (invariant to hinting, translation, UPM, scale, winding, and start point via 24-point arc-length resampling) matched only **`7/21 (33.3%)`** of intra-font positional variants across 15 clean `(font, char)` groups, whereas fuzzy analytical Vector-HOG (`cos >= 0.95`) matched **`20/21 (95.2%)`**. Within the same font, Thai positional vowels and tone marks undergo subtle shape redraws rather than pure translations.
- **Subsetted fonts invert or omit metadata**: `0/139` Watsom + MBU `/Type0` fonts retain `cmap` or `post != 3.0`, `JSJindara` reverses contour winding (CCW) on `1,526/1,526 (100%)` of glyph occurrences, negative `hmtx` advance widths appear as unsigned `> 32767` (e.g., `65532 = -4`), and `48.9% (203/415)` of MacThai `/Type1` CFF combining marks have non-zero advance widths.

## 2. Unified Polyline IR (TTF + CFF)

Flattening TrueType `glyf` quadratic contours (both simple glyphs and recursive composite `numberOfContours < 0` glyphs) and CFF `/FontFile3` Type 2 cubic charstrings into one format-agnostic polyline intermediate representation (IR) lets a single verification engine cover both `/Type0` `/CIDFontType2` subsets and `/Type1` CFF fonts (enabling replacement of the 38 hardcoded MacThai `/ToUnicode` SHA-256 hashes in `recovery/data.py`).[^src-ttf][^src-recovery-data]

Note that [ttf.py](../../../src/thaipdftotext/ttf.py) already accepts omitted `/CIDToGIDMap` as `/Identity` per PDF 1.7 §9.7.4.2; only stream-based `/CIDToGIDMap` tables and composite/CFF contour decoding remain to be added for full runtime coverage.[^src-ttf]

## 3. Verified Zero-Shot Benchmark Summary

All models below were trained **zero-shot on preinstalled macOS system fonts** (19 Thai faces, or 27 faces = 19 Thai + 8 Latin for multi-script tests; zero Watsom or MBU fonts seen) and benchmarked with **pure-Python stdlib inference (`math.sumprod`)** across 13 Watsom PDFs + 5 MBU `samples/` PDFs:

- **Evaluation sets**: `T1` = 950 clean Watsom `/Type0` glyphs (including `DailyPrayer.pdf` UPC families); `T2` = 193 MBU `AngsanaNew` glyphs (including `T2-PUA` = 41 PUA); `T3` = 144 Bucket C + *nikhahit* outlines; `Silent-21` = 21 unique silent single-codepoint mismaps; `T4` = 1,469 MacThai `/Type1` CFF glyphs; `T5` = 32 intra-font above-mark variants; plus OOD sets `T6g` (27 genuine Watsom non-Thai), `Lat618` (618 unseen macOS Latin glyphs), `4` `U+F71B` tofu boxes, `3` `Wingdings-Regular` glyphs, `DailyPrayer.pdf` genuine Pali (`296` tokens), and phinthu-dense MBU Tipitaka Pali (`samples/02`, `1,500` tokens incl. `20` *phinthu* `ฺ`).

| Approach (Zero-Shot, Pure-Python Stdlib) | T1 (950) Top-1/3 | T2 (193) Top-1/3 | T2-PUA (41) | T3 (144) Top-1/3 | S21 Top-1 | T4 CFF (1,469) Top-1/3 | OOD / Pali Safety (`T6g` / `Lat618` / `F71B` / `Wdg`) | ms/gl | Footprint (f32 / int8) | Notes |
|---|---:|---:|---:|---:|---:|---:|---|---:|---:|---|
| `B1_VHOG_LogReg` (raw, 19f) | 84.4 / 93.8% | 86.5 / 95.3% | 95.1% | 91.0 / 95.8% | 95.2% | 88.4 / 96.3%* | Thai-only (~55% OOD leak) | 0.45 | 102 / 26 KB | Collapses on italics (-22 pp) & loopless |
| `VHOG_MLP_slantAug` (19f) | 94.6 / 98.5% | 90.2 / 94.8% | **97.6%** | 94.4 / 98.6% | 85.7% | 92.5 / 98.1%* | Thai-only | **0.66** | 291 / 73 KB | Best pure-vector Top-1; overconfident OOD |
| `VHOG_MQDF_k4` (subspace, 19f) | 92.7 / 98.4% | 89.1 / 97.4% | 87.8% | 95.8 / 97.9% | 95.2% | 94.3 / 99.0%* | Thai-only | 1.82 | 511 / 128 KB | Strong isolated subspace; weaker PUA |
| `Raster16_Chamfer` (19f) | 73.5 / 90.9% | 69.4 / 88.1% | 56.1% | 77.1 / 95.1% | 85.7% | 77.5 / 93.7% | Thai-only | 2.49 | 457 / 114 KB | Blurs fine Thai head-loop topology |
| `VHOG_MQDF + TangentRerank` (19f) | 93.2 / **99.3%** | 90.7 / **99.0%** | 87.8% | 95.8 / 98.6% | 95.2% | 94.7 / **99.3%*** | Thai-only | 4.51 | 2,338 / 585 KB | Highest isolated Top-3; large footprint |
| `Hybrid_K3_RBF` (VHOG+Rast16, 19f) | 92.3 / 99.1% | **91.2** / 98.4% | 92.7% | 93.1 / 98.6% | 95.2% | 91.6 / 98.0%* | Thai-only | 1.50 | 577 / 144 KB | Best compact single-model Pareto point |
| `Hybrid_MLP_slantAug` (19f) | **95.5** / 98.4% | 86.5 / 95.9% | 90.2% | **96.5** / 97.9% | 95.2% | 93.7 / 98.3%* | Thai-only | 1.95 | 571 / 143 KB | Top isolated single-model accuracy |
| `K3-int8 Proto-MLLR+Uniq+MLP` (19f) | 95.2 / 99.2% | 88.1 / 97.9% | 82.9% | 95.8 / 98.6% | 95.2% | **95.2 / 99.2%** | Thai-only | ~2.1 | 1,148 / 287 KB | Fixed CFF, real `int8` (<0.1 pp drift); PUA needs GSUB |
| `+ Geom-Partitioned Hungarian` (T4) | — | — | — | — | — | **96.5%** (med **98.5 / 100%**) | — | +2 ms/font | +0 KB | Uses geometric combining partition (`is_geom_combining`) |
| `MultiScript K3-int8 + Tofu + sim>=0.76` (19f / 27f) | 92.0 / 91.7% | 80.3 / 82.4% | — | **97.2** / 94.4% | 95.2% | — | **0/27 / 1.9%→1.0% / 0/4 / 0/3** | 3.28 | 1,892 / **473 KB** | 190 classes; ~50× lower OOD leak |
| `+ 0-KB Thai Orthographic Rules` | — | — | — | 94.8% (127/134) | **100%** (21/21) | — | **DailyPrayer Pali: 100% (0/284 flips); MBU Tipitaka: 93.4% (+6.93 pp, 0/1,297 flips, 0/20 `ฺ` flips)** | +0.01 | +0 KB | Beats 250-KB trigram LM on Pali safety |

*\*`T4` rows marked `*` reflect initial pre-fix CFF width extraction; verified fixed-CFF `T4` metrics are reported on `K3-int8 Proto-MLLR+Uniq+MLP` (`95.2% / 99.2%`) and `Geom-Partitioned Hungarian` (`96.5%`).*

## 4. Target 5-Stage Zero-Dependency Architecture

To preserve `raw_text` and obey the non-guessing invariant in `AGENTS.md`, deploy flexible outline verification in five stages:[^pipeline-staged]

1. **Stage 0 — Deterministic Fast-Paths & Tofu Gate**: Keep exact `/Encoding` `/Differences`, existing SHA-256 fast-path caches, and a deterministic `is_tofu_box` filter (`nc == 1`, `solidity >= 0.96`, `h/base_h >= 0.75`, `w/base_h >= 0.25`) that catches `4/4 (100%)` `U+F71B` rectangles and `19/19 (100%)` `.notdef` boxes with `0/2,813 (0.00%)` false positives, preserving them as unrecoverable.[^pitfalls-pua]
2. **Stage 1 — Per-Font Unsupervised Geometric Calibration**: Estimate italic slant and vertical cap-height (`base_h`) directly from each PDF font's own outlines (identifying combining marks via `is_geom_combining` alongside `adv == 0 or adv > 32767`). This resolves `0.35–0.41` vs `0.47–0.58` UPM scale skew (`JasmineUPC`: `58.3% → 91.7%`) and italic shear (`CordiaNew-Italic`: `70% → 90–100%`).
3. **Stage 2 — Unified Multi-Script `int8` Hybrid Classifier (`~473 KB`, `~3.3 ms/glyph`)**: Combine analytical Vector-HOG + `16×16` blurred even-odd scanline raster into an `int8`-quantized `K=3` RBF + MLP ensemble trained offline on **100+ open Thai fonts** (TLWG + Google Fonts) + **all `GSUB` positional alternates** + **ASCII/punctuation** (with Latin reference fonts), gated by `max_sim >= 0.76`.
   - **Critical OOD guardrail**: Never apply an unconditional `nonthai_top5` cutoff — symmetric evaluation proved it silently drops `4.5–6.3 pp` of valid Thai glyphs (`T1` `91.3% → 86.8%`, `T3` `93.8% → 87.5%`). Any run-level script gate for visual twins (`'0'`/`'๐'`, `'.'`/`'ฺ'`, `'n'`/`'ท'`) must be strictly conditioned on verified surrounding Latin/digit runs.
4. **Stage 3 — Within-Font Adaptation & Global Assignment**:
   - **Intra-font matching (`cos >= 0.96`)** against clean peer glyphs in the same font for positional variants.
   - **Nearest-`K=3`-prototype MLLR mean-shift + single base-consonant uniqueness prior** (applied once, excluding `ญ`/`ฐ` alternates and combining marks) for `/Type0` subsets.
   - **Geometric-partitioned Hungarian assignment** for whole-font `/Type1` CFF verification (`96.5%` Top-1, `98.5%` median font Top-1, `100.0%` median Top-3).
5. **Stage 4 — 0-KB Deterministic Thai Orthographic Tie-Breaking + Abstention**: Strip intracluster `TJ` spaces before applying hard Thai invariants (`ๅ` only after `ฤ`/`ฦ`, decomposed `ํ+[tone?]+า` → `[tone?]+ำ`, combining-mark cluster legality) strictly to break low-margin Top-3 outline ties. Drop any character trigram LM (unnecessary `250 KB` overhead that destroys Pali *phinthu* `ฺ`). Any glyph below strict `(p1, margin)` thresholds stays visibly preserved with Top-3 diagnostic candidates.

## 5. Training Font Bank & Provenance Hygiene

To eliminate the macOS 19-font diversity bottleneck (which lacks book serifs like `Angsana`/`Sarabun`, calligraphic faces, and diverse loopless families) without violating licenses or leaking test sets, organize the offline training bank into two license tiers plus an explicit exclusion list. Apply a uniform **max 4 faces per family** selection (`Light 300`, `Regular 400`, `Bold 700`, `Regular Italic` where available; Variable Fonts instantiated at `wght=300, 400, 700` via `fontTools.varLib.instancer`) so weight-heavy families do not drown out 1–2 face families.

### Tier 1 — Permissive Core (`SIL OFL 1.1` / `Apache-2.0`, 48 Families)
Cleanest provenance for shipping derived `int8` weights inside `thaipdftotext`, sourced from `github.com/google/fonts`:

- **Thai — 30 Families**:
  - *Looped Book Serif & Traditional Sans (11)*: `sarabun`, `notoserifthai`, `notosansthailooped`, `ibmplexsansthailooped`, `taviraj`, `trirong`, `pridi`, `maitree`, `athiti`, `niramit`, `fahkwang` (closes the `AngsanaNew` / `CordiaNew` / `*UPC` / `DBThaiTextX` / `JSJindara` gap).
  - *Loopless Modern / Geometric (11)*: `notosansthai`, `ibmplexsansthai`, `anuphan`, `prompt`, `kanit`, `mitr`, `baijamjuree`, `chakrapetch`, `k2d`, `kodchasan`, `krub` (closes the `DBGillSiamX-Light` gap).
  - *Calligraphic / Brush / Handwritten / Display (8)*: `charm`, `charmonman`, `srisakdi`, `chonburi`, `sriracha`, `pattaya`, `itim`, `mali` (closes the `DBPenThaiX` / `DBMahaChaiX` / `DBKingKaan` gap).
- **Latin + Monospace + Script — 15 Families** (for multi-script ~190-class training):
  - *PDF metric-compatible classics (5)*: `ofl/tinos` (`Times`), `ofl/arimo` (`Arial`), `apache/cousine` (`Courier`), `ofl/carlito` (`Calibri`), `ofl/caladea` (`Cambria`).
  - *Modern sans / serif / condensed / script (7)*: `ofl/inter`, `ofl/roboto`, `ofl/opensans`, `ofl/sourceserif4`, `ofl/merriweather`, `ofl/oswald`, `ofl/caveat`.
  - *Monospace (3)*: `ofl/jetbrainsmono`, `ofl/firacode`, `ofl/inconsolata`.
- **Negative-Only OOD Threshold Calibration — 3 Families** *(not trained as Thai classes)*: `ofl/notosanssymbols`, `ofl/notosanssymbols2`, `ofl/notosansmath`.

### Tier 2 — Legacy Thai DTP & Rich-`GSUB` Ablation Pack (`GPLv2+` / Public Dedication, 25 Families)
Evaluate as an explicit ablation against Tier 1, and only fold into shipped `int8` weights if zero-shot gains on held-out commercial fonts (`DB*`, `PSL*`, `Angsana`/`*UPC`) justify `GPLv2+` training provenance:

- **`fonts-tlwg` (13 families, `linux.thai.net/pub/thailinux/software/fonts-tlwg/fonts/`)**: `Norasi`, `Kinnari`, `Laksaman`, `Garuda`, `Loma`, `Waree`, `Umpush`, `Sawasdee`, `Purisa`, `TlwgMono`, `TlwgTypewriter`, `TlwgTypist`, `TlwgTypo` — legacy Thai print proportions and complete TLWG `GSUB` positional alternates.
- **Thai National Fonts (SIPA / DIP, 2 primary families, `github.com/epsilonxe/SIPAFonts`)**: `TH Sarabun New`, `TH Sarabun PSK` (with both `GSUB` and legacy Windows PUA `U+F700–U+F71A` slots; skip the remaining 11 SIPA families already modernized in Tier 1 OFL and deduplicate near-identical glyphs at `cos > 0.995` against `Sarabun`).
- **JS Fonts (10 families, 2006 public / GPLv2 release via `jeffmcneill/thai-font-collection`)**: `JS Chanok`, `JS Saksit`, `JS Angsumalin`, `JS Wansika`, `JS Chawlewhieng`, `JS Chaimongkol`, `JS Prasoplarp`, `JS Sadayu`, `JS Thanaporn`, `JS Wanida` — captures 1990s Thai DTP book/display aesthetics. Two mandatory guardrails: (1) verify a true Unicode `U+0E01–U+0E5B` `cmap` (`>= 80/87` code points) before ingestion (classic copies frequently use TIS-620/Windows-874/MacThai slots and reversed CCW winding), and (2) hard-exclude `JSJindara*` since it appears in Watsom `T1`/`T3`.

### Hard Blocklist (Never Download / Never Train On)
- **Proprietary Windows Thai**: `Angsana*`, `Cordia*`, `Browallia*`, `DilleniaUPC`, `EucrosiaUPC`, `FreesiaUPC`, `IrisUPC`, `JasmineUPC`, `KodchiangUPC`, `LilyUPC`, `Leelawadee*`, `Tahoma*` *(Microsoft / Unity Progress EULA + `T1`/`T2`/`T3` test leakage)*.
- **Held-out corpus PDF families**: `DB*`, `PSL*`, `JSJindara*`, `ChulabhornLikitText*`, `TEPC*`, `UPCM*`.

### Curation Guardrails
- Harvest all `GSUB` positional alternates and legacy PUA (`U+F700–U+F71A`, `U+F884–U+F89E`) glyphs mapped back to canonical Thai code points.
- Store font binaries strictly locally under `.tmp/font_bank/` (never commit font files to git) and enforce a strict font-family train/eval split.

## 6. Optional Offline ML Oracle

`OpenThai2.2-OCR-Text` (Apache-2.0, `~8 MB` ONNX, `~0.39 s/page` CPU) includes a dedicated secondary recognizer for loopless/old Thai fonts and a dedicated classifier for old-style `๙` vs `๕`. It is a strong candidate as an optional offline `[oracle]` extra for automated ground-truth curation (closing the no-renderer oracle caveat in [cmap-and-fonts.md](../pitfalls/cmap-and-fonts.md)) while keeping core runtime zero-ML-dependency.[^pitfalls-cmap]

## Related Concepts

- [Staged Conversion Pipeline](./staged-conversion.md) - Extraction, recovery rules, and `pypdf` replay architecture.
- [Fonts and ToUnicode CMaps](../pitfalls/cmap-and-fonts.md) - Empirical pitfalls in embedded TTF/CFF outlines, `hmtx`, OOD gates, and Thai LMs.
- [Legacy Thai PUA Glyphs](../pitfalls/thai-pua-glyphs.md) - Positional PUA tables and why `U+F71B` tofu boxes must remain unmapped.

[^src-ttf]: [src/thaipdftotext/ttf.py](../../../src/thaipdftotext/ttf.py)
[^src-recovery-rules]: [src/thaipdftotext/recovery/rules.py](../../../src/thaipdftotext/recovery/rules.py)
[^src-recovery-data]: [src/thaipdftotext/recovery/data.py](../../../src/thaipdftotext/recovery/data.py)
[^pipeline-staged]: [Staged Conversion Pipeline](./staged-conversion.md)
[^pitfalls-cmap]: [Fonts and ToUnicode CMaps](../pitfalls/cmap-and-fonts.md)
[^pitfalls-pua]: [Legacy Thai PUA Glyphs](../pitfalls/thai-pua-glyphs.md)
