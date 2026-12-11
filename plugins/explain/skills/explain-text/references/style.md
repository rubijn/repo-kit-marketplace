# Writing rules

The rules come from ASD-STE100, the controlled English written for aircraft maintenance
manuals. The standard is for English; apply the same rules in the language of the request.
Never name the standard in the output unless the user asks.

## Two modes

The full standard is strict enough to make some explanations stiff. The default mode goes
most of the way — roughly 80 % — and keeps the rules that buy the most clarity.

| Rule | Default (close to the standard) | `--strict` |
| --- | --- | --- |
| Length of a step (numbered list item) | 25 words max | 20 words max |
| Length of a descriptive sentence | 30 words max | 25 words max |
| One idea per sentence | yes | yes |
| Voice and tense | active, present; passive allowed when the actor is unknown or irrelevant | active, present only |
| One term = one meaning | yes | yes |
| Define each technical term at first use | yes | yes |
| One action per step | yes | yes |
| Paragraph length | up to 4 sentences | up to 3 sentences |
| Words with several meanings ("run", "set", "handle") | avoid when a precise verb exists | replace every time |

A word is anything separated by spaces; `inline code` counts as one word.

## Rules for every sentence

- **One sentence, one idea.** Two ideas → two sentences.
- **Active voice, present tense.** "The loader reads the file", not "The file is read".
- **One term, one meaning.** Define a technical term the first time, then use that term and
  no synonym. If the code calls it `block_size`, the text says `block_size` every time —
  not "context length" in one place and "window" in another.
- **Steps are numbered lists, one action each.** Start with the verb.
- **No metaphor, no vague phrase** ("in a way", "basically", "it should be noted that",
  "kind of", "and so on"). Say the thing.
- **Concrete over abstract.** Name the function, the file, the value.

## Structure

Four sections, in this order, with headings in the language of the request:

1. **In short** — two sentences at most: what it is, and what it is for.
2. **The parts** — a table with two columns, *part* and *role*. One row per component,
   class or file that matters. A role is one short sentence.
3. **How it works** — the steps in the order they happen, as a numbered list.
4. **Limits** — what it does not do, and what can fail.

Then a short **Sources** list: the `file:line` references used above.

## Accuracy

- Read the code before writing about it. Cite `file:line` for every important claim
  (`model.py:42`), inline, right after the claim.
- Invent no number. A value comes from the code (cite it) or from the request. Otherwise
  write that it was not checked.
- When you are not sure how something behaves, write that, in one sentence, in *Limits*.

## Example (default mode, fictional project)

> **In short.** `sync.py` copies new flight logs from the aircraft server to an S3 bucket.
> It runs once per landing (`sync.py:12`).
>
> **How it works**
>
> 1. Read the bucket name from `BUCKET` (`sync.py:20`).
> 2. List the log files newer than the last upload (`sync.py:31`).
> 3. Upload each file with a retry limit of `MAX_RETRIES` (`sync.py:44`).
