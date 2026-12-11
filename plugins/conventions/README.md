# conventions

A repository layout made for AI agents, and a skill that checks a repository against it,
migrates it, or sets it up.

```bash
/plugin install conventions --marketplace rubijn/repo-kit-marketplace
```

The goal: an agent that clones the repository finds, in under a minute, what the project is,
what was decided, what is built, and where the last session stopped. Everything it needs is
versioned in the repository; nothing depends on one person's machine or memory.

## The layout

| Path | What |
| --- | --- |
| `AGENTS.md` | the entry point for every agent: what the repository is, its commands, its rules, where things are, and a "Decided and built" table |
| `CLAUDE.md` | one line, `@AGENTS.md`, then Claude Code specifics only |
| `docs/adr/` | decision records `NNNN-<slug>.md`, each accepted one with a `Tasks` checklist: an unticked task is not built |
| `.ai/` | the agents' working material, versioned: `prompts/`, `handoff/`, `work/`, `migrations/`, `proposals/`, `resources/`, `explain/` |

Every rule has an ID, a severity and its reason in
[`skills/repo-layout/references/rules.md`](skills/repo-layout/references/rules.md). The layout
imposes no language: English and French headings are both accepted.

## The skill

| Command | Does |
| --- | --- |
| `/conventions:repo-layout check [path]` | read-only report: a verdict, then the findings by area with the fix for each |
| `/conventions:repo-layout fix [path]` | migrates an existing repository: a plan in groups that you approve one by one, applied with `git mv` on a branch, references rewritten, then checked again. It never pushes, never commits, never deletes a file |
| `/conventions:repo-layout init [path]` | sets the layout up in a repository that has no `AGENTS.md`, filled from what the repository really holds |

The skill is slash-only. `check_layout.py` and `migrate.py` are standard-library Python; the
first one also runs alone, for example in CI:

```bash
python3 -I skills/repo-layout/scripts/check_layout.py <path>
```

A ticked task is never invented to make the check pass: the skill ticks an item only when it
can point to evidence in the repository, and never changes the status of a decision record.

## Optional parts

Two rules are suggestions and never errors:

- an OKF documentation bundle in `docs/okf/` (English files for agents and retrieval);
- an ICM workspace, one `CONTEXT.md` contract per working folder, designed with the third-party
  [`icm-architect`](https://github.com/RinDig/icm-architect) skill (MIT), which is not part of
  this plugin.

## Works with

The other plugins of this marketplace follow the layout: `session` reads `.ai/handoff/` and
`docs/adr/`, `explain` writes under `.ai/explain/`, `repo-tools` clones linked repositories under
`.ai/resources/`. None of them is required.
