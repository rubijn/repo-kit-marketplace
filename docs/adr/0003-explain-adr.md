# ADR 0003 — `explain-adr` turns one decision record into an interactive page

- **Status:** Accepted (2026-12-13, decided by the repository owner)
- **Date:** 2026-12-13
- **Depends on:** —

## Context

A decision record is written to be exact, not to be easy to follow. ADR 0002 of this repository
is 150 lines: a context with a table of measurements, a decision in five parts, five rejected
options, five consequences and twelve tasks. It names four tools, two skills, one settings file
and one lint rule. A reader who thinks in pictures and in steps has to rebuild, alone, what
exists before the decision, what changes, which file does what, and what is still to build.

The `explain` plugin already has three skills. Each reads the source first, writes one
disposable file under `.ai/explain/{topic}/` and checks its own output:

| Skill | Output | Why it does not cover a decision record |
| --- | --- | --- |
| `explain-text` | controlled-language text | still text |
| `explain-diagram` | up to three static diagrams | shows a structure; a decision is a change of state, with options, risks and tasks around it |
| `explain-webpage` | one interactive page, three to five interactions, free story | given the path of an ADR, it produces a page, but its sections change from one run to the next: the options, the risks or the tasks are there or not, depending on the story the model chose |

A decision record has a known shape (context, decision, rejected options, consequences, tasks),
so the page that explains it can have a known shape too. That is what a dedicated skill adds: the
reader finds the same sections, in the same place, for every ADR.

The shape is a convention, not a guarantee. The `repo-layout` skill asks for a status line and
a `Tasks` checklist, but a repository that does not follow it has records without tasks,
without a status, or with the options under another heading. The skill must work on those too.

## Decision

### 1. A fourth skill in the `explain` plugin

`plugins/explain/skills/explain-adr/`, self-contained like the three others. It is read-only on
the repository it explains: it never edits an ADR and never ticks a task.

### 2. Input

One ADR, given as a path or as a number (`2`, `0002`, `ADR 0002`). A number is resolved to
`docs/adr/NNNN-*.md` of the current repository, then to any `adr/` or `decisions/` folder when
`docs/adr/` does not exist. No argument: the skill lists the ADRs it finds, with their status,
and asks which one. Several matches: it asks.

### 3. What the page contains

Seven sections, in this order. A section whose source is absent from the ADR is left out and
named in a "not in this ADR" note; nothing is invented to fill it.

| Section | Shows | Interaction |
| --- | --- | --- |
| Header | number, title, status, date, what it depends on, the decision in one sentence | — |
| Steps | before → decision → after, one step at a time | step-through |
| System | one inline SVG of the parts involved, in the state before and the state after; the move between the two is animated | before / after switch; each part is clickable |
| Elements | one card per file, tool, script, setting or component the ADR names: what it does, what calls it, what it takes in, what it produces, whether it exists in the repository today | opened from the SVG or from a list |
| Options | the option chosen and each rejected one, with the ADR's reason | one option at a time |
| Stakes | the problem with the ADR's own figures, then the consequences sorted into gains, costs and risks | — |
| Tasks | done and remaining, with a progress bar | filter: all, done, remaining |

Five interactions, the upper limit `explain-webpage` already sets.

### 4. Two sources, kept apart

Every statement on the page comes from the ADR (tagged with its section) or from the repository
(tagged `file:line`). The page says which. When the two disagree, for example a ticked task
whose file does not exist, the page shows the disagreement; it does not resolve it.

### 5. What it reuses

- The output folder `.ai/explain/{topic}/`, with the topic `adr-NNNN-slug`.
- `shared/scripts/render.py`, copied into the skill by `tools/sync-shared.py`, run with
  `--exercise` on desktop light, desktop dark and mobile.
- The technical contract of `explain-webpage` (one `index.html`, light and dark, phone-ready,
  accessible controls, no console error), with one difference: no CDN at all. SVG, CSS and
  JavaScript are inline, so the page opens without a network.
- The optional `humanizer` pass.

The page rules live in the skill's own `references/adr-page.md`. They are not shared with
`explain-webpage`: the two skills are vendored one at a time, and the rules differ on the
section list and on the CDN.

### 6. Language

The language of the request. Names from the code and from the ADR (files, settings, rule codes)
stay as they are written.

### 7. Leak gate

`plugins/explain/skills/explain-adr/` is added to `MARKETPLACE_LEAK_RECORDS_ALLOWED` in
`marketplace.config.json`: the skill reads decision records, so it names the folder and shows
fictional numbered examples. `plugins/explain/README.md` is added for the same reason.

## Rejected options

- **An ADR mode in `explain-webpage`.** One skill instead of two, and no fourth copy of the
  page contract. But its description is a trigger contract for "explain X in HTML", its story
  is free on purpose, and its page is "built for this one question". A fixed section list, the
  resolution of a number and the reading of tasks would be a second skill inside the first.
- **`explain-diagram` alone.** A static diagram shows the system after the decision. It does
  not carry the order of the steps, the options that lost, the risks or the progress.
- **A script that parses the ADR into JSON, and a fixed HTML template.** Reproducible, and
  testable. But the records differ too much from one repository to the next (see Context), and
  the hard part, saying what each named element does, needs the code to be read, not the ADR to
  be parsed.
- **Put the skill in the `conventions` plugin, beside `repo-layout`, which defines the ADR
  format.** `conventions` checks and repairs; this skill explains and writes a disposable file.
  And it must work on records that do not follow that format.
- **A static site of all the ADRs of a repository.** A different need (browse, search) and a
  build step. This skill explains one record, when it is asked.

## Consequences

- The same seven sections for every ADR: the reader knows where to look.
- A third copy of `render.py` under `plugins/explain/`, kept identical by `sync-shared.py`.
- The page contract now exists twice, in `webpage.md` and in `adr-page.md`. A change to one
  (a new accessibility rule, for example) has to be made in the other by hand.
- The quality of the element cards depends on the model reading the repository. A wrong card is
  worse than no card: the two-source rule of § 4 and the "exists today" check limit this, they
  do not remove it.
- An ADR that names more than about twelve elements gives an SVG that is hard to read on a
  phone. The skill groups them; the grouping is a judgment, not a rule.
- The page is a snapshot. A task ticked after the page was built does not show; the page
  carries the date and the commit it was built from.

## Amendments

### 2026-12-22 — The skill is renamed `adr-explain`

The skills about decision records share the `adr-` prefix, with `adr-brief`. Only the name and the
folder change (`plugins/explain/skills/adr-explain/`), in `explain` 0.3.0. The text of this record
keeps the former name.

## Tasks

- [x] Accept, amend or reject this ADR.
- [x] `plugins/explain/skills/explain-adr/SKILL.md` and `references/adr-page.md` (2026-12-13:
      amended after the two runs below: disagreements block, "status not stated" badge, source
      tags, narrow SVG, `<select>` for options, `git rev-parse` allowed for the commit).
- [x] `tools/sync-shared.py` copies `render.py` into the skill (2026-12-13: `render.py` no
      longer counts a label under `visibility: hidden` as overlapping, and skips a control an
      earlier one hid, for the three HTML skills).
- [x] `marketplace.config.json`: the skill folder and the plugin README in
      `MARKETPLACE_LEAK_RECORDS_ALLOWED`.
- [x] Demonstration: the page of ADR 0002 of this repository, `render.py --exercise` clean on
      the three views (2026-12-13: 22 controls, all changed the screen; it found one
      disagreement, a setting read by `validate.py` and missing from the table of ADR 0002 § 2.
      `.ai/explain/` is git-ignored, files only, since its check report holds absolute paths).
- [x] A second run on a record without `Tasks` and without a status line: the missing sections
      are left out and named (2026-12-13: a fictional `decisions/0007-*.md`, run by an agent
      that read only the skill; clean at the first render, 16 remarks, all taken into the
      skill).
- [x] `explain` plugin: version, README, CHANGELOG (0.2.0).
- [x] `AGENTS.md`: the plugin table and the "Decided and built" line.
