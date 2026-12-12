# Changelog

## 0.2.0

- New skill `marketplace-lint`: read-only check of a plugin marketplace (catalog, skills, README
  inventory, CI, repository layout, configuration), with rule IDs and reasons in
  `references/marketplace-rules.md`.
- New skill `marketplace-init`: scaffolds a marketplace that passes those rules, with a hello
  plugin and CI for GitLab or GitHub.
- A marketplace states its own choices in `marketplace.config.json`: `MARKETPLACE_LICENSE`,
  `MARKETPLACE_CATEGORIES`, `MARKETPLACE_FORMER_RESOLVERS`.
- `check_layout.py` of `repo-layout` is now a shared file, copied into the three skills: its
  content does not change.

## 0.1.0

- First release: the `repo-layout` skill (`check`, `fix`, `init`), its rules and templates.
