---
name: explain-text
description: Explain a topic, a repository or source code in controlled, plain written language (simplified technical English in the style of ASD-STE100, applied in the language of the request) — writes explanation.md under .ai/explain/{topic}/ with a fixed structure (in short, parts, how it works, limits) and file:line sources. Use when the user asks for a simplified, controlled-language, STE or ASD-STE100 written explanation, or a "plain text / written explanation" file of something. Do not use for an ordinary "explain X" answered in chat.
argument-hint: <topic | path | repo> [--strict]
allowed-tools: ["Read", "Grep", "Glob", "Write", "Edit", "Skill(humanizer)", "Bash(uv run:*)"]
---

Explain `$ARGUMENTS` in short, plain sentences. The file is a discardable artifact written
for this one question: optimise it for the reader now, not for maintenance.

## Workflow

1. **Input.** `$ARGUMENTS` is a topic, a file or directory path, or a repository, plus an
   optional `--strict`. If nothing is left after removing the flag, ask what to explain and
   stop. If it is a remote URL, ask for a local clone.
2. **Mode.** Default: *close to the standard* — the soft limits. `--strict`: the full limits.
   Both are in [references/style.md](references/style.md); read it before writing.
3. **Language.** Write in the language of the request and apply the rules in that language.
   Do not name the standard in the output unless the user asks.
4. **Output dir.** `OUT=.ai/explain/<topic-slug>/` under the current directory — slug in
   lowercase ASCII kebab-case, at most 40 characters. Reuse it if it exists; overwrite
   `explanation.md` only.
5. **Read before writing.** For code, read the code first. Cite `file:line` for every
   important claim. Invent no number: a value comes from the code, or the text says it was
   not checked.
6. **Write** `OUT/explanation.md` with the four sections of the style guide, in that order.
7. **Humanize.** If the `humanizer` skill is available, run it on `OUT/explanation.md` in
   file mode; otherwise apply its rules by hand: no inflated or promotional words, no
   filler, no reflex groups of three, no habitual em dashes, no vague attribution ("experts
   say"), no closing line that restates what was just said. Change the prose only — never
   code, names, values or `file:line` citations — and add no fact. On any conflict,
   [references/style.md](references/style.md) wins: sentence limits, one idea per sentence,
   one term per meaning, the four sections. No added personality or varied rhythm here.
8. **Self-check:**

   ```bash
   uv run "${CLAUDE_SKILL_DIR}/scripts/check_text.py" OUT/explanation.md [--strict]
   ```

   It lists sentences over the length limits and a too-long first section. Rewrite them —
   split the sentence, do not drop the content — and run it again. Then reread the text
   yourself for the rules a script cannot check: one idea per sentence, active voice,
   one term for one meaning, no vague phrase.
9. **Answer.** Paste the *in short* section, then give the absolute path of
   `explanation.md`. Say the folder is disposable.

## Rules

- Publish nothing online: no upload, no share link, no artifact publishing.
