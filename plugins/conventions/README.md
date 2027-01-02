# conventions

A repository layout made for AI agents, and a set of rules for plugin marketplaces, with skills
that check a repository or a marketplace against them, migrate it, or set it up.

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
| `docs/prd/` | optional: product requirement documents `NNNN-<slug>.md`, what a product should be, before its decision records |
| `docs/ideas/` | optional: ideas nobody has decided yet, `NNNN-<slug>.md`, each with a date or an event that brings it back |
| `.ai/` | the agents' working material, versioned: `prompts/`, `handoff/`, `work/`, `migrations/`, `proposals/`, `resources/`, `explain/` |

Every rule has an ID, a severity and its reason in
[`skills/repo-layout/references/rules.md`](skills/repo-layout/references/rules.md). The layout
imposes no language: English and French headings are both accepted.

## The `repo-layout` skill

| Command | Does |
| --- | --- |
| `/conventions:repo-layout check [path]` | read-only report: a verdict, then the findings by area with the fix for each |
| `/conventions:repo-layout fix [path]` | migrates an existing repository: a plan in groups that you approve one by one, applied with `git mv` on a branch, references rewritten, then checked again. It never pushes, never commits, never deletes a file |
| `/conventions:repo-layout init [path]` | sets the layout up in a repository that has no `AGENTS.md`, filled from what the repository really holds |

An agent can also start it, for example once per repository in a batch you launched; `fix` still
waits for your approval of its plan. `check_layout.py` and `migrate.py` are standard-library Python; the
first one also runs alone, for example in CI:

```bash
python3 -I skills/repo-layout/scripts/check_layout.py <path>
```

A ticked task is never invented to make the check pass: the skill ticks an item only when it
can point to evidence in the repository, and never changes the status of a decision record, a PRD or an idea.

## The `idea` skill

| Command | Does |
| --- | --- |
| `/conventions:idea {the idea}` | writes the idea in `docs/ideas/NNNN-<slug>.md` of the current repository, with the status `Raw` and a date to read it again (14 days later unless you give one) |

Saying "note the idea: …" does the same. The skill follows `docs/ideas/README.md` when the repository
has one, adds to an idea that is already there instead of writing it twice, marks what you did not
say as "not said yet", and never commits. To type `/idea` without the prefix, in every project, link
the skill folder into `~/.claude/skills/`:

```bash
ln -s "$PWD/skills/idea" ~/.claude/skills/idea
```

## Marketplaces

Two skills for the maintainer of a Claude Code / Codex plugin marketplace.

| Command | Does |
| --- | --- |
| `/conventions:marketplace-lint [path]` | read-only report on a marketplace: catalog and manifests, skills frontmatter, README inventory, CI, repository layout, configuration, and whether its repository tools are the current generic release. A verdict, then the findings by area with the fix for each |
| `/conventions:marketplace-init {name} [path]` | scaffolds a new marketplace that passes those rules: catalog, a hello plugin, the generic repository tools (`validate.py`, `bump.py`, optionally `pack.py`, `vendor.py`), `AGENTS.md`, `docs/adr/`, `.ai/`, CI for GitLab or GitHub. It writes into an empty folder only, and never commits or pushes |
| `/conventions:marketplace-init --update-tools [path]` | refreshes those tools in an existing marketplace: an unmodified older release is updated, a modified copy is never overwritten, a repository's own tool is replaced only when named |

Every rule has an ID and its reason in
[`skills/marketplace-lint/references/marketplace-rules.md`](skills/marketplace-lint/references/marketplace-rules.md).
`check_marketplace.py` is standard-library Python and also runs alone; `marketplace-init` copies
it into the new marketplace's `tools/` for its CI:

```bash
python3 -I skills/marketplace-lint/scripts/check_marketplace.py <path>
```

A marketplace states its own choices in `marketplace.config.json` at its root, all optional:

```json
{
  "MARKETPLACE_LICENSE": "MIT",
  "MARKETPLACE_CATEGORIES": ["development", "documentation", "operations"]
}
```

Without that file the check asks only that each plugin declares a license, and accepts any
category. The configuration rules follow one convention: settings are flat `UPPER_SNAKE_CASE`
keys of a `config.json`, shipped as defaults and overridden under `~/.config/ai/<marketplace>/`;
secrets live in one file per service under `~/.config/ai/<service>/`, mode 600; one resolver,
`ai_config.py`, reads both.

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
