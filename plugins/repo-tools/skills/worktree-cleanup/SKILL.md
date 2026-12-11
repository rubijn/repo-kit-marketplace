---
name: worktree-cleanup
description: Clean up the git worktrees and local branches of the current repository — fetches origin with prune, deletes the worktrees and branches that are merged into the default branch and gone from origin, and for every other one says why it stays (branch still on origin with its ahead/behind status, commits only in this clone, modified or untracked files, stash, a process running in it). Detects squash merges through the merged GitLab MR (glab) or GitHub PR (gh). Use when the user runs the worktree-cleanup skill, or asks to clean up, prune or remove merged worktrees or branches. `install` puts the same check on PATH as `git wt-clean`.
argument-hint: "[install] [--include-ignored]"
disable-model-invocation: true
allowed-tools: ["AskUserQuestion", "Bash(python3 -I ${CLAUDE_SKILL_DIR}/scripts/worktree_cleanup.py:*)", "Bash(git rev-parse:*)", "Bash(git worktree list:*)", "Bash(chmod +x:*)", "Bash(ln -sfn:*)", "Bash(ls:*)", "Bash(command -v:*)"]
---

<role>
You clean up a repository's worktrees and branches without ever losing work: the script decides,
you show its report, the user confirms once.
</role>

<instructions>
`$ARGUMENTS` starting with `install`: go to **Install**. Anything else is passed to the script.

`S="python3 -I ${CLAUDE_SKILL_DIR}/scripts/worktree_cleanup.py"`. Run it from the repository the
user is in. It finds the main checkout itself; it never lists or touches it.

1. **Report.** `$S --report` (add `--include-ignored` if the user passed it). It fetches origin
   with `--prune`, then prints three groups:
   - **To delete**: merged into `origin/<default>` and gone from origin, nothing left in it.
   - **Kept: would lose work (warning)**: each with its reason and the commits or files at stake.
   - **Kept: still in use**: branch still on origin (ahead/behind), new branch, detached.
2. **Explain.** Show the report in the user's language. For each warning, say in one line what
   would be lost and what to do instead (push the commits, commit or stash the files, open an MR or a PR,
   `git worktree unlock`, close the pane running in it). Never offer to force a warning.
3. **One confirmation.** Nothing in *To delete*: stop. Otherwise AskUserQuestion: delete the listed
   worktrees and branches / cancel. Worktrees kept only for ignored files (`.env`, renders) are
   deleted only if the user passed `--include-ignored` or picks that option now.
4. **Delete.** `$S --yes` (plus `--include-ignored` if confirmed). It re-checks everything before
   deleting, so an item that changed since the report is kept.
5. **Report.** What was removed (worktree paths, branches with their last commit), what stays.

## Install

`git-wt-clean` on `PATH` lets `git wt-clean` run the same check from any terminal (a herdr pane),
asking `[y/N]` itself.

1. `chmod +x ${CLAUDE_SKILL_DIR}/scripts/worktree_cleanup.py`
2. If `~/.local/bin/git-wt-clean` exists and is not a symlink, show it and ask first. Then
   `ln -sfn ${CLAUDE_SKILL_DIR}/scripts/worktree_cleanup.py ~/.local/bin/git-wt-clean`.
3. `command -v git-wt-clean`: empty means `~/.local/bin` is not on `PATH`; say so, edit no rc file.

When the skill is installed from a plugin, the link points into the plugin cache, whose path
changes with the version: re-run `install` after updating the plugin.
</instructions>

<constraints>
- Delete only through the script, never with `git worktree remove`, `git branch -D` or `rm`.
- Never touch the main checkout, the default branch, or a branch that still exists on origin.
- Never push, never delete a remote branch, never merge or rebase to make something deletable.
</constraints>
