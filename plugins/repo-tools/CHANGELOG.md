# Changelog

## 0.2.0

- New skill `worktree-cleanup`: deletes the git worktrees and local branches that are merged
  and gone from the remote, and says why each other one stays. Squash merges are found through
  the merged GitLab merge request (`glab`) or GitHub pull request (`gh`). `install` puts the
  same check on `PATH` as `git wt-clean`.

## 0.1.0

- First release: the `linked-repos` skill (`init`, `update`, `install`) and its five terminal
  commands, `open-editor`, `open-dir`, `open-repo`, `open-cd` and `open-herdr`.
