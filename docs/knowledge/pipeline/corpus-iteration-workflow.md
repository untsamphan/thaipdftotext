---
type: Playbook
title: Corpus Iteration Workflow
description: Repeatable six-step loop for testing thaipdftotext on progressively larger Thai PDF batches, diagnosing and logging issues, implementing verified fixes, running regressions, and committing.
tags: [workflow, playbook, corpus, diagnostics, regression, okf]
status: draft
generated: { by: agent/gemini-helium, at: "2027-01-01T19:23:00Z" }
sources:
  - id: agents-md
    resource: AGENTS.md
    title: Agent Guidelines
  - id: unfixable-catalog
    resource: docs/knowledge/pitfalls/unfixable-pdf-artifacts.md
    title: Unfixable PDF Artifacts (Notice, No Auto-Fix)
  - id: outline-verification
    resource: docs/knowledge/pipeline/outline-verification.md
    title: Flexible Outline Verification
  - id: teacher-corpus
    resource: docs/knowledge/pipeline/teacher-corpus.md
    title: Teacher Corpus Provenance
---

# Corpus Iteration Workflow

Repeatable loop used to stress-test and harden `thaipdftotext` against progressively larger sets of real-world Thai PDFs:

> **choose another bigger set → diagnose the books → save the issues → fix all the fixable issues → run regression suite → commit.**

All temporary downloads, diagnostic dumps, and ad-hoc scripts stay under `.tmp/` (never committed).[^agents-md]

## Step 1 — Choose Another Bigger Set

Select a fresh, larger batch of Thai PDFs distinct from previously tested sets (varying publishers, eras, authoring tools, and font families).

- Keep each batch under `.tmp/<batch-name>/` (e.g., `.tmp/teachers_starter/` for 8 books, `.tmp/teachers_batch2/` for 16 books).
- Pick untested entries (`"status": "candidate"`) from [teacher-candidates.json](./teacher-candidates.json) before crawling new sources; skip already-verified URLs in [teacher-corpus.json](./teacher-corpus.json).
- Prefer direct PDF downloads in a manageable size range (~0.25–12 MB).
- For slow hosts like Archive.org, use parallel `curl -L --max-time 75 --retry 1` writing to `.part` files before renaming, and verify the `%PDF` magic header.
- Record provenance (title, source URL, local path, SHA-256) in the batch manifest.[^teacher-corpus]

## Step 2 — Diagnose the Books

Run `thaipdftotext` diagnostics on every PDF in the batch and write outputs under `.tmp/<batch-name>_diag/<book-id>/` (`pages.jsonl`, `raw.txt`, `decoded.txt`, `fonts.json`, `summary.json`, plus normalized `out.txt`).

Key signals to inspect per book:

- `thai_pct` (extracted Thai characters ÷ non-whitespace characters)
- `warning_counts`: `unknown_private_use_characters`, `c1_control_character`, `reserved_thai_codepoint`, `replacement_character`, `outline_glyph_abstained`, `leaked_glyph_name`, `symbol_mapped_text_suspected`, `ocr_garbage_suspected`, `intracluster_space_detected`, `used_font_without_to_unicode`, `blank_extracted_page`, `blank_page_with_xobject`
- `recovery_provenance` (`rules_applied`, `recovered_runs`, `recovered_chars`, `pages_with_recovery`)
- Text anomalies not always caught by warnings yet (e.g., duplicate `ำา`, literal spaces before `า`, missing combining marks, raw `/G<n>` or `/afii...` glyph names)

For suspect fonts, run the offline outline auditor before proposing any mapping:

```bash
.venv/bin/python3 scripts/verify_outlines.py .tmp/<batch-name>/<book>.pdf --json-out .tmp/outline_audits/<book>.json
```

## Step 3 — Save the Issues

Write a structured manifest to `.tmp/<batch-name>/issues.json` capturing per-book metadata, SHA-256, counts, warnings, recovery provenance, and observed issues.

Triage every issue into one of two buckets before editing code:

1. **Fixable from PDF bytes / metadata / outlines** — deterministic evidence exists in `ToUnicode`, `/Encoding /Differences`, `/Widths`, embedded `cmap`/`post` glyph names, or embedded font outlines.[^outline-verification]
2. **Unfixable / intentionally preserved** — e.g., image-only scans, English-only ASCII OCR garbage, raw control-byte streams, tofu boxes (`U+F71B`), literal upstream `intracluster_space_detected`, or low-confidence stylized/ambiguous glyphs where auto-fixing risks wrong output (e.g., `PSL-ThaiCommon` `U+00D8` `การปØิบัติ` where top-1 is `ฎ` instead of `ฏ`).[^unfixable-catalog]

## Step 4 — Fix All the Fixable Issues

Follow project guardrails strictly:[^agents-md]

- **Never silently strip, guess, or hide** unverified glyphs, unknown PUA, `U+FFFD`, C1 controls (`U+0080–U+009F`), or reserved Thai codepoints (`U+0E3B–U+0E3E`, `U+0E5C–U+0E7F`). Always emit a per-page warning when they remain.
- **Check embedded font outlines and `ToUnicode` CMaps** before adding any mapping. Never add global PUA mappings for font-specific glyphs (e.g., `U+F71B` is a tofu box in MBU `AngsanaNew` but `uni0E0E.alt1` in `UPC-Merremia`).
- Prefer **minimal, general, provenance-tracked rules** in `src/thaipdftotext/recovery/rules.py` (with rule IDs in `recovery/data.py` and exports in `recovery/__init__.py`), plus targeted diagnostic detectors in `src/thaipdftotext/extract.py`.
- Re-extract the affected batch books into `.tmp/<batch-name>_diag/`, compare before/after metrics, and refresh `.tmp/<batch-name>/issues.json`.
- Update `tests/test_core.py` if `DEFAULT_RECOVERY_RULES` changes, and add focused unit tests for each new rule or warning.

## Step 5 — Run Regression Suite

Run both unit tests and opt-in real-PDF corpus goldens using the repo venv:[^agents-md]

```bash
.venv/bin/pytest -q
THAIPDFTOTEXT_RUN_CORPUS=1 .venv/bin/pytest -q
```

If a corpus golden fails:

- **Extracted text (`decoded_text_sha256`) changed** → diff old vs. new output immediately to catch unintended regressions (e.g., `lpteean/15_เปิดประตูสู่สัจจธรรม.pdf` caught script-context renormalization turning `”` into `้`). Fix the rule, never blindly overwrite the golden.
- **Only `warning_counts` gained a new true-positive warning** → inspect flagged pages to confirm 100% precision before updating the golden JSON (e.g., `ocr_garbage_suspected` on `lpteean/06_`, `tamroy_1_`, `tamroy_2_`).

## Step 6 — Document Unfixable Artifacts & Commit

1. Record newly confirmed unfixable or intentionally abstained artifacts in [Unfixable PDF Artifacts](../pitfalls/unfixable-pdf-artifacts.md) (with warning ID, evidence, observed occurrences, and why not auto-fixed).
2. Update `README.md` if new CLI warnings or rules were introduced.
3. Append a concise dated entry to [Update Log](../log.md).
4. Review `git status --short && git diff --stat` (confirm `.tmp/` stays untracked), then commit code/tests and documentation cleanly.

## Reference Runs

| Batch | Size | Highlights | Commits |
| :--- | :--- | :--- | :--- |
| Starter (`teachers_starter`) | 8 books (~31 MB) | `reserved_thai_codepoint`, `ocr_garbage_suspected`, `U+0E33 → U+0E4D`, Word 2010 `0x011E → U+0020`, `truetype_post_uni_glyph_name`, Thai-script renormalization | `25e51ae`, `ce126aa` |
| Batch 2 (`teachers_batch2`) | 16 books (~62 MB) | Semicolon-less `/afii` (`10_`: 71.1% → 98.8% Thai), `type1_gid_outline_recovery` (`07_`: 0.0% → 98.3% Thai, 771,200 tokens), punctuation-preserving renormalization fix (`lpteean/15_`) | `87db58e` |

[^agents-md]: `AGENTS.md`
[^unfixable-catalog]: `docs/knowledge/pitfalls/unfixable-pdf-artifacts.md`
[^outline-verification]: `docs/knowledge/pipeline/outline-verification.md`
[^teacher-corpus]: `docs/knowledge/pipeline/teacher-corpus.md`
