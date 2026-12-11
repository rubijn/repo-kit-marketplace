# session

Skills for the conversation itself: how decisions are put to you during a working session.

```bash
/plugin install session --marketplace rubijn/repo-kit-marketplace
```

| Skill | Does |
| --- | --- |
| `/session:ask-decisions [path] [section]` | walks a list of pending decisions, one question dialog per decision, each with its context, a recommended answer and the alternatives; then recaps, and writes the answers back into the file the list came from if you agree |

The skill is slash-only. It does not discover decisions: it takes the list from the previous
reply or from a section of a file (`§13`, or a heading). For a plan that is still vague, run an
interview skill first, for example `grill-me` from
[mattpocock/skills](https://github.com/mattpocock/skills) (MIT), which is not part of this
plugin.

Without the question dialog (Codex, a headless run), it asks one question per message in plain
text.

`skills/ask-decisions/references/question-format.md` is the format of a question. Another skill
that asks through the same dialog can reuse it.
