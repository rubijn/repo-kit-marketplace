### Question format

Every question put to the user through `AskUserQuestion` follows these rules.

- **Each question stands alone.** The user sees only the dialog, not your earlier messages. Write
  the `question` as `Q<n>/<total> — <short title> ? Context: <context>`, with `Context:`
  translated (`Contexte :` in French). The skill's own instructions say what `<total>` counts.
  The context is what the user needs to decide: what exists today, what the choice changes, and
  any fact you found. Keep it to a few sentences.
- **`header`** is the topic in at most 12 characters, for example `SCP` or `State lock`.
- **Options:** 2 to 4 concrete answers. Each has a `label` of 1 to 5 words and a `description`
  that says what the answer means and what it costs. Put your recommended answer first and end
  its label with `(Recommended)`, translated into the language of the conversation
  (`(Recommandé)` in French). Do not add an "Other" option: the tool adds a free-text answer
  itself.
- **A question with no natural set of answers** (a name, a number, a free description): still
  propose 2 to 4 plausible candidates. The user types their own answer in the free-text field.
- **`multiSelect: true`** only when the answers are not mutually exclusive.
- **`preview`** only when the options are code or configuration to compare side by side, for
  example two `backend` blocks. Never with `multiSelect`: the tool shows previews for
  single-select questions only.
- **Language:** write questions, labels and descriptions in the language the user writes in.
