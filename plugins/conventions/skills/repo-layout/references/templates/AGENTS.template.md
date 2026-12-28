# AGENTS.md

Instructions for AI agents working in `{group}/{project}`. Read this file in full before changing
anything. `CLAUDE.md` imports it and adds only Claude Code specifics.

## What this repo is

{Two to five sentences: what the project does, for whom, and its current state. Say plainly what
is in transition or not built yet.}

## Commands

```bash
{build, test, lint, run: the commands an agent needs, each with one line of comment}
```

## Where things are

| Path | Role |
| --- | --- |
| `{src}/` | {role} |
| `docs/adr/` | Architecture decision records: `NNNN-slug.md`, each with a `Tasks` checklist. An unticked task is not built. |
| `docs/prd/` | {Only when it exists.} Product requirement documents: `NNNN-slug.md`, what a product should be, before its ADRs. |
| `docs/ideas/` | {Only when it exists.} Ideas nobody has decided yet: `NNNN-slug.md`, each with a date to read it again. Nothing here is a decision. |
| `docs/okf/` | {Only when the bundle exists; delete the row otherwise.} OKF v0.2 documentation bundle for agents and RAG, in English: contents, purpose, stack, build, deployment, configuration, each fact with its source. Start at [`docs/okf/index.md`](docs/okf/index.md). |
| `.ai/` | Working material of agents, versioned: see [`.ai/README.md`](.ai/README.md). Hidden in Finder and skipped by some tools; read it from here. |

## Decided and built

The ADRs are the reference; this table summarises them. Where it disagrees with an ADR, the ADR
wins and this table needs fixing.

| Topic | ADR | Built now? |
| --- | --- | --- |
| {topic} | 0001 | {Yes / Partly / No}: {what is done, what is not} |

## Rules

- {Repository rules every agent must follow: safety, secrets, conventions, what never to touch.}
