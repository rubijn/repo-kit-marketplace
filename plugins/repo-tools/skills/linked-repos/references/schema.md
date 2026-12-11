# `context.json`, `.env`, `.env.example`

## `context.json`

At the project root. Committed. Two-space or four-space indent — keep whatever the file already
uses.

```json
{
  "dependencies": {
    "network-account": {
      "name": "network-account",
      "local": "${NETWORK_ACCOUNT_PATH}",
      "url": "https://git.example.com/platform/network-account",
      "branch": "main",
      "readonly": true
    }
  }
}
```

| Field | Required | Meaning |
| --- | --- | --- |
| key | yes | Kebab-case identifier. The clone directory name and the variable stem. |
| `local` | yes | A literal path, or `${VAR}` resolved from the project's root `.env`. Always write `${VAR}`. |
| `url` | no | Git remote. Filled from `git -C <path> remote get-url origin` when the repo is local. |
| `branch` | no | Git ref the project expects. Informational — the skill never checks it out. |
| `readonly` | no | Default `true`. When `true` the agent must not write to that repo. |
| `name` | no | Defaults to the key. Write it anyway, equal to the key, unless the user gives another. |

Keep keys in the order they were added. Add fields in the order above.

## Variable name

Key upper-snake-cased plus `_PATH`: every character outside `[A-Za-z0-9]` becomes `_`, then
uppercase.

| Key | Variable |
| --- | --- |
| `billing-api` | `BILLING_API_PATH` |
| `network-operation-center` | `NETWORK_OPERATION_CENTER_PATH` |

## Resolving `local`

1. `${VAR}` → look up `VAR=` in the root `.env`. Last assignment wins; strip surrounding quotes.
   Ignore the shell environment — `.env` is the only source.
2. A relative result is relative to the **project root**, not to the shell's working directory.
3. Expand a leading `~` to the home directory.

Status of one entry, checked in this order:

| Status | Condition |
| --- | --- |
| `missing variable` | `VAR` not in `.env`, or empty |
| `missing directory` | resolved path does not exist (`git -C` fails with `cannot change to`) |
| `not a git repo` | path exists, `git -C <path> rev-parse --show-toplevel` fails |
| `OK` | otherwise |

## `.env`

Git-ignored. Holds the real path — absolute or relative, whatever the user gave. Append new
variables; never reorder or rewrite lines the skill did not add. Other variables in the file
belong to someone else: leave them alone and do not echo their values.

## `.env.example`

Committed. Lists every variable in `context.json`, one line each, under a two-line header when
the file is new:

```bash
# Copy to .env (git-ignored). Local paths of the repos declared in context.json.
# Read by tooling and agents only, never by the application.
NETWORK_ACCOUNT_PATH=./.ai/resources/repositories/network-account
```

The value is **never** a machine-specific absolute path. Use the default clone path
`./<subfolder>/<key>` when a subfolder is known, otherwise `/path/to/<key>`. A user's
`/Users/...` or `/home/...` path from `.env` must not be copied here.

## Clone subfolder

Asked once at `init`, only when a project is cloned. Offer, default first:

1. `.ai/resources/repositories/`
2. `.context/repos/`
3. `.deps/`

Add `<subfolder>/*` to `.gitignore` (the `*` keeps the directory itself committable).

At `update`, recover it from the first of these that matches: the common parent of the
relative paths in `.env.example`, then one of the three options above already in `.gitignore`.
If neither matches, skip the undeclared-directory check and say so.

## `.gitignore`

Append missing lines at the end, under a comment, never inside another block:

```gitignore
# Linked repositories (context.json) — local paths and clones, never committed.
.env
.ai/resources/repositories/*
```

Treat a line as present when an equivalent pattern exists (`.env`, `/.env`).

## Inherited links

Candidates offered from a linked repo's own `context.json` (SKILL.md § Inherited links).

**Same repo.** Two entries name the same repo when their `url`s match after normalising: drop
the scheme and user (`https://`, `ssh://`, `git@`), turn the `host:path` form into `host/path`,
strip a trailing `.git` and `/`, lowercase the host. No `url` on either side: compare keys only.

A source entry is **skipped** when it names this project (its `url` matches
`git -C <root> remote get-url origin`), the source repo itself, or a repo already declared here
under any key. It is a **conflict** when its key is declared here for another repo: report it
(`key — here <url>, in <source> <url>`) and offer nothing for it. Two sources offering the same
repo: offer it once, naming both.

**Path of a selected entry.** Resolve the source's `local` against the *source* root: `${VAR}`
from the source's `.env` (that variable only; never print another), relative to the source root,
`~` expanded. Use it when it is a git repo whose origin is the same repo; write that path to
`.env` (absolute, since it was relative to another root). Otherwise clone into the subfolder:
the one recovered as in § Clone subfolder, or asked once as at `init`. `.env.example` gets the
usual placeholder, never the resolved path.

Write the entry with the source's key; `name`, `url`, `branch` copied, `readonly` asked.
