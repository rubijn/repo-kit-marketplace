# Prompt 0001 — Build ADR 0001, architecture hubs

Read [`docs/adr/0001-architecture-hubs.md`](../../docs/adr/0001-architecture-hubs.md) in full,
then `AGENTS.md`.

If the ADR is still `Proposed`, stop and ask the user to accept, amend or reject it.

Once it is accepted, build its tasks in this order, one branch and one pull request per plugin,
each with its version bump and its `CHANGELOG.md` section:

1. `repo-tools`, skill `linked-repos`: the link kind (`depends`, `member`) and the way a project
   declares it is a hub. An existing `context.json` without a kind must behave as today. Put
   the open question "how does a project declare it is a hub" to the user before writing code.
2. `conventions`, skill `repo-layout`: the hub layout, its `AGENTS.md` template, the checks.
3. `session`, skills `whereami` and `resume`: follow a member's link to its hub's workstream.

Constraints:

- This repository is public. Every example uses neutral names (`billing-api`,
  `billing-architecture`, `git.example.com`). Name no real system.
- A skill folder stays self-contained; shared files change under `shared/` only.
- Tick an ADR task only when its change is merged.

Done when `python3 tools/validate.py`, the unit tests of each touched skill and
`claude plugin validate . --strict` pass, and the table "Decided and built" of `AGENTS.md`
agrees with the ADR.
