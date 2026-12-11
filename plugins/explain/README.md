# explain

Explain a topic, a repository or source code, in the format you ask for. Each skill reads the
code first, cites its sources as `file:line`, writes one disposable file under
`.ai/explain/{topic}/` of the current directory, then checks its own output.

```bash
/plugin install explain --marketplace rubijn/repo-kit-marketplace
```

| Skill | Writes | Checks itself with |
| --- | --- | --- |
| `/explain:explain-text {topic}` | `explanation.md`: controlled, plain language in the style of ASD-STE100, in the language of the request, with a fixed structure (in short, parts, how it works, limits) | `check_text.py`: sentence and paragraph lengths |
| `/explain:explain-diagram {topic}` | `diagram.html`: one self-contained page of UML class, sequence, flow or block diagrams | `render.py`: headless screenshots, console errors, Mermaid errors, overlapping labels |
| `/explain:explain-webpage {topic}` | `index.html`: one self-contained interactive page (sliders, buttons, light and dark theme, phone-ready) | `render.py --exercise`: the same, and it drives every control once |

The skills start on their own only when the request names the format ("explain X with a
diagram", "explain X in HTML", "a simplified written explanation of X"). A plain "explain X" is
answered in chat. Nothing is published online.

## Requirements

- [`uv`](https://docs.astral.sh/uv/): the scripts declare their dependencies inline and are run
  with `uv run`.
- For the two HTML skills, a Chromium browser: the one Playwright downloaded, else the installed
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
