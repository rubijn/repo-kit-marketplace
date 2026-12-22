---
name: adr-explain
description: Explain one architecture decision record (ADR) as an interactive web page — writes a single self-contained index.html under .ai/explain/adr-{number}-{slug}/ with the steps before, at and after the decision, an animated before/after SVG of the system, one card per file, tool or component the ADR names, the options compared, the stakes and risks, and the progress of its Tasks; then opens it headless, checks the console and drives every control. Use when the user asks to explain, visualise, walk through or "make readable" an ADR or a decision record ("explain ADR 0002", "explique-moi l'ADR 3", "what does this ADR change", "I cannot follow this ADR"), or gives a file of docs/adr/ and asks to understand it. Do not use to write, review, amend or accept an ADR, to list or search ADRs, nor for a topic that is not a decision record.
argument-hint: <number | path>
allowed-tools: ["Read", "Grep", "Glob", "Write", "Edit", "Skill(humanizer)", "Bash(uv run:*)", "Bash(git rev-parse:*)"]
---

Explain the decision record `$ARGUMENTS` with one interactive page. The reader finds a wall of
text hard to follow and understands through pictures and steps: the page must let them see what
existed, what the decision changes, what each named thing does, and what is left to build.

The page is a discardable snapshot. The ADR stays the reference.

## Workflow

1. **Find the ADR.** `$ARGUMENTS` is a path, or a number in any form (`2`, `0002`, `ADR 0002`).
   - A number: pad it to four digits and glob `docs/adr/NNNN-*.md` from the repository root.
     No `docs/adr/`: glob `**/adr/NNNN-*.md`, then `**/decisions/NNNN-*.md`.
   - Empty: list the records you find (number, title, status) and ask which one. Stop.
   - No match, or several: say what you found and ask. Never pick one silently.
2. **Language.** Write the page in the language of the request, whatever the language of the
   ADR. Names of files, settings, rule codes and commands stay as they are written.
3. **Output dir.** `OUT=.ai/explain/adr-NNNN-<slug>/` under the current directory, with the
   number and slug of the ADR's file name; the slug alone is cut to 40 characters. Reuse it if
   it exists; overwrite `index.html` only. Note the short commit for the header:
   `git rev-parse --short HEAD` (no git repository: leave it out).
4. **Read the ADR, all of it.** Note which of these it has, under whatever heading: status and
   date, what it depends on, context, decision, options not taken, consequences, a task
   checklist. A part that is absent is absent from the page too (step 6).
5. **Read the repository for each element the ADR names.** An element is a file, a script, a
   tool, a skill, a setting, a rule code or a component. For each one:
   - Find it (`Glob`, `Grep`). Found: read enough to say what it does, what calls it, what it
     takes in and what it produces, with one `file:line`. Not found: it is "not in the
     repository today", which is normal for something a pending task will create.
   - Keep the two sources apart: what the ADR says about it (tag the section), and what the
     repository shows (tag `file:line`).
   - Note every disagreement: the ADR says a part is removed and it is still there, names a
     file that does not exist, describes a behaviour the code does not have, or ticks a task
     the repository does not show. Without a status or a task list you cannot tell "not built
     yet" from "built differently": say what each source shows and leave it there.
   - More than twelve elements: group the minor ones under the component they belong to.

   If the ADR depends on another record, read that one's title, status and decision only, to
   say in one sentence what this ADR builds on.
6. **Build.** Follow [references/adr-page.md](references/adr-page.md): the seven sections, what
   each one answers, how to draw the before/after SVG, and the technical contract. Write
   `OUT/index.html`.
7. **Humanize.** Run the `humanizer` skill, if it is available, in embedded mode on the visible
   text of `index.html`; otherwise apply its rules by hand: no inflated or promotional words,
   no filler, no reflex groups of three, no habitual em dashes, no vague attribution, no
   closing line that restates what was just said. Leave code, markup, names, values, quotations
   of the ADR and `file:line` citations as they are, and add no fact.
8. **Self-check.** Open it headless on desktop and phone, light and dark, and drive every
   control:

   ```bash
   uv run "${CLAUDE_SKILL_DIR}/scripts/render.py" OUT/index.html --out-dir OUT/.check --views desktop-light,desktop-dark,mobile-light --exercise
   ```

   Read the screenshots, including each `interact-NN.png`. Fix every console error, every
   control that fails or changes nothing, every SVG label that is cut or overlaps another,
   horizontal overflow on mobile, and unreadable text in either theme. Render again until the
   result is `clean` or only warnings you can justify. Exit 4 means no browser: relay the
   install command it prints and ask before running it.
9. **Answer.** In a few lines: the decision in one sentence, the count of tasks done and
   remaining, any disagreement between the ADR and the repository (step 5), the parts of the
   ADR that were absent, and the absolute path of `index.html`. Say the folder is disposable.

## Rules

- **Read-only on the record.** Never edit the ADR, never tick a task, never change its status,
  even when the repository shows a task is done. Report it in the answer and on the page.
- **Invent nothing.** No option the ADR does not list, no risk it does not state, no figure it
  does not give. Your own reading of a risk goes in the chat answer, marked as yours, not on
  the page.
- **A disagreement is shown, not resolved**: a ticked task whose file does not exist, a status
  "Accepted" with every task open, an element the ADR describes one way and the code another.
- Publish nothing online: no upload, no share link, no artifact publishing.
- One file, no build step, no network: no CDN, no external font or image.

## Example

Request: "explique-moi l'ADR 7". The repository has `docs/adr/0007-queue-retries.md`, status
Accepted, which replaces a cron job (`jobs/retry_cron.py`) with a retry queue
(`workers/retry_worker.py`, setting `RETRY_MAX_ATTEMPTS`), rejects two options and has six
tasks, four ticked.

Result: `.ai/explain/adr-0007-queue-retries/index.html`, in French. The SVG shows the cron job
and the table it polls; the switch replaces them with the queue and the worker. Clicking
`retry_worker.py` opens its card: role, caller, input, output, `workers/retry_worker.py:18`.
The tasks section shows 4 of 6, and flags the fifth task: ticked, but
`tests/test_retry_worker.py` is not in the repository.

Request: "explain ADR 7", where `decisions/0007-queue-retries.md` has the same content but no
status line, no date and no task list. Result: the same page in English, a "status not stated"
badge, no tasks section, cards without a "Tasks" field, and the disagreements (the cron job is
still there; `workers/dead_letter.py` does not exist) in the "ADR and repository" block of
section 4. The closing note names the four missing parts.
