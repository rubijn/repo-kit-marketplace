# Report template — whereami

Write the report in the user's language. The labels below are the English ones; translate them
when the user writes in another language (in French: `✅ fait`, `⏭️ prochaine étape, moi`,
`toi`, `à vérifier`). The whole report fits in one screen: about 20 lines.

## Template

```markdown
- Last commit: `<sha>` <subject> (<when>, <author>).
- Branch `<branch>` → upstream `<upstream | none>`, <N> ahead / <M> behind<, ⚠️ tracks origin/main: a push would go to main>.
- Left aside: `<file>`, `<file>` <+N> <(or: nothing)>.
- MR `!<n>` <open | draft | to check>, pipeline <state | to check>.

Where we are, in order:

| # | Step | State |
| --- | --- | --- |
| 1 | <step> (<evidence>) | ✅ done |
| 2 | <step> (<evidence>) | ✅ done |
| 3 | <step> (<evidence>) | ⏭️ next step, <me | you> |
| 4 | <step> (<evidence>) | <me | you> |
| 5 | <step> (<evidence>) | <me | you>, to check |

Links:

- MR !<n>: <url>
- ADR <NNNN>: `docs/adr/<NNNN-slug>.md`

<One sentence, a question, that proposes the next step: "Shall I do X?" or "Do you want me to …?">
```

On GitHub, write `PR #<n>` instead of `MR !<n>`.

## Rules

- **Facts**: 2 to 4 bullets. Drop a bullet that has nothing to say (no request, nothing left
  aside) rather than writing "none" four times. Keep the ⚠️ upstream warning whenever it applies.
- **State column**: only `✅ done`, `⏭️ next step, me`, `⏭️ next step, you`, `me`, `you`,
  optionally followed by `, to check` or by a ⚠️ contradiction. `me` is the agent, `you` the user.
- **Evidence**: in parentheses in the Step cell — MR `!51`, PR `#12`, ADR 0014 (3/5), memo
  `12-08`, commit `a86d3e4`. Short; the links section carries the URLs.
- **Links**: only the requests and ADRs cited in the table. Omit the whole section when there
  are none. An ADR has no web URL here: give its repo path; build a web URL only from the
  `origin` remote and the default branch when it is plain `https://<host>/<group>/<repo>`.
- **Closing question**: one sentence, about the `⏭️` row. If that step is `you`, ask whether
  the user wants help with it or wants you to do the step after.

## Example

```markdown
- Last commit: `a86d3e4` Merge branch 'feat/export-csv' (2 hours ago).
- Branch `feat/import-retry` → no upstream: never pushed.
- Left aside: 14 modified files (importer, docs), 2 untracked notes in `.ai/work/`.

Where we are, in order:

| # | Step | State |
| --- | --- | --- |
| 1 | CSV export of the monthly report (`912ad3e`, MR `!48`) | ✅ done |
| 2 | Retry of a failed import (uncommitted diff) | me |
| 3 | Merge request for the import retry | ⏭️ next step, me |
| 4 | ADR 0007: run the importer on both environments (8/10) | you |
| 5 | ADR 0009: decide where the retry state is stored (Proposed) | you |

Links:

- ADR 0007: `docs/adr/0007-import-environments.md`

Shall I commit the import retry and prepare the merge request?
```
