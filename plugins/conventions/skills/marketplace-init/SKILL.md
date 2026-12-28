---
name: marketplace-init
description: Scaffold a new Claude Code / Codex plugin marketplace that follows a set of marketplace rules from the first commit — catalog, one hello plugin with shipped config defaults and the ai_config.py resolver, the generic repository tools (validate.py, bump.py, optionally pack.py and vendor.py), AGENTS.md and CLAUDE.md, docs/adr/, .ai/, CI for GitLab or GitHub — then prove it with the same check the marketplace-lint skill runs; or refresh those tools in an existing marketplace. Use when the user asks for a new plugin marketplace or to refresh those tools, or runs the marketplace-init skill with {name} [path] or --update-tools [path].
argument-hint: "{name} [path] | --update-tools [path]"
allowed-tools: ["Read", "AskUserQuestion", "Bash(python3 -I ${CLAUDE_SKILL_DIR}/scripts/init_marketplace.py:*)", "Bash(python3 -I ${CLAUDE_SKILL_DIR}/scripts/check_marketplace.py:*)", "Bash(python3 -I tools/validate.py:*)", "Bash(git rev-parse:*)", "Bash(git init:*)", "Bash(git add -A:*)", "Bash(git status:*)", "Bash(claude plugin validate:*)"]
---

Create a marketplace that passes the marketplace rules before anyone adds a plugin to it. The
rules it satisfies are in [`references/marketplace-rules.md`](references/marketplace-rules.md).

`$ARGUMENTS` is `{name} [path]`. `name` is the catalog name, a lowercase slug such as
`ops-marketplace`; it becomes the folder under `~/.config/ai/` and can never change once
published. `path` defaults to `./{name}`. Answer in the user's language; the files are written
in English.

`S=${CLAUDE_SKILL_DIR}/scripts`

1. **Ask once**, with one `AskUserQuestion` (free text through "Other" where needed): the owner's
   name and e-mail (main contact), the purpose in one or two sentences, the repository URL
   (`https://<host>/<group>/{name}`, GitLab or GitHub), the license of the plugins (an SPDX id
   such as `MIT`, or a `LicenseRef-…` for internal code), and the hello plugin name (recommend
   `<name without -marketplace>-hello`, and say it is permanent once published). Ask for a
   closed list of categories only if the user wants one: without it the marketplace sets none.
2. **Dry run**: `python3 -I $S/init_marketplace.py <path> --name … --owner-name … --owner-email …
   --purpose … --repo-url … --license … --hello … --dry-run` (plus `--categories a,b,c` and
   `--category <one of them>` when a list was given; `--with pack` and/or `--with vendor` when
   the user wants those tools — `validate.py` and `bump.py` are always written). The CI file
   follows the host of the URL:
   GitHub Actions for a host containing `github`, GitLab CI otherwise; `--forge` overrides it.
   Exit 1: show the refusal (non-empty folder, bad slug, e-mail, URL or license) and ask again
   for that value only. Show the file list.
3. **Write**: the same command without `--dry-run`. It writes only into an absent or empty
   folder and never overwrites a file.
4. `git init` when `<path>` is not a repository yet (`git status` fails), then `git add -A` in
   `<path>`: staged files count as tracked, which the layout rules require of every `.md` under
   `.ai/`. Do not add a remote, commit or push.
5. **Prove it**: run `python3 -I $S/check_marketplace.py <path>` and
   `claude plugin validate <path> --strict`. The bootstrap is done only when both pass;
   otherwise report the findings, which are a bug in this skill's templates.
6. End with the next steps, as text: create the project on the forge, push, install with
   `claude plugin marketplace add <url>.git`, then run the hello skill; add the next plugin by
   copying the hello plugin's layout; when the `marketplace-lint` skill reports CFG-02, copy its
   newer `ai_config.py` over the plugin's; when it reports TLS-01, refresh the tools (below).
   With `vendor.py`, say that `marketplace.config.json` must name the vendored plugin
   (`MARKETPLACE_VENDOR_PLUGIN`) before its first use.

## Refresh the tools of an existing marketplace

`$ARGUMENTS` is `--update-tools [path]` (default: the git top level). The tools are
`tools/validate.py`, `bump.py`, `pack.py`, `vendor.py`, shipped in `references/tools/` with
`releases.json`.

1. `python3 -I $S/init_marketplace.py --update-tools <path> --dry-run`, plus `--with <tools>`
   for a tool the user wants added and `--replace-local <tools>` for a repository's own tool
   (no `TOOL_VERSION`) the user agreed to replace. Show its lines: `current`, `would be added`,
   `would be updated`, `would be replaced`, `KEPT`.
2. A `KEPT` tool is modified, or local and not named in `--replace-local`: never overwrite it.
   Say what to do instead (propose the change upstream; compare the local tool with the generic
   one before replacing it).
3. With the user's go-ahead, the same command without `--dry-run`. Then run the repository's
   `tools/validate.py` and its tests, and leave the change uncommitted for review.
