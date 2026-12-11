"""Open several folders in one editor window: a git repository and all its worktrees
(`open-editor --worktrees`), or every checkout of a context.json (`open-editor --all`).

How an editor takes several folders differs, so each one has a preset, chosen by the
basename of the editor command's first word:

- Zed, Sublime Text: every folder in one call, `-n` for a new window, `-a` to add to the
  open one (`--add`). Zed reopens the window with its folders on its own.
- VS Code and its forks (Cursor, VSCodium, Windsurf): a `.code-workspace` file listing the
  worktrees is written to ~/.local/state/ai/repo-kit/repo-tools/linked-repos/workspaces/ and opened. It is rewritten on every
  run, so a removed worktree drops out; the editor reloads its folders when the file
  changes, and its other keys (`settings`, `extensions`...) are kept.

Any other editor: set `LINKED_REPOS_WORKTREES` in ~/.config/ai/repo-kit/repo-tools/linked-repos/config.json,
`{"new": ["myeditor", "--new-window"], "add": ["myeditor", "--add"]}`, to which the
folders are appended. Without it, only the main checkout is opened.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

# Generated files, not configuration: kept with the other state of this skill.
WORKSPACES = Path("~/.local/state/ai/repo-kit/repo-tools/linked-repos/workspaces").expanduser()

# flags appended after the editor's own executable; "workspace": open a .code-workspace file
PRESETS: dict[str, dict] = {
    "zed": {"new": ["-n"], "add": ["-a"]},
    "subl": {"new": ["-n"], "add": ["-a"]},
    **{name: {"workspace": True} for name in
       ("code", "code-insiders", "cursor", "codium", "windsurf")},
}


def list_worktrees(repo: Path) -> list[dict]:
    """The checkouts of the repository `repo` is in, main first: [{"path", "branch"}].

    Bare entries and worktrees whose directory is gone (prunable) are skipped.
    """
    result = subprocess.run(["git", "-C", str(repo), "worktree", "list", "--porcelain"],
                            capture_output=True, text=True)
    if result.returncode != 0:
        return []
    return parse_porcelain(result.stdout)


def parse_porcelain(output: str) -> list[dict]:
    """Parse `git worktree list --porcelain` into [{"path", "branch"}], keeping usable ones."""
    worktrees: list[dict] = []
    for block in output.strip().split("\n\n"):
        fields: dict[str, str] = {}
        for line in block.splitlines():
            key, _, value = line.partition(" ")
            fields[key] = value
        if "worktree" not in fields or "bare" in fields or "prunable" in fields:
            continue
        path = Path(fields["worktree"])
        if not path.is_dir():
            continue
        branch = fields.get("branch", "").removeprefix("refs/heads/")
        if not branch:
            branch = "detached " + fields.get("HEAD", "")[:8]
        worktrees.append({"path": path, "branch": branch})
    return worktrees


def preset_for(editor: list[str], config: dict | None) -> dict | None:
    """How `editor` opens several folders: the config's `worktrees`, else a known preset.

    Returns {"new": argv, "add": argv} (full commands, folders to append) or
    {"workspace": argv} (command to append a .code-workspace file to), or None.
    """
    if config is not None:
        return config
    flags = PRESETS.get(Path(editor[0]).name)
    if flags is None:
        return None
    if flags.get("workspace"):
        return {"workspace": [editor[0]]}
    return {mode: [editor[0], *flags[mode]] for mode in ("new", "add")}


def validate_config(value: object, source: Path) -> dict | None:
    """Check the `worktrees` key of the config file: {"new": [...], "add": [...]} of strings."""
    if value is None:
        return None
    ok = (isinstance(value, dict) and set(value) == {"new", "add"}
          and all(isinstance(argv, list) and argv and all(isinstance(a, str) for a in argv)
                  for argv in value.values()))
    if not ok:
        sys.exit(f"{source}: 'worktrees' must be {{\"new\": [\"cmd\", ...], \"add\": [\"cmd\", ...]}}.")
    return value


def workspace_file(main: Path, kind: str = "") -> Path:
    """Where the .code-workspace file of the repository whose main checkout is `main` lives.

    `kind` tells two files of one repository apart: "" for its worktrees, "linked" for
    `--all`, the project and its linked repos.
    """
    digest = hashlib.sha1(str(main).encode()).hexdigest()[:8]
    stem = f"{main.name}-{kind}" if kind else main.name
    return WORKSPACES / f"{stem}-{digest}.code-workspace"


def write_workspace(target: Path, worktrees: list[dict]) -> None:
    """Write the folders of `target`, keeping every other key of an existing file."""
    data: dict = {}
    if target.is_file():
        try:
            loaded = json.loads(target.read_text())
            data = loaded if isinstance(loaded, dict) else {}
        except json.JSONDecodeError:
            data = {}  # VS Code allows comments; a file we cannot parse is rewritten
    data["folders"] = [{"path": str(w["path"]), "name": f"{w['path'].name} ({w['branch']})"}
                       for w in worktrees]
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def command(editor: list[str], config: dict | None, worktrees: list[dict], add: bool,
            kind: str = "") -> list[str]:
    """The command that opens `worktrees` (first one first) in `editor`, writing a workspace file if needed.

    `worktrees` is any list of {"path", "branch"}: a repository's worktrees, or with
    `kind="linked"` the checkouts of a context.json.
    """
    folders = [str(w["path"]) for w in worktrees]
    preset = preset_for(editor, config)
    if preset is None:
        print(f"'{Path(editor[0]).name}' has no multi-folder preset: opening the first folder only. "
              f"Set 'worktrees' in the config to open them all.", file=sys.stderr)
        return [*editor, folders[0]]
    if "workspace" in preset:
        target = workspace_file(worktrees[0]["path"], kind)
        write_workspace(target, worktrees)
        print(f"Workspace file: {target}")
        return [*preset["workspace"], str(target)]
    return [*preset["add" if add else "new"], *folders]
