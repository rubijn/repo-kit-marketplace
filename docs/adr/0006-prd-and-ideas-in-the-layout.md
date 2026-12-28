# ADR 0006 — `repo-layout` checks PRDs and ideas

- **Status:** Accepted
- **Date:** 2026-12-28
- **Depends on:** —

## Context

The layout of the `repo-layout` skill has one place for what is decided, `docs/adr/`, and one for the
agents' material, `.ai/`. Two kinds of text come before a decision and have no place:

- **A product requirement document (PRD)**: what a product should be, for whom, in what order. It
  leads to several ADRs and is not one. The checker ignores `docs/prd/`, so nothing keeps its form.
- **An idea**: a few lines worth keeping, too early for a PRD or an ADR, and not a task. Put in a task
  list it hides the tasks; put in an ADR it looks decided; left in a conversation it is lost.

`.ai/proposals/` is close, but holds worked-out drafts, in a hidden folder, and nothing brings one back.

## Decision

1. **Two optional folders**, `docs/prd/` and `docs/ideas/`. Absent, nothing is reported. Present,
   findings are `warn` at most: a repository that has them already does not start to fail.
2. **Both are numbered like the ADRs**: `NNNN-<slug>.md`, first line `# PRD NNNN — <title>` or
   `# IDEA NNNN — <title>`, a status and a date in the same list form, unique numbers without gaps.
3. **An idea has four states**: `Raw`, `Ripening`, `Promoted`, `Dropped`. The path is idea, then PRD
   or ADR, then tasks.
4. **An open idea says when to read it again**: a `Revisit` line, a date or an event. A passed date is
   `info`, a reminder. A promoted idea names what it became; a dropped one stays, with the reason.
5. **`AGENTS.md` names the folders** when they exist (ENTRY-04, `warn`). Neither has a row in the
   "Decided and built" table: only ADRs are built.
6. **`.ai/proposals/` stays**, for worked-out drafts. `.ai/prd/` and `.ai/ideas/` are moved to `docs/`.

## Rejected options

- **Ideas named by slug or by date, without a number.** No clash between two sessions that write at
  the same time, but one more form to remember, and harder to cite. The clash is caught by IDEA-04.
- **YAML frontmatter for ideas.** Easier to parse, but a second header form beside the ADRs' list.
- **Ideas in `.ai/proposals/`.** Some tools skip dot-folders, and an idea is for people first.
- **One file with all the ideas.** Quick to write, but no state per idea and conflicts at each merge.
- **`error` severity, as for ADRs.** Optional folders must not break the CI of a repository.

## Consequences

- PRDs, ideas and ADRs read the same way, and the check lists the first two with their status.
- The result of the check depends on the day, through IDEA-06. It is `info`, so the exit code does not.
- Two branches can take the same number; the newer idea is then renumbered.
- An idea in a public repository is public. The rules say so; no script can check it.

## Tasks

- [x] Accept, amend or reject this ADR.
- [x] `check_layout.py`: PRD-01 to 04, IDEA-01 to 06, ENTRY-04, AI-01; the list in the report.
- [x] `check_marketplace.py` reports them with the LAY findings.
- [x] Tests: absent, conforming, misnamed, duplicate and gap, header, revisit and outcome, due date,
      French, misplaced under `.ai/`.
- [x] `rules.md`, the two templates, and the `AGENTS.md` and `.ai/README.md` templates.
- [x] `SKILL.md`: check, `fix` group G, `init`.
- [x] `conventions`: version (minor), README, CHANGELOG; the "Decided and built" line.
- [x] Merged.
