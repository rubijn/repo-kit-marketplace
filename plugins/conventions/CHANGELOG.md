# Changelog

## 0.7.1

- `marketplace-init` and `marketplace-lint` carry `ai_config.py` 1.1.1: when a key is missing, the message also gives the
  `accounts connect <service>/<name>` command when `accounts` is installed.

## 0.7.0

- New skill `idea`: writes an idea down in `docs/ideas/` of the current repository, in the form
  `repo-layout` checks (IDEA-01 to IDEA-05), when the user runs it or says "note the idea".
- The template of an idea is now a shared file, copied into `repo-layout` and `idea`.

## 0.6.3

- `vendor.py` 1.1.1: the head of `VENDOR.md` no longer calls every component third-party, which was
  wrong for a marketplace that also vendors its own. It says they are maintained outside the
  repository, and that the Upstream column tells where each one comes from. The file changes at the
  next command that rewrites it. `marketplace-init --update-tools` updates the copy of a
  marketplace.

## 0.6.2

- `bump.py` 1.0.1: a plugin named like its marketplace, the owner or another plugin's author gets
  its own version raised in the catalog. Before, the first `version` after that name was changed:
  the marketplace's, or another plugin's. `marketplace-init --update-tools` updates the copy of a
  marketplace.

## 0.6.1

- `ai_config.py` 1.1.0: `secrets()` asks an `accounts` command, when one is installed and knows the
  connection, before it reads the secret file. No skill of this plugin reads a secret that way
  today: the file is kept identical in every marketplace.

## 0.6.0

- `repo-layout` knows two optional folders (ADR 0006): `docs/prd/`, product requirement documents
  (rules PRD-01 to PRD-04), and `docs/ideas/`, ideas nobody has decided yet (IDEA-01 to IDEA-07),
  both numbered like the ADRs. An open idea needs a revisit date or event, a promoted one says what
  it became; a passed date is reported as `info`. Nothing is reported when the folders are absent,
  and these rules never report an error.
- ENTRY-04 warns when `AGENTS.md` does not name one of these folders; AI-01 sends `.ai/prd/` and
  `.ai/ideas/` to `docs/`.
- New templates `prd.template.md` and `idea.template.md`; `fix` has a group for both folders.
- `marketplace-lint` (`check_marketplace.py` 2.2.0) reports the new rules with the other LAY findings.

## 0.5.0

- An agent can start `marketplace-lint` and `marketplace-init` (`disable-model-invocation` removed).
  `marketplace-init` still asks its questions and shows a dry run before it writes.

## 0.4.0

- `repo-layout` can be started by an agent (`disable-model-invocation` removed), for example
  once per repository in a batch. Its description limits this to a user request or a procedure
  the user started. `fix` still needs the user's approval of its plan: where the user cannot be
  asked, it returns the plan and changes no file.
- `vendor.py` 1.1.0: `slash_only: false` removes a `disable-model-invocation` set upstream, so a
  marketplace can let an agent start a vendored skill whose author made it slash-only. `true`,
  the default, is unchanged.

## 0.3.1

- `marketplace-lint` (`check_marketplace.py` 2.1.1) drops three false positives:
  - SKL-02 read the `>` of a `description: >-` block scalar as part of the description; the
    text of the block is read now, so a real `<` or `>` in it still fails;
  - CFG-04 took `~/.config/ai` without a trailing slash (`${AI_CONFIG_HOME:-$HOME/.config/ai}`)
    for a foreign configuration root;
  - CFG-04 accepts a former path when the line above it says so (`deprecated:`, `former`), as in
    a deprecation message printed over two lines.

## 0.3.0

- The generic repository tools `validate.py`, `bump.py`, `pack.py` and `vendor.py` ship in
  `references/tools/` of `marketplace-init` and `marketplace-lint`, with `releases.json` (the
  SHA-256 of every released version).
- `marketplace-init` writes `tools/validate.py` and `tools/bump.py` into a new marketplace
  (`--with pack,vendor` for the others), and its CI templates run `tools/validate.py`.
- `marketplace-init --update-tools [path]` refreshes them in an existing marketplace:
  `--with` adds a tool, `--replace-local` replaces a repository's own tool; a modified copy is
  never overwritten.
- `marketplace-lint`: rule TLS-01, a tool that is an older release, a local tool or absent
  (`validate.py`) warns, a modified copy fails. `check_marketplace.py` 2.1.0, `--tools DIR`.

## 0.2.1

- `marketplace-lint` knows the keys of `marketplace.config.json` read by the generic
  repository tools (`MARKETPLACE_RESOLVER_REFERENCE`, `MARKETPLACE_INVENTORY`,
  `MARKETPLACE_VENDOR_*`, `MARKETPLACE_LEAK_*`): MKT-08 no longer rejects them, and reports a
  misspelling. `references/marketplace-rules.md` lists them.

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
