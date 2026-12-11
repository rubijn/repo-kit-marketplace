---
name: explain-webpage
description: Explain a topic, a repository or source code as one interactive web page — writes a single self-contained index.html (sliders, buttons, clickable parts, light and dark theme, phone-ready) under .ai/explain/{topic}/, then opens it headless, checks the console and drives every control. Use when the user asks for an HTML page, a web page, an interactive explainer or "explain X in HTML". Do not use for a plain "explain X" that names no format, nor to build or edit a real website.
argument-hint: <topic | path | repo>
allowed-tools: ["Read", "Grep", "Glob", "Write", "Edit", "Skill(humanizer)", "Bash(uv run:*)"]
---

Explain `$ARGUMENTS` with one interactive page. The page is a discardable artifact built for
this one question: optimise it for understanding now, not for reuse or maintenance.

## Workflow

1. **Input.** `$ARGUMENTS` is a topic, a file or directory path, or a repository. If it is
   empty, ask what to explain and stop. If it is a remote URL, ask for a local clone.
2. **Language.** Write the page in the language of the request. Keep code names as they are.
3. **Output dir.** `OUT=.ai/explain/<topic-slug>/` under the current directory — slug in
   lowercase ASCII kebab-case, at most 40 characters. Reuse it if it exists; overwrite
   `index.html` only.
4. **Read before writing.** For code, read the code first. Use the real names and the real
   default values, each with its `file:line`. A value that is an example or a simplification
   says so on the page. Invent no value.
5. **Build.** Follow [references/webpage.md](references/webpage.md) for the story order, the
   interaction budget and the technical contract. Write `OUT/index.html`.
6. **Humanize.** Run the `humanizer` skill, if it is available, in embedded mode on the
   visible text of `index.html`: headings, paragraphs, captions, button and slider labels;
   otherwise apply its rules by hand: no inflated or promotional words, no filler, no reflex
   groups of three, no habitual em dashes, no vague attribution ("experts say"), no closing
   line that restates what was just said. Leave code, markup, names, values and `file:line`
   citations as they are, and add no fact.
7. **Self-check** — open it in a browser, on desktop and phone, light and dark, and drive
   every control:

   ```bash
   uv run "${CLAUDE_SKILL_DIR}/scripts/render.py" OUT/index.html --out-dir OUT/.check --views desktop-light,desktop-dark,mobile-light --exercise
   ```

   Read the screenshots, including each `interact-NN.png`. Fix every console error, every
   control that fails or changes nothing, horizontal overflow on mobile, and unreadable text
   in either theme. Render again until the result is `clean` or only warnings you can justify.
   Exit 4 means no browser: relay the install command it prints and ask before running it.
8. **Answer.** List the sections and what each interaction answers, the sources you cited,
   and the absolute path of `index.html`. Say the folder is disposable.

## Rules

- Publish nothing online: no upload, no share link, no artifact publishing.
- One file, no build step. Libraries only from a pinned CDN URL.
