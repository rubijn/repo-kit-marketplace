# explain

Explain a topic, a repository, source code or one decision record, in the format you ask for.
Four skills read the code first, cite their sources as `file:line`, write one disposable file
under `.ai/explain/{topic}/` of the current directory, then check their own output. The fifth,
`adr-brief`, answers in the terminal and writes nothing.

```bash
/plugin install explain --marketplace rubijn/repo-kit-marketplace
```

| Skill | Writes | Checks itself with |
| --- | --- | --- |
| `/explain:explain-text {topic}` | `explanation.md`: controlled, plain language in the style of ASD-STE100, in the language of the request, with a fixed structure (in short, parts, how it works, limits) | `check_text.py`: sentence and paragraph lengths |
| `/explain:explain-diagram {topic}` | `diagram.html`: one self-contained page of UML class, sequence, flow or block diagrams | `render.py`: headless screenshots, console errors, Mermaid errors, overlapping labels |
| `/explain:explain-webpage {topic}` | `index.html`: one self-contained interactive page (sliders, buttons, light and dark theme, phone-ready) | `render.py --exercise`: the same, and it drives every control once |
| `/explain:adr-explain {number or path}` | `index.html` for one decision record (ADR), always with the same sections: the steps, a before/after diagram of the system, one card per file or tool the record names, the options, the stakes, the progress of its tasks. No CDN: it opens without a network | `render.py --exercise` |
| `/explain:adr-brief {number or path}` | nothing: a one-screen brief of one decision record in the terminal, to read or approve it in a minute. Answer with a letter to open a part, then ask for its exact text | — |

The skills start on their own only when the request names the format ("explain X with a
diagram", "explain X in HTML", "a simplified written explanation of X"), or asks to explain a
decision record ("explain ADR 0002"). `adr-brief` starts when the request is to read, review or
summarise a record in the chat ("brief ADR 2"). A plain "explain X" is answered in chat. Nothing is
published online.

`adr-explain` only reads the record: it never edits it and never ticks a task. A part the record
does not have (no status, no task list, no options) is left out of the page and named in a
closing note. When the record and the repository disagree, the page shows it.

## The output folder

`.ai/explain/{topic}/` is disposable. The HTML skills also write `.check/` there (screenshots
and a `report.json` that holds absolute paths), so keep the folder out of git. To ignore its
files and still track a `.md` written there:

```gitignore
.ai/explain/**
!.ai/explain/**/
!.ai/explain/**/*.md
```

## Requirements

- [`uv`](https://docs.astral.sh/uv/): the scripts declare their dependencies inline and are run
  with `uv run`.
- For the three HTML skills, a Chromium browser: the one Playwright downloaded, else the installed
  Google Chrome or Edge. `render.py` never downloads a browser; with none, it exits 4 and prints
  the install command.

## Optional dependency

When the [`humanizer`](https://github.com/blader/humanizer) skill (MIT) is installed, each skill
runs it on the visible text. Without it, the same rules are applied by hand. It is not part of
this plugin.

## Credits

These skills adapt, in their own words, three of the four instruction sets of
[codesimple-lab/4-formats](https://github.com/codesimple-lab/4-formats) (written, diagram, web
page). Those come from Andrej Karpathy's
[post on formats for understanding LLM output](https://x.com/karpathy/status/2105819303471976479),
which is also the source of the "80 % of the way to ASD-STE100" soft mode of `explain-text` and
of the idea of explanations as discardable, purpose-built artifacts. 4-formats carries no
license, so none of its text is copied here.

## Using a skill alone

Each skill folder is self-contained, its scripts included: `skills/<name>/` can be copied into
`~/.claude/skills/` or into another plugin.
