#!/usr/bin/env python3
"""Open a repo linked by a project's context.json in the file manager.

Finder on macOS, Explorer on Windows, the desktop's default file manager on Linux
(`xdg-open`). Works in any project set up with the `linked-repos` skill: the project
root is the nearest directory, from the current one upwards, holding a `context.json`.
See `context_picker.py` for how entries are resolved. With no `context.json` upwards,
it opens the current directory, no menu.

Usage
  open-dir                  pick a repo with the arrow keys
  open-dir <key|name>       open that folder directly, no menu
  open-dir --list           print every entry and its local path, open nothing
  open-dir --root DIR       use DIR's context.json instead of searching upwards

Keys: Up/Down (or j/k) to move, Enter to open, q/Esc to quit without opening.
"""

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

from context_picker import run


def target(entry: dict) -> tuple[str | None, str | None]:
    """A file manager opens the local checkout: openable only if it exists."""
    return (str(entry["path"]), None) if entry["path"] else (None, entry["error"])


def file_manager_command(path: str) -> list[str] | None:
    """The command that opens `path` in this platform's file manager, None on Windows."""
    if sys.platform == "darwin":
        return ["open", path]
    if sys.platform == "win32":
        return None  # os.startfile: Explorer, without a console window
    for command in ("xdg-open", "gio", "kde-open", "gnome-open"):
        if shutil.which(command):
            return [command, "open", path] if command == "gio" else [command, path]
    sys.exit("No file manager opener on PATH (xdg-open, gio, kde-open, gnome-open). "
             "Install xdg-utils.")


def open_in_file_manager(path: str, args: argparse.Namespace) -> None:
    command = file_manager_command(path)
    if command is None:
        os.startfile(path)  # type: ignore[attr-defined]  # Windows only
        return
    subprocess.run(command, check=True)


def main() -> int:
    return run("open-dir", "Open a repo linked by context.json in the file manager.",
               target, open_in_file_manager, standalone=Path)


if __name__ == "__main__":
    raise SystemExit(main())
