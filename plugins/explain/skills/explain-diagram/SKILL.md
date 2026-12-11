---
name: explain-diagram
description: Explain a topic, a repository or source code with diagrams — writes one self-contained diagram.html (UML class, sequence, flow or block diagrams) under .ai/explain/{topic}/, then renders it headless and fixes what it sees. Use when the user asks for a diagram, schema, drawing or "visual" explanation of something ("draw how X works", "diagram this repo", "explain X with a diagram", "schéma de …"). Do not use for a plain "explain X" that names no format.
argument-hint: <topic | path | repo>
allowed-tools: ["Read", "Grep", "Glob", "Write", "Edit", "Skill(humanizer)", "Bash(uv run:*)"]
---

Explain `$ARGUMENTS` with up to three diagrams in one HTML file. The file is a discardable
artifact built for this one question: optimise it for the reader now, not for maintenance.

## Workflow

1. **Input.** `$ARGUMENTS` is a topic, a file or directory path, or a repository. If it is
   empty, ask what to explain and stop. If it is a remote URL, ask for a local clone.
2. **Language.** Write every label and sentence in the language of the request. Keep code
   names (classes, functions, variables) as they are in the code.
3. **Output dir.** `OUT=.ai/explain/<topic-slug>/` under the current directory — slug in
   lowercase ASCII kebab-case, at most 40 characters. Reuse it if it exists; overwrite
   `diagram.html` only.
4. **Read before drawing.** For code, read the code first. Every box must map to something
   that exists; note `file:line` for each one. Invent no value: a number on an arrow comes
   from the code, or it does not appear.
5. **Choose and draw.** Follow [references/diagrams.md](references/diagrams.md) for the
   diagram types, the readability limits and the HTML skeleton. Write `OUT/diagram.html`.
6. **Humanize.** Run the `humanizer` skill, if it is available, in embedded mode on the
   reader-facing text of `diagram.html`: titles, captions, takeaways, legend, prose labels;
   otherwise apply its rules by hand: no inflated or promotional words, no filler, no reflex
   groups of three, no habitual em dashes, no vague attribution ("experts say"), no closing
   line that restates what was just said. Leave code, Mermaid syntax, names, values and
   `file:line` citations as they are, and add no fact.
7. **Self-check** — render it and look at the result:

   ```bash
   uv run "${CLAUDE_SKILL_DIR}/scripts/render.py" OUT/diagram.html --out-dir OUT/.check --views desktop-light,desktop-dark
   ```

   Read every screenshot it lists. Fix cut text, overlaps, unreadable arrows, a missing
   legend, and every `ERROR` / `WARN` line, then render again. Exit 4 means no browser:
   relay the install command it prints and ask before running it.
8. **Answer.** Give the one-sentence takeaway of each diagram, the sources you cited, and
   the absolute path of `diagram.html`. Say the folder is disposable.

## Rules

- Publish nothing online: no upload, no share link, no artifact publishing.
- Mermaid comes from the CDN pinned in the skeleton; everything else is inline.
