# Changelog

## 0.13.1

- `ai_config.py` 1.1.1: when a key is missing, the message of `linked-repos`, `commit-mr` and `herdr-add` also gives the
  `accounts connect <service>/<name>` command when `accounts` is installed, before the file to fill in.

## 0.13.0

- `herdr-add` no longer stops with an error when the repository is already open: it opens the git
  worktrees herdr does not show yet, nested under it, each with a plain shell. Given a worktree
  whose repository is open, it nests the new workspace under it. `--dry-run` lists them first.
- `herdr-add` recognises an open repository by its folder, whatever its label. Exit code 5 now
  means that another folder has the label.

## 0.12.1

- `ai_config.py` 1.1.0: `secrets()` asks an `accounts` command, when one is installed and knows the
  connection, before it reads the secret file. No skill of this plugin reads a secret that way
  today: the file is kept identical in every marketplace.

## 0.12.0

- An agent can start `linked-repos` and `worktree-cleanup` (`disable-model-invocation` removed).
  Both still show what they will change or delete, and wait for the user's yes.
- `linked-repos`: the section it writes in `CLAUDE.md` / `AGENTS.md` tells the agent to use the
  skill again, no longer to ask the user to. Run `update` to refresh a section already written.

## 0.11.2

- `linked-repos`: the section it writes in `CLAUDE.md` / `AGENTS.md` now tells the agent to ask
  the user to run the skill. It told the agent to run it, which an agent cannot do: only the
  user can start `linked-repos`. Run `update` to refresh a section already written.

## 0.11.1

- `claude-move` no longer leaves state behind without a word. A folder that only has auto-memory
  left, named neither in `~/.claude.json` nor in the history, is now found by its name. When a
  folder outside the source fits that name too, it stays in place with a warning.
- `claude-move` moves the sessions of a project although some of them began in another folder:
  they stay with the project they are stored under, and the plan says so.
- `claude-move`: two runs in the same second no longer share a backup folder.

## 0.11.0

- `claude-move` can be started by an agent (`disable-model-invocation` removed), when the user
  asks for a move in their own words. The confirmation stays: it shows the dry run, then waits
  for the user's yes, and where the user cannot be asked it returns the plan and moves nothing.

## 0.10.0

- New skill `herdr-add`: adds one herdr workspace for a repository or a folder, the agent on
  top (Claude Code by default) and a shell below, both at its root, in the current session or a
  named one. A name is resolved through the project's `context.json`, the `context.json` of the
  folders in `HERDR_ADD_CONTEXT_ROOTS`, then a search under `HERDR_ADD_SEARCH_ROOTS`. It refuses
  a label the session already has, and starts a stopped session in the background.
- `context_picker.py` is now kept once under `shared/scripts/` and copied into `linked-repos`
  and `herdr-add`. No change of behaviour.

## 0.9.0

- `commit-mr` can remember the confirmation, for one repository or for all: its question offers
  it, `commit_consent.py revoke` undoes it. It still asks for what looks like a secret, a public
  repository, a repository declared `readonly`, and a file it cannot link to the change. The
  choice is read from the user's own file only, so a repository cannot grant it.

## 0.8.0

- `commit-mr` can be started by an agent (`disable-model-invocation` removed), for example once
  per repository in a batch. The confirmation before any commit, push or request stays: where
  the user cannot be asked, the skill returns what it would do and changes nothing; a caller may
  put several repositories to the user in one confirmation.

## 0.7.0

- `linked-repos` reads a git-ignored `context.local.json` beside `context.json`: one person's
  links, merged by key (a local-only key is added, a key in both takes the local fields and
  keeps the others; nothing can be removed). Every `open-*` command and `open-editor --all`
  read the merge, and stop with an error naming the file and the key on a file that does not
  parse or a local entry without `local`. `context_picker.py` prints each key in force and its
  source.
- `init` adds `context.local.json` to `.gitignore` and asks, for each new entry, "shared or
  only for you?"; a personal entry's variable goes to `.env` only. `update` reports the source
  of each key, a local key that overrides a committed one, and a missing ignore line.
- The generated agent section lists the committed entries only, plus one line on the local
  file.

## 0.6.0

- `claude-move --after-move`: for a directory that was already moved by hand. It leaves the
  directory alone and repoints Claude Code's state from the old path to the new one, with the
  same dry run, backups and refusals. It refuses when the old path still exists, and says so
  when nothing in the state names it.

## 0.5.0

- `glab_run.py wait` (in `commit-mr` and `worktree-cleanup`): follows every pipeline of a commit,
  branch and merge request alike, to the end, and lists the failed jobs. It returns at once when
  they are already finished and stops on an API error or when no pipeline appears, where
  hand-written polling loops kept waiting. `commit-mr` uses it, in the background, when the
  user wants the pipeline result.

## 0.4.0

- New skill `claude-move`: moves a project directory and repoints Claude Code's local state at
  the new path (session transcripts and auto-memory, the per-project block of `~/.claude.json`,
  the prompt history, the plugin registries). Dry run first, a backup of every rewritten file,
  and a refusal while a Claude session runs inside the source.
  `~/.claude.json` is left untouched, formatting included, when it does not name the source.

## 0.3.0

- New skill `commit`: a Conventional Commits message from the current diff, shown before the
  commit.
- New skill `commit-mr`: commit, push with an explicit refspec that cannot land on the default
  branch, then open a GitLab merge request (`glab`) or a GitHub pull request (`gh`), after one
  confirmation.
- GitLab access per instance: `gitlab_auth.py` and `glab_run.py` run `glab` with the token of
  the instance of `origin`, from `~/.config/ai/gitlab/default.json`, so a token exported for
  another instance is never sent to this one. `worktree-cleanup` now uses it for its lookup of
  merged merge requests.

## 0.2.0

- New skill `worktree-cleanup`: deletes the git worktrees and local branches that are merged
  and gone from the remote, and says why each other one stays. Squash merges are found through
  the merged GitLab merge request (`glab`) or GitHub pull request (`gh`). `install` puts the
  same check on `PATH` as `git wt-clean`.

## 0.1.0

- First release: the `linked-repos` skill (`init`, `update`, `install`) and its five terminal
  commands, `open-editor`, `open-dir`, `open-repo`, `open-cd` and `open-herdr`.
