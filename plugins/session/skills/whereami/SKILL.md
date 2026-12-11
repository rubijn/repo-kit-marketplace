---
name: whereami
description: Read-only summary of where the current project stands — a short table of the main steps, done / next / to do, with who does what (me or you) — built from the .ai/handoff/ memos, the ADR task lists, git state and open merge or pull requests, and the repo's context files. Use when the user asks where the project is, what is done, what is left, what comes next or who does what ("où on en est ?", "on en est où ?", "c'est quoi la suite ?", "status of this repo", "where are we?"), or returns to a project after a break. Not for picking up one handoff memo and checking it in detail (that is the resume skill).
argument-hint: "[focus]"
allowed-tools: ["Read", "Glob", "Grep", "Bash(ls:*)", "Bash(git rev-parse:*)", "Bash(git branch --show-current)", "Bash(git status:*)", "Bash(git log:*)", "Bash(git worktree list:*)", "Bash(git remote get-url:*)", "Bash(python3 -I ${CLAUDE_SKILL_DIR}/scripts/glab_run.py mr list:*)", "Bash(gh pr list:*)", "Bash(command -v glab)", "Bash(command -v gh)"]
---

Tell the user, in one screen, where the current project stands and what comes next. This is a
synthesis: you read, you never write. No commit, push, fetch, checkout, file edit or build.

`$ARGUMENTS`, if any, is a focus (a topic, an ADR number, a branch): give it priority in the
table, but still say what else is in flight.

## 1. Gather, in this order of priority

Work from the repository root (`git rev-parse --show-toplevel`; outside git, the working
directory, and say git state is unknown). Read only what you need: headings, task lists,
the last sections of a memo. The detailed rules are in `references/sources.md` — read it before
you start.

1. **Handoff memos** in `.ai/handoff/`, most recent first (by the `YYYY-MM-DD-HHMM-` name, not by
   mtime). The latest memo is the main source when there is one; older ones only for open items
   it does not close.
2. **ADRs** in `docs/adr/`: status, ticked / total tasks, and the "Decided and built" table of
   `AGENTS.md`.
3. **Git**: branch, upstream, ahead / behind, modified and untracked files, last commits,
   `git worktree list`, and the open merge or pull request of the branch when `glab` or `gh` is
   available. A missing or failing CLI is not an error: write "to check" for the request.
4. **Context files**: `AGENTS.md` / `AGENT.md`, `CLAUDE.md`, `README.md`, `PLAN.md`, other `.md`
   at the root and in `.ai/` (`work/`, `proposals/`, `README.md`). `CLAUDE.md` and `AGENTS.md`
   are often already loaded: do not re-read them then.

## 2. Cross-check

Every row of the table rests on evidence: a memo line, an ADR task, a commit, an MR. Where a memo
claims something git contradicts (branch, commit, "pushed", "merged", a file that is not there),
git wins: flag the contradiction in the table, do not copy the claim. When nothing tells you,
write "to check". Never guess who does a step: `me` only for work an agent can do in this
repo, `you` for what needs the user (a decision, a review, a merge, a run on their machine, an
access).

## 3. Report

Use the template in `references/report.md`, in the user's language: 2 to 4 fact bullets, the
table (8 rows at most, one `⏭️ next step`), the links if any, then one question that
proposes the next step. Nothing else: no preamble, no per-file summary, no source list beyond
the short citation in each row.

Then stop. Do not start the next step, even an obvious one, until the user says go.

## Never

- Write, move or delete anything — memos, ADRs, `AGENTS.md` table included, even if stale: say
  it is stale.
- Run a git command that changes state (`fetch`, `pull`, `switch`, `stash`, `commit`, `push`).
  Ahead / behind is relative to the last fetch: say so when it matters.
- Re-check one memo in depth: that is the `resume` skill. Point to it when the user wants to
  pick the work up from a memo.
