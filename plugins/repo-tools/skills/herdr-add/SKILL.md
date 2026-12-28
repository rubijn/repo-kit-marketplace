---
name: herdr-add
description: Add one herdr workspace for a repository or a folder, with a coding agent in the top pane and a shell in the bottom pane, both at its root. Use when the user runs the herdr-add skill, or asks to add, open or set up a herdr workspace for a repository, a project or a folder, in the current herdr session or a named one. When the repository is already open, it opens the git worktrees herdr does not show yet, nested under it. Use it too when the user asks to show or open the worktrees of a repository in herdr. Not for splitting the current pane, starting an agent next to this one, or opening one workspace per linked repository (that is open-herdr of the linked-repos skill).
argument-hint: "[session] [label] {path|name} [--focus]"
allowed-tools: ["Bash(python3 -I ${CLAUDE_SKILL_DIR}/scripts/herdr_add.py:*)"]
---

# herdr-add

Creates one [herdr](https://herdr.dev) workspace: the agent (Claude Code by default) on top,
about 80 % of the height, and a shell below, both with their working directory at the root of
the target folder. The bundled script does the work, so the result is the same every time.

When the repository is already open in the session, no second workspace is made:

| Target | Result |
| --- | --- |
| its main checkout | each worktree herdr does not show yet is opened, nested under it, with a plain shell and no agent |
| one of its worktrees, not shown yet | the workspace, agent and shell, is nested under the repository |
| one of its worktrees, already shown | nothing; the script gives its workspace |

A worktree whose folder is gone, or that an agent made for itself under `.claude/worktrees/`, is
left out. A new explicit label still adds a separate workspace for a main checkout.

## Arguments

| Call | Session | Label | Folder |
| --- | --- | --- | --- |
| `billing-api` | the current one | `billing-api` | resolved from the name |
| `~/src/notes` | the current one | `notes` | the path |
| `work ~/src/notes` | `work`, an existing session | `notes` | the path |
| `notes-ws ~/src/notes` | the current one (no session is called `notes-ws`) | `notes-ws` | the path |
| `work notes-ws ~/src/notes` | `work` | `notes-ws` | the path |

With two arguments, the first is a session only when a herdr session of that name exists;
otherwise it is the label. A target holding a `/`, or starting with `~` or `.`, is a path. Any
other target is a name, looked up in this order:

1. the `context.json` of the current project (nearest one upwards, merged with
   `context.local.json`, paths from `.env`), by key, `name` or folder name;
2. the `context.json` of each folder listed in `HERDR_ADD_CONTEXT_ROOTS`, for a hub project
   that lists every repository of the machine;
3. a folder of that name under `HERDR_ADD_SEARCH_ROOTS` (default `~/Projects`), five levels
   down at most.

When the conversation already gave the folder of a name (a repository and its clone), pass the
path: it saves the search and cannot pick a wrong match.

## Steps

1. Run the script with the user's arguments as they are, each one quoted:

   ```bash
   python3 -I ${CLAUDE_SKILL_DIR}/scripts/herdr_add.py <args...>
   ```

   Add `--focus` only when the user asked to switch to the new workspace: by default the focus
   stays here, so the conversation stays in view. `--dry-run` prints what would be created and
   changes nothing, which helps when the arguments are ambiguous, or when the repository may have
   many old worktrees.
2. Read the JSON it prints and report in one or two lines: session, label, folder, and the agent
   on top. `agent_status`:
   - `ready`: done;
   - `blocked`: the agent waits for a confirmation in the new workspace, usually the
     folder-trust question; say so;
   - `failed: …`: the workspace and both panes exist; the agent can be started by hand in the
     top pane.
   `already_open: true`: the project was open; name the worktrees of `worktrees_opened`, or say
   that none was missing, and give the error of each one in `worktrees_failed`. `nested_under`:
   the new workspace sits under its repository.
   `session_started: true` means the session was stopped and now runs in the background: give
   `herdr session attach <session>` to see it.
3. On an error (JSON on stderr), explain it and stop:

   | Exit | Meaning | Tell the user |
   | --- | --- | --- |
   | 2 | wrong arguments | the table above |
   | 3 | folder not found, or the name matches several (`candidates`) | the candidates; ask for the path |
   | 4 | outside herdr without a session, or no session of that name | `herdr session list`; this skill does not create a session |
   | 5 | another folder of the session already has that label (`workspace_id`) | another label, or `herdr workspace focus <id>` |
   | 6 | herdr refused a command | its message, as it is |
   | 1 | a settings file does not parse | the file and the error |

Never close or rename a workspace this skill did not just create.

## Settings

User file: `~/.config/ai/repo-kit/repo-tools/herdr-add/config.json` (levels and precedence in
[references/config.md](references/config.md)).

| Key | Default | Meaning |
| --- | --- | --- |
| `HERDR_ADD_AGENT` | `"claude"` | the agent kind started on top, one of `herdr agent start --kind` |
| `HERDR_ADD_RATIO` | `0.8` | the share of the height kept by the top pane |
| `HERDR_ADD_CONTEXT_ROOTS` | `[]` | folders whose `context.json` also resolves names |
| `HERDR_ADD_SEARCH_ROOTS` | `["~/Projects"]` | folders searched for a name, last |
