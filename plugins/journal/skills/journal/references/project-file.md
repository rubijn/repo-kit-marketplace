# `journal/journal.json`

Versioned, because it describes the journal of this project and not the machine of a user.

| Key | Default | Meaning |
| --- | --- | --- |
| `language` | `"en"` | `en` or `fr`: words of the page, default sections, typography |
| `title` | | title of the browser tab, and of the home page without `heading` |
| `heading`, `intro` | | large title and first sentence of the home page |
| `theme` | | stylesheet of the project, relative to `journal/`: `style/theme.css` |
| `hero` | `[]` | images of the home page: `[{"src": "../design/logo.png", "alt": "…"}]`, relative to `journal/` |
| `sections` | those of the language | heading to kind, see [entry.md](entry.md). Given, it replaces the whole default list |
| `labels` | those of the language | any word of the page, for example `{"brand": "Carnet", "strip": "{n} tries"}`. The keys are in `scripts/journal_project.py` |
| `media` | `[]` | folders of the repository, tracked or not, where images and clips of the day are looked for. A path in backticks under one of them must exist |
| `exclude` | `[]` | glob patterns on those paths: `["*/drafts/*"]` |
| `since` | the day of `init` | days before this one are never reported as late |
| `reminder` | `true` | `false`: no reminder at the start of a session |
| `material` | outside the repository | folder for the raw material |
| `forbidden_words` | | a list of names for this project only |

`material` and `forbidden_words` may point into the repository only at a path that git ignores: the
script refuses otherwise. Without `material`, the raw material goes to
`~/.local/state/ai/repo-kit/journal/journal/<project>/`.

## Forbidden words

One name per line; `#` starts a comment. The user's own list applies to every project:
`~/.config/ai/repo-kit/journal/journal/forbidden-words.txt`. `verify` reports the entry and the line of the
list, never the word.
