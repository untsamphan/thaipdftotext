---
type: Technical Concept
title: Teacher Corpus Provenance
description: Source and verification records for the 24 PDFs in the teacher-corpus audit.
tags: [pdf, corpus, provenance, regression]
status: active
---

# Teacher Corpus Provenance

The [manifest](./teacher-corpus.json) records the eight starter and sixteen batch 2 PDFs from the audit. Each entry identifies the exact download URL, title, author, subject, document languages, and the evidence used to identify the edition. Historical filenames retain their original search labels so existing local copies still work. Use the `author` and `subject` fields for attribution. An empty `author` list records an unconfirmed volume-level credit. A corporate name can credit the group that prepared a collection. Languages describe the document as read on the page, including substantive sections in a second language. The `coverage` field describes the observed extraction case for each file.

For example, the cover of `03_mahabua_forestmonks.pdf` credits Luang Por Phut Thaniyo. The catalog lists Maha Bua among the book's subjects. In `07_mun_biography_ajahn_mun_bhuridatto_by_ajahn_.pdf`, Maha Bua identifies himself as the author and Ajahn Mun is the subject. [ForestMonks catalog](https://archive.org/metadata/ForestMonks)

## Download verification

On 2027-01-01 UTC, all 24 listed URLs returned HTTP 200 on a full HTTPS GET with certificate verification and redirects enabled. Each response began with `%PDF-` and matched its local corpus file byte for byte. The records include the response host, file size, SHA-256, and page count parsed with `pypdf`. Batch 2 book 10 initially returned HTTP 500 and matched on retry. The verification date identifies when the URLs were checked.

To check a URL again, use `curl --fail --location --output` and compare the PDF's SHA-256 to `download_verification.sha256`. Store the books under `.tmp/teachers_starter/` and `.tmp/teachers_batch2/` using the manifest filenames. Set `THAIPDFTOTEXT_TEACHER_CORPUS_DIR` to the parent of those two directories to use a different location. With `THAIPDFTOTEXT_RUN_CORPUS=1`, pytest verifies the local PDF identities and controls offline alongside the Watsom and LP Teean goldens.

## Clean controls

The clean controls are visually reviewed pages with pinned extraction hashes. The tests require raw and decoded text to agree, zero recovered runs, and the recorded page warnings.

| PDF control | What it checks |
| --- | --- |
| *กรรมของคนไทย ทำกันไว้เอง*, starter book 08, PDF page 76 | Thai prose, Pali terms in Thai script, and Thai numerals on a page with no warnings. |
| *Handbook for Mankind*, batch 2 book 14, PDF page 3 | An English contents page with dot leaders. It retains the layout warning for an upward jump. |

## Recovery regressions

The same offline suite replays the original audited cases. Page numbers refer to the PDF page index starting at one.

| PDF case | Expected behavior |
| --- | --- |
| Starter book 01 and batch 2 books 02, 04, and 05, page 2 | The raw extraction retains the gap. Recovery reads the Nikhahit across the `TJ` split and the normalized output contains `จัดทำขึ้น`. |
| Batch 2 book 07 | Page 4 preserves the parentheses identifying the author of the Ajahn Mun biography. Each page reports the glyph name, font, and source byte for its unresolved numbered glyphs. |
| Batch 2 book 09 | The extractor preserves 35 `U+0018` characters and reports the correct count on each of the 27 affected pages. |
| Batch 2 book 10 | The normalized output matches the independently replayed reference for the 2,931 semicolon-less AFII repairs. |

For corpus expansion, choose editions that exercise a distinct encoding or layout behavior and pair them with readable controls that could trigger the same recovery or warning. Identify the printed language and credits from the edition itself or its catalog, and record the download evidence for that particular file.

## Corpus CI

The [push workflow](../../../.github/workflows/ci.yml) runs the separate corpus job on `main` using a GitHub-hosted macOS runner. The runner needs macOS for the two Ayuthaya font tests. The job checks the Watsom and LP Teean PDFs against their post-recovery goldens and checks the teacher PDFs against the provenance manifest. It then runs the full suite with corpus tests enabled and rejects any skips in the pytest JUnit report.

Create a ZIP from the repository root using the local benchmark PDFs. Use the exact filenames and directory layout in the tracked goldens and manifest.

```sh
zip -q .tmp/corpus.zip pdf/watsom/*.pdf pdf/lpteean/*.pdf \
  .tmp/teachers_starter/*.pdf .tmp/teachers_batch2/*.pdf
```

Store the ZIP in authorized private storage. In GitHub's `corpus` environment, limit deployments to `main` and set the secret `THAIPDFTOTEXT_CORPUS_URL` to an HTTPS download URL accessible to the runner. The URL must work without an interactive sign-in. A missing URL, missing PDF, or checksum mismatch fails the job before pytest starts.
