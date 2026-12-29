# Agent Guidelines

- Use `.venv/bin/python3` and `.venv/bin/pytest` for Python commands and tests.
- Navigate project know-how via the OKF v0.2 knowledge bundle at [`docs/knowledge/index.md`](docs/knowledge/index.md).
- Preserve raw extracted text and unknown PUA characters. Never silently strip or guess unverified glyphs.
- Check embedded font outlines and `ToUnicode` CMaps before adding any new PUA character mapping.
- Keep temporary outputs and generated diagnostics under `.tmp/` (never commit them).
