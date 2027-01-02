# repo-kit

Claude Code and Codex plugins for working in a git repository with AI agents.

| Plugin | Does |
| --- | --- |
| [`repo-tools`](plugins/repo-tools/README.md) | links a project to the other repositories it works with (`context.json`, `.env`, a section in `AGENTS.md`), and opens any of them from the terminal; cleans up merged worktrees and branches; commits and opens a merge or pull request; moves a project without losing its Claude Code state |
| [`session`](plugins/session/README.md) | says where the project stands, resumes from a handoff memo, and walks a list of pending decisions with you |
| [`conventions`](plugins/conventions/README.md) | a repository layout made for agents (`AGENTS.md`, `docs/adr/`, `.ai/`), with a skill that checks it, migrates to it or sets it up, and a skill that writes an idea down in `docs/ideas/`; rules for plugin marketplaces, with a skill that checks one and a skill that scaffolds one |
| [`explain`](plugins/explain/README.md) | explains a topic, a repository or code as a controlled-language text, a diagram page or an interactive web page; explains one decision record (ADR) as a page with a fixed shape, or as a one-screen brief in the terminal |
| [`progress`](plugins/progress/README.md) | shows where a long job is, in a line above the prompt and a pane, from a small JSON file the job writes (Claude Code only) |
| [`journal`](plugins/journal/README.md) | keeps the logbook of a project, one entry per day written from the real conversations and commits, and builds an illustrated page in the project's own style |

## Install

```bash
claude plugin marketplace add rubijn/repo-kit-marketplace
claude plugin install repo-tools@repo-kit
# restart Claude Code
```

Codex reads the same catalog:

```bash
codex plugin marketplace add rubijn/repo-kit-marketplace
codex plugin add repo-tools@repo-kit
```

Each skill folder is self-contained, so one skill can also be copied alone into
`~/.claude/skills/` or vendored into another marketplace.

## Licence

MIT, see [`LICENSE`](LICENSE).
