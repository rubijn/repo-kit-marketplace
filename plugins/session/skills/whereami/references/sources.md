# Reading rules — whereami

What to read in each source, what to keep, and what to leave out. Keep the reads small: the
report is one screen, so most of what you read never reaches it.

## 1. Handoff memos — `.ai/handoff/`

- List `.ai/handoff/*.md`. Sort by name: `YYYY-MM-DD-HHMM-<slug>.md` sorts by date. Files
  without that prefix are older; use them only when no dated file exists, then by `ls -t`, and
  say so.
- Read the latest memo in full. From it keep: the git header (branch, HEAD, tree state), what it
  says is done, the open items and the next step it names, and who it expects to act.
- Read older memos only to find open items the latest one does not mention. One line each at
  most. A memo older than the last merge of its branch is history: skip it.
- A memo written on another branch than the current one: say so in the facts; it may be a
  teammate's, or the work moved.
- No memo: fine, ADRs and git carry the report.

## 2. ADRs — `docs/adr/`

- For each `NNNN-*.md`: the title (first line), the status line, and the `## Tasks` /
  `## Tâches` checklist: count `- [x]` and `- [ ]`.
- `Accepted` with unticked tasks = in progress. `Proposed` = decided by nobody yet: that is a
  `you` step (decide). All tasks ticked = done. `Superseded`, `Rejected`, `Deprecated`: leave
  out of the table.
- Compare with the "Decided and built" table of `AGENTS.md` (or `Décidé et construit`,
  `État d'avancement`). When the table and the ADR disagree, the ADR wins; mention the stale
  table in one fact bullet, do not fix it.
- Many ADRs: put in the table only the ones with open work, the one the branch is about, and
  the focus from `$ARGUMENTS`. Group the finished ones in one `✅ done` row only if it helps.

## 3. Git

Read-only commands only:

```bash
git branch --show-current
git status -sb                      # upstream, ahead / behind, modified, untracked
git rev-parse --abbrev-ref --symbolic-full-name @{u}   # upstream, fails when none
git log --oneline -8
git log -1 --format='%h %s (%cr, %an)'
git worktree list
git remote get-url origin
```

- **Upstream**: a feature branch whose upstream is `origin/main` (or the default branch) is a
  trap: a plain `git push` would go to main. Flag it in the facts, with ⚠️.
- **No upstream**: the branch was never pushed. Say so.
- **Ahead / behind** is relative to the last fetch; you do not fetch. Say "since the last
  fetch" when the number drives a step.
- **Left aside**: modified or untracked files that no step of the table explains. Name up to
  three, then "+N".
- **Worktrees**: other worktrees are other work in flight. Mention them in one fact or one row
  only when they relate to the project's steps; cleaning up stale ones is not this skill's job.

### Merge or pull request, and pipeline

The host of `git remote get-url origin` decides: one containing `github` is GitHub, any other
GitLab.

- **GitLab:** `python3 -I ${CLAUDE_SKILL_DIR}/scripts/glab_run.py mr list --source-branch <branch>`.
  It runs `glab` against the instance of `origin`, with the token stored for that instance
  when there is one, and without the GitLab variables of the shell.
- **GitHub:** `gh pr list --head <branch> --state open --json number,title,isDraft,url`.

The CLI missing (`command -v glab`, `command -v gh`), a non-zero exit, or no remote: the request
state is "to check", not an error. Keep the number (`!51`, `#12`), title, state (draft, open)
and its web URL. Pipeline state only when the list output shows it; do not run more commands to
get it.

## 4. Context files

- `AGENTS.md` / `AGENT.md`, `CLAUDE.md`: often already in context — use what is loaded.
  From them keep: what the project is (one phrase, for yourself), the "Decided and built" table,
  any "next" or "open" section.
- `PLAN.md`, `README.md`, `ROADMAP.md`, `TODO.md` at the root: headings first; read a section
  only if it names phases, milestones or open items.
- `.ai/README.md`, `.ai/work/`, `.ai/proposals/`: titles and open checklists. `.ai/prompts/` is
  history: read the newest prompt only if nothing else says what is being built now.
- Linked repositories (`context.json`): mention a step in another repo
  only when a memo or ADR names it; do not open the other repo.

## 5. Building the table

- One row per main step, in the order the work goes: done steps first, then the next step, then
  what follows. 8 rows at most: merge small steps, drop old done ones.
- Exactly one row is `⏭️ next step, <who>`: the first step not done whose prerequisites
  are done. If two could go first, pick the one that unblocks the other person.
- Every row names its evidence in the Step cell or after the state, short: `ADR 0007 8/10`,
  `MR !51`, `memo 12-08`, `a86d3e4`. No evidence: "to check".
- A memo claim git contradicts goes in the row as `⚠️ memo says X, git says Y`.
