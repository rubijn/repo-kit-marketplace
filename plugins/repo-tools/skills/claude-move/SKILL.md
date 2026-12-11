---
name: claude-move
description: Move a local project directory and repoint Claude Code's local state (sessions, memory, trust, history) at the new path. Use when the user runs the claude-move skill with a source path and a destination path.
argument-hint: <source_path> <dest_path>
disable-model-invocation: true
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

## Steps

1. If `$ARGUMENTS` does not hold exactly two paths, ask for them and stop.
2. Dry run — it changes nothing:

   ```bash
   python3 "${CLAUDE_SKILL_DIR}/scripts/claude_move.py" <source_path> <dest_path>
   ```

3. Show the plan as printed: state dirs renamed, global files rewritten, warnings, and any
   in-project files (`CLAUDE.md`, `.claude/settings*.json`, `.mcp.json`) that still name the old
   path. Ask the user to confirm. Do not continue without a yes.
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

Exit 2 means it failed after the directory moved: relay the output verbatim and point at the
backup directory under `~/.claude/backups/claude-move-*`. Do not try to repair state by hand.
