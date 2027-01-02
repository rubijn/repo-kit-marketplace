---
name: idea
description: Write an idea down in the current repository, as one numbered file in docs/ideas/ with a status and a date to read it again, so that it is neither lost nor taken for a decision. Use when the user runs the idea skill followed by an idea, or says "note the idea", "note this idea", "keep this idea for later", "I have an idea, write it down", "note l'idée", "note cette idée", "garde cette idée", even when the sentence was dictated and goes on with the idea itself. Not for a task to do (a todo), nor for a decision already taken (a decision record), nor when the user only discusses an idea without asking to keep it.
argument-hint: "{the idea}"
allowed-tools: ["Read", "Write", "Edit", "Glob", "Grep", "AskUserQuestion", "Bash(git rev-parse:*)", "Bash(git branch --show-current)", "Bash(date:*)"]
---

Write one idea down, fast, and go back to what the user was doing. An idea is a few lines nobody has
decided yet. This skill keeps it; it does not research it, plan it or start it.

`$ARGUMENTS` is the idea, in the user's own words. When it is empty, take the idea the user just
described in the conversation. When there is none, ask for it in one sentence and stop.

## 1. Find the folder

The folder is `docs/ideas/` at the git top level of the working directory
(`git rev-parse --show-toplevel`). When the user names another repository, use that one, if its
path is known for certain; otherwise ask. Outside a git repository, ask where to write.

Then read, when they exist:

- `docs/ideas/README.md`: the repository's own form. It wins over the template: extra lines it asks
  for (a zone, an owner) are filled in, and its rules are followed.
- The first line, the status and the `Revisit` line of every `docs/ideas/NNNN-*.md`.

**Same idea already there:** do not create a second file. Add what is new to the existing one, under
a line with today's date, and say so. A dropped idea stays dropped: tell the user why it was dropped
and ask whether to open it again.

## 2. Write the file

Path: `docs/ideas/NNNN-<kebab-slug>.md`, four digits, the next free number, `0001` in a new folder.
The slug is short and in English, unless the files already there use another language. The form is
[`references/templates/idea.template.md`](references/templates/idea.template.md).

- **Language:** the one of the ideas already there; otherwise the one of `AGENTS.md` or `README.md`;
  otherwise the user's. In French the lines are `Statut`, `Date`, `Relire`, `Devenue`, and a new idea
  is `Brute`.
- **Title:** the idea in one sentence that still makes sense in six months, without the conversation.
- **Status:** `Raw`. **Became:** `—`.
- **Revisit:** the date or the event the user gave; otherwise today plus 14 days.
- **The idea:** two to five lines, faithful to what the user said. Repair dictation errors only when
  the meaning is certain. Otherwise keep the words and say that they are unclear.
- **Why it is worth keeping**, **Missing to decide:** from what the user said or from the
  conversation. When neither says it, write "not said yet". Never invent a reason, a figure, a
  solution or a next step.

An idea is as visible as its repository. When it names something private (a customer, a person, an
internal system, a secret) and the repository is public or may be shared, say so and ask before
writing. Never write a secret.

Ask nothing else before writing: the file is short and easy to correct.

## 3. Answer

In the user's language, at most four lines: the number with its title, the path, the revisit date
(and that it is the default when the user gave none), and what is marked "not said yet". When the
current branch is not the default one, name it: the file is in that working tree, not committed.

When this was the first idea of the repository and `AGENTS.md` does not name `docs/ideas/`, offer in
one line to add it there. Do not edit it unasked.

Then go back to the work in progress.

## Never

- Commit, push, or open a request: the file waits for the user's next commit.
- Start on the idea, or change the status of an idea without being asked.
- Write several ideas in one file: one file each, numbered in the order the user gave them.
