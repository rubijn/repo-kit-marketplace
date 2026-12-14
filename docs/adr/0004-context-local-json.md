# ADR 0004 — `linked-repos` reads `context.local.json` over `context.json`

- **Status:** Accepted
- **Date:** 2026-12-14
- **Depends on:** —

## Context

The `linked-repos` skill of `repo-tools` links a project to the repositories it works with. Three
files hold the links (`references/schema.md`):

| File | Committed | Holds |
| --- | --- | --- |
| `context.json` | yes | one entry per linked repository under `dependencies.<key>`: `name`, `local`, `url`, `branch`, `readonly` |
| `.env.example` | yes | one `<KEY>_PATH` per entry, with a default path |
| `.env` | no | the paths of this machine |

`context.json` is the same for every person who clones the project. In practice it mixes two
kinds of entries:

- the repositories the whole team needs to work in the project (the code it operates, the charts
  it deploys);
- the repositories one person links for their own work: a personal notes vault, the repository
  of their tooling, or a repository in a restricted group (for example `secure/identity`) that
  the rest of the team cannot clone.

A team project of this kind declared fifteen linked repositories, of which six were useful to the
team. A new member who runs `init` is offered nine repositories they do not need, five of which
they cannot clone, and an agent that reads the generated section of `AGENTS.md` believes they are
part of the project. Removing them from `context.json` takes them away from the person who uses
them.

`.env` already separates what is personal (paths) from what is shared (declarations). There is
no such separation for the declarations themselves.

Who reads `context.json` today:

- the skill itself, for `init`, `update` and `install` (`SKILL.md`), and the generated section of
  `AGENTS.md` (`references/agent-section.md`);
- `scripts/context_picker.py` (`find_root`, `load_entries`), used by `open-cd`, `open-dir`,
  `open-repo`, `open-herdr` and `open-editor`;
- `scripts/open-editor.py --all`, which checks for `context.json` itself.

`scripts/linked_config.py` reads the settings of the skill (`config.json`), not `context.json`.

## Decision

### 1. A second, personal file: `context.local.json`

Beside `context.json`, at the project root, git-ignored. Same schema: one object
`dependencies`, one entry per key, the same five fields. It is optional; when it is absent,
nothing changes.

### 2. Merge by key

The entries in force are `context.json` merged with `context.local.json`, key by key:

- a key only in `context.json` is kept as it is;
- a key only in `context.local.json` is added, after the committed entries, in the order of the
  local file;
- a key in both takes each field the local entry sets, and keeps the other fields of the
  committed entry (a person can mark a shared repository `readonly: false` for themselves, or
  point it at another branch).

A local file that does not parse, or an entry that lacks `local` and is not also in
`context.json`, is an error that names the file and the key; the scripts stop instead of
ignoring it.

`context.local.json` cannot remove a committed entry. A shared entry a person does not want is
left unresolved in their `.env`, as today.

### 3. Paths stay in `.env`

A local entry's `local` is a `${VAR}` read from `.env`, or a literal path, exactly like a
committed one. There is no second path mechanism and no `.env.local`. The variables of local
entries go to `.env` only, never to `.env.example`: the example lists the committed entries.

### 4. Every reader reads the merge

`context_picker.py` gets one function that returns the merged entries, used by `load_entries`
and by `open-editor --all`. The project root is still the nearest directory that holds a
`context.json`: a `context.local.json` alone does not make a project. The skill's `init`,
`update` and `install` read the merge too.

### 5. What `init` and `update` write

- `init` adds `context.local.json` to `.gitignore`, in the block of the linked repositories.
- A new entry is written to `context.json` by default; the skill asks "shared or only for you?"
  and writes it to `context.local.json` on "only for you".
- `update` reports, for each key, which file it comes from, and a local key that shadows a
  committed one.
- The generated section of `AGENTS.md` lists the committed entries only, and adds one line: "A
  git-ignored `context.local.json` may add personal entries; read it if present."

## Rejected options

- **Keep one `context.json` and trim it to the team's entries.** The person who linked the
  personal repositories loses them, or adds them back in an uncommitted change that a commit
  then sweeps in.
- **A `team` flag per entry.** Still one committed file: the restricted repository's URL and
  group stay visible to everyone who clones the project.
- **Personal entries in the user's settings (`~/.config/ai/repo-kit/...`).** Links belong to one
  project, not to a person across all projects; the settings convention is for paths, ids and
  switches of the skill.
- **A second path file, `.env.local`.** Two places for paths. `.env` is already personal and
  git-ignored.
- **A local file that can remove committed entries.** A merge that both adds and removes is
  harder to read, and an agent could not trust `context.json` to be a floor.

## Consequences

- The committed `context.json` says what the team needs; a newcomer's `init` offers only that.
- A person keeps their own links in the same project without changing what others see.
- Two files to read instead of one: an agent that reads `context.json` by hand, without the
  scripts, misses the local entries. The line in the generated section of `AGENTS.md` is the
  mitigation.
- The merge is a new function with its own tests; every `open-*` command changes behaviour when
  a local file exists.
- A project generated before this version has no `context.local.json` line in `.gitignore`
  until `init` or `update` runs again; until then a local file could be committed by mistake.
  `update` reports a missing ignore line.

## Tasks

- [x] Accept, amend or reject this ADR.
- [x] `scripts/context_picker.py`: the merge function (§ 2), used by `load_entries`; errors
      that name the file and the key.
- [x] `scripts/open-editor.py --all` reads the merge.
- [x] Tests of the merge in `scripts/tests/` (only committed, only local, both with a field
      override, unparsable local file, local entry without `local`, root with only a local
      file).
- [x] `SKILL.md`: `init` adds `context.local.json` to `.gitignore` and asks "shared or only for
      you?"; `update` reports the source of each key, a shadowed key and a missing ignore line;
      `install` reads the merge.
- [x] `references/schema.md`: the `context.local.json` section and the `.gitignore` block.
- [x] `references/agent-section.md`: committed entries only, plus the line on the local file.
- [x] `repo-tools`: version (minor), README, CHANGELOG.
- [x] `AGENTS.md`: the "Decided and built" line.
