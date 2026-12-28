# journal

Keep the logbook of a project: one entry per day of work, written from what really happened, and an
illustrated page to read it, in the project's own style.

```bash
/plugin install journal --marketplace rubijn/repo-kit-marketplace
```

| Call | Does |
| --- | --- |
| `/journal:journal` | writes or completes the entry of the day, checks it, asks two or three questions, rebuilds the page |
| `/journal:journal YYYY-MM-DD` | the same, for a past day |
| `/journal:journal init` | starts a journal in the repository |
| `/journal:journal style` | creates or changes the look of the page, from the identity of the project |

## What is shared, what belongs to the project

| In the plugin | In the repository, under `journal/` |
| --- | --- |
| the method, the checks, the structure of the page, a neutral look | the entries, `journal.json` (language, titles, sections, image folders), `style/theme.css` |

A theme is one stylesheet. Two projects share the engine and nothing else; a project without a theme gets
a neutral page, light or dark with the system.

## Privacy

- The material of a day holds raw conversations. It is written outside the repository, or at a path
  that git ignores; the script refuses any other place.
- `verify` checks that each quote was really said, that links exist, and that no e-mail address and no
  name of your list `~/.config/ai/repo-kit/journal/journal/forbidden-words.txt` is in an entry.
- Nothing is sent anywhere, and nothing is committed unless you ask.

## The reminder

A `SessionStart` hook says which past days have no entry. It says nothing in a repository without
`journal/journal.json`; `"reminder": false` in that file turns it off.

## Limits

- Conversations are read from the transcripts of Claude Code on this machine, an internal format that
  an update can change. Those of Codex are not read.
- Sessions of a worktree outside the main clone are found while the worktree exists.
- The page has words and typography for English and French. Another language works with `labels`,
  `sections` and `journal/README.md` headings written to match.
