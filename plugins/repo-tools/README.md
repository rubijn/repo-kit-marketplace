# repo-tools

Tools for a project that works with other git repositories.

```bash
/plugin install repo-tools --marketplace rubijn/repo-kit-marketplace
```

| Skill | Does |
| --- | --- |
| `/repo-tools:linked-repos init` | declares the linked repositories in `context.json`, their local paths in `.env`, and writes a short section in `AGENTS.md` / `CLAUDE.md` so an agent can resolve "look in project X" |
| `/repo-tools:linked-repos update` | reconciles those files with what is on disk, and offers the links a linked repository declares itself |
| `/repo-tools:linked-repos install` | installs five terminal commands in `~/.local/bin` |

The skill is slash-only: it never starts on its own. Every write is previewed first.

## The three files

- `context.json`: committed. One entry per linked repository: `local` (always `${KEY_PATH}`),
  `url`, `branch`, `readonly` (default `true`: an agent must not write there).
- `.env`: git-ignored. The real local paths.
- `.env.example`: committed. Every variable, never a machine-specific path.

The full contract is in [`skills/linked-repos/references/schema.md`](skills/linked-repos/references/schema.md).

## The terminal commands

All of them find the nearest `context.json` upwards and list the project itself first.

| Command | Does |
| --- | --- |
| `open-editor` | opens a checkout in your editor; `-w` adds its git worktrees, `-A` opens every linked checkout in one window |
| `open-dir` | opens it in the file manager |
| `open-repo` | opens its GitLab or GitHub page on the current branch |
| `open-cd` | moves the shell there (a shell function, bash and zsh) |
| `open-herdr` | opens one [herdr](https://herdr.dev) workspace per checkout |

Requirements: `git` and Python 3.10 or later, standard library only. `open-herdr` needs `herdr`.

## Settings

Settings follow the convention of this marketplace, described in
[`skills/linked-repos/references/config.md`](skills/linked-repos/references/config.md). The
skill-level user file is `~/.config/ai/repo-kit/repo-tools/linked-repos/config.json`:

```json
{
  "LINKED_REPOS_EDITOR": "cursor",
  "LINKED_REPOS_FORGES": {"git.example.com": "github"}
}
```

A key can also sit at plugin level (`~/.config/ai/repo-kit/repo-tools/config.json`) or
marketplace level (`~/.config/ai/repo-kit/config.json`); an environment variable named like a
key replaces it. No secret is stored there.

## Using the skill alone

The skill folder is self-contained: `skills/linked-repos/` can be copied into `~/.claude/skills/`
or into another plugin, resolver included. It references its own files through
`${CLAUDE_SKILL_DIR}` only, and keeps reading the same settings files.
