# ADR 0002 — `marketplace-init` ships the repository tools, `marketplace-lint` keeps them current

- **Status:** Accepted (2026-12-12, decided by the repository owner)
- **Date:** 2026-12-12
- **Depends on:** —

## Context

A marketplace built on these conventions has four repository tools under `tools/`:
`validate.py` (the offline house checks, the CI gate), `bump.py` (moves `plugin.json` and the
catalog entry to a new version together), `pack.py` (one reproducible zip per plugin, for an
uploader that takes an archive) and `vendor.py` (copies third-party skills into one plugin at a
pinned commit, hash-locked, with an optional local directive appended to each `SKILL.md`).

Each marketplace has its own copy, adapted by hand. Measured on 2026-12-12 over six
marketplaces of one owner:

| Tool | Copies | Lines |
| --- | --- | --- |
| `validate.py` | 6 | 1118, 894, 894, 804, 188, 177 |
| `bump.py` | 4 | 361 to 363; the copies differ only in two docstring lines |
| `pack.py` | 1 | 265 |
| `vendor.py` | 1 | 1056 |

The four larger `validate.py` share one core, almost word for word: catalog and manifests
(source resolves, both versions agree, slug shape, semver, category, relative paths), skills
(`name`, `description`, `allowed-tools`, `model` and `effort`), agents (`tools`), slug
immutability against the base branch, and the configuration convention (resolver copies
identical, shipped `config.json` clean). Around it, each copy adds a check only it needs:
vendored content in one, README inventories in two, a leak gate in the two small public ones.
The same check carries a different number from one copy to the next.

What differs is mostly data: the license expected of first-party plugins, the closed list of
categories, the name of the vendored plugin, the heading and preamble of a vendored directive,
the path of the resolver reference. `marketplace.config.json` already holds the first three
for `marketplace-lint`.

Drift is the cost. A fix made in one copy reaches the others only when someone ports it, and
`marketplace-lint` cannot tell whether a repository's `validate.py` is current, since every
copy is supposed to differ.

## Decision

### 1. One generic source per tool

- `shared/tools/validate.py`, `bump.py`, `pack.py` and `vendor.py` are the reference. Standard
  library only, run with `python3 -I`, no network except `vendor.py sync` and `outdated`.
- Each carries one line `TOOL_VERSION = "X.Y.Z"`, raised on every change, and names no
  organisation, plugin or repository.
- Their tests live in `tools/tests/` of this repository, beside those of the other shared
  scripts.
- `tools/sync-shared.py` copies them into `references/tools/` of `marketplace-init` (to write
  them) and of `marketplace-lint` (to compare against them).

### 2. Everything a repository chooses is a setting

The tools read `marketplace.config.json` at the repository root (flat `UPPER_SNAKE_CASE`
keys, never a secret, the same file `marketplace-lint` reads). A check whose setting is absent
is off, or uses a neutral default:

| Key | Read by | Absent means |
| --- | --- | --- |
| `MARKETPLACE_LICENSE` | `validate`, lint | any non-empty license |
| `MARKETPLACE_CATEGORIES` | `validate`, lint | `category` optional, any value |
| `MARKETPLACE_FORMER_RESOLVERS` | `validate`, lint | no former name to flag |
| `MARKETPLACE_RESOLVER_REFERENCE` | `validate` | copies compared with each other only |
| `MARKETPLACE_INVENTORY` | `validate` | README inventories not checked |
| `MARKETPLACE_VENDOR_PLUGIN` | `validate`, `vendor` | no vendored plugin: the vendored checks and `vendor.py` are off |
| `MARKETPLACE_VENDOR_DIRECTIVE_HEADING`, `MARKETPLACE_VENDOR_DIRECTIVE_PREAMBLE` | `validate`, `vendor` | `## Local directive` and a neutral preamble |
| `MARKETPLACE_LEAK_PATTERNS` | `validate` | no leak gate; when set, the file of private patterns (gitignored) is read too if present |
| `MARKETPLACE_LEAK_RECORDS_ALLOWED` | `validate` | with the leak gate on, no check on decision records; when set, a file outside these path prefixes that names one is a leak (amended 2026-12-13: read by the tool since it was built, missing from this table) |

The final list is fixed when the tools are written; a new key is added to this table and to
`references/marketplace-rules.md` in the same change.

- Checks keep stable string codes (`E-CATEGORY`, `E-VENDOR-MODIFIED`…); messages no longer
  carry gate numbers.
- No local hook: a repository that needs another check proposes it here, behind a setting.

### 3. `marketplace-init` writes the tools, then refreshes them

- A new marketplace gets `tools/validate.py` and `tools/bump.py`; `pack.py` and `vendor.py`
  when asked (`--with pack,vendor`). Its CI template runs `tools/validate.py` and the tests.
- `init_marketplace.py --update-tools <path>` refreshes the tools already present in an
  existing marketplace: it overwrites only a file that carries `TOOL_VERSION` and is not
  modified (its bytes match a known release), and reports the rest. This is how a fix reaches
  an existing marketplace. `--replace-local <tool>` also replaces a tool without
  `TOOL_VERSION`, a repository's own, which is how it moves to the generic one (amended
  2026-12-12, when the tools were built: without it the first move had no command).

### 4. `marketplace-lint` reports a stale or modified copy

New rule `TLS-01`, on the model of `CFG-02`:

- `tools/<tool>.py` identical to the reference: PASS.
- An older release, unmodified: WARN, "run `marketplace-init --update-tools`".
- Carries `TOOL_VERSION` but matches no release: FAIL, "modified copy".
- No `TOOL_VERSION`: WARN, "a local tool; the generic one is available".
- `tools/validate.py` absent: WARN. The other three are optional.

To recognise an older release, the skill ships `references/tools/releases.json`: for each tool,
its released versions and the SHA-256 of each.

### 5. Rollout

1. This repository: the generic tools replace its own `tools/validate.py`, with its leak
   gate on, and a GitHub Actions workflow runs it and the tests (today `marketplace-lint`
   reports DOC-04 on this repository: no CI).
2. The largest existing copy is the reference implementation: the generic `validate.py` must
   report the same codes as that copy on that repository, at the same commit, before it
   replaces it. Then `bump.py`, `pack.py` and `vendor.py` the same way.
3. The other marketplaces, one change each, through `--update-tools`, once `marketplace-lint`
   and its references are vendored there.

## Rejected options

- **Keep one hand-made copy per repository.** The state described above; drift is measured.
- **No copy: each repository's CI downloads the tools at a pinned commit.** Adds network to
  every pipeline and a failure mode an air-gapped runner cannot pass; the tools are small and
  stdlib-only.
- **A Python package.** An install step in every CI, a registry to publish to, for four
  scripts with no dependency.
- **Ship only the check script, as first built.** It checks conventions, not manifests: the
  CI gate of each repository stays a hand-made `validate.py`, which is the drift above.
- **A hook for local checks.** Puts the drift back in a second file.

## Consequences

- One fix, one release: `marketplace-lint` points every marketplace to it.
- The generic `validate.py` is larger than any copy that needs few checks; the settings keep
  the unused ones off.
- `--update-tools` writes into an existing repository: it is the only write `marketplace-init`
  makes outside an empty folder, and it never touches a modified file.
- A repository that edits its copy fails `TLS-01` until the change is proposed here.
- `check_marketplace.py` and `validate.py` overlap on catalog and skill rules. A disagreement is
  a bug in one of them; the reference implementation test of § 5 covers `validate.py` only.

## Tasks

- [x] Accept, amend or reject this ADR.
- [x] `shared/tools/validate.py`: the common core, the optional checks behind their settings,
      `TOOL_VERSION`; tests in `tools/tests/`.
- [x] Same codes as the reference implementation on its repository, at the same commit (2026-12-12:
      identical on the clean tree and with 15 injected defects; no difference either on the five
      other marketplaces measured).
- [x] `shared/tools/bump.py` and `pack.py`, with their tests (2026-12-12: same output as the
      reference implementation, plugin zips byte-identical; `bump --changed` no longer bumps a
      plugin twice, see its docstring).
- [x] `shared/tools/vendor.py`, with its tests; it reads its plugin, heading and preamble from
      the settings (2026-12-12: same output as the reference implementation for `check`, `list`,
      `outdated` and four real re-syncs at the pinned commit, which left the tree unchanged).
- [x] `tools/sync-shared.py` copies them into both skills; `references/tools/releases.json`
      (written by `sync-shared.py`, which fails a tool changed without a new `TOOL_VERSION`).
- [x] `marketplace-init`: writes `validate.py` and `bump.py`, `--with`, `--update-tools`
      (`--replace-local`), CI templates updated, tests.
- [x] `marketplace-lint`: rule `TLS-01`, `references/marketplace-rules.md`, tests.
- [x] The settings table of § 2 in `references/marketplace-rules.md`. The
      `marketplace.config.json` template keeps the two keys a new marketplace sets; the others
      are switches, documented in the table.
- [x] This repository: generic `tools/validate.py` with the leak gate, GitHub Actions workflow;
      `marketplace-lint` passes DOC-04.
- [x] `conventions` plugin: version, README, CHANGELOG (0.3.0).
- [x] Rollout (§ 5, steps 2 and 3): the reference implementation's repository moves to the
      generic tools with `--update-tools --replace-local`, then each other marketplace
      (2026-12-12: the five other marketplaces of the Context, each with its choices in
      `marketplace.config.json` and the same findings before and after on its own tree, clean
      and with defects injected; one deliberate difference: a leftover former resolver is now
      reported as such).
