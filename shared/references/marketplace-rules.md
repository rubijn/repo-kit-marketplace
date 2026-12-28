# Marketplace rules

Checked by `scripts/check_marketplace.py`, read-only. Each rule says why it exists and how to
fix a finding.

`FAIL` breaks a rule and makes the script exit 1. `WARN` is a deviation to fix when convenient.
A plugin listed with an external `source` (git, GitHub) is not this repository's files and is
skipped; so is a vendored plugin (one with a `VENDOR.md`), except for MKT rules.

## A marketplace's own choices: `marketplace.config.json`

Some rules depend on a choice only the marketplace can make. It states them in
`marketplace.config.json` at its root; every key is optional, and `null` means "no choice".
The same file drives the generic repository tools (`tools/validate.py`…): MKT-08 knows their
keys too, so a misspelling is reported here.

| Key | Value | Rule it drives |
| --- | --- | --- |
| `MARKETPLACE_LICENSE` | the license expected of first-party plugins: an SPDX id (`"MIT"`) or a `LicenseRef-…` | MKT-04 |
| `MARKETPLACE_CATEGORIES` | a closed list of catalog categories | MKT-05 |
| `MARKETPLACE_FORMER_RESOLVERS` | file names the configuration resolver had before `ai_config.py` | CFG-02, CFG-04 |
| `MARKETPLACE_RESOLVER_REFERENCE` | repo-relative path of the reference `ai_config.py`; absent, the copies are compared with each other | `tools/validate.py` |
| `MARKETPLACE_INVENTORY` | `true`: the root `README.md` tables list exactly the skills on disk | `tools/validate.py` |
| `MARKETPLACE_VENDOR_PLUGIN` | the plugin that holds vendored third-party content, pinned in `tools/vendor/sources.json` | `tools/validate.py`, `tools/vendor.py` |
| `MARKETPLACE_VENDOR_DIRECTIVE_HEADING`, `MARKETPLACE_VENDOR_DIRECTIVE_PREAMBLE` | heading and first paragraph of the local directive appended to a vendored skill | `tools/validate.py`, `tools/vendor.py` |
| `MARKETPLACE_LEAK_PATTERNS` | file of private patterns, gitignored, one regular expression per line; set, the leak gate runs | `tools/validate.py` |
| `MARKETPLACE_LEAK_RECORDS_ALLOWED` | with the leak gate: path prefixes allowed to name decision records; set, any other file that does is a leak | `tools/validate.py` |

```json
{
  "MARKETPLACE_LICENSE": "MIT",
  "MARKETPLACE_CATEGORIES": ["development", "documentation", "operations"]
}
```

## MKT — catalog and manifests

| ID | Rule | Why | Fix |
| --- | --- | --- | --- |
| MKT-01 | `.claude-plugin/marketplace.json` parses and has `name` and `owner` | It is the only file a client must find | Add the keys |
| MKT-02 | Every relative `source` holds `.claude-plugin/plugin.json` | A wrong source installs nothing | `"./plugins/<name>"`, relative to the marketplace root |
| MKT-03 | `version` is semver and equal in `plugin.json` and the catalog | Clients cache by version; drift hides changes | Set the same version in both files |
| MKT-04 | A first-party plugin declares a license: FAIL when none; WARN when `MARKETPLACE_LICENSE` is set and the plugin's differs | A plugin without a license cannot be reused; a plugin may keep a license of its own | Set it in `plugin.json` |
| MKT-05 | `category` is in `MARKETPLACE_CATEGORIES`, when the marketplace set that list | A closed list keeps the catalog browsable | Pick one from the list |
| MKT-06 | No `commands/` directory | One layout: `skills/<name>/SKILL.md` | Move each command to a skill |
| MKT-07 | No `.agents/plugins/marketplace.json` | Codex prefers it to `.claude-plugin/`: a silent divergence | Delete it |
| MKT-08 | `marketplace.config.json`, when present, holds a JSON object with known keys of the right type | A misspelled key would switch a rule off without a word | Use the keys of the table above |

## SKL — skills and agents

| ID | Rule | Why | Fix |
| --- | --- | --- | --- |
| SKL-01 | `SKILL.md` `name` equals its directory | The invocation `/plugin:skill` is built from both | Rename one |
| SKL-02 | `description` present, without `<` or `>` | It is the trigger contract; some clients strip angle brackets | Say when it applies; write `{topic}` |
| SKL-03 | Skills use `allowed-tools`, agents use `tools` | The other key is ignored: an agent with `allowed-tools` gets no tool | Rename the key |

## DOC — documentation and CI

| ID | Rule | Why | Fix |
| --- | --- | --- | --- |
| DOC-01 | Every skill is named in `README.md` or in its plugin's `README.md` | The inventory is how people find skills | Add a row |
| DOC-02 | Each plugin has `README.md` and `CHANGELOG.md` | Install doc and what changed per version | Add them |
| DOC-03 (WARN) | A hello plugin (`*-hello`) exists | It proves an install end to end | The `marketplace-init` skill shows one |
| DOC-04 | A CI file (`.gitlab-ci.yml` or `.github/workflows/*.yml`) runs a validator or the tests (`claude plugin validate`, `validate.py`, `check_marketplace.py`, `unittest`, `pytest`) | Rules nobody runs drift | Add a job |

## LAY — repository layout

The findings of the `repo-layout` skill (`check_layout.py`), with their own rule IDs (ENTRY-,
AI-, ADR-, PRD-, IDEA-, STATE-). Its errors are FAIL here, its warnings WARN. Fix them with that skill's
`fix` mode. `--layout none` skips them, for a CI image without `git`.

## CFG — configuration

One convention: a setting is a flat `UPPER_SNAKE_CASE` key of a `config.json`, shipped as a
default in the plugin and overridden under `~/.config/ai/<marketplace>/`; a secret is in
`~/.config/ai/<service>/<profile>.json`, mode 600, and never in a settings file. One resolver,
`ai_config.py`, reads both.

| ID | Rule | Why | Fix |
| --- | --- | --- | --- |
| CFG-01 | A shipped `config.json` (`<plugin>/` or `<plugin>/skills/<skill>/`) holds an object with flat `UPPER_SNAKE` keys, none ending in `_TOKEN`, `_API_KEY`, `_SECRET`, `_PASSWORD`, `_PRIVATE_KEY` | Defaults are committed and copied into every install; the environment overrides a key by its name | Rename the key; move a secret to `~/.config/ai/<service>/<profile>.json` |
| CFG-02 | Every `ai_config.py` of the marketplace is identical; FAIL when it differs from the reference of the same version, WARN when it is another version, or when a plugin still carries a file named in `MARKETPLACE_FORMER_RESOLVERS` | One resolver, reviewed once | Copy the reference `ai_config.py` over each copy |
| CFG-03 | No dotenv `source`d into the shell, no `curl -u user:secret`, no `--token` / `--api-key` / `--password` option | The secret would reach the transcript, `ps` or shell history | Read it in-process: `ai_config.secrets()` |
| CFG-04 | A script names no configuration root outside `~/.config/ai/` (`~/.config/<tool>/`, `~/.claude/skills/.env`) unless the line, or the line above it, says it is a former path (`former`, `legacy` or `deprecated`) | One root is one place to look, to back up and to protect | Use `ai_config.load()`; keep the former path one release as a marked fallback |

## TLS — repository tools

`tools/validate.py`, `tools/bump.py`, `tools/pack.py` and `tools/vendor.py` are generic: one
source, shipped with the `marketplace-init` and `marketplace-lint` skills in
`references/tools/`, each file carrying a `TOOL_VERSION` line. `references/tools/releases.json`
records the SHA-256 of every released version, so a copy is either a release or modified.
Everything a repository chooses is a key of `marketplace.config.json` (table above), never an
edit of the tool.

| ID | Rule | Why | Fix |
| --- | --- | --- | --- |
| TLS-01 | Each `tools/<tool>.py` present is the current release: WARN when it is an older release, unmodified, or a local tool without `TOOL_VERSION`, or when `tools/validate.py` is absent; FAIL when it carries a `TOOL_VERSION` but matches no release | A fix made once reaches every marketplace; an edited copy drifts and silently misses the next one | `marketplace-init --update-tools <path>` (add `--replace-local <tool>` to move from a local tool); a change goes upstream, never into the copy |

The check runs only where the reference folder is available (the skill's own
`references/tools/`, or `--tools DIR`); the copy of `check_marketplace.py` in a marketplace's
`tools/` skips it.

Not checked by the script, and worth a look by hand: a settings file of the user is never read
with `cat` or `Read` when it may hold a secret, and a setting that grants access (an allowlist)
takes no environment override.
