# Repository layout rules

The goal: an agent that clones the repository finds, in under a minute, what the project
is, what was decided, what is built, and where the last session stopped. Everything it needs is
versioned in the repository. Nothing depends on one person's machine or memory.

Each rule has an ID. `scripts/check_layout.py` checks the rules marked **(script)**; the rules
marked **(judgment)** need the agent to read the files. Severity: `error` breaks the convention,
`warn` is a deviation to fix when convenient, `info` is a fact worth knowing.

The convention does not impose a language. A project written in French keeps French headings;
the checker accepts the English and French forms listed below.

## Where things go

| Path | What | Who reads it |
| --- | --- | --- |
| `AGENTS.md` | Entry point for every agent: what the repo is, commands, rules, where things are, what is built | every agent (Claude Code through `CLAUDE.md`, Codex, Cursor…) |
| `CLAUDE.md` | `@AGENTS.md` import, then Claude Code specifics only | Claude Code |
| `docs/adr/` | Architecture decision records: durable decisions, read by humans and agents | everyone |
| `docs/prd/` | Optional (PRD-01): product requirement documents, what a product or a feature should be, before its ADRs | everyone |
| `docs/ideas/` | Optional (IDEA-01): ideas worth keeping that nobody has decided yet, one short file each | everyone |
| `.ai/` | Working material of agents: prompts, handoffs, migration tables, work notes, generated explanations | agents first, humans when digging |
| `docs/okf/` | Optional (ENTRY-06): OKF documentation bundle, in English | agents, RAG and vector stores |
| `CONTEXT.md` | Optional (ENTRY-07): ICM folder contracts, designed with the `icm-architect` skill | the agent working in that folder |

Why the split: an ADR is a decision the team keeps, so it lives in a visible folder that every
tool indexes. `.ai/` holds the material that produced the work. It stays versioned but out of
the way. Some tools (`rg`, `fd`, several indexers) skip dot-folders by default, which is why
`AGENTS.md` must point to `.ai/` explicitly.

## ENTRY — agent entry point

- **ENTRY-01** (script, error): `AGENTS.md` exists at the repository root.
  `AGENT.md` (singular) is reported as `warn` with the fix "rename to `AGENTS.md`": only
  Claude Code reads it, and only through the import; Codex and the other tools read `AGENTS.md`.
- **ENTRY-02** (script, error): `CLAUDE.md` exists and contains a line that is exactly
  `@AGENTS.md`. Claude Code then loads the shared file instead of a copy that drifts.
- **ENTRY-03** (judgment, warn): `CLAUDE.md` holds only Claude Code specifics (skills, plugins,
  hooks, tool quirks). Repository rules, commands and architecture belong in `AGENTS.md`.
  The script reports `info` when `CLAUDE.md` is over 80 lines besides the import, as a hint.
- **ENTRY-04** (script, error): `AGENTS.md` names `docs/adr/` when the folder exists, and
  `.ai/` when the folder exists. A pointer is what makes a hidden folder discoverable.
  `docs/prd/` and `docs/ideas/` follow the same rule as `warn`, since both are optional.
- **ENTRY-05** (judgment, warn): `AGENTS.md` has a "where things are" section (a table or list
  of the top-level folders and their role) and says which `.ai/` subfolders are in use.
- **ENTRY-06** (script, info / warn, **optional**, never an error): the repository has an OKF
  v0.2 documentation bundle, `docs/okf/` by default: English Markdown files that tell an agent,
  without reading the code, what the repository contains, does, uses, and how it is built and
  deployed. The script finds it by an `index.md` whose frontmatter declares
  `okf_version: "0.2"` (in `docs/okf/`, else the shallowest such folder within three levels).
  - Absent: `info`, a suggestion. Nothing requires it.
  - Present but `AGENTS.md` does not name its folder: `warn`, fix "add it to the 'where things
    are' section" — the same reason as ENTRY-04.
  - The bundle is always in English, whatever the repository's language: it may be loaded into
    a vector store with other repositories' bundles. This is the one exception to writing in
    the repository's language.
- **ENTRY-07** (script, info / warn, **optional**, never an error): the repository is laid out
  as an ICM (Interpretable Context Methodology) workspace: each working folder carries a
  `CONTEXT.md` contract (what it reads, does, writes, and how it is checked), and `AGENTS.md`
  routes to them. It suits repositories whose work is a repeated, checked sequence or a body of
  knowledge (docs, pipelines, vaults, a context map) more than plain code. It is designed with
  the third-party `icm-architect` skill; tell it to keep `AGENTS.md`, `docs/adr/`, `.ai/` and
  `docs/okf/` in place. The script finds the shallowest `CONTEXT.md`
  within three levels, dot-folders and build folders skipped.
  - Absent: `info`, a suggestion. Nothing requires it.
  - Present but `AGENTS.md` never names `CONTEXT.md`: `warn`, fix "name the folders that carry
    one in its 'where things are' section": a contract nobody routes to is not read.

## AI — the `.ai/` folder

- **AI-01** (script, warn): each subfolder of `.ai/` has a known name:

  | Folder | Holds | Written by |
  | --- | --- | --- |
  | `prompts/` | Prompts that produced work, kept as history (`NNNN-<slug>.md`, `NNNN-<slug>.prompt.md`, AI-08) | people, agents |
  | `handoff/` | Session handoffs `YYYY-MM-DD-HHMM-<slug>.md` | a handoff skill, read by the `resume` skill |
  | `work/` | Work notes, task lists, investigations in progress | agents |
  | `migrations/` | Mapping tables and decisions of a migration, one folder per ADR number | agents |
  | `proposals/` | Worked-out drafts not yet turned into an ADR or a change; a short idea goes to `docs/ideas/` | agents, people |
  | `resources/` | Reference material copied in (lists, screenshots, linked-repo clones) | people, the `linked-repos` skill |
  | `explain/` | Explanations generated by the `explain-*` skills | those skills |

  Known variants, reported with the canonical name as the fix: `works/`, `task/`, `tasks/`,
  `todo/` → `work/`; `proposal/` → `proposals/`; `resource/` → `resources/`;
  `migration/` → `migrations/`; `prompt/` → `prompts/`. `prd/` and `ideas/` are moved to `docs/prd/`
  and `docs/ideas/`. Any other name is `warn`: either move
  its content to a known folder, or keep it and say why in `.ai/README.md` (the script then
  reports it as `info`).
- **AI-02** (script, warn): no loose files at the root of `.ai/` other than `README.md`.
  A loose `handoff.md` goes to `handoff/` with a dated name.
- **AI-03** (script, warn): `.ai/README.md` exists and names every subfolder present, one line
  each. It is the index an agent reads after `AGENTS.md`.
- **AI-04** (script, error): there is no `.ai/adr/` (nor `.ai/adrs/`, `.ai/decisions/`).
  ADRs live in `docs/adr/` (ADR-01).
- **AI-05** (script, error): `.ai/` is versioned: not listed in `.gitignore`, and its files are
  tracked. An untracked `.ai/` is invisible to the next agent that clones the repository.
- **AI-07** (script, error): every `.md` file under `.ai/` is tracked, whatever folder it is in.
  No `.gitignore` rule hides one, and none is left untracked: prompts, raw requests, handoffs,
  work notes and proposals are the trail of how the work was created, and a lost one cannot be
  rebuilt. Private or disposable material (exports, third-party media, rendered pages) may be
  git-ignored only as non-`.md` files, typically under `resources/` or `explain/`. Git cannot
  re-include a file inside an ignored folder, so ignore the files, not the folder:
  `.ai/explain/**`, `!.ai/explain/**/`, `!.ai/explain/**/*.md` instead of `.ai/explain/`. A commit
  skill never leaves such a file out as "unrelated": it proposes it, in its own commit if needed.
- **AI-08** (script, warn): each prompt in `.ai/prompts/` is named `NNNN-<slug>.md`, four
  digits from `0001`, numbered by the date it was first committed. The raw request
  `NNNN-<slug>.md` and its rewritten `NNNN-<slug>.prompt.md` share one number; two prompts never
  share one. The number gives the order the work was asked in, which a name alone does not.
  An unnumbered name or a placeholder (`00XX-`) is the finding; the fix is
  `migrate.py prompts`: existing numbers are kept, the others follow the highest one, oldest
  first, and references `.ai/prompts/<old>` are rewritten. `README.md` is not a prompt.
- **AI-06** (script, warn): no file under `.ai/` contains a local home path (`/Users/<name>/`,
  `/home/<name>/`, `C:\Users\`) or something that looks like a secret (private key block, AWS
  access key ID, `token=`/`password=` with a value). Name a secret, never its value.

## ADR — architecture decision records

- **ADR-01** (script, error): ADRs live in `docs/adr/`. Allowed content:
  - `NNNN-<kebab-slug>.md`, four digits, starting at `0001`;
  - `README.md` (optional index);
  - a folder named exactly like an ADR without `.md`, for its assets (images);
  - language folders (`en/`, `fr/`), each following the same rules.

  `0000-index.md` is `warn`, fix: rename to `README.md`. Any other file is `warn`.
- **ADR-02** (script, error): the first line is `# ADR NNNN — <title>`, and `NNNN` matches the
  file name. `# NNNN — <title>` and `# ADR NNNN: <title>` are `warn`.
- **ADR-03** (script, error): a metadata list follows the title with at least a status line and
  a date line. Accepted forms: `- Status: …`, `- **Status:** …`, `- **Statut** : …`;
  `- Date: YYYY-MM-DD` the same way. The status starts with one of `Proposed`, `Accepted`,
  `Superseded`, `Deprecated`, `Rejected` (or `Proposé`, `Accepté`, `Remplacé`, `Obsolète`,
  `Rejeté`, any case). A superseded ADR names the ADR that replaces it.
- **ADR-04** (script, warn): an accepted ADR has a `## Tasks` (or `## Tâches`) section of
  checkbox items (`- [ ]`, `- [x]`). An unticked task is not built. This is what lets an agent
  tell decided from done.
- **ADR-05** (script, warn): numbers are unique, and have no gaps.
- **ADR-06** (judgment, warn): a ticked task is backed by something in the repository or in a
  merged change. Never tick a task to satisfy the checker.

## PRD — product requirement documents (optional)

A PRD says what a product or a feature should be, for whom and in what order, while that is still
the question. Each technical choice it leads to becomes an ADR. No finding when the folder is
absent, and never an error.

- **PRD-01** (script, warn): PRDs are `docs/prd/NNNN-<kebab-slug>.md`, four digits from `0001`.
  `README.md`, language folders and asset folders are allowed as in ADR-01.
- **PRD-02** (script, warn): the first line is `# PRD NNNN — <title>`, with the number of the file.
- **PRD-03** (script, warn): a status line and a date line follow the title, in the forms of
  ADR-03. The status starts with `Draft` (`Brouillon`) or a status of ADR-03.
- **PRD-04** (script, warn): numbers are unique, and have no gaps.

A PRD has no row in the "Decided and built" table: only its ADRs are built.

## IDEA — ideas to come back to (optional)

An idea is a few lines nobody has decided yet: too early for a PRD or an ADR, and not a task. The
folder exists so that it is neither lost nor taken for a decision. An idea is in one of four states:
`Raw` (written down), `Ripening` (being thought about), `Promoted` (it became a PRD, an ADR or a
change) or `Dropped`; in French `Brute`, `Mûrissante`, `Promue`, `Abandonnée`. Template:
`references/templates/idea.template.md`. No finding when the folder is absent, and never an error.

- **IDEA-01** (script, warn): ideas are `docs/ideas/NNNN-<kebab-slug>.md`, as in PRD-01.
- **IDEA-02** (script, warn): the first line is `# IDEA NNNN — <title>`, with the number of the file.
- **IDEA-03** (script, warn): a status line, starting with one of the four states, and a date line.
- **IDEA-04** (script, warn): numbers are unique, and have no gaps. Take the next free number;
  when two branches took the same one, the newer idea is renumbered.
- **IDEA-05** (script, warn): an open idea (`Raw`, `Ripening`) has a `Revisit` (`Relire`) line: a
  date, or the event that brings it back ("after the pilot"). A promoted idea has a
  `Became` (`Devenue`) line naming the PRD, the ADR or the change. An idea without a date to read
  it again is lost, only more slowly.
- **IDEA-06** (script, info): the revisit date has passed. It is a reminder, not a fault.
- **IDEA-07** (judgment, warn): a dropped idea stays in the folder and says why in one line, so
  that nobody has the same idea again without the answer.

An idea is as visible as its repository: one that names something private does not belong in a
public repository.

## STATE — what is built

- **STATE-01** (script, error when ADRs exist): `AGENTS.md` has a section headed
  `Decided and built` (or `Décidé et construit`, `État d'avancement`) holding a table with one
  row per ADR, with its number and whether it is built (`Yes`, `Partly`, `No`, or the French
  `Oui`, `En partie`, `Non`, with a short reason).
- **STATE-02** (script, warn): every ADR number found in `docs/adr/` appears in that table.
- **STATE-03** (judgment, warn): the table agrees with the ADRs. An ADR whose tasks are all
  ticked is not `No`; an ADR with unticked tasks is not `Yes`. The script prints the
  ticked/total task count per ADR to make this check fast.
