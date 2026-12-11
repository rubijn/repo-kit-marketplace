# repo-tools

Tools for a project that works with other git repositories, and for keeping a clone tidy.

```bash
/plugin install repo-tools --marketplace rubijn/repo-kit-marketplace
```

| Skill | Does |
| --- | --- |
| `/repo-tools:linked-repos init` | declares the linked repositories in `context.json`, their local paths in `.env`, and writes a short section in `AGENTS.md` / `CLAUDE.md` so an agent can resolve "look in project X" |
| `/repo-tools:linked-repos update` | reconciles those files with what is on disk, and offers the links a linked repository declares itself |
| `/repo-tools:linked-repos install` | installs five terminal commands in `~/.local/bin` |
| `/repo-tools:worktree-cleanup` | deletes the worktrees and local branches that are merged and gone from the remote, after one confirmation, and says why each other one stays |
| `/repo-tools:worktree-cleanup install` | puts the same check on `PATH` as `git wt-clean` |

Both skills are slash-only: they never start on their own. Every write or deletion is shown first.

## linked-repos

### The three files

- `context.json`: committed. One entry per linked repository: `local` (always `${KEY_PATH}`),
  `url`, `branch`, `readonly` (default `true`: an agent must not write there).
- `.env`: git-ignored. The real local paths.
- `.env.example`: committed. Every variable, never a machine-specific path.

The full contract is in [`skills/linked-repos/references/schema.md`](skills/linked-repos/references/schema.md).

### The terminal commands

All of them find the nearest `context.json` upwards and list the project itself first.

| Command | Does |
| --- | --- |
| `open-editor` | opens a checkout in your editor; `-w` adds its git worktrees, `-A` opens every linked checkout in one window |
| `open-dir` | opens it in the file manager |
| `open-repo` | opens its GitLab or GitHub page on the current branch |
| `open-cd` | moves the shell there (a shell function, bash and zsh) |
| `open-herdr` | opens one [herdr](https://herdr.dev) workspace per checkout |

Requirements: `git` and Python 3.10 or later, standard library only. `open-herdr` needs `herdr`.

### Settings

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

## worktree-cleanup

A worktree or a branch is deleted only when its branch is merged into the default branch, no
longer exists on the remote, and holds nothing else: no modified or untracked file, no stash,
no running process. Everything else is kept, with the reason.

A merge is recognised three ways: the branch is an ancestor of the default branch, every commit
is already there by content (rebase), or a merged request has the branch head as its head
(squash). The last one asks the forge's own CLI with its own login: `gh` when the host of
`origin` contains `github`, `glab` otherwise. Without the CLI, a squash-merged branch is kept.

`git wt-clean --report` shows the report and deletes nothing; `--yes` deletes without asking.

Requirements: `git` and Python 3.10 or later; `gh` or `glab` for squash merges.

## Using a skill alone

Each skill folder is self-contained: `skills/<name>/` can be copied into `~/.claude/skills/`
or into another plugin, resolver included. It references its own files through
`${CLAUDE_SKILL_DIR}` only, and keeps reading the same settings files.
