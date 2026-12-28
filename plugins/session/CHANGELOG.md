# Changelog

## 0.4.0

- An agent can start `resume` (`disable-model-invocation` removed), when the user asks to resume
  from a handoff.

## 0.3.0

- `ask-decisions` can now be started by the agent, not only by the user: it loses
  `disable-model-invocation`. An agent that is about to wait for an answer on one or more
  decisions starts it, and asks them one dialog each, in place of questions in prose at the end
  of a reply. The list is then the decisions the agent was about to ask. A single decision gets
  no recap table.

## 0.2.1

- `whereami`: its copy of `glab_run.py` gains `wait` (follow a pipeline to the end); the skill
  itself does not use it.

## 0.2.0

- New skill `resume`: picks a handoff memo in `.ai/handoff/`, checks it against the branch and
  the code, reports, then waits.
- New skill `whereami`: a read-only, one-screen summary of where the project stands, built from
  the handoff memos, the decision records, git and the open merge or pull request.
- `resume/references/handoff-memo.md`: the memo format both skills expect.

## 0.1.0

- First release: the `ask-decisions` skill.
