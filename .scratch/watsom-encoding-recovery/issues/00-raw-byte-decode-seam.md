# 00: Add raw-byte decode seam, shared provenance field, and golden baseline table

**What to build:** Prefactor extraction so all recovery classes share a single font-aware raw-byte decode seam instead of patching already-decoded strings from `pypdf`'s `visitor_text`. Keep `raw` (`raw.txt` / `raw_text`) strictly as stock `pypdf` output, and route recovery through the new seam into `decoded` (`decoded.txt` / `decoded_text`). Define one `schema_version: 1`-compatible recovery-provenance diagnostics field used by every downstream recovery ticket.

Also commit a golden baseline table (per-book counts and `raw_text_sha256` values across all 13 watsom books, containing zero copyrighted text) so `raw.txt` immutability and Ticket `06`'s regression gate compare against a fixed, committed baseline.

**Blocked by:** None (can start immediately).

**Status:** done

- [x] A font-aware raw-byte decode seam exposes each run's raw source bytes, active font dictionary, `/Encoding` `/Differences`, and `ToUnicode` CMap (including inside nested `/Form` XObjects) without changing stock `pypdf` output in `raw` / `raw.txt`.
- [x] One shared, `schema_version: 1`-compatible recovery-provenance field is added to diagnostics (`summary.json` / `pages.jsonl`) and defaults cleanly to empty/zero when no recovery rule fires.
- [x] A committed golden baseline table records per-book page/warning/anomaly counts and `raw_text_sha256` values for all 13 watsom books (zero copyrighted text committed).
- [x] Existing detector code, thresholds, warning codes, CLI stderr/`--quiet` behavior, and existing tests remain unchanged (with one thin CLI test verifying provenance/warning behavior).
- [x] Synthetic PDF tests confirm the seam exposes raw bytes and font metadata at both page level and nested `/Form` XObject scope with zero behavior change when no recovery rule is registered.

## Comments

### Implementation Summary

- Added font-aware raw-byte decode seam types and helpers in `src/thaipdftotext/extract.py`:
  - `FontContext`, `RawTextRun`, `RecoveryAction`, `RecoveryRule`
  - `_extract_encoding_differences`, `_build_font_context`, `_operand_raw_bytes`, `_ScopeFrame`
  - Optional keyword arguments `recovery_rules` and `run_observer` on `extract_page` and `extract_pdf`, tracking `q`/`Q`, `Tf`, and nested `/Form` XObjects via `visitor_operand_before` / `visitor_operand_after` while guarding cyclic `/Form` XObjects.
  - Kept `raw` (`raw.txt` / `raw_text`) strictly as stock `pypdf` output, and kept all detector code, thresholds, warning codes, and CLI stderr/`--quiet` behavior unchanged.
- Added shared `schema_version: 1`-compatible `recovery_provenance` field:
  - Per page (`pages.jsonl`): `{"rules_applied": {}, "recovered_runs": 0, "recovered_chars": 0}`
  - Summary (`summary.json`): `{"rules_applied": {}, "recovered_runs": 0, "recovered_chars": 0, "pages_with_recovery": 0}`
- Generated golden baseline table at `.scratch/watsom-encoding-recovery/golden-baseline.json` covering all 13 watsom books in `/Volumes/Elements/watsom/book/` (`extractor: pypdf 6.21.4`, counts and SHA-256 hashes only, zero copyrighted text). All counts match the `diagnostics_v2` baseline in `spec.md`.
- Added synthetic tests in `tests/test_core.py`:
  - `test_raw_byte_decode_seam_page_and_nested_form_xobject`
  - `test_raw_byte_decode_seam_records_provenance_without_altering_raw`
  - `test_cli_diagnostics_include_default_recovery_provenance`

### Verification

- `.venv/bin/pytest -q`: `19 passed in 0.10s`
- `.venv/bin/ruff check src/thaipdftotext/extract.py tests/test_core.py`: `All checks passed!` (note: pre-existing `UP035` in untouched `src/thaipdftotext/cli.py:8`)
- `.venv/bin/mypy`: `Success: no issues found in 6 source files`
