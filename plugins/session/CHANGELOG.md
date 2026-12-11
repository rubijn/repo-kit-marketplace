# Changelog

## 0.2.0

- New skill `resume`: picks a handoff memo in `.ai/handoff/`, checks it against the branch and
  the code, reports, then waits.
- New skill `whereami`: a read-only, one-screen summary of where the project stands, built from
  the handoff memos, the decision records, git and the open merge or pull request.
- `resume/references/handoff-memo.md`: the memo format both skills expect.

## 0.1.0

- First release: the `ask-decisions` skill.
