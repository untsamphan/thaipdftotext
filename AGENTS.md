# Agent Guidelines

- Use `.venv/bin/python3` and `.venv/bin/pytest` for Python commands and tests.
- Navigate project know-how via the OKF v0.2 knowledge bundle at [`docs/knowledge/index.md`](docs/knowledge/index.md).
- Preserve raw extracted text and unknown PUA characters. Never silently strip or guess unverified glyphs.
- Never silently output certainly incorrect or unmapped characters (e.g., unknown PUA, `U+FFFD`, C1 controls `U+0080–U+009F`, or abstained/unverified outline glyphs); always emit a per-page warning identifying the page and offending character/codepoint.
- Check embedded font outlines and `ToUnicode` CMaps before adding any new PUA character mapping.
- Keep temporary outputs and generated diagnostics under `.tmp/` (never commit them).

## Agent skills

### Issue tracker

Local markdown files under `.scratch/<feature-slug>/`. See `docs/agents/issue-tracker.md`.

### Triage labels

Default canonical labels (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`). See `docs/agents/triage-labels.md`.

### Domain docs

OKF v0.2 bundle at `docs/knowledge/` (bridged via `CONTEXT.md` stub). See `docs/agents/domain.md`.
