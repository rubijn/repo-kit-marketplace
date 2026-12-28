# Configuration: where a setting and a secret live

One convention for every skill of this marketplace. A component never invents its own file.

## Settings

A setting is a path, an id, a URL, a switch or a list. It is one flat `UPPER_SNAKE_CASE` key,
prefixed with the skill's name, in a `config.json`. Levels, lowest precedence first; a higher
level replaces the whole value:

| # | Level | File | Written by |
| --- | --- | --- | --- |
| 1 | code default | in the script | the skill |
| 2 | plugin default | `<plugin>/config.json` | the plugin, committed |
| 3 | skill default | `<plugin>/skills/<skill>/config.json` | the plugin, committed |
| 4 | marketplace, user | `~/.config/ai/repo-kit/config.json` | the user |
| 5 | plugin, user | `~/.config/ai/repo-kit/<plugin>/config.json` | the user |
| 6 | skill, user | `~/.config/ai/repo-kit/<plugin>/<skill>/config.json` | the user |
| 7 | environment | a variable named like the key (JSON text when the value is not a string) | shell, CI |
| 8 | argument | a script option | the caller |

`repo-kit` is the marketplace name of the catalog, `<plugin>` the plugin name: both are
immutable, so the paths never move. A skill vendored into another marketplace keeps reading
the same user files, under these names.

| Key | File | Meaning |
| --- | --- | --- |
| `LINKED_REPOS_EDITOR` | `repo-kit/repo-tools/linked-repos/config.json` | the command `open-editor` runs: a string split like a shell would (`"zed -n"`) or a list (`["zed", "-n"]`); default `cursor` |
| `LINKED_REPOS_WORKTREES` | same | `{"new": [...], "add": [...]}`: how an editor with no preset opens several folders |
| `LINKED_REPOS_FORGES` | same | `{"git.example.com": "github"}`: host to `github` or `gitlab`, for `open-repo` |
| `COMMIT_MR_SKIP_CONFIRM` | `repo-kit/repo-tools/commit-mr/config.json`, this file only | `true`: `commit-mr` no longer asks before it commits, pushes and opens the request, in every repository; default `false` |
| `COMMIT_MR_SKIP_REPOS` | same | `["git.example.com/group/project"]`: the same, for these repositories only |
| `COMMIT_MR_ASK_REPOS` | same | repositories that still ask when every repository is allowed |

The three `COMMIT_MR_` keys are a consent, not a preference: they are written by
`commit_consent.py` on the user's own answer, and read from that one file, never from the
environment or a shipped default, which a repository could set.

Read and write them with the resolver, never by hand-parsing a file:

```bash
C="${CLAUDE_SKILL_DIR}/scripts/ai_config.py"
python3 -I "$C" set  repo-kit [<plugin> [<skill>]] --key K --value V
python3 -I "$C" path repo-kit [<plugin> [<skill>]]           # the file of that level
```

A skill's own script shows its resolved settings and where each comes from, for example
`python3 -I "${CLAUDE_SKILL_DIR}/scripts/linked_config.py" show`.

Directories are created mode 700 and files mode 600. `AI_CONFIG_HOME` replaces `~/.config/ai`
as a whole, for tests and containers; `XDG_CONFIG_HOME` is not read.

## Secrets

A token, an API key or a password is never a setting. A key ending in `_TOKEN`, `_API_KEY`,
`_SECRET`, `_PASSWORD` or `_PRIVATE_KEY` found in a `config.json` is an error. A secret lives in
one JSON file per service, mode 600, that the user fills in their own editor:
`~/.config/ai/<service>/default.json`, or `<profile>.json`.

| Service | File | Content |
| --- | --- | --- |
| GitLab | `~/.config/ai/gitlab/default.json` | one entry per instance, keyed by its base URL: `{"https://gitlab.example.com": {"token": "", "user_id": 0, "default": true}}`. Read by `gitlab_auth.py`; `$AI_GITLAB_CONFIG` names another file. Optional: without it, `glab` uses its own login |

`ai_config.secrets()` looks for a key in the environment, then asks the `accounts` command when one
is installed and knows the connection `<service>/<profile>` (`accounts get <service>/<profile>
--json` writes `{"VARIABLE": "value"}`, exit code 2 for a connection it does not know), then reads
the file. The command is optional; `AI_ACCOUNTS=off` turns it off. `gitlab_auth.py` reads its own
file, which holds several instances, and does not ask it.

A variable of the same name overrides a key, which is how CI works with no file. A secret file
readable by other users is refused: `chmod 600` it. No component asks for a secret in chat,
prints one, or reads such a file with `cat`, `source` or the `Read` tool: the script that needs
the secret reads it in-process.

## State

Generated data (caches, locks, generated files) is not configuration: it goes to
`~/.local/state/ai/repo-kit/<plugin>/<skill>/`.
