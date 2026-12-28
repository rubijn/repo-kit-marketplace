# session

Skills for picking a working session up where it stopped, and for the decisions it leaves open.

```bash
/plugin install session --marketplace rubijn/repo-kit-marketplace
```

| Skill | Does |
| --- | --- |
| `/session:whereami [focus]` | read-only summary of where the project stands, in one screen: a few facts, then a table of the main steps, done / next / to do, with who does what (the agent or you) and the evidence for each row |
| `/session:resume [memo] [task]` | picks a handoff memo, checks it against the branch and the code, reports what is confirmed and what is not, proposes the next task, then waits |
| `/session:ask-decisions [path] [section]` | walks a list of pending decisions, one question dialog per decision, each with its context, a recommended answer and the alternatives; then recaps, and writes the answers back into the file the list came from if you agree |

`whereami` also starts on its own when you ask where the project is ("where are we?", "what is
left?"). `ask-decisions` also starts on its own when the agent is about to wait for your answer
on one or more decisions, in place of questions in prose at the end of a reply. `resume`
starts when you ask to pick up from a handoff. `whereami` and `resume` never write: no commit, no fetch, no checkout, no file edit.

## What they read

| Source | Where | Used by |
| --- | --- | --- |
| Handoff memos | `.ai/handoff/YYYY-MM-DD-HHMM-<slug>.md` | `whereami`, `resume` |
| Decision records | `docs/adr/NNNN-<slug>.md`, with a status line and a `Tasks` checklist | `whereami` |
| Git | branch, upstream, ahead / behind, worktrees, last commits | `whereami`, `resume` |
| Merge or pull request of the branch | `glab` (GitLab) or `gh` (GitHub), when logged in | `whereami` |
| Context files | `AGENTS.md`, `CLAUDE.md`, `README.md`, `PLAN.md`, `.ai/` | `whereami` |

Every source is optional: a repository with no memo and no decision record still gets a report
from git. Where a memo and git disagree, git wins and the report says so.

## Handoff memos

These skills read memos; they do not write them. Any handoff skill does, once told to follow
[`skills/resume/references/handoff-memo.md`](skills/resume/references/handoff-memo.md): the memo
goes inside the repository, its name starts with the date and time, and it opens with the
branch, the HEAD commit and the state of the tree. For example the `handoff` skill of
[mattpocock/skills](https://github.com/mattpocock/skills) (MIT), which is not part of this
plugin and saves to a temporary directory unless told otherwise.

## ask-decisions

It does not discover decisions: it takes the list from the previous reply, from a section of
a file (`§13`, or a heading), or, when the agent starts it, from the decisions the agent was
about to ask. For a plan that is still vague, run an interview skill first, for
example `grill-me` from the same repository. Without the question dialog (Codex, a headless
run), it asks one question per message in plain text.

`skills/ask-decisions/references/question-format.md` is the format of a question. Another skill
that asks through the same dialog can reuse it.

## GitLab access

`whereami` runs `glab` through `glab_run.py`, which uses the token stored for the GitLab
instance of `origin` in `~/.config/ai/gitlab/default.json` when there is one, and `glab`'s own
login otherwise. The file is optional; its form is described in the `repo-tools` plugin.
