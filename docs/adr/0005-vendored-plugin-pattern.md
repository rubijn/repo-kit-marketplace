# ADR 0005 — A vendored plugin in any marketplace: admission policy, scaffold and review skill

- **Status:** Proposed
- **Date:** 2026-12-21
- **Depends on:** 0002

## Context

A marketplace built on these conventions sometimes wants skills it did not write: a well-known
skill for interviewing the user, for writing a handoff, for a cloud provider's permissions.
Pointing the catalog at the upstream repository is not an option, for the two reasons
`tools/vendor.py` gives: the plugin would keep upstream's slug, and nothing would be reviewed
before an update reaches the users.

ADR 0002 made the tool generic. `shared/tools/vendor.py` copies a third-party skill or agent
into one plugin of the marketplace at a pinned commit, records a SHA-256 per file, switches off
hooks and MCP servers unless allowed, makes the skill slash-only by default and appends a local
directive. `tools/validate.py` fails a vendored file that was edited by hand, a missing license
file or an undeclared folder (`E-VENDOR-*`).

The tool is the smaller half of the practice. What a marketplace needs around it exists today
only in the one repository the tool was extracted from (the reference implementation of
ADR 0002 § 5), as habits of its owner:

| Part | State on 2026-12-21 |
| --- | --- |
| The tool | Generic: `shared/tools/vendor.py` 1.1.0, shipped by `marketplace-init --with vendor` |
| The vendored plugin itself (manifest, `VENDOR.md`, `tools/vendor/sources.json`, the three settings) | Written by hand; `marketplace-init` writes the tool and stops there |
| Which upstream may be vendored | Not written anywhere |
| What to do with a useful skill from an upstream that fails the bar | Not written anywhere |
| The review before a pinned commit moves | A person reads the diff; no checklist, no record |

The second and third rows matter most. A skill is text that steers an agent with the user's
access, sometimes with scripts beside it. A repository's star count says how many people looked,
not what the text does: a count can be bought, and a popular skill can still carry an install
script, a call to a remote service or a paragraph that promotes its author's product. Measured
on 2026-12-21 on four public skill repositories considered for one project: 67,516 stars, 3,656,
642 and 29. The last one installs through a script piped to a shell and had no commit for three
months; the third one is the source of a skill already used for a month without trouble.

A public plugin of the same owner already shows the other path:
`rubijn/scouting-marketplace/plugins/humanizer` is a first-party skill written from two
MIT-licensed upstreams, with their license texts under `LICENSES/` and the upstreams named in
its documentation.

## Decision

### 1. Three outcomes for a third-party skill

Written in `shared/references/marketplace-rules.md`, so that every marketplace applies the same
rule:

| Outcome | When | What happens |
| --- | --- | --- |
| **Vendor** | The upstream passes every admission criterion of § 2 | Copied unchanged at a pinned commit by `tools/vendor.py`, into the vendored plugin |
| **Rewrite** | The skill is useful but its upstream fails a criterion that a rewrite removes (too few users, an install script, a bundled promotion, scripts that are not needed) | A first-party skill is written from the method, in a first-party plugin, with the credit of § 4 |
| **Reject** | The skill fails on content: a hidden instruction, an exfiltration path, a license that forbids reuse | Not used; the reason is recorded where the review was made |

A skill is never used through its upstream's own install script, whatever the outcome.

### 2. Admission criteria for vendoring

All of them, checked at the commit that will be pinned:

1. **License** allows redistribution and is named in the repository (`E-VENDOR-LICENSE` already
   requires the field and the file).
2. **Audience**: the upstream has at least `MARKETPLACE_VENDOR_MIN_STARS` stars (default
   `1000`), or its publisher is in `MARKETPLACE_VENDOR_TRUSTED` (a list of `host/owner`, for the
   marketplace's own other repositories and the publishers it decides to trust). The count is a
   floor that removes unread repositories; it proves nothing by itself.
3. **Maintained**: a commit in the last twelve months.
4. **Read in full** by a person or an agent, with the checklist of § 3. This is the criterion
   that carries the trust.
5. **Self-contained**: the folder works without a file outside it and without a network call
   at load time.
6. **No hooks, no MCP server**, unless the entry says so (`allow_hooks`, `allow_mcp`), with the
   reason in its review record.

### 3. The review, and its record

One checklist, in `references/vendor-review.md` of the new skill (§ 6), used before the first
vendoring and before every move of a pinned commit:

- every file of the folder is listed; none is skipped because it is long;
- each script is read: what it runs, what it writes, what it sends;
- the text is searched for instructions foreign to the skill's job: sending data, calling a
  service, recommending a product, changing settings, asking for a secret;
- for a move of the pinned commit, the diff between the two commits is read, not the new
  version alone.

The result is recorded in the entry of `tools/vendor/sources.json`, in an optional object the
tool keeps and does not interpret beyond its shape:

```json
"review": {"date": "2026-12-21", "stars": 67516, "last_commit": "2026-12-17", "outcome": "vendor", "note": "text only"}
```

`tools/validate.py` reports an entry without `review` (`W-VENDOR-UNREVIEWED`), and one whose
`review.date` is older than the commit that last changed its `sha` (`W-VENDOR-REVIEW-STALE`).
Both are warnings: they inform, the merge request that moves the `sha` stays the audit trail.

### 4. Credit for a rewritten skill

A first-party skill written from a third-party one:

- names each upstream, with its URL and license, in a `## Based on` section of the skill's
  plugin `README.md`;
- ships each upstream's license text as `LICENSES/<owner>-<repo>.txt` in the plugin, when the
  upstream's license asks for its notice to be kept;
- copies no file from the upstream. A passage kept word for word is quoted as such.

`marketplace-lint` gains a rule: a plugin with a `## Based on` section and a license listed
there that requires a notice has the matching file under `LICENSES/`.

### 5. `marketplace-init --with vendor` writes the whole vendored plugin

Today it writes `tools/vendor.py`. It will also write, when they are absent:

- the plugin folder, named by a new argument `--vendor-plugin <slug>` (no default: the slug is
  immutable, so the owner chooses it), with its `plugin.json`, its catalog entry, an empty
  `skills/` and the `VENDOR.md` the tool regenerates;
- `tools/vendor/sources.json` with no target;
- `MARKETPLACE_VENDOR_PLUGIN`, the two directive settings and the two settings of § 2 in
  `marketplace.config.json`.

`--update-tools` does not touch any of these: they are the repository's own content.

### 6. A skill that drives the review: `vendor-review`

A new skill of the `conventions` plugin. Given the URL of a skill or of a repository of skills,
it:

1. reads the upstream at one commit (clone into a temporary folder, never an install script);
2. gathers the facts of § 2 (license, stars, last commit, files, scripts, hooks, MCP);
3. reads every file with the checklist of § 3;
4. proposes one of the three outcomes of § 1 for each skill, with the criterion that decided;
5. on the owner's agreement only: runs `tools/vendor.py add` and `sync` for a vendored skill
   and writes its `review` object, or hands a rewrite to the owner as a brief (the method to
   keep, the parts to leave out, the credit to write). It does not write the rewritten skill
   itself: that is authoring, done with the usual skill tools.

It reads GitHub and GitLab through their public pages or the `gh` and `glab` CLIs when present;
a missing count is reported as "unknown" and fails criterion 2 unless the publisher is trusted.

### 7. This repository keeps no vendored plugin

The rule of `AGENTS.md`, "Third-party skills are never copied here", stays. This marketplace is
a source that others vendor from; a third-party skill it relies on remains a dependency named in
the plugin `README.md`. The pattern is provided for the marketplaces that use these tools, each
in its own domain.

## Rejected options

- **A star threshold alone.** Simple, and wrong in both directions: it admits a popular skill
  nobody read and refuses a small one already proven in use. The threshold is kept as one
  criterion among six.
- **Vendor everything, rewrite nothing.** A marketplace then either carries unread code from
  small upstreams or goes without skills it needs.
- **Rewrite everything.** Loses the upstream's fixes for skills that are maintained by many
  people, and the maintenance lands on one owner.
- **A vendored plugin in this repository.** Its scope is tools for working in a git repository;
  a general collection of third-party skills has no domain and would grow without limit.
- **Automatic acceptance by a scanner.** A scanner helps criterion 4 and can be called from the
  checklist; it does not replace reading, and a tool that says "safe" is trusted too easily.

## Consequences

- A marketplace gets a reviewed third-party plugin in one command, with the same rules as the
  others.
- The cost of trust is explicit: every vendored skill was read once, and again at each move.
  A marketplace that vendors many skills pays this cost on each update.
- `vendor.py` and `validate.py` change (the `review` object, two warnings, two settings): a new
  `TOOL_VERSION` each, and every marketplace refreshes its copies with `--update-tools`.
- A rewritten skill is first-party: its bugs are the owner's, and the upstream's later
  improvements are not received.
- The default of 1,000 stars is a starting value, taken from the four repositories measured in
  the Context. It is a setting so that a marketplace can move it with a reason.

## Tasks

- [ ] Accept, amend or reject this ADR.
- [ ] `shared/references/marketplace-rules.md`: the three outcomes (§ 1), the admission
      criteria (§ 2), the credit rule (§ 4) and the two new settings in its table.
- [ ] `shared/tools/vendor.py`: keeps and checks the shape of `review`; `add` accepts it; new
      `TOOL_VERSION`; tests.
- [ ] `shared/tools/validate.py`: `W-VENDOR-UNREVIEWED`, `W-VENDOR-REVIEW-STALE`, the two
      settings; new `TOOL_VERSION`; tests.
- [ ] `marketplace-init`: `--with vendor` writes the vendored plugin, `sources.json` and the
      settings; `--vendor-plugin`; tests.
- [ ] `marketplace-lint`: the `LICENSES/` rule of § 4, in `check_marketplace.py` and
      `marketplace-rules.md`; tests.
- [ ] Skill `vendor-review` in `conventions`, with `references/vendor-review.md` and its
      fact-gathering script; tests.
- [ ] `conventions` plugin: version, README, CHANGELOG.
- [ ] Tried on a real marketplace: one skill vendored, one rewritten, one rejected, each with
      its record.
