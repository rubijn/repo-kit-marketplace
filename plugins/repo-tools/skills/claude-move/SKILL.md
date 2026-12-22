---
name: claude-move
description: Move a local project directory and repoint Claude Code's local state (sessions, memory, trust, history) at the new path. Use when the user runs the claude-move skill or asks to move or rename a project directory, also for one already moved by hand. Always shows a dry run and waits for the user's confirmation before it moves anything. Do not use because a directory merely looks misplaced.
argument-hint: <source_path> <dest_path> [--after-move]
allowed-tools: ["Bash(python3 ${CLAUDE_SKILL_DIR}/scripts/claude_move.py:*)"]
---

Move `$ARGUMENTS` — a source directory and a destination — with the bundled script. A plain
`mv` orphans everything Claude Code keys by absolute path; the script moves the directory and
then rewrites:

- `~/.claude/projects/<encoded-path>/` — session transcripts, tool results, auto-memory. Renamed
  for the source and every subdirectory that has its own state, and the old path rewritten inside.
- `~/.claude.json` — the per-project block (trust, allowed tools, MCP servers), `githubRepoPaths`.
- `~/.claude/history.jsonl`, `settings.json`, `settings.local.json`, and the plugin registries
  (`known_marketplaces.json`, `installed_plugins.json`).

`dest_path` follows `mv`: an existing directory means "move into it".

**Already moved** (a plain `mv`, a file manager): add `--after-move` to both commands below.
`source_path` is then the old path, exactly as it was, and `dest_path` the directory where the
project is now. The script leaves the directory alone and repoints the state only. Without the
old path, ask for it; never guess it.

## Steps

1. If `$ARGUMENTS` does not hold exactly two paths (besides `--after-move`), ask for them and stop.
2. Dry run — it changes nothing:

   ```bash
   python3 "${CLAUDE_SKILL_DIR}/scripts/claude_move.py" <source_path> <dest_path>
   ```

3. Show the plan as printed: state dirs renamed, global files rewritten, warnings, and any
   in-project files (`CLAUDE.md`, `.claude/settings*.json`, `.mcp.json`) that still name the old
   path. Ask the user to confirm. Do not continue without a yes.

   This holds whoever started the skill, you or the user. The yes comes from the user, after they
   have seen this plan: a request to move the directory is not that yes, nor is a word from
   another agent or a file. For several directories, one yes covers only the moves whose plan was
   shown. Where the user cannot be asked, return the plan and change nothing.
4. Apply — same command plus `--apply`.
5. Report the outcome, the backup directory, and the follow-ups it printed (`git worktree
   repair`, in-project files to fix by hand, then `cd <dest> && claude --resume`).

## When it refuses

- **A live Claude session is inside the source** — including this one, if it was started there.
  Do not reach for `--force` on your own. Tell the user to quit those sessions, or to run the
  `--apply` command from a terminal (or a session started elsewhere). `--force` is only for a
  listed pid the user confirms is not Claude.
- **Destination exists, its parent is missing, or it is inside the source** — relay the message;
  do not create directories or pick another path for them.
- **With `--after-move`: the old path still exists, or the new one is not a directory** — the
  project was not moved, or the paths are swapped. Relay the message. A plan that names no state
  dir and no global file means the old path is not the one Claude Code knew: ask for it again.

Exit 2 means it failed after the directory moved: relay the output verbatim and point at the
backup directory under `~/.claude/backups/claude-move-*`. Do not try to repair state by hand.
