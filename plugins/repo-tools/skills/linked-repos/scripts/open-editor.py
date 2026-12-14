#!/usr/bin/env python3
"""Open a repo linked by a project's context.json in your editor (Cursor by default).

Works in any project set up with the `linked-repos` skill: the project root is the
nearest directory, from the current one upwards, holding a `context.json`. See
`context_picker.py` for how entries are resolved. With no `context.json` upwards, it
opens the current directory, no menu.

The editor is, first match wins: `--editor`, then `editor` in
~/.config/ai/repo-kit/repo-tools/linked-repos/config.json (`LINKED_REPOS_EDITOR`, written by the `linked-repos` skill, `install`),
then `cursor`. It is a command with its arguments: a string split like a shell would
(`"zed -n"`, `--editor "code -n"`) or, in the config file, a list (`["zed", "-n"]`).

Usage
  open-editor                  pick a repo with the arrow keys
  open-editor <key|name>       open that repo directly, no menu
  open-editor --list           print every entry and its local path, open nothing
  open-editor --root DIR       use DIR's context.json instead of searching upwards
  open-editor --editor code    open with another command, this time only
  open-editor -w, --worktrees  open the repo and all its git worktrees in one window
  open-editor -w -a, --add     add them to the open window instead (Zed, Sublime)
  open-editor -A, --all        open the project and every linked repo in one window
  open-editor -A -a            add them to the open window instead (zed -a, subl -a)

`--all` opens the checkouts of context.json merged with context.local.json, not their
worktrees; entries whose checkout is missing are skipped with a warning.

`--worktrees` uses a preset per editor (Zed, Sublime, VS Code, Cursor...) or the
`worktrees` key of the config file: see `editor_worktrees.py`.

Keys: Up/Down (or j/k) to move, Enter to open, q/Esc to quit without opening.
"""

import argparse
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

from context_picker import ContextError, find_root, git, load_entries, run
from editor_worktrees import command as worktrees_command, list_worktrees, validate_config

from linked_config import CONFIG, read_config

DEFAULT_EDITOR = "cursor"


def configured_editor() -> list[str]:
    """`editor` from the config file as an argv, or the default when the file or the key is absent.

    Either a string split like a shell would (`"zed -n"`) or a list of arguments
    (`["zed", "-n"]`, no quoting needed for a path with spaces).
    """
    editor = read_config().get("editor")
    if editor is None:
        return [DEFAULT_EDITOR]
    if isinstance(editor, str):
        command = shlex.split(editor)
    elif isinstance(editor, list) and all(isinstance(arg, str) for arg in editor):
        command = editor
    else:
        command = []
    if not command or not command[0].strip():
        sys.exit(f"{CONFIG}: 'editor' must be a non-empty string (\"zed -n\") "
                 f"or list of strings ([\"zed\", \"-n\"]).")
    return command


def target(entry: dict) -> tuple[str | None, str | None]:
    """An editor opens the local checkout: openable only if it exists."""
    return (str(entry["path"]), None) if entry["path"] else (None, entry["error"])


def editor_command(args: argparse.Namespace) -> list[str]:
    command = shlex.split(args.editor) if args.editor else configured_editor()
    if shutil.which(command[0]) is None:
        hint = " (Cursor: Command Palette → Install 'cursor' command)" if command[0] == "cursor" else ""
        sys.exit(f"'{command[0]}' is not on PATH{hint}.")
    return command


def open_in_editor(path: str, args: argparse.Namespace) -> None:
    command = editor_command(args)
    if args.add and not args.worktrees:
        sys.exit("-a/--add goes with -w/--worktrees or -A/--all.")
    if not args.worktrees:
        subprocess.run([*command, path], check=True)
        return
    worktrees = list_worktrees(Path(path))
    if not worktrees:
        print(f"{path}: not a git repository, opening it alone.", file=sys.stderr)
        subprocess.run([*command, path], check=True)
        return
    # the config's `worktrees` describes the configured editor, not one given with --editor
    config = None if args.editor else validate_config(read_config().get("worktrees"), CONFIG)
    for worktree in worktrees:
        print(f"  {worktree['path']}  ({worktree['branch']})")
    subprocess.run(worktrees_command(command, config, worktrees, args.add), check=True)


def linked_folders(root: Path) -> list[dict]:
    """The project and its linked repos as [{"path", "branch"}], existing checkouts only."""
    folders = []
    for entry in load_entries(root):
        if entry["path"] is None:
            print(f"skipped {entry['name']}: {entry['error']}", file=sys.stderr)
            continue
        branch = git(entry["path"], "branch", "--show-current") or "detached"
        folders.append({"path": entry["path"], "branch": branch})
    return folders


def open_all(args: argparse.Namespace) -> int:
    """--all: every checkout of context.json and context.local.json in one window, no worktrees."""
    if args.target or args.worktrees:
        sys.exit("-A/--all takes no entry and does not go with -w/--worktrees.")
    root = args.root.resolve() if args.root else find_root(Path.cwd())
    if root is None or not (root / "context.json").is_file():
        print("No context.json here or in any parent directory: opening the current directory.",
              file=sys.stderr)
        subprocess.run([*editor_command(args), "."], check=True)
        return 0
    try:
        folders = linked_folders(root)
    except ContextError as error:
        print(error, file=sys.stderr)
        return 1
    if args.list:
        for folder in folders:
            print(f"  {folder['path']}  ({folder['branch']})")
        return 0
    command = editor_command(args)
    config = None if args.editor else validate_config(read_config().get("worktrees"), CONFIG)
    for folder in folders:
        print(f"  {folder['path']}  ({folder['branch']})")
    subprocess.run(worktrees_command(command, config, folders, args.add, kind="linked"), check=True)
    return 0


def build_parser() -> argparse.ArgumentParser:
    """The options of open-editor itself; `run` adds target, --root and --list."""
    parser = argparse.ArgumentParser(prog="open-editor",
                                     description="Open a repo linked by context.json in your editor.")
    parser.add_argument("--editor",
                        help=f"command used to open the repo (default: 'editor' in {CONFIG}, else cursor)")
    parser.add_argument("-w", "--worktrees", action="store_true",
                        help="open the repo and all its git worktrees in one window")
    parser.add_argument("-A", "--all", action="store_true",
                        help="open the project and every linked repo of context.json in one window (no worktrees)")
    parser.add_argument("-a", "--add", action="store_true",
                        help="with --worktrees or --all: add them to the open window "
                             "(Zed, Sublime, or 'worktrees.add')")
    return parser


def main() -> int:
    full = build_parser()
    full.add_argument("target", nargs="?", help="entry key or name to open directly, no menu")
    full.add_argument("--root", type=Path, help="project root holding context.json (default: search upwards)")
    full.add_argument("--list", action="store_true", help="print what would open, open nothing")
    args = full.parse_args()
    if args.all:
        return open_all(args)
    return run("open-editor", "", target, open_in_editor, build_parser(), standalone=Path)


if __name__ == "__main__":
    raise SystemExit(main())
