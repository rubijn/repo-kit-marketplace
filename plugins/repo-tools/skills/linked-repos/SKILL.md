---
name: linked-repos
description: Set up or reconcile the linked repositories a project declares in context.json, context.local.json and .env. Use when the user asks to link a repository to this one or to change such a link, or runs the linked-repos skill with init, update or install (the global open-editor, open-dir, open-repo, open-cd and open-herdr commands, and the editor open-editor uses).
argument-hint: init|update|install [editor]
allowed-tools: ["Read", "Write", "Edit", "Glob", "Grep", "AskUserQuestion", "Bash(git -C:*)", "Bash(git clone:*)", "Bash(cp .env.example .env)", "Bash(ls:*)", "Bash(ln -sfn:*)", "Bash(mkdir -p ~/.local/share/linked-repos)", "Bash(chmod +x:*)", "Bash(command -v:*)", "Bash(python3 -I ${CLAUDE_SKILL_DIR}/scripts/linked_config.py:*)", "Bash(python3 -I ${CLAUDE_SKILL_DIR}/scripts/context_picker.py:*)", "Bash(python3 -I ${CLAUDE_SKILL_DIR}/scripts/ai_config.py set repo-kit repo-tools linked-repos:*)"]
---

Manage the repositories the current project links to, so an agent started here can resolve
"look in project <name>" to a path. Four files, all at the project root:

- `context.json` — committed; declares the linked repos the whole team needs.
- `context.local.json` — git-ignored, optional; adds one person's own entries, or overrides
  fields of committed ones. The entries in force are both files merged by key
  (`references/schema.md` § `context.local.json`).
- `.env` — git-ignored; holds the real local paths, of both files' entries.
- `.env.example` — committed; lists every variable of `context.json`, never a
  machine-specific absolute path, never a variable of a local entry.

The project root is the nearest directory holding a `context.json`; a `context.local.json`
alone does not make one. `python3 -I ${CLAUDE_SKILL_DIR}/scripts/context_picker.py` prints
each key in force and the file it comes from, and stops on a file that does not parse or a
local entry without `local`.

Read `references/schema.md` before touching any of them, and `references/agent-section.md`
before writing `CLAUDE.md` / `AGENTS.md`.

`$ARGUMENTS` is `init`, `update` or `install`, the last optionally followed by an editor
command (`install code`). Anything else: ask which one, and stop.

**Every write is previewed first.** Before cloning, or creating or editing any file, show the
exact change (file, lines added or replaced, clone URL and target) and wait for a yes. Batch
the previews of one step into a single confirmation.

## init

1. **No `context.json`** — ask whether to add linked projects. If no, skip to step 4.
   For each project, ask its key, then local or git:
   - **Local** — ask for the path. Verify with `git -C <path> rev-parse --show-toplevel`; refuse
     anything that is not a git repo. Read `url` (`git -C <path> remote get-url origin`) and
     `branch` (`git -C <path> branch --show-current`) from it.
   - **Git** — ask for the URL. Ask once, for all git projects, for the clone subfolder:
     `.ai/resources/repositories/` (default), `.context/repos/`, `.deps/`. Clone with
     `git clone [--branch <branch>] <url> <subfolder>/<key>`, then read `branch` back from it.
   - Ask `readonly` (default yes).
   - Ask "shared with the team, or only for you?" (default shared).

   Then write `<KEY>_PATH` to `.env`, and `${<KEY>_PATH}` to `context.json` and the variable to
   `.env.example` for a shared entry, or to `context.local.json` only for a personal one (its
   variable never goes to `.env.example`). For git projects add `<subfolder>/*` to `.gitignore`.
2. **`context.json` exists, no `.env`** — `cp .env.example .env`. If `.env.example` is missing
   too, say so and point to `update`. Then run step 3 and list what is still to fill.
3. **Both exist** — check every entry in force (`context.json` merged with
   `context.local.json`): variable defined in `.env`, directory exists, directory
   is a git repo. Report one line per entry: `OK`, `missing variable`, `missing directory`, or
   `not a git repo`. Fix nothing here.
4. **Always** — run [Inherited links](#inherited-links), ensure `.env` and `context.local.json`
   are in `.gitignore` (block in `references/schema.md` § `.gitignore`), and write or refresh
   the agent section.

## update

Read the four files, `.gitignore`, and each resolvable repo; run
`python3 -I ${CLAUDE_SKILL_DIR}/scripts/context_picker.py` for the entries in force and their
source (an error there is reported first, and nothing else is proposed until it is fixed). Then
collect:

- the source of each key, and each local key that overrides a committed one (one line each,
  reported, never changed)
- `context.local.json` missing from `.gitignore`: propose the line, even when the file does not
  exist yet
- entries with no variable in `.env`, committed entries with no variable in `.env.example`,
  variables with no entry, and a local entry's variable found in `.env.example` (propose to
  remove it from there)
- `url` / `branch` drift against `git -C <path> remote get-url origin` / `branch --show-current`
- directories under the clone subfolder (`ls`) not declared in either file
- an agent section missing or out of date with the declared keys or with the template
  (see `references/agent-section.md`)

Present every proposed change as one numbered list. Write nothing until the user confirms;
apply only the items they accept. A drifted `branch` is reported, never fixed by checkout.
Then run [Inherited links](#inherited-links); the agent section is refreshed after it, so it
lists what was added.

## Inherited links

Run by `init` (step 4) and `update`. A linked repo may declare its own links: offer them here.

1. For each entry in force with status `OK`, read `<path>/context.json` if present. No linked repo has
   one: say nothing and stop.
2. Build the candidates as in `references/schema.md` § Inherited links: entries not already
   declared here (in either file) and not this project itself, each with the repo it comes from. Same key, other
   repo: a conflict, reported, never offered.
3. Ask with `AskUserQuestion`, `multiSelect: true`, one question per source repo (four options
   at most each; more, split into several questions): label the key, description the `url`,
   `branch` and where the checkout would come from. Nothing selected: stop.
4. For each selected entry, take `url`, `branch`, `name` from the source; ask `readonly`
   (default yes, whatever the source says) and shared or only for you (default shared). Its path: the source's checkout when it resolves to
   a git repo with the same origin, else a clone into the subfolder as in `init` step 1.
   Then write it exactly like an `init` entry — `context.json` or `context.local.json`, `.env`,
   `.env.example` for a shared entry, `.gitignore` — in the same batched preview.

One level only: the candidates' own `context.json` files are not read.

## install

Installs five terminal commands on the user's `PATH`. All work from anywhere inside any project
set up by this skill: they find the nearest `context.json` upwards, merge it with the
`context.local.json` beside it, resolve `local` exactly as above, and list the project itself
first. A file that does not parse, or a local entry without `local`, stops them with an error
naming the file and the key. Shared code: `scripts/context_picker.py`.

- `open-editor` — opens the local checkout in the editor set in
  `~/.config/ai/repo-kit/repo-tools/linked-repos/config.json` (`{"LINKED_REPOS_EDITOR": "cursor"}`,
  the default when the key is absent; the other levels a setting can come from are in
  `references/config.md`). `--editor <cmd>` overrides it for one run. Any command works, arguments included:
  a string split like a shell would (`"zed -n"`, `"code -n"`) or a list (`["zed", "-n"]`).
  No `context.json` upwards: opens the current directory (`.`) directly, no menu.
  `-w`/`--worktrees` opens the repo and all its git worktrees in one window (`-a`/`--add`:
  into the open one). Presets for Zed and Sublime (`-n`/`-a`) and the VS Code family (a
  `.code-workspace` file in `~/.local/state/ai/repo-kit/repo-tools/linked-repos/workspaces/`, rewritten each run); any other
  editor needs `"LINKED_REPOS_WORKTREES": {"new": [...], "add": [...]}` in the same file, else only the
  main checkout opens. Detail: `scripts/editor_worktrees.py`.
  `-A`/`--all` opens the project and every existing checkout of the merged entries in one
  window, worktrees left out, with the same presets (`-a` adds to the open window, the
  VS Code family gets its own `<project>-linked-*.code-workspace`). Missing checkouts are
  skipped with a warning; no `context.json`: the current directory.
- `open-dir` — opens the local checkout in the file manager: Finder (`open`) on macOS,
  Explorer on Windows, `xdg-open` (else `gio open`) on Linux. Same fallback as `open-editor`.
- `open-repo` — opens the repo's GitLab or GitHub page in the browser, on the checkout's current
  branch (commit if detached). A host containing `github` is GitHub, any other GitLab; `LINKED_REPOS_FORGES`
  in the same file overrides that per host (`{"LINKED_REPOS_FORGES": {"git.example.com": "github"}}`). No checkout: falls back to `url` and `branch` from `context.json`.
  `--default` opens the project home, `--remote NAME` reads another remote. No `context.json`
  upwards: opens the current git repo directly, no menu.

- `open-cd` — moves the shell to the local checkout. A program cannot change its parent
  shell's directory, so the `cd` is the shell function `open-cd` in `scripts/open-cd.sh`
  (bash and zsh), which runs the script with `--output FILE` and `cd`s to what it wrote.
  Without the function the script opens a sub-shell there instead. No `context.json`
  upwards: the root of the current git repo (the current directory outside git), no menu.
- `open-herdr [session]` — starts the herdr session (default name: the project folder) in
  the background if needed, creates one workspace per existing checkout (the project
  first), labelled with its folder name, then attaches. On a running session it adds only
  the labels that are missing. Inside herdr it prints the attach command instead.
  `--list` shows the plan, `--no-attach` skips the attach. Takes no `<key|name>`.

Common options: `<key|name>` opens directly, `--list` prints what each entry opens,
`--root DIR` picks the project explicitly.

1. **Editor.** Run `python3 -I ${CLAUDE_SKILL_DIR}/scripts/linked_config.py show`. The editor is the one given after
   `install`; else `LINKED_REPOS_EDITOR` when its `source` is not `default`; else ask, default
   `cursor`. Check the command's first word with `command -v`; not found, say so (Cursor:
   Command Palette → Install 'cursor' command) and ask whether to keep it anyway. Only when the
   editor differs from the resolved value, write it with
   `python3 -I ${CLAUDE_SKILL_DIR}/scripts/ai_config.py set repo-kit repo-tools linked-repos --key LINKED_REPOS_EDITOR --value "<editor>"`:
   it creates the `file` printed above (mode 600) and keeps its other keys. Never hand-edit
   that file.
2. `chmod +x ${CLAUDE_SKILL_DIR}/scripts/open-*.py`
3. Preview, then for each `<cmd>` in `open-editor`, `open-dir`, `open-repo`, `open-cd`,
   `open-herdr`: `ln -sfn ${CLAUDE_SKILL_DIR}/scripts/<cmd>.py ~/.local/bin/<cmd>`.
   If `~/.local/bin/<cmd>` already exists and is not a symlink, show it and ask first.
   Then `mkdir -p ~/.local/share/linked-repos` and
   `ln -sfn ${CLAUDE_SKILL_DIR}/scripts/open-cd.sh ~/.local/share/linked-repos/open-cd.sh`.
   Grep the user's shell rc (`~/.zshrc`, `~/.bashrc`) for `open-cd.sh`: absent, put
   `source ~/.local/share/linked-repos/open-cd.sh` in the same preview, appended to the rc of
   `$SHELL` (`~/.zshrc` for zsh, `~/.bashrc` for bash; any other shell: give the line, add
   nothing). Present already: leave the rc alone. After adding it, say to run
   `source <rc>` or open a new terminal.
   `open-herdr` needs `herdr` (`command -v herdr`): absent, say so and install it anyway.
4. `command -v open-editor open-dir open-repo open-cd open-herdr` — if empty, `~/.local/bin` is not on `PATH`; say so,
   and do not edit the rc for it: the `open-cd.sh` line of step 3 is the only rc change.

Keep them as symlinks, never copies: each script imports its helpers from the directory it
really lives in. When the skill is installed from a plugin, the links point into the plugin
cache, whose path changes with the plugin version: re-run `install` after updating the plugin.

## Report

End with the per-entry status table from init step 3 and the files written.

## Never

- Write inside a linked repo, check out, pull, or fetch — only `git clone` into the subfolder.
- Print `.env` values that look like secrets; this skill only reads `*_PATH` variables.
- Commit `context.local.json`, or copy a local entry or its variable into `context.json` or
  `.env.example` without the user asking.
- Follow a linked repo's own `context.json`: it is only read to offer its entries
  ([Inherited links](#inherited-links)), one level deep, never resolved beyond that.
- Read a linked repo's `.env` for anything but the one `*_PATH` variable an offered entry names.
