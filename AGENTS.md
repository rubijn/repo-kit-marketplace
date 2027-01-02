# AGENTS.md

Instructions for AI agents working in `repo-kit-marketplace`. Read this file in full before
changing anything. `CLAUDE.md` imports it.

## What this repo is

A public Claude Code and Codex plugin marketplace. `.claude-plugin/marketplace.json` is the
catalog (name `repo-kit`); each directory under `plugins/` is one plugin, installable on its own:

| Plugin | Does |
| --- | --- |
| `repo-tools` | links a project to other repositories and opens them from the terminal (`linked-repos`); deletes merged worktrees and branches (`worktree-cleanup`); commits and opens a merge or pull request (`commit`, `commit-mr`); moves a project with its Claude Code state (`claude-move`); adds a herdr workspace with an agent and a shell for a repository (`herdr-add`) |
| `session` | says where the project stands (`whereami`), resumes from a handoff memo (`resume`), puts pending decisions to the user one dialog each (`ask-decisions`) |
| `conventions` | checks a repository against a layout made for agents, migrates it or sets it up (`repo-layout`); writes an idea down in `docs/ideas/` (`idea`); checks a plugin marketplace against the marketplace rules (`marketplace-lint`) and scaffolds one that passes them (`marketplace-init`) |
| `explain` | explains a topic, a repository or code as a text, a diagram page or a web page (`explain-text`, `explain-diagram`, `explain-webpage`); explains one decision record as a page with a fixed shape (`adr-explain`), or shows it in the terminal as a one-screen brief to open part by part (`adr-brief`) |
| `progress` | shows where a long job is, in a line above the prompt and a pane (`/progress`), from a JSON file the job writes. A mod: hooks modules, no skill, Claude Code only |
| `journal` | keeps the logbook of a project in `journal/` (`journal`): entries checked against the real conversations, a page whose structure is shared and whose look is a stylesheet of the project, a `SessionStart` reminder that is silent without `journal/journal.json` |

Scope: tools for working in a git repository with agents. A skill that needs something else to
make sense (a notes vault, a knowledge base, one company's systems) does not belong here.

## The repo is public: no leaks

Nothing here may name an employer, a customer, an internal system, a person's machine or an
e-mail address. Examples use neutral names (`billing-api`, `git.example.com`). No reference to
the decision records of another repository: when a rule matters, write it here, in the skill or
its `references/`.

`python3 tools/validate.py` enforces generic patterns and, locally, the private patterns of
`.leak-patterns` (gitignored). Never copy those patterns into a tracked file. A skill whose job
is to read a repository's own decision records has its folder listed in
`MARKETPLACE_LEAK_RECORDS_ALLOWED` of `marketplace.config.json`: it may name the folder and show
fictional numbered examples.

## Where things are

| Path | Role |
| --- | --- |
| `plugins/` | One folder per plugin, each with its skills |
| `shared/` | Files copied into the skills by `tools/sync-shared.py`; `shared/tools/` holds the generic repository tools and `releases.json` (one SHA-256 per released `TOOL_VERSION`, written by the sync, which refuses a tool changed without a new version), copied into `references/tools/` of `marketplace-init` and `marketplace-lint`, and `validate.py`, `bump.py` to this repository's own `tools/` |
| `tools/` | `validate.py` and `bump.py` (copies of `shared/tools/`, never edited here), the sync script and the tests of the shared scripts and tools |
| `marketplace.config.json` | This repository's choices read by `tools/validate.py` and `marketplace-lint`: license, resolver reference, leak gate |
| `.github/workflows/` | CI: `tools/validate.py`, the shared copies, every test suite, `claude plugin validate` |
| `docs/adr/` | Architecture decision records: `NNNN-slug.md`, each with a `Tasks` checklist. An unticked task is not built. |
| `.ai/` | Working material of agents, versioned: see [`.ai/README.md`](.ai/README.md). In use: `prompts/`. |

## Decided and built

The ADRs are the reference; this table summarises them. Where it disagrees with an ADR, the ADR
wins and this table needs fixing.

| Topic | ADR | Built now? |
| --- | --- | --- |
| Cross-repository work lives in the hub of its system | 0001 | No: proposed on 2026-12-12, not accepted; no skill implements it |
| `marketplace-init` ships `validate.py`, `bump.py`, `pack.py`, `vendor.py`; `marketplace-lint` reports a stale or modified copy | 0002 | Yes (12/12, 2026-12-12): the four generic tools in `shared/tools/` with `releases.json`, shipped by `marketplace-init` (`--update-tools`) and checked by `marketplace-lint` (TLS-01); `validate.py` and `bump.py` used by this repository, and every other marketplace moved to them |
| `adr-explain`, a fourth skill of the `explain` plugin, turns one decision record into an interactive page | 0003 | Yes (8/8, 2026-12-13): `plugins/explain/skills/adr-explain/`, in `explain` 0.2.0; shown on ADR 0002 and on a record without status or tasks |
| `linked-repos` reads a git-ignored `context.local.json` over `context.json`, merged by key; paths stay in `.env` | 0004 | Yes (9/9, 2026-12-14): merge in `scripts/context_picker.py`, read by every `open-*` command and `open-editor --all`; `init`, `update` and the agent section in `SKILL.md` and its references; `repo-tools` 0.7.0 |
| A vendored plugin in any marketplace: admission policy for third-party skills (vendor, rewrite or reject), `marketplace-init --with vendor` writes the whole plugin, a `vendor-review` skill | 0005 | No: proposed on 2026-12-21, not accepted (0/9); only the generic `tools/vendor.py` of ADR 0002 exists |
| `repo-layout` checks two optional folders, `docs/prd/` and `docs/ideas/`, numbered like the ADRs | 0006 | Yes (8/8, 2026-12-28): PRD- and IDEA- rules, templates and `fix` group in `conventions` 0.6.0 |

## Commands

```bash
python3 tools/sync-shared.py                     # copy shared/ into the skills
python3 tools/validate.py --base-ref origin/main # generic house checks + leak gate (settings: marketplace.config.json)
python3 tools/sync-shared.py --check             # the copies are current (CI runs it)
python3 tools/bump.py bump patch --changed       # plugin.json and catalog together, for each changed plugin
python3 -I -m unittest discover -s tools/tests -t tools/tests   # the shared scripts
claude plugin validate . --strict                # the catalog
claude plugin validate plugins/<name> --strict   # one plugin
claude plugin test plugins/progress              # the tests of the mod
python3 -m unittest discover -s plugins/<plugin>/skills/<skill>/scripts/tests   # one skill's tests
python3 -m unittest discover -s plugins/conventions/skills/repo-layout/tests    # repo-layout keeps them beside scripts/
python3 -I plugins/conventions/skills/marketplace-lint/scripts/check_marketplace.py .   # the marketplace rules, on this repository
```

Test end to end without pushing:

```bash
claude plugin marketplace add "$PWD" --scope local
claude plugin install <plugin>@repo-kit
# restart Claude Code
```

## Rules

- **A skill folder is self-contained.** Other marketplaces vendor skills from here one at a
  time, so a skill never imports or runs a file outside its own folder. It references its files
  through `${CLAUDE_SKILL_DIR}`, never `${CLAUDE_PLUGIN_ROOT}`, never a hardcoded path.
- **Shared files** live once under `shared/` and are copied into each skill that needs them by
  `tools/sync-shared.py`. Never edit a copy inside a skill.
- **A skill never names its own plugin.** Write "the `linked-repos` skill", not
  `/repo-tools:linked-repos`: vendored elsewhere, the prefix is different. Only a plugin's
  `README.md` shows the full slash command.
- **Skills only, no `commands/`.** A skill uses `allowed-tools`; an agent uses `tools`. The one
  exception is a mod (`progress`): TypeScript hooks modules under `hooks/`, their state contract in
  `types/`, tests in `hooks/*.test.tsx`. It starts no process, uses no network and writes no file.
  A plugin may also ship a command hook (`journal`): it runs a script of its skill, never fails and
  says nothing in a repository that did not ask for it.
- **A skill's `description` is its trigger contract**: when it applies, not what it is. No
  `<` or `>` in it (write `{topic}`). The folder name and the frontmatter `name` must match.
- **An agent can start every skill.** No `SKILL.md` carries `disable-model-invocation: true`
  (`tools/tests/test_agent_invocable.py` fails otherwise). A skill that writes, spends or deletes is
  protected by its own steps: it shows what it will do and waits for the user's yes, and its
  `description` says when it applies.
- **Bump the version for any change to a plugin**, in the same commit: its `plugin.json`,
  its catalog entry (both must agree) and a section of its `CHANGELOG.md`. Clients load a
  cache keyed by version; an unbumped change is invisible.
- **The plugin `name` is an immutable slug.** Relabel with `displayName`.
- **Third-party skills are never copied here.** They are dependencies, listed in the plugin
  README with their source and licence.
- **Scripts use the Python standard library only** and are run with `python3 -I`; each skill
  with scripts has tests under `scripts/tests/`. The one exception is a script that needs a
  browser or another heavy dependency: it declares pinned dependencies inline (PEP 723) and is
  run with `uv run` (`render.py` of the `explain` plugin).

## Configuration: one convention

The full reference is `shared/references/config.md`, copied into each skill's `references/`.
The rules a change must keep:

- **Settings** (paths, ids, URLs, switches) are flat `UPPER_SNAKE_CASE` keys of a `config.json`,
  prefixed with the skill's name. User files, lowest precedence first:
  `~/.config/ai/repo-kit/config.json` (marketplace), `~/.config/ai/repo-kit/<plugin>/config.json`,
  `~/.config/ai/repo-kit/<plugin>/<skill>/config.json`. A plugin may ship defaults in
  `<plugin>/config.json` and `<plugin>/skills/<skill>/config.json`. The environment, then a
  script argument, override them.
- **Secrets** (token, API key, password) are never settings: one JSON file per service, mode 600,
  `~/.config/ai/<service>/default.json`, filled by the user in their own editor. A secret-shaped
  key in a `config.json` is an error; `tools/validate.py` fails a shipped one. No component asks
  for a secret in chat, prints one, or reads such a file with `cat`, `source` or `Read`.
- **Shared today**: `scripts/ai_config.py`, `references/config.md` (configuration);
  `scripts/gitlab_auth.py`, `scripts/glab_run.py` (GitLab access per instance, and `glab_run.py
  wait`, the one way to follow a pipeline: no hand-written polling loop in a skill; tests in
  `tools/tests/test_gitlab_auth.py`); `references/commit-message.md`; `references/templates/idea.template.md` (the form of an idea, for `repo-layout` and `idea`); `scripts/render.py` (the
  headless page check of the `explain` skills); `scripts/context_picker.py` (reads a project's `context.json` merged with `context.local.json`, for `linked-repos` and `herdr-add`); `scripts/check_layout.py` (the layout check, for
  `repo-layout` and the two marketplace skills); `scripts/check_marketplace.py` and
  `references/marketplace-rules.md` (the marketplace rules, tests in
  `tools/tests/test_check_marketplace.py`).
- **One resolver**: `shared/scripts/ai_config.py` (stdlib only; `load`, `secrets`, CLI `set`,
  `init`, `check`, `path`), copied by `tools/sync-shared.py` into the `scripts/` of every skill
  that reads configuration; its tests are `tools/tests/test_ai_config.py`. It is the same file
  as in `rubijn/scouting-marketplace`: change it there too, or not at all. A skill calls it
  through a thin script of its own that fixes the three names and passes
  `plugin_dir=<its plugin>` (`linked_config.py` is the model). A new key is added to the table
  of `config.md` in the same commit.
- **The names never change.** A skill reads `repo-kit/<plugin>/<skill>` even when it is vendored
  into another marketplace, so a user's settings follow the skill.
- **State** (caches, generated files) goes to `~/.local/state/ai/repo-kit/<plugin>/<skill>/`,
  never next to the settings.

## Git

Work on a branch, never on `main`: `git switch --no-track -c <branch> origin/main`, and push
with an explicit refspec, `git push -u origin <branch>:refs/heads/<branch>`.
