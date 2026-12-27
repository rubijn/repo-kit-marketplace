# Agent section for `CLAUDE.md` / `AGENTS.md`

## Where it goes

- Write it to whichever of `CLAUDE.md` and `AGENTS.md` exists at the project root — both if both.
  If neither exists, ask which to create; do not create both by default.
- Markers present (`<!-- linked-repos:start -->` / `<!-- linked-repos:end -->`) → replace
  everything between them, markers included. Never append a second copy.
- No markers → append at the end of the file, after one blank line.
- No markers, but a hand-written section already covers `context.json` (a heading naming it, such as
  `## Linked repositories (context.json)`) → show it and ask: replace it with the
  generated section, or leave both. Never delete it silently.

## Template

Fill `<entries>` with one item per key of `context.json` only (never a key of
`context.local.json`: the section is committed), in `context.json` order: `` `<key>` `` (plus
`` (`<name>`) `` when `name` differs), then a space and `— readonly` or `— writable`. Drop the line entirely
if `context.json` declares nothing. The result stays under 20 lines.

```markdown
<!-- linked-repos:start -->
## Linked repositories (`context.json`)

Declared: <entries>.

A git-ignored `context.local.json` may add personal entries; read it if present.

When the user names one of these projects (by key or `name`):

1. Resolve its `local`: a literal path, or `${VAR}` read from this project's root `.env`
   (relative paths are relative to this project's root). Missing variable or directory: say so,
   do not guess a path.
2. Read that repo's `CLAUDE.md` / `AGENTS.md` before anything else in it.
3. `readonly` (default `true`): never write to that repo. Check out, pull, or fetch nothing
   unless asked.
4. Do not follow that repo's own `context.json` unless asked.

Do not edit `context.json`, `context.local.json` or `.env` by hand — ask the user to run the `linked-repos` skill (`update`).
<!-- linked-repos:end -->
```

## Example

```markdown
Declared: `billing-api` — writable, `network-account` — readonly.
```
