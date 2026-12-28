# The form of an entry

The page is built from these forms, so they matter. An empty section is left out.

```markdown
---
day: 2026-03-14
until: 2026-03-14T18:11+01:00
---

# Saturday 14 March 2026: the day the cache lied

## The day in three sentences
```

`until` is the time of the last message taken into account, with its offset. In French: `jour`,
`jusqu_a`, and `# Samedi 14 mars 2026 : …`.

Each section has a **kind**, set in `journal.json`, which decides how it is drawn. A heading that is not
listed there is drawn as `text`.

| Kind | Default heading (en / fr) | Content and form |
| --- | --- | --- |
| `summary` | The day in three sentences / Le jour en trois phrases | what was wanted, what was obtained; shown under the title |
| `timeline` | The thread / Le fil | the steps in order, changes of mind included. `- **18:32, a title.** Text` puts the time in the margin; `### 14:00 to 18:30: a chapter` groups them; `![caption](path)` alone in its paragraph shows an image. A step that names a batch shows its sheet |
| `gallery` | Image batches / Les planches | one table, no empty line inside, `[16](…/sheet.jpg)` in the first column, then number of images, what was sought, verdict. No batch left out, even a failed one |
| `failures` | What failed / Les ratés | `- **What.** What was learned` |
| `quotes` | Quotes / Les phrases | `> “…”` or `> « … »`, then a paragraph with the time and the context |
| `compare` | Worth showing / À montrer | a table `Before \| After`, one image or clip in each cell, drawn side by side |
| `figures` | Figures / Les chiffres | tries, costs, durations, only when known; say "estimate" when it is one |
| `ideas` | Ideas / Idées | `- **An angle.** For a video, an article…` |
| `todo` | To complete / À compléter | questions still without an answer |
| `text` | any other heading | paragraphs, lists, tables |

## The index, `journal/README.md`

Two tables feed the home page:

- **The days / Les jours**: `[14 March](2026-03-14.md)`, what happened, then any number of columns of
  counts. Their headers become the captions of the card ("78 images · 1 panel").
- **Stories to tell / Les histoires à raconter**: story, what carries it, days, ready. "Yes" or "Oui"
  marks a story ready to tell.
