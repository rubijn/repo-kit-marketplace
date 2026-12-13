# Changelog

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
