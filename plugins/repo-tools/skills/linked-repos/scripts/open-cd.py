#!/usr/bin/env python3
"""Move the shell to a repo linked by a project's context.json.

A program cannot change the directory of the shell that runs it, so the `cd` is done
by a shell function, `open-cd`, defined in `open-cd.sh` beside this script: it runs
this script with `--output FILE`, which writes the chosen path there, then `cd`s to it.
Run without `--output` (the function is not sourced), this script opens a sub-shell in
the chosen directory instead: `exit` comes back.

Works in any project set up with the `linked-repos` skill: the project root is the
nearest directory, from the current one upwards, holding a `context.json`. See
`context_picker.py` for how entries are resolved. With no `context.json` upwards, it
goes to the root of the current git repo (the current directory outside git), no menu.

Usage
  open-cd                   pick a repo with the arrow keys
  open-cd <key|name>        go to that repo directly, no menu
  open-cd --list            print every entry and its local path, go nowhere
  open-cd --root DIR        use DIR's context.json instead of searching upwards

Keys: Up/Down (or j/k) to move, Enter to go, q/Esc to quit without moving.
"""

import argparse
import os
import sys
from pathlib import Path

from context_picker import git_toplevel, run

FUNCTION = Path(__file__).resolve().with_name("open-cd.sh")


def target(entry: dict) -> tuple[str | None, str | None]:
    """A cd goes to the local checkout: possible only if it exists."""
    return (str(entry["path"]), None) if entry["path"] else (None, entry["error"])


def hint(home: Path, shell: str) -> str:
    """How to get a real cd: reload the rc if it already sources open-cd.sh, else add the line.

    A terminal opened before `install` wrote the rc line lacks the function although the
    rc is right, so telling it to add the line again would be wrong.
    """
    rcs = [".zshrc", ".bashrc"]
    if Path(shell).name == "bash":
        rcs.reverse()
    for rc in rcs:
        try:
            if "open-cd.sh" in (home / rc).read_text(errors="replace"):
                return (f"~/{rc} sources open-cd.sh but this shell predates it: "
                        f"run `source ~/{rc}` or open a new terminal for a real cd.")
        except OSError:
            continue
    # The link `install` makes: stable across plugin versions, unlike FUNCTION in the cache.
    linked = home / ".local/share/linked-repos/open-cd.sh"
    function = "~/.local/share/linked-repos/open-cd.sh" if linked.exists() else FUNCTION
    return f"For a real cd, source {function} in your shell rc."


def go(path: str, args: argparse.Namespace) -> None:
    if args.output:
        Path(args.output).write_text(path)
        return
    shell = os.environ.get("SHELL") or "/bin/sh"
    print(f"Sub-shell in {path}: `exit` to come back. {hint(Path.home(), shell)}",
          file=sys.stderr)
    os.chdir(path)
    os.execvp(shell, [shell])


def main() -> int:
    parser = argparse.ArgumentParser(prog="open-cd",
                                     description="Move the shell to a repo linked by context.json.")
    parser.add_argument("--output", help=argparse.SUPPRESS)  # set by the open-cd shell function
    return run("open-cd", parser.description, target, go, parser=parser, standalone=git_toplevel)


if __name__ == "__main__":
    raise SystemExit(main())
