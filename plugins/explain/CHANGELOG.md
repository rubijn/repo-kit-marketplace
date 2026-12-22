# Changelog

## 0.3.0

- **Renamed:** the `explain-adr` skill is now `adr-explain`, so that the skills about decision
  records share the `adr-` prefix. Nothing else changes in it. The former command is gone.
- New skill `adr-brief`: one decision record (ADR) in the terminal, as a one-screen brief (status,
  the decision in one sentence, before/after table, how it works, risks, what is left to decide).
  The reader opens a part with its letter, then its exact text. Read-only, writes no file.

## 0.2.0

- New skill `explain-adr`: one decision record (ADR) as an interactive page with a fixed shape
  (steps, before/after diagram of the system, one card per element the record names, options,
  stakes, tasks). Read-only on the record; no CDN.
- `render.py` (the three HTML skills): a label under `visibility: hidden` is no longer counted
  as overlapping, and with `--exercise` a control hidden by an earlier one is skipped, not
  failed.

## 0.1.1

- README: credits for the work these skills adapt.

## 0.1.0

- First release: the `explain-text`, `explain-diagram` and `explain-webpage` skills.
