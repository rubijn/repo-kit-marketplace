# Handoff memo

What the `resume` and `whereami` skills expect of a memo. Any handoff skill can write one; give
it these rules, for example as a standing instruction of the repository.

- **Where:** inside the repository, at `.ai/handoff/YYYY-MM-DD-HHMM-<slug>.md`. Never in a
  temporary directory: a memo may be committed, and read by a teammate or from another branch.
- **Name:** `YYYY-MM-DD-HHMM` is the local date and time, so that sorting the names sorts the
  memos by age. `<slug>` is a short dash-case slug of what the next session will do.
- **Never overwrite** a memo: if the file exists, append `-2`, `-3`, and so on to the name.
- **Git header:** the memo starts with the current branch, the HEAD commit (short SHA and
  subject), and whether the working tree is clean or has uncommitted changes. Outside a git
  repository, it says so instead.
- **Body:** no fixed structure. What is done, what is left, the next step, who is expected to
  act, and the files, plans and decision records concerned, cited by path.
