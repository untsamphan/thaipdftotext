# Conversion Pipeline

Architecture and override contracts for converting poorly encoded Thai PDFs reproducibly.

## Concepts

- [Staged Conversion Pipeline](./staged-conversion.md) - Separation of extraction, PUA decoding, span patching, and Thai normalization while retaining raw evidence.
- [Checksum-Bound Span Patches](./checksum-bound-patches.md) - Contract for applying deterministic, half-open span overrides between PUA decoding and normalization.
