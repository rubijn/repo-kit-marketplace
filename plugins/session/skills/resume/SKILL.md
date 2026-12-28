---
name: resume
description: Resume work from a handoff memo saved in .ai/handoff/ — picks the memo, checks it against the branch and the code, reports, then waits. Use when the user asks to resume from a handoff, or runs the resume skill.
argument-hint: "[slug | path] [task]"
allowed-tools: ["Read", "Glob", "Grep", "Bash(ls:*)", "Bash(git rev-parse:*)", "Bash(git branch --show-current)", "Bash(git status:*)", "Bash(git log:*)", "Bash(git diff:*)"]
---

Re-orient in this repository from a handoff memo, check the memo against what is really here,
report, and stop. The memo format is in [references/handoff-memo.md](references/handoff-memo.md).
Memos live in `.ai/handoff/` at the repo root
(`git rev-parse --show-toplevel`; outside git, the working directory). They may be committed,
so a memo can come from a teammate or another branch.

## 1. Pick the memo

`$ARGUMENTS` may start with a memo selector, followed by an optional task.

- **First token is a path** to an existing file: use it.
- **First token matches file names** in `.ai/handoff/` (substring of the name): use the match;
  several matches, take the last by name.
- **Otherwise** the whole argument is a task, and the memo is the default: list
  `.ai/handoff/*.md` and take the **last by name**. Names start with `YYYY-MM-DD-HHMM-`, so
  that is the most recent. Never sort by mtime here: a clone, pull or checkout resets it.
  Files without that prefix predate the convention; use them only when no dated file exists,
  then by mtime (`ls -t`), and say so.
- A single token that matches nothing and is not a path: say no memo matches, list the
  available names, stop.
- **No `.ai/handoff/` or no memo:** say so, say that a handoff skill told to follow
  `references/handoff-memo.md` writes one, stop.

## 2. Check it

Read the whole memo, then compare it with the repo. Read only what you need to confirm a claim.

1. **Git header.** The memo starts with branch, HEAD and tree state. Compare with
   `git branch --show-current`, `git rev-parse --short HEAD` and `git status --short`.
   - Other branch: report it first; the memo may be a teammate's.
   - Same branch, HEAD moved: `git log --oneline <memo-sha>..HEAD` says what landed since.
   - Memo SHA unknown here (`git rev-parse --verify <sha>^{commit}` fails): say so; it may be
     unpushed or rewritten.
   - No header (older memo): say the git state could not be checked.
2. **Files.** For every file the memo cites, check it exists and that the state it describes
   (code present, TODO left, test added) is what the file shows. `git diff` for claims about
   uncommitted work.
3. **Artifacts.** Plans, ADRs, issues cited by path: check the path exists. Do not re-read
   their full content into the report.

`CLAUDE.md` and `AGENTS.md` are already loaded; do not re-read or summarise them.

## 3. Report, then stop

```markdown
## Resume Report

**Memo:** `.ai/handoff/<file>` — <one line on what it is about>
**Git:** <memo branch @ sha> → <current branch @ sha>, tree <clean|dirty> — <match | mismatch: …>

### Confirmed
- <claim> — `path:line`

### Discrepancies
- <claim vs reality> — `path:line`   (or "None")

### Proposed next task
<one or two sentences, and the files expected to change>
```

The proposed task is the memo's next step, unless `$ARGUMENTS` carried a task: that wins.

**Then stop and wait for the user.** Change no file, run no build or test, start nothing,
until they say go.

## Never

- Move, rename, edit or delete a memo — `.ai/handoff/` is read-only for this skill.
- Check out the memo's branch or reset to its SHA; report the mismatch and let the user decide.
- Trust the memo over the code: where they disagree, the code wins and the report says so.
