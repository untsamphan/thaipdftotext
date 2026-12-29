# Domain Docs

How the engineering skills should consume and update this repo's domain documentation when exploring or designing within the codebase.

## Single Source of Truth: Open Knowledge Format (OKF v0.2)

The canonical domain model, architecture components, decisions, and ubiquitous language for this project are maintained exclusively in the **Open Knowledge Format (OKF v0.2)** bundle under `docs/knowledge/` (bridged via a root `CONTEXT.md` stub).

Do not create or maintain secondary glossary files or detached ADR directories.

## Before exploring, follow Progressive Exposure

Skills navigating domain knowledge (`/diagnosing-bugs`, `/tdd`, `/improve-codebase-architecture`, `/wayfinder`, `/wait-what`) must follow the three-tier Progressive Exposure protocol:

1. **Root Manifest**: Read `docs/knowledge/index.md` to identify which category owns the target domain.
2. **Category Navigation**: Read that category's `index.md` (e.g. `docs/knowledge/architecture/index.md`) to locate the relevant concepts.
3. **Atomic Reading**: Read only the targeted atomic concept file (e.g. `docs/knowledge/architecture/overview.md`).

If `docs/knowledge/index.md` does not exist yet, **proceed silently**. The `/domain-modeling` skill will scaffold it lazily when domain concepts or architectural decisions crystallize.

## Architectural Decisions & Components

Architectural decisions and component specifications reside natively in `docs/knowledge/architecture/` as atomic OKF concepts.
- No separate `docs/adr/` directory is used.
- When a skill mentions checking ADRs in the area being modified, inspect the relevant atomic files in `docs/knowledge/architecture/` (and domain-specific decisions in their owning categories).
- **Flagging Conflicts**: If a proposal or change contradicts an existing architectural decision, state it explicitly:
  > *Contradicts `docs/knowledge/architecture/<decision>.md`, but worth reopening because…*

## Vocabulary & Ubiquitous Language

When naming domain concepts (in issue titles, refactor proposals, hypotheses, test names, database schemas):
- Always use the canonical terms established in `docs/knowledge/`.
- Do not drift to colloquial synonyms.

## Active Domain Modeling & Authoring Conventions

When active skills (`/domain-modeling`, `/grill-with-docs`) crystallize a new domain concept or make an architectural decision:

1. **Do NOT append raw definitions to `CONTEXT.md` or write template files into `docs/adr/`**.
2. **Create or update atomic concept files**:
   - Location: `docs/knowledge/<category>/<slug>.md`
   - Include valid OKF v0.2 YAML frontmatter:
     ```yaml
     ---
     type: Concept # or Architecture Component / Architecture Decision
     title: Human Readable Title
     description: Concise summary of the concept or decision
     tags: [tag1, tag2]
     status: draft # or stable
     sources:
       - resource: path/to/source/file.py
         id: ref-id
         title: Descriptive reference title
     ---
     ```
3. **Register in Category Index**: Add a link and one-line summary to `docs/knowledge/<category>/index.md`.
