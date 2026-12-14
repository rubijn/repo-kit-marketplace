#!/usr/bin/env python3
"""Open a herdr session with one workspace per repo of a project's context.json.

The project itself comes first, then every linked repo whose local checkout exists, each
in its own workspace labelled with the checkout's folder name. herdr shows each
workspace's branch in its sidebar. Works in any project set up with
the `linked-repos` skill: the project root is the nearest directory, from the current one
upwards, holding a `context.json`. With no `context.json` upwards, the session gets one
workspace: the root of the current git repo (the current directory outside git).

The session is started in the background when it is not running, then attached. Run again
on a running session, it adds only the workspaces whose label is missing: nothing is
closed or duplicated. Inside herdr (`HERDR_ENV=1`) it does not attach, which would nest a
client: it prints the attach command instead.

Usage
  open-herdr [SESSION]        create or complete SESSION, then attach (default: project folder name)
  open-herdr SESSION --list   print the workspaces it would create, change nothing
  open-herdr SESSION --no-attach
  open-herdr SESSION --root DIR   use DIR's context.json instead of searching upwards
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from context_picker import ContextError, find_root, git_toplevel, load_entries, project_entry

START_TIMEOUT = 10.0  # seconds to wait for a freshly started session server


def session_name(root: Path) -> str:
    """A default session name from the project folder: lowercase, [a-z0-9_-] only."""
    name = re.sub(r"[^a-z0-9_-]+", "-", root.name.lower()).strip("-")
    return name or "project"


def plan(entries: list[dict], existing: set[str]) -> tuple[list[tuple[str, Path]], list[str]]:
    """The (label, path) workspaces to create, and one warning per entry left out.

    Labels are folder names; a second checkout with the same folder name gets `-<key>`.
    An entry whose label is already a workspace of the session is skipped silently.
    """
    workspaces: list[tuple[str, Path]] = []
    warnings: list[str] = []
    taken: set[str] = set()
    for entry in entries:
        if entry["path"] is None:
            warnings.append(f"{entry['name']}: {entry['error']}, no workspace")
            continue
        label = entry["path"].name
        if label in taken:
            label = f"{label}-{entry['key']}"
        taken.add(label)
        if label not in existing:
            workspaces.append((label, entry["path"]))
    return workspaces, warnings


def herdr(session: str, *args: str) -> dict | None:
    """Run `herdr --session SESSION args`; its JSON result, or None when the call fails."""
    result = subprocess.run(["herdr", "--session", session, *args], capture_output=True, text=True)
    if result.returncode != 0:
        return None
    try:
        return json.loads(result.stdout).get("result")
    except json.JSONDecodeError:
        return None


def workspaces(session: str) -> list[dict] | None:
    """The session's workspaces, or None when its server is not running."""
    result = herdr(session, "workspace", "list")
    return None if result is None else result.get("workspaces", [])


def start(session: str) -> list[dict]:
    """Start the session's server in the background and wait for its API to answer."""
    subprocess.Popen(["herdr", "--session", session, "server"], stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    deadline = time.monotonic() + START_TIMEOUT
    while time.monotonic() < deadline:
        found = workspaces(session)
        if found is not None:
            return found
        time.sleep(0.2)
    sys.exit(f"herdr session '{session}' did not start within {START_TIMEOUT:.0f} s "
             f"(check `herdr session list`).")


def main() -> int:
    parser = argparse.ArgumentParser(prog="open-herdr", description=__doc__.split("\n\n")[0])
    parser.add_argument("session", nargs="?", help="herdr session name (default: project folder name)")
    parser.add_argument("--root", type=Path, help="project root holding context.json (default: search upwards)")
    parser.add_argument("--list", action="store_true", help="print the workspaces to create, change nothing")
    parser.add_argument("--no-attach", action="store_true", help="create the workspaces, do not attach")
    args = parser.parse_args()

    root = args.root.resolve() if args.root else find_root(Path.cwd())
    if root is not None and (root / "context.json").is_file():
        try:
            entries = load_entries(root)
        except ContextError as error:
            print(error, file=sys.stderr)
            return 1
    elif args.root:
        print(f"No context.json in {root}.", file=sys.stderr)
        return 1
    else:
        root = git_toplevel(Path.cwd())
        entries = [project_entry(root)]
    session = args.session or session_name(root)

    if shutil.which("herdr") is None:
        print("herdr is not on PATH: https://herdr.dev", file=sys.stderr)
        return 1

    current = workspaces(session)
    existing = {w.get("label", "") for w in current or []}
    todo, warnings = plan(entries, existing)
    for warning in warnings:
        print(f"skipped {warning}", file=sys.stderr)

    if args.list:
        state = "running" if current is not None else "not running"
        print(f"session {session} ({state})")
        for label, path in todo:
            print(f"  + {label:<30} {path}")
        for label in sorted(existing):
            print(f"  = {label} (already there)")
        return 0

    if current is None:
        start(session)
        print(f"Started herdr session {session}.")
    for label, path in todo:
        if herdr(session, "workspace", "create", "--cwd", str(path), "--label", label, "--no-focus") is None:
            print(f"{label}: workspace create failed", file=sys.stderr)
            return 1
        print(f"  + {label}  {path}")
    if not todo:
        print(f"Session {session}: every workspace is already there.")

    # Focus the project's own workspace, the first entry.
    first = entries[0]["path"].name
    match = next((w for w in workspaces(session) or [] if w.get("label") == first), None)
    if match:
        herdr(session, "workspace", "focus", match["workspace_id"])

    if args.no_attach:
        print(f"Attach with: herdr session attach {session}")
    elif os.environ.get("HERDR_ENV") == "1":
        print(f"Inside herdr: attach from another terminal with `herdr session attach {session}`.")
    else:
        os.execvp("herdr", ["herdr", "session", "attach", session])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
