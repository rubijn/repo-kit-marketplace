# repo-tools

Tools for a project that works with other git repositories, for keeping a clone tidy, for
shipping a change, and for moving a project on disk.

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
| `/repo-tools:commit` | writes a Conventional Commits message from the current diff and commits after your approval |
| `/repo-tools:commit-mr` | commits, pushes the branch and opens a GitLab merge request or a GitHub pull request, after one confirmation |
| `/repo-tools:herdr-add [session] [label] {path\|name}` | adds one [herdr](https://herdr.dev) workspace for a repository or a folder: the agent on top, a shell below, both at its root; when the repository is already open, opens its missing worktrees under it |
| `/repo-tools:claude-move {source} {dest}` | moves a project directory and repoints Claude Code's local state at the new path, after a dry run and your confirmation |

An agent can start each of them when you ask for what it does: a commit, a merge request, a
herdr workspace, a cleanup.
`commit-mr` still shows everything and waits for your confirmation, unless you told it to stop asking. Every
write, deletion, push or request is shown first.

## linked-repos

### The four files

- `context.json`: committed. One entry per linked repository the team needs: `local` (always
  `${KEY_PATH}`), `url`, `branch`, `readonly` (default `true`: an agent must not write there).
- `context.local.json`: git-ignored, optional. Your own links, same schema, merged over
  `context.json` key by key: it adds entries, or overrides fields of a committed one
  (`readonly: false` for you only). It cannot remove a committed entry.
- `.env`: git-ignored. The real local paths, of both files.
- `.env.example`: committed. Every variable of `context.json`, never a machine-specific path.

The full contract is in [`skills/linked-repos/references/schema.md`](skills/linked-repos/references/schema.md).

### The terminal commands

All of them find the nearest `context.json` upwards, merge the `context.local.json` beside it,
and list the project itself first.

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

## herdr-add

`/repo-tools:herdr-add billing-api` adds to the current herdr session a workspace labelled
`billing-api`, with Claude Code in the top pane and a shell in the bottom pane, both at the root
of the checkout. `/repo-tools:herdr-add work notes ~/src/notes` does the same in the session
`work`, with the label `notes`. With two arguments, the first is a session only if one has that
name. The focus stays where it is unless you add `--focus`.

When the repository is already open, the same command opens its missing git worktrees under it, each
with a plain shell. Given one of those worktrees, it adds the workspace, agent and shell, under the
repository.

A name that is not a path is looked up in the `context.json` of the current project, then in the
`context.json` of the folders listed in `HERDR_ADD_CONTEXT_ROOTS` (a hub project that lists all
your checkouts), then as a folder of that name under `HERDR_ADD_SEARCH_ROOTS`. Settings, in
`~/.config/ai/repo-kit/repo-tools/herdr-add/config.json`:

```json
{
  "HERDR_ADD_AGENT": "claude",
  "HERDR_ADD_RATIO": 0.8,
  "HERDR_ADD_CONTEXT_ROOTS": ["~/src/hub"],
  "HERDR_ADD_SEARCH_ROOTS": ["~/src"]
}
```

`open-herdr` of `linked-repos` builds a whole session, one workspace per linked checkout;
`herdr-add` adds one workspace with its agent and shell.

Requirements: `herdr` and Python 3.10 or later, standard library only.

## worktree-cleanup

A worktree or a branch is deleted only when its branch is merged into the default branch, no
longer exists on the remote, and holds nothing else: no modified or untracked file, no stash,
no running process. Everything else is kept, with the reason.

A merge is recognised three ways: the branch is an ancestor of the default branch, every commit
is already there by content (rebase), or a merged request has the branch head as its head
(squash). The last one asks the forge's own CLI: `gh` when the host of `origin` contains
`github`, `glab` otherwise (see [GitLab access](#gitlab-access)). Without the CLI, a
squash-merged branch is kept.

`git wt-clean --report` shows the report and deletes nothing; `--yes` deletes without asking.

Requirements: `git` and Python 3.10 or later; `gh` or `glab` for squash merges.

## commit and commit-mr

`commit-mr` never pushes to the default branch: on it, it proposes a feature branch first. It
creates branches with `--no-track` and pushes with an explicit refspec
(`git push -u origin <branch>:refs/heads/<branch>`), because with `push.default=upstream` a
branch that tracks `origin/main` pushes to `main`. It never amends, never force pushes, never
skips hooks. The request is opened with `glab` or `gh` only, when the CLI is logged in and no
request is open for the branch; otherwise it prints the URL the push returned.

The confirmation of `commit-mr` offers to stop asking, in this repository or in all of them. The
choice is kept in `~/.config/ai/repo-kit/repo-tools/commit-mr/config.json`. It still asks, whatever
you chose, for a file or an unpushed commit that looks like a secret, a public repository (or one
whose visibility it cannot read), a repository declared `readonly` in `context.json`, and a file it
cannot link to the change. From a terminal, inside the repository:

```bash
python3 -I skills/commit-mr/scripts/commit_consent.py show
python3 -I skills/commit-mr/scripts/commit_consent.py revoke --scope repo   # or: all
```

Claude Code's own permissions still apply to each command.

The message rules are in `skills/commit/references/commit-message.md`. A repository's own
instructions win over them.

## claude-move

Claude Code keys its local state by absolute path. After a plain `mv`, `claude --resume` comes
up empty, auto-memory disappears and the trust prompt returns. `claude-move` moves the directory,
then:

- renames the state folders under `~/.claude/projects/`, for the project and for every
  subdirectory that has its own, and rewrites the old path inside (transcripts, tool results,
  auto-memory);
- remaps the per-project block of `~/.claude.json` (trust, allowed tools, MCP servers);
- rewrites `~/.claude/history.jsonl`, `settings.json`, `settings.local.json` and the plugin
  registries.

The destination follows `mv`: an existing directory means "move into it". Every rewritten file
is first copied to `~/.claude/backups/claude-move-<timestamp>/`. A path that only shares a
prefix with the source (`app2` beside `app`) is left alone. Files inside the project that name
the old path (`CLAUDE.md`, `.mcp.json`, `.claude/settings*.json`) are listed, not edited.

An agent can start it when you ask for a move in your own words. Either way it shows the dry run
first and moves nothing before your yes.

It refuses while a Claude session runs inside the source, the current one included: run it from
a session started elsewhere, or run the script from a terminal:

```bash
python3 skills/claude-move/scripts/claude_move.py <source> <dest>           # dry run
python3 skills/claude-move/scripts/claude_move.py <source> <dest> --apply
```

When the directory was already moved some other way, `--after-move` repoints the state without
touching the directory: `/repo-tools:claude-move {old path} {new path} --after-move`, or

```bash
python3 skills/claude-move/scripts/claude_move.py <old path> <new path> --after-move           # dry run
python3 skills/claude-move/scripts/claude_move.py <old path> <new path> --after-move --apply
```

The old path is given as it was then; it must no longer exist, and the new one must be the
project's directory. To move several projects, run the command once for each.

Requirements: Python 3.10 or later, standard library only.

## GitLab access

`glab` keeps one login per host, but a `GITLAB_TOKEN` exported in the shell wins over it, for
every host. With several GitLab instances, that sends the wrong token and returns a false 401.
`commit-mr` and `worktree-cleanup` therefore run `glab` through `glab_run.py`: it finds the
instance from `origin`, drops the GitLab variables of the shell, and hands `glab` the token of
that instance when you stored one.

The file is optional, mode 600, filled in your own editor, never in a chat:

```json
{
  "https://gitlab.example.com": {"token": "", "user_id": 0, "default": true},
  "https://gitlab.com": {"token": "", "user_id": 0, "default": false}
}
```

at `~/.config/ai/gitlab/default.json`. Without it, `glab` uses its own login for that host.
`python3 -I skills/commit-mr/scripts/gitlab_auth.py --repo .` checks the access and never prints
a token.

## Using a skill alone

Each skill folder is self-contained: `skills/<name>/` can be copied into `~/.claude/skills/`
or into another plugin, resolver included. It references its own files through
`${CLAUDE_SKILL_DIR}` only, and keeps reading the same settings files.
