"""Shared core of the linked-repos launchers (open-editor, open-dir, open-repo).

Finds the project's `context.json` (nearest one, from the current directory upwards),
resolves each entry's `local` the way the `linked-repos` skill does — `${VAR}` from
the root `.env`, process environment as fallback, relative paths taken from the project
root — and offers a curses picker over the entries. The project itself is listed first,
as "(this project)".

Each launcher supplies one function, `target(entry) -> (value, error)`, that says what
opening an entry means (a local path for an editor, a web URL for GitLab or GitHub) and whether it
can be opened at all.
"""

import argparse
import json
import os
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

PLACEHOLDER = re.compile(r"^\$\{(\w+)\}$")

Target = Callable[[dict], tuple[str | None, str | None]]


def find_root(start: Path) -> Path | None:
    """Return the first directory from `start` upwards that holds a context.json."""
    for directory in (start, *start.parents):
        if (directory / "context.json").is_file():
            return directory
    return None


def load_env(path: Path) -> dict[str, str]:
    """Parse a dotenv file: KEY=VALUE lines, comments and blanks skipped, quotes stripped."""
    env: dict[str, str] = {}
    if not path.is_file():
        return env
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip().removeprefix("export ").strip()
        env[key] = value.strip().strip('"').strip("'")
    return env


def resolve_local(local: str, env: dict[str, str], root: Path) -> tuple[Path | None, str | None]:
    """Resolve an entry's `local` field. Returns (path, error); the path may not exist."""
    match = PLACEHOLDER.match(local)
    if match:
        var = match.group(1)
        value = env.get(var) or os.environ.get(var)
        if not value:
            return None, f"missing {var} in .env"
        local = value
    # context.json: a relative path is relative to the project root, not to the cwd.
    return (root / Path(local).expanduser()).resolve(), None


def git(path: Path, *args: str) -> str | None:
    """Run `git -C path args` and return stripped stdout, or None on failure."""
    result = subprocess.run(["git", "-C", str(path), *args], capture_output=True, text=True)
    return result.stdout.strip() if result.returncode == 0 else None


def git_toplevel(path: Path) -> Path:
    """The git repo `path` is in, or `path` itself outside any repo."""
    return Path(git(path, "rev-parse", "--show-toplevel") or path)


def project_entry(root: Path) -> dict:
    """The entry for the project itself, listed first."""
    return {"key": ".", "name": "(this project)", "path": root, "error": None,
            "url": None, "branch": None, "readonly": False}


def load_entries(root: Path) -> list[dict]:
    """The project itself, then every context.json dependency.

    Each entry: key, name, path (existing directory or None), error (why path is None),
    url, branch, readonly — the last three as declared in context.json.
    """
    data = json.loads((root / "context.json").read_text())
    env = load_env(root / ".env")

    entries = [project_entry(root)]
    for key, repo in data.get("dependencies", {}).items():
        path, error = resolve_local(repo.get("local", ""), env, root)
        if path is not None and not path.is_dir():
            path, error = None, f"missing directory ({path})"
        entries.append({"key": key, "name": repo.get("name", key), "path": path, "error": error,
                        "url": repo.get("url"), "branch": repo.get("branch"),
                        "readonly": repo.get("readonly", True)})
    return entries


def _pick(stdscr, rows: list[tuple[dict, str, bool]], title: str) -> dict | None:
    import curses

    curses.curs_set(0)
    curses.use_default_colors()
    curses.init_pair(1, curses.COLOR_BLACK, curses.COLOR_WHITE)
    curses.init_pair(2, curses.COLOR_RED, -1)

    selectable = [i for i, (_, _, ok) in enumerate(rows) if ok]
    cursor = selectable[0]
    top = 0

    while True:
        height, width = stdscr.getmaxyx()
        visible = max(1, height - 3)
        if cursor < top:
            top = cursor
        elif cursor >= top + visible:
            top = cursor - visible + 1

        stdscr.erase()
        stdscr.addnstr(0, 0, f"{title}: Up/Down to move, Enter to open, q to quit", width - 1)
        for screen_row, i in enumerate(range(top, min(len(rows), top + visible)), start=2):
            _, text, ok = rows[i]
            attr = curses.color_pair(1) if i == cursor else curses.A_NORMAL if ok else curses.color_pair(2)
            stdscr.addnstr(screen_row, 0, text, width - 1, attr)
        stdscr.refresh()

        key = stdscr.getch()
        if key in (curses.KEY_UP, ord("k")):
            cursor = next((i for i in reversed(selectable) if i < cursor), cursor)
        elif key in (curses.KEY_DOWN, ord("j")):
            cursor = next((i for i in selectable if i > cursor), cursor)
        elif key in (curses.KEY_ENTER, ord("\n"), ord("\r")):
            return rows[cursor][0]
        elif key in (ord("q"), 27):  # 27 = Esc
            return None


def run(prog: str, description: str, target: Target, opener: Callable[[str, argparse.Namespace], None],
        parser: argparse.ArgumentParser | None = None,
        standalone: Callable[[Path], Path] | None = None) -> int:
    """Common CLI: [target] | --list | --root DIR, then hand the chosen value and the args to `opener`.

    `standalone`: when no context.json is found upwards (and no --root is given), the only
    entry is `standalone(cwd)` instead of failing — `git_toplevel` or `Path` (the cwd itself).
    """
    parser = parser or argparse.ArgumentParser(prog=prog, description=description)
    parser.add_argument("target", nargs="?", help="entry key or name to open directly, no menu")
    parser.add_argument("--root", type=Path, help="project root holding context.json (default: search upwards)")
    parser.add_argument("--list", action="store_true", help="print every entry and what it opens, open nothing")
    args = parser.parse_args()

    root = args.root.resolve() if args.root else find_root(Path.cwd())
    if root is not None and (root / "context.json").is_file():
        entries = load_entries(root)
        source = root / "context.json"
    elif standalone and not args.root:
        root = standalone(Path.cwd())
        entries = [project_entry(root)]
        source = root
    else:
        print("No context.json here or in any parent directory — run the linked-repos skill (init).",
              file=sys.stderr)
        return 1

    name_w = max(len(e["name"]) for e in entries)
    rows = []
    for entry in entries:
        value, error = target(entry)
        tail = value if value else error
        if value and entry["readonly"]:
            tail += " [readonly]"
        rows.append((entry, f"{entry['name']:<{name_w}}  {tail}", value is not None))

    if args.list:
        for _, text, _ in rows:
            print(text)
        return 0

    if args.target:
        choice = next((e for e in entries if args.target in (e["key"], e["name"])), None)
        if choice is None:
            print(f"No entry '{args.target}' in {source}.", file=sys.stderr)
            return 1
    elif len(entries) == 1:
        choice = entries[0]  # nothing to pick from
    else:
        if not any(ok for _, _, ok in rows):
            print("No entry can be opened — check .env (see .env.example).", file=sys.stderr)
            return 1
        if not sys.stdin.isatty():
            print("No terminal for the menu — pass an entry key, or use --list.", file=sys.stderr)
            return 1
        try:
            import curses  # not in Windows' stdlib: `pip install windows-curses` for the menu
        except ImportError:
            print("No curses module for the menu — pass an entry key, use --list, "
                  "or `pip install windows-curses`.", file=sys.stderr)
            return 1
        choice = curses.wrapper(_pick, rows, f"{root.name} — {prog}")
        if choice is None:
            print("Cancelled.")
            return 0

    value, error = target(choice)
    if value is None:
        print(f"{choice['name']}: {error}", file=sys.stderr)
        return 1
    print(f"Opening {choice['name']}: {value}")
    opener(value, args)
    return 0
