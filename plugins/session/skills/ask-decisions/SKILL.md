---
name: ask-decisions
description: Put a list of pending decisions to the user one at a time, each in its own question dialog with context, a recommended answer and alternatives. Use when the user runs the ask-decisions skill, optionally with a file path and a section such as §13.
argument-hint: "[path] [§section | heading]"
disable-model-invocation: true
allowed-tools: ["AskUserQuestion", "Read", "Glob", "Grep", "Edit"]
---

Walk a list of decisions that already exists, one `AskUserQuestion` dialog per decision, then
recap. This skill does not discover decisions: for a vague plan, use an
interview skill such as `grill-me` first.

Read `references/question-format.md` before the first question. Every question follows it.

## 1. Find the list

`$ARGUMENTS` is `[path] [§<n> | <heading text>]`.

- **No argument:** your previous reply. Take the last numbered list in it whose items carry a
  recommendation (`Recommandé :`, `Recommended:`), or that sits under a heading naming decisions
  ("Décisions pour toi", "Open decisions", "To validate").
- **A path:** that file. `§13` matches the heading numbered 13; other text matches a heading by
  substring. With no section, take the section named like an open-decisions section, as above.
- **A path, and your last reply also has a list:** the file wins. Say so in one line.
- **No list found:** say what you searched (the reply, or the file and section) and stop. Never
  invent decisions.

Say in one line how many decisions you found, and where. For each item, read the facts it needs
from the files the source cites (`Read`, `Grep`). Do not dispatch sub-agents.

## 2. Order

Source order, except that an item another one depends on moves before it. The moved question's
context says why ("asked first: item 4 depends on it").

## 3. Ask one decision per call

Exactly one question per `AskUserQuestion` call: each answer can change what comes next.

- `<total>` counts the whole list and stays as announced, even when items are skipped.
- Option 1 is the item's own recommendation. Then the alternatives the item names, then the
  obvious opposite.
- **Sub-items with their own treatment each** (a list of accounts, each with its own fate): ask
  the item as a whole first, with the list in the context. Options: "Accept the list
  (Recommended)", "Review one by one", "Reject". On "Review one by one", ask one question per
  sub-item, numbered `Q6.1/8`, `Q6.2/8`. Use one `multiSelect` question instead only when the
  sub-items share one yes/no attribute and there are 4 or fewer.

After each answer, echo it in one line (`Q3/8 SCP → Yes, after M14`), then re-read the items
left. An answer that removes an item: skip it, say so in one line, record it as "n/a". An answer
that changes an item's options: rewrite them before asking.

## 4. Free text, notes, discussion

- **Free text** is the answer, verbatim. If it does not settle the item ("depends on X"), ask one
  follow-up dialog for that item only, then go on.
- **Notes** (`annotations`) stay beside the answer.
- **The user wants to discuss** (they chose "Chat about this", or answered with a question):
  discuss in plain text. Then print `Resume: Q<n>/<total> — <title>`, and either record the
  outcome they stated, or ask the item again with the discussion folded into its context.

## 5. Recap, then write-back

Print a table: `#`, decision, answer, how it was given (option, free text, discussion, n/a), notes.

When the source is a file, ask one last dialog: "Write into `<path>` §<n> (Recommended)", "Show
the diff first", "No". On write, `Edit` only the source section: record each answer there, in
the file's language and style. For an ADR, the section becomes the dated decisions taken. Change
nothing outside it, and change `Status` only if the user asks in this dialog's free text. On
"Show the diff first", show the exact replacement, then ask again with "Write" and "No".

When the source is your reply, write nothing.

## 6. Language

Questions, labels, descriptions, the recap and the fixed labels above go in the user's language.
The source list's language is the fallback.

## 7. Without `AskUserQuestion`

If the tool is not available (Codex, a headless run): one question per message in plain text,
same anatomy, options numbered `1.` to `4.` with the recommended one first, then a last line
"Or answer freely." in the user's language. Wait for the reply before the next question. Never
fall back to the whole list at once: that is the format this skill replaces.
