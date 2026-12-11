# Commit message

The single source of the message rules. The `commit` and `commit-mr` skills both read this file.

Follow Conventional Commits:

```
<type>(<optional scope>): <short description>

<optional body>

<optional footer>
```

**Allowed types**: `feat`, `fix`, `docs`, `style`, `refactor`, `perf`, `test`, `build`, `ci`, `chore`

- Description: under 72 characters, lowercase, imperative mood.
- Scope: the affected area, e.g. `feat(auth):`, `fix(api):`.
- Body: include only when the "why" isn't obvious from the description.
- Footer: add `BREAKING CHANGE:` for breaking changes; reference issues with `Closes #<id>`.
- A repository's own instructions (`AGENTS.md`, `CLAUDE.md`) win over this file when they set
  other types, scopes or a language.
- Add the attribution lines the session requires, if any, and no other.
