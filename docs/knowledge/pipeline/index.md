# Conversion Pipeline

Architecture for converting poorly encoded Thai PDFs reproducibly.

## Concepts

- [Staged Conversion Pipeline](./staged-conversion.md) - Separation of extraction, PUA decoding, and Thai normalization while retaining raw evidence.
- [Flexible Outline Verification](./outline-verification.md) - Zero-ML-dependency hybrid vector/raster glyph recognition (`fontTools` + pure-Python `int8`), per-font calibration, multi-script OOD gating, and 0-KB orthographic tie-breaking.
- [Teacher Corpus Provenance](./teacher-corpus.md) - Audited PDF editions, attribution, download evidence, and clean extraction controls.
- [Corpus Iteration Workflow](./corpus-iteration-workflow.md) - Repeatable six-step loop for selecting larger PDF batches, diagnosing, logging issues, fixing, running regressions, and committing.
