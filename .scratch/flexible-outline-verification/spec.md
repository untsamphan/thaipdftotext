Status: done

# Spec: Flexible PDF Glyph-to-Unicode Outline Verification

## Problem Statement

Current glyph-to-Unicode verification and recovery in `thaipdftotext` rely on two brittle mechanisms:

1. **Geometric bounding-box heuristics** (`NIKHAHIT_GEOMETRIC_CRITERIA` in `src/thaipdftotext/recovery/data.py`), which are ambiguous on real Thai outlines (e.g., low *mai tho* `U+0E49` passes `nc=2` ring checks, *thanthakhat* `U+0E4C` mimics *mai tho*, and `48.9%` of MacThai `/Type1` CFF combining marks have non-zero advance widths while negative `hmtx` advances appear as `> 32767`).
2. **Exact raw hashes** (`nikhahit_fingerprints.json`, `type0_outline_map.json`, and 38 hardcoded MacThai `/ToUnicode` SHA-256 hashes), which fail on unseen fonts, new subsets, and minor intra-font glyph variations. Even canonical geometric hashing normalized for hinting, translation, UPM, scale, winding, and start point matched only `7/21 (33.3%)` of clean intra-font positional variants (vs. `20/21 = 95.2%` for fuzzy analytical Vector-HOG).

We need a flexible, zero-runtime-ML-dependency outline verifier that recognizes Thai glyphs across unseen fonts and minor contour variations while strictly preserving `raw_text`, rejecting OOD/non-Thai/tofu (`U+F71B`) glyphs, and never corrupting Pali or rare Thai words.

## Research Findings & Target Architecture

Full experimental results, verified benchmark comparisons, and architectural details are recorded in:

- [Flexible Outline Verification (`docs/knowledge/pipeline/outline-verification.md`)](../../docs/knowledge/pipeline/outline-verification.md)
- [Fonts and ToUnicode CMaps (`docs/knowledge/pitfalls/cmap-and-fonts.md`)](../../docs/knowledge/pitfalls/cmap-and-fonts.md)

### Summary of Target 5-Stage Zero-Dependency Pipeline (`int8`, Pure Python `math.sumprod`)

1. **Stage 0 — Deterministic Fast-Paths & Tofu Gate**: Preserve `/Encoding` `/Differences` and SHA-256 caches; reject tofu boxes via `is_tofu_box` (implemented in `src/thaipdftotext/outline/features.py` as solid 1-contour or hollow 2-contour concentric axis-aligned rectangles near baseline: `y0 <= 0.15`, `h >= 0.35`, `w >= 0.15`, `0.22 <= w/h <= 1.6`).
2. **Stage 1 — Per-Font Unsupervised Geometric Calibration**: Estimate italic slant and cap-height (`base_h`) from each font's own outlines (combining `adv == 0 or adv > 32767` with `is_geom_combining`, and reading CFF `T2CharString.width` post-draw).
3. **Stage 2 — Unified Multi-Script `int8` Hybrid Classifier (`508.6 KB`, `2.7 ms/glyph`)**: `Vector-HOG + 16×16 blurred even-odd scanline raster` → `int8` `K=3` RBF + `256`-hidden MLP ensemble trained offline on `Tier 1 + Tier 2` (`203` training faces, `37,109` glyphs with swap-safe `GSUB` + ASCII/punctuation, SIPA deduped at `cos > 0.995` vs. `Sarabun`), gated by `max_sim >= 0.76`. (Never use an unconditional `nonthai_top5` cutoff, which drops `4.5–6.3 pp` of valid Thai; condition any cross-script gate strictly on verified surrounding Latin/digit runs.)
4. **Stage 3 — Within-Font Adaptation & Global Verification**: Intra-font matching (`cos >= 0.97`), nearest-`K=3`-prototype MLLR mean-shift + single base-consonant uniqueness prior for `/Type0`, and geometric-partitioned Hungarian assignment for whole-font `/Type1` CFF verification (`98.09%` Top-1, `97.93%` median font Top-1, `100.0%` median Top-3).
5. **Stage 4 — 0-KB Deterministic Thai Orthographic Tie-Breaking + Abstention**: Strip intracluster `TJ` / cursor-move spaces before combining marks and apply hard Thai invariants (`ๅ` after `ฤ`/`ฦ`, decomposed `ํ+[tone?]+า`, cluster legality) strictly on low-margin Top-3 outline ties (`21/21` `Silent-21`, `100.0%` genuine `DailyPrayer` Pali with `0/600` flips, `100.0%` MBU Tipitaka Pali with `0/981` flips and `0/16` *phinthu* `ฺ` flips). Drop the 250-KB character trigram LM. Uncertain glyphs remain visibly preserved with Top-3 diagnostic candidates.

### Step 1 Open-Font Benchmark Verification (Completed)

- **Tier 1 (`142` faces, `25,188` glyphs) vs. Tier 1+2 (`203` faces, `37,109` glyphs)**: `Tier1+2_All_203f` (`K=3`, `508.6 KB` `int8`) cuts unseen commercial errors by **`-48.2%`** (`114 → 59` errors across `2,756` glyphs): `T1` `95.16% → 97.05%`, `T2 MBU AngsanaNew` `97.41% → 100.0%`, `T2-PUA` `100.0%`, `T3 Bucket C` `95.14% → 97.92%` (`98.51%` after Stage 4), `Silent-21` `100.0% (21/21)`, `T4 MacThai CFF Hungarian` `96.19% → 98.09%`, `T5` `100.0%`, `T6g` `0/27`, `EngPDF` `0/98`, `Lat618` `4/618 (0.65%)`, `F71B` `0/4`, `Wingdings` `0/3`, `T6_ThaiNum` `30/30`, `UPCMNumeric` `10/10`, `DailyPrayer` Pali `100.0% (0 flips)`, `MBU Tipitaka` Pali `100.0% (0/16 ฺ flips)`.
- **`K=5` Thai prototype ablation**: Adds `95.3 KB` (`508.6 → 603.9 KB`) for `<= +0.10 pp`; keep `K=3`.

## Phased Roadmap

### Phase A — Offline Training, Harness Cleanup & Curation Oracle
1. **Clean up `.tmp/outline_research/` harness bugs**:
   - Fix `build_datasets.py` CFF width extraction (`gobj.draw(NullPen())` before reading `gobj.width`).
   - Fix `exp4b_true_nonthai_audit.py` to decode `/TrueType` `/Encoding` and `/Type1` Latin fonts in non-Thai PDFs.
   - Fix `exp5_orthographic_tiebreak.py` to strip `TJ < -180` fake spaces and isolate the genuine Pali slice of `DailyPrayer.pdf`.
2. **Build open-licensed multi-script training bank** (finalized manifest in [outline-verification.md](../../docs/knowledge/pipeline/outline-verification.md); binaries local under `.tmp/font_bank/`, max 4 faces per family, Variable Fonts instantiated at `wght=300/400/700`, harvesting all `GSUB` + PUA alternates):
   - **Tier 1 (`SIL OFL 1.1` / `Apache-2.0`, 48 families from `github.com/google/fonts`)**: 30 Thai (`11` looped serif/sans + `11` loopless geometric + `8` calligraphic/display) + 15 Latin/monospace/script (`tinos`, `arimo`, `cousine`, `carlito`, `caladea`, `inter`, `roboto`, `opensans`, `sourceserif4`, `merriweather`, `oswald`, `caveat`, `jetbrainsmono`, `firacode`, `inconsolata`) + 3 negative-only OOD symbol/math families (`notosanssymbols`, `notosanssymbols2`, `notosansmath`).
   - **Tier 2 (`GPLv2+` ablation, 25 families)**: `fonts-tlwg` (`13` families), SIPA National Fonts (`TH Sarabun New` + `TH Sarabun PSK`, deduplicated at `cos > 0.995` vs `Sarabun`), and `10` Unicode-`cmap`-verified JS Fonts (`>= 80/87` Thai code points).
   - **Hard blocklist**: Proprietary Windows Thai (`Angsana*`, `Cordia*`, `Browallia*`, `*UPC`, `Leelawadee*`, `Tahoma*`) and held-out corpus PDF families (`DB*`, `PSL*`, `JSJindara*`, `ChulabhornLikitText*`, `TEPC*`, `UPCM*`) — never train on them to preserve EULA safety and honest zero-shot evaluation.
3. **Run integrated 5-stage benchmark**: Evaluate `MultiScript (Thai + GSUB + ASCII/punct) + K=3 int8 Proto-MLLR + Uniq + context-conditioned RunScript + 0-KB Ortho Rules` end-to-end, and benchmark Hybrid `K=3` RBF+MLP vs. an offline-trained `int8` tiny 2D depthwise-separable CNN (`~25–50 KB`).
4. **Optional `[oracle]` extra**: Evaluate integrating `OpenThai2.2-OCR-Text` (Apache-2.0, `~8 MB` ONNX) as an optional offline curation/audit oracle so outline maps and candidate recoveries can be verified automatically without a system PDF renderer.

### Phase B — Runtime Decoder & Gated Integration
1. **Unified outline decoding**: Use `fontTools` (core dependency) with defensive wrappers for truncated PDF-subset `hmtx` tables, composite `glyf` contours (`numberOfContours < 0`), stream-based `/CIDToGIDMap`, and CFF `/FontFile3` Type 2 charstrings (reading `.width` post-draw). Note `ttf.py` already handles omitted `/CIDToGIDMap` as `/Identity`.
2. **Font-level verification & gated recovery**: Integrate Stage 0–4 to verify `/Type1` MacThai fonts (generalizing beyond hardcoded CMap hashes) and Bucket C `/Type0` subsets, convert Thai-numeral-in-ASCII fonts to visual `๐–๙` under font-level consensus (`>= 3` digits, `>= 80%` matching `๐–๙`), and emit Top-3 diagnostic candidates for low-confidence/tofu glyphs without guessing.
3. **Corpus verification**: Verify zero regressions on `THAIPDFTOTEXT_RUN_CORPUS=1 .venv/bin/pytest tests/test_corpus.py` alongside committed synthetic PDF unit tests (updating/reviewing golden expectations explicitly for newly enabled visual `๐–๙` digit fonts).

## Locked-In Architectural Decisions

1. **Runtime outline parser dependency (`1C`)**: Add `fontTools` as a core runtime dependency in `pyproject.toml`, paired with defensive handling for truncated PDF-subset `hmtx` tables, `(1,0)`/`(3,0)` TrueType CMaps, and lazy CFF `T2CharString.width` (simpler maintenance and full OTF/CFF coverage).
2. **Thai-numeral-in-ASCII policy (`2B`)**: Automatically convert ASCII `'0'–'9'` to visually rendered Thai digits `๐–๙` in `decoded_text` when font-level outline consensus triggers (`>= 3` ASCII digit glyphs present and `>= 80%` matching visual `๐–๙`), matching user visual expectations while leaving `raw_text` strictly untouched.
3. **Rollout order (`3A`)**: Ship **Phase A** first (packaged `int8` model + offline audit/curation tool & diagnostics), then **Phase B** runtime gated recovery.
4. **Shipped `int8` weights (`4A`)**: Ship **`Tier 1 + Tier 2`** (`Tier1+2_All_203f`, `K=3`, `523,063` bytes / `510.8 KiB` `int8` weights, `-48.2%` commercial font errors over Tier 1) with transparent training provenance documented in `src/thaipdftotext/outline/MODEL_CARD.md`. Default runtime `/Type0` recovery only acts on suspect tokens (unmapped, `U+FFFD`, unmapped PUA, leaked syllables, or `ำ→า/ํ`) unless `force_verify=True`.

## Implementation Issues

- [01 — Outline Extraction & Features](./issues/01-outline-extraction-and-features.md) (`ready-for-agent`)
- [02 — Train & Package `int8` Hybrid Model](./issues/02-train-and-package-int8-model.md) (`ready-for-agent`, blocked by `01`)
- [03 — Phase A Offline Audit & Diagnostics Tool](./issues/03-phase-a-offline-audit-tool.md) (`ready-for-agent`, blocked by `01, 02`)
- [04 — Phase B Runtime `/Type0` & MacThai Recovery](./issues/04-phase-b-runtime-type0-and-macthai-recovery.md) (`ready-for-agent`, blocked by `02, 03`)
- [05 — Phase B Font-Consensus Thai-Numeral-in-ASCII Conversion](./issues/05-phase-b-thai-numeral-ascii-conversion.md) (`ready-for-agent`, blocked by `04`)

## Shared Definition of Done

- `raw` (`raw.txt` / `raw_text`) remains strictly unmodified stock `pypdf` output.
- `schema_version: 1` compatibility, existing warning codes, and `AGENTS.md` non-guessing rules (preserve unknown PUA, `U+FFFD`, and tofu boxes unless strictly verified) are preserved.
- Zero copyrighted PDFs or `.tmp/` artifacts are committed; automated tests use synthetic PDFs plus the opt-in `tests/test_corpus.py` golden gate.
