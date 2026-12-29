---
type: Specification
title: Checksum-Bound Span Patches
description: JSON schema and guard rules for applying span-level overrides to font-decoded PDF page text.
tags: [specification, patches, provenance, recovery]
status: draft
generated: { by: agent/gemini-helium, at: "2026-12-29T14:16:00Z" }
sources:
  - id: thaipitaka-recoveries
    resource: ../thaipitaka/core/text/pdf_recoveries.py
    title: Guarded PDF recovery helper (thaipitaka)
---

# Checksum-Bound Span Patches

Use `src/thaipdftotext/patches.py` to fix unrecoverable font glyphs or localized spacing errors without modifying the source PDF or adding unsafe global regexes.[^thaipitaka-recoveries]

## Placement

Apply patches **after** PUA decoding and **before** Thai Unicode normalization.

## Schema (v1)

```json
{
  "schema_version": 1,
  "operations": [
    {
      "id": "patch-001",
      "source": {
        "pdf_sha256": "<64-hex>",
        "pdf_page": 1,
        "decoded_sha256": "<64-hex>"
      },
      "span": {
        "start": 10,
        "end": 13,
        "before": "ไ\uf71bด้",
        "after": "ได้"
      }
    }
  ]
}
```

## Guard Rules

Before applying any edit to a page, verify:

1. `pdf_sha256` and `pdf_page` match the input PDF.
2. `decoded_sha256` matches the SHA-256 of the decoded page text.
3. Half-open spans (`[start, end)`) do not overlap and `len(before) == end - start`.
4. `decoded_text[start:end] == before`.

Fail fast on any mismatch instead of silently applying a stale patch.

[^thaipitaka-recoveries]: Guarded PDF recovery helper (`thaipitaka`)
