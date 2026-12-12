---
name: marketplace-lint
description: Read-only check of a Claude Code / Codex plugin marketplace against a set of marketplace rules — catalog and manifests, skills frontmatter, README inventory, CI, repository layout, one configuration convention (settings under ~/.config/ai, secrets per service, one ai_config.py resolver), and the generic repository tools (validate.py, bump.py, pack.py, vendor.py) being the current release. Use when the user runs the marketplace-lint skill, or asks whether a marketplace follows the rules before a merge or a release.
argument-hint: "[path]"
disable-model-invocation: true
allowed-tools: ["Read", "Glob", "Grep", "Bash(python3 -I ${CLAUDE_SKILL_DIR}/scripts/check_marketplace.py:*)", "Bash(claude plugin validate:*)", "Bash(git rev-parse:*)"]
---

Check one marketplace and report, rule by rule, what passes and what does not. Change nothing.
The rules, their IDs and the reason for each are in
[`references/marketplace-rules.md`](references/marketplace-rules.md): read it before explaining
a finding.

`$ARGUMENTS` is the marketplace root; default the git top level of the working directory
(`git rev-parse --show-toplevel`). Answer in the user's language.

1. Run `python3 -I ${CLAUDE_SKILL_DIR}/scripts/check_marketplace.py <path>`.
   Exit 2: it could not run (no `.claude-plugin/marketplace.json`, unreadable catalog). Say why
   and stop.
2. Run `claude plugin validate <path> --strict`. The two do not subsume each other: the CLI
   checks the manifest schema, the script checks the marketplace rules.
3. Report, shortest useful form:
   - one verdict line: `conforms` or `N FAIL, M WARN`, plus the CLI result;
   - one table per area that has findings (MKT catalog, SKL skills, DOC documentation, LAY
     layout, CFG configuration, TLS repository tools): rule, file, what is wrong, the fix from the rules file.
     Collapse repeated findings into one row with a count;
   - one line listing the areas that passed.
4. When the marketplace has no `marketplace.config.json`, say in one line that MKT-04 and MKT-05
   then check only that a license is declared, and name the keys that would tighten them.
5. For a LAY finding, point to the `repo-layout` skill in `fix` mode. For a CFG-02 warning (an
   older `ai_config.py`), say which copy is the reference: `scripts/ai_config.py` of this skill.
   For a TLS-01 finding, point to the `marketplace-init` skill's `--update-tools` (with
   `--replace-local <tool>` for a local tool); a FAIL is an edited copy, whose change belongs
   upstream. Never apply a fix: this skill is read-only.

Never open a file under `~/.config/ai/`: the check is about the repository, and those files may
hold secrets.
