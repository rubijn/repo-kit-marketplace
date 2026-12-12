# ADR 0001 — Cross-repository work lives in the hub of its system

- **Status:** Proposed
- **Date:** 2026-12-12
- **Depends on:** —

## Context

The skills of this marketplace work in one repository at a time. `linked-repos` lets a project
declare other repositories in `context.json`, and `repo-layout` gives each repository a `.ai/`
folder and `docs/adr/`. Neither says where work that spans several repositories is recorded.

What a review of one user's practice showed (2026-12-12, about 45 days of agent sessions):

- Prompts, proposals and handoffs of cross-repository work are written in the repository where
  the idea came up, which is often unrelated to the work.
- The state of such work is then only in session transcripts: the user asks "where am I" again
  and again, and asks the agent to search old conversations.
- `context.json` mixes two meanings, "I depend on this" and "I often work with this". Most
  links end up writable, and the graph of links has cycles.
- A repository without code, holding the decisions, standards and workstreams of one system,
  already works well where it exists. It is read far more than it is worked in: the work
  itself happens in the code repositories.

The tempting answer, one repository above everything, fails for three reasons: it spans
confidentiality levels that must stay apart, it adds one more place for the truth, and agent
tools load memory, permissions and instructions by working directory.

## Decision

One placement rule: **a document lives in the smallest repository that contains everything it
speaks about.**

| Level | What | Holds |
| --- | --- | --- |
| Repository | `.ai/` and `docs/adr/`, unchanged | what touches this repository only |
| Hub of a system | a repository without code | cross-repository ADRs, standards and contracts, workstreams, their handoffs, the links to the members |
| Portfolio | an inventory the user already has, never a new repository | the list of systems and their hubs, as pointers |

A **system** is a set of repositories shipped together, with one owner and one confidentiality
level. A hub is the last of three answers, tried in order:

1. **Parent.** One repository is the natural parent of the others: it is the hub.
2. **Merge.** Few repositories and one team: merge them into one repository.
3. **Hub.** Three repositories or more, shipped together, no parent: create a repository named
   `architecture` beside them.

Rules that go with it:

- **Boundary.** Work that crosses two confidentiality levels lives on the more restricted side.
  A hub never spans two levels.
- **Decide in the hub, execute in the repository.** A hub session writes the ADR and splits the
  work into one prompt per repository. Each prompt runs in its repository and cites the
  workstream ID.
- **The repository keeps the rule, the hub keeps the why.** A clone stays self-sufficient.
- **Two kinds of links.** `depends`: read-only, towards what the project needs. `member`:
  writable, declared only by a hub. A project that is not a hub declares no writable link
  except for a stated, temporary reason.
- **A hub does not copy an inventory.** It cites it.

## Rejected options

- One repository above all the others — crosses confidentiality levels, and no agent tool
  loads the instructions of the target repository from there.
- One hub per application — an application's own work already has a home, its `.ai/`.
- Keeping only per-repository `.ai/` folders — this is the current state and its failure is
  the context above.
- A notes vault as the hub — out of scope for this marketplace, and not cloned with the code.

## Consequences

- `linked-repos` gains a link kind and a notion of hub; existing `context.json` files keep
  working, an absent kind meaning `depends`.
- `repo-layout` gains a layout for a hub, which has no source folder and whose `.ai/work/` is
  the board of its workstreams.
- `whereami` and `resume`, run in a member, can point to the hub's workstream.
- More repositories to keep alive. The parent and merge answers exist to keep that number low.
- The trigger is a judgment call: "shipped together" needs a human answer where no inventory
  states it.

## Tasks

- [ ] Accept, amend or reject this ADR.
- [ ] `linked-repos`: add the link kind to `references/schema.md`, to the agent section and to
      `update` (report a writable link declared by a project that is not a hub).
- [ ] `linked-repos`: decide how a project declares that it is a hub.
- [ ] `repo-layout`: add the hub layout to `references/rules.md` and a template of its
      `AGENTS.md`; teach `check_layout.py` to accept a repository without code.
- [ ] `whereami` and `resume`: read the hub's workstream when the project is a member.
- [ ] Document the placement rule and the three answers in the `conventions` plugin README.
