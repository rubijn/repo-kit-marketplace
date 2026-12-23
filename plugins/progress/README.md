# progress

Follow a long job from Claude Code. A line above the prompt says where the job is, and the
`/progress` command opens a pane with its items, its meters and its links. The job itself can be
anything: a script, a batch of agents, a migration. It only has to write one small JSON file.

```bash
/plugin install progress --marketplace rubijn/repo-kit-marketplace
```

This plugin is a mod: it draws in the interface of Claude Code and has no skill. Codex does not
load it.

## The file

By default `tmp/progress.json`, in the folder the session started in; the `file` option of the
plugin changes it. Keep it out of git. Only `title` is required:

```json
{
  "title": "Batch 7",
  "step": "review",
  "current": { "label": "services", "done": 8, "total": 20 },
  "overall": { "label": "services", "done": 148, "total": 400 },
  "meters": [{ "label": "weekly credits", "percent": 42 }],
  "items": [{ "name": "billing-api", "state": "running", "note": "second try" }],
  "links": [{ "label": "PR 12", "url": "https://git.example.com/pull/12", "state": "done" }],
  "finished": false
}
```

`state` is `waiting`, `running`, `done`, `failed` or `skipped`. Write the file to a temporary name
and rename it, so that it is never read half written.

## What it does

- It reads the file every 3 seconds. It writes nothing, starts no process and uses no network.
- A running job whose file has not changed for 15 minutes shows "no news for 15 min".
- A finished job leaves the line after 15 minutes. `Hide` removes the line; `/progress` brings it
  back.
- Only `https` links are shown.
