Status: ready-for-agent
Blocked by: 01

# 02 — Offline Trainer & Packaged `Tier 1 + Tier 2` `int8` Hybrid Model

## Summary

Build the reproducible offline training script (`Tier 1 + Tier 2`, `K=3`, `190` classes), export and package the `~509 KB` per-row symmetric `int8` weights with `MODEL_CARD.md`, and implement pure-Python stdlib `Stage 2`–`Stage 4` inference (`math.sumprod` ensemble, `max_sim >= 0.76`, symmetric context-conditioned RunScript gate, nearest-`K=3` MLLR, single base-consonant uniqueness prior, geometric-partitioned Hungarian, and 0-KB Thai orthographic tie-breaking).

## Scope & Target Files

- **`scripts/train_outline_model.py`**:
  - Read open-licensed font manifest (`.tmp/font_bank/manifest.json`), enforce the hard blocklist assertion (`Angsana*`, `Cordia*`, `*UPC`, `Leelawadee*`, `Tahoma*`, `DB*`, `PSL*`, `JSJindara*`, `Chulabhorn*`, `TEPC*`, `UPCM*`), use swap-safe GSUB harvesting (rejecting contextual `SingleSubst` mark-reordering swap subtables in `fonts-tlwg` Lookups `20..51` & `Chonburi` Lookup `15` while keeping PUA `U+E000–U+F8FF` targets allowed for `.descless`/`.low`), deduplicate SIPA against `Sarabun` at `cos > 0.995`, train `Tier1+2_All_203f` `K=3` prototypes + `557->256->190` MLP (reusing `trainer.c` or NumPy/C offline helper), and write packed per-row symmetric `int8` model artifact.
- **`src/thaipdftotext/outline/model_tier12_k3_int8.bin`** (or compact binary/JSON-packed `int8` weights, `~509 KB`) and **`src/thaipdftotext/outline/MODEL_CARD.md`**:
  - Document Tier 1 (`SIL OFL 1.1` / `Apache-2.0`, `142` faces) and Tier 2 (`fonts-tlwg` `GPLv2+` Font Exception, SIPA, JS Fonts, `61` faces) training provenance and verified zero-shot benchmark metrics (`T1 97.05%`, `T2 100.0%`, `T3 97.92%`, `T4 Hung 98.09%`, `0` Pali flips).
- **`pyproject.toml`**:
  - Declare packaged outline model weights + `MODEL_CARD.md` under `[tool.setuptools.package-data]`.
- **`src/thaipdftotext/outline/model.py`**:
  - 100% pure-Python stdlib `math.sumprod` runtime loader & inference implementing Stages 2–4:
    - `predict_ensemble` (real `int8` dequantized `K=3` RBF + `256`-hidden MLP + `max_sim >= 0.76` OOD gate + abstention with Top-3 candidates).
    - `compute_nearest_k3_mllr` + single base-consonant uniqueness prior (`0.35`, excluding `ญ`/`ฐ` and combining marks).
    - `hungarian_max_weight` + geometric-partitioned `/Type1` CFF solver (`is_geom_combining`, spacing columns + `ญ`/`ฐ`).
    - Symmetric context-conditioned `run_script_prior` gate (`latin_num` + `nonthai_top5 > 0.05` — never unconditional).
    - `orthographic_bonus` / `choose_orthographic_candidate` (`0`-KB invariants on low-margin Top-3 ties after stripping intracluster spaces).
- **`tests/test_outline_model.py`**:
  - Verify `importlib.resources` package-data loading, `int8` predictions on synthetic Thai vs. Latin glyphs, `U+F71B` / non-Thai abstention, base-consonant uniqueness penalty applied once, and 0-KB orthographic Pali safety (never flipping genuine `ฺ` or final `ํ`).

## Acceptance Criteria

- Packaged `int8` model loads via `importlib.resources` cleanly inside an installed wheel (`<= 550 KB`).
- Inference runs with zero ML runtime dependencies (`pypdf` + `fonttools` + stdlib `math` only).
- All unit tests, `ruff check`, and `mypy` pass.

## Verification Commands

- `.venv/bin/pytest -q tests/test_outline_model.py tests/test_outline.py tests/test_core.py`
- `.venv/bin/ruff check src tests scripts`
- `.venv/bin/mypy`

## Comments
