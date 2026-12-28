#!/usr/bin/env python3
"""Add one workspace to a herdr session: an agent on top, a shell below, both at a folder's root.

Usage
  herdr_add.py [options] TARGET                    current session, label = the folder's name
  herdr_add.py [options] SESSION_OR_LABEL TARGET   a session if one has that name, else a label
  herdr_add.py [options] SESSION LABEL TARGET

TARGET is a path (it holds a `/`, or starts with `~` or `.`) or a name. A name is resolved, in
order, through the `context.json` of the current project (nearest one upwards, merged with
`context.local.json`, as the `linked-repos` skill writes them), through the `context.json` of
each folder of HERDR_ADD_CONTEXT_ROOTS, then as a folder of that name under
HERDR_ADD_SEARCH_ROOTS.

When the repository is already open in the session, no second workspace is made:
  - TARGET is its main checkout: the git worktrees herdr does not show yet are opened, nested
    under it, each with a plain shell;
  - TARGET is one of its worktrees: the workspace (agent and shell) is nested under it.
An explicit LABEL that no workspace has still adds a separate workspace for a main checkout.

Options
  --focus     switch to the new workspace (default: the focus stays where it is)
  --dry-run   print what would be created, change nothing

A stopped session is started in the background, the way `open-herdr` does. Prints one JSON
object. Exit codes: 0 done, 2 usage, 3 target not found or ambiguous, 4 session problem,
5 label already used by another folder of the session, 6 herdr refused a command, 1 bad settings.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # python3 -I drops the script dir
import ai_config  # noqa: E402
from context_picker import ContextError, find_root, load_entries  # noqa: E402

# The names of the marketplace this skill comes from. They stay the same when the skill is
# vendored into another plugin, so the user's settings follow the skill.
MARKETPLACE, PLUGIN, SKILL = "repo-kit", "repo-tools", "herdr-add"
DEFAULTS = {
    "HERDR_ADD_AGENT": "claude",
    "HERDR_ADD_RATIO": 0.8,
    "HERDR_ADD_CONTEXT_ROOTS": [],
    "HERDR_ADD_SEARCH_ROOTS": ["~/Projects"],
}
SEARCH_DEPTH = 5
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", ".cache", "Library"}
START_TIMEOUT = 10.0
AGENT_TRIES = 5

EXIT_USAGE, EXIT_NOT_FOUND, EXIT_SESSION, EXIT_TAKEN, EXIT_HERDR = 2, 3, 4, 5, 6


class Failure(Exception):
    def __init__(self, code: int, message: str, **extra):
        super().__init__(message)
        self.code, self.extra = code, extra


# --- arguments -------------------------------------------------------------------------------

def split_args(args: list[str], sessions: set[str]) -> tuple[str | None, str | None, str]:
    """(session, label, target) from the positional arguments; None means "not given"."""
    if len(args) == 1:
        return None, None, args[0]
    if len(args) == 2:
        first, target = args
        return (first, None, target) if first in sessions else (None, first, target)
    if len(args) == 3:
        return args[0], args[1], args[2]
    raise Failure(EXIT_USAGE, "usage: herdr_add.py [session] [label] {path|name}")


def is_path(target: str) -> bool:
    return "/" in target or target.startswith(("~", "."))


# --- target ----------------------------------------------------------------------------------

def from_context(root: Path, name: str) -> Path | None:
    """The checkout of entry `name` (key, `name` field or folder name) in root's context.json."""
    try:
        entries = load_entries(root)
    except ContextError:
        return None
    for entry in entries[1:]:
        path = entry["path"]
        if path is not None and name in (entry["key"], entry["name"], path.name):
            return path
    return None


def search(roots: list[Path], name: str, depth: int = SEARCH_DEPTH) -> list[Path]:
    """Every folder called `name` under the roots, `depth` levels down at most."""
    found: list[Path] = []
    for root in roots:
        if not root.is_dir():
            continue
        base = len(root.parts)
        for current, dirs, _ in os.walk(root):
            here = Path(current)
            if len(here.parts) - base >= depth:
                dirs[:] = []
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
            if name in dirs:
                found.append((here / name).resolve())
    return sorted(set(found))


def resolve(target: str, cwd: Path, context_roots: list[Path], search_roots: list[Path]) -> Path:
    if is_path(target):
        path = (cwd / Path(target).expanduser()).resolve()
        if not path.is_dir():
            raise Failure(EXIT_NOT_FOUND, f"no such folder: {path}")
        return path
    project = find_root(cwd)
    for root in ([project] if project else []) + context_roots:
        if (root / "context.json").is_file():
            path = from_context(root, target)
            if path is not None:
                return path
    hits = search(search_roots, target)
    if len(hits) == 1:
        return hits[0]
    if hits:
        raise Failure(EXIT_NOT_FOUND, f"'{target}' names several folders: give the path",
                      candidates=[str(h) for h in hits])
    roots = ", ".join(str(r) for r in search_roots) or "no search root"
    raise Failure(EXIT_NOT_FOUND, f"no folder named '{target}' (context.json files, then {roots})")


# --- names -----------------------------------------------------------------------------------

def agent_name(label: str, taken: set[str]) -> str:
    """A herdr agent name, [a-z][a-z0-9_-]{0,31}, from the label and unique among `taken`."""
    base = re.sub(r"[^a-z0-9_-]+", "-", label.lower())
    base = re.sub(r"^[^a-z]+", "", base).rstrip("-")[:28] or "ws"
    name, n = base, 2
    while name in taken:
        name, n = f"{base}-{n}", n + 1
    return name


# --- herdr -----------------------------------------------------------------------------------

def herdr(session: str, *args: str) -> tuple[dict | None, str]:
    """Run `herdr --session SESSION args`: (its JSON result or None, the error text)."""
    run = subprocess.run(["herdr", "--session", session, *args], capture_output=True, text=True)
    text = run.stdout or run.stderr
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None, text.strip()
    if "error" in data:
        err = data["error"]
        return None, f"{err.get('code', 'error')}: {err.get('message', '')}".strip()
    return data.get("result"), ""


def sessions() -> dict[str, bool]:
    run = subprocess.run(["herdr", "session", "list", "--json"], capture_output=True, text=True)
    try:
        return {s["name"]: bool(s.get("running")) for s in json.loads(run.stdout)["sessions"]}
    except (json.JSONDecodeError, KeyError, TypeError):
        return {}


def start(session: str) -> None:
    subprocess.Popen(["herdr", "--session", session, "server"], stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    deadline = time.monotonic() + START_TIMEOUT
    while time.monotonic() < deadline:
        if herdr(session, "workspace", "list")[0] is not None:
            return
        time.sleep(0.2)
    raise Failure(EXIT_SESSION, f"session '{session}' did not start within {START_TIMEOUT:.0f} s")


def settings() -> ai_config.Settings:
    # <plugin>/skills/<skill>/scripts/: the plugin that holds this skill, whichever it is
    return ai_config.load(MARKETPLACE, PLUGIN, SKILL, defaults=DEFAULTS, plugin_dir=HERE.parents[2])


# --- worktrees -------------------------------------------------------------------------------

def checkouts(session: str, folder: Path) -> tuple[str, list[dict]]:
    """(repository name, its checkouts as herdr lists them), or ("", []) outside git."""
    found, _ = herdr(session, "worktree", "list", "--cwd", str(folder))
    if found is None:
        return "", []
    return found["source"]["repo_name"], found["worktrees"]


def at(trees: list[dict], folder: Path) -> dict | None:
    return next((t for t in trees if Path(t["path"]).resolve() == folder), None)


def worktree_label(repo: str, tree: dict) -> str:
    """`site : login` for feat/login; the folder's name when no branch is checked out."""
    branch = tree.get("branch")
    return f"{repo} : {branch.split('/', 1)[-1] if branch else Path(tree['path']).name}"


def missing(trees: list[dict]) -> list[dict]:
    """The worktrees to open: not shown yet, still on disk, not an agent's own temporary one."""
    return [t for t in trees if t["is_linked_worktree"] and not t["is_prunable"]
            and not t.get("open_workspace_id") and "/.claude/worktrees/" not in t["path"]]


def open_missing(session: str, repo: str, trees: list[dict], parent: str, dry: bool) -> dict:
    """Open every missing worktree under `parent`. One that herdr refuses does not stop the rest."""
    opened, failed = [], []
    for tree in missing(trees):
        item = {"label": worktree_label(repo, tree), "path": tree["path"]}
        if not dry:
            done, err = herdr(session, "worktree", "open", "--workspace", parent, "--path", tree["path"],
                              "--label", item["label"], "--no-focus")
            if done is None:
                failed.append({**item, "error": err})
                continue
        opened.append(item)
    return {"worktrees_opened": opened, "worktrees_failed": failed}


def paths(values) -> list[Path]:
    return [Path(str(v)).expanduser() for v in (values or [])]


def run(argv: list[str]) -> dict:
    focus = "--focus" in argv
    dry = "--dry-run" in argv
    positional = [a for a in argv if a not in ("--focus", "--dry-run")]
    if any(a.startswith("--") for a in positional) or not positional:
        raise Failure(EXIT_USAGE, "usage: herdr_add.py [--focus] [--dry-run] [session] [label] {path|name}")
    if shutil.which("herdr") is None:
        raise Failure(EXIT_HERDR, "herdr is not on PATH: https://herdr.dev")
    try:
        conf = settings()
    except ai_config.ConfigError as exc:
        raise Failure(1, str(exc)) from exc

    known = sessions()
    session, label, target = split_args(positional, set(known))
    folder = resolve(target, Path.cwd(), paths(conf["HERDR_ADD_CONTEXT_ROOTS"]),
                     paths(conf["HERDR_ADD_SEARCH_ROOTS"]))
    named, label = label is not None, label or folder.name
    if session is None:
        session = os.environ.get("HERDR_SESSION") if os.environ.get("HERDR_ENV") == "1" else None
        if not session:
            raise Failure(EXIT_SESSION, "not inside herdr: name the session")
    if session not in known:
        raise Failure(EXIT_SESSION, f"no herdr session '{session}' (herdr session list)")

    started = False
    if not known[session]:
        if dry:
            return {"dry_run": True, "session": session, "session_running": False, "label": label,
                    "path": str(folder)}
        start(session)
        started = True

    listed, err = herdr(session, "workspace", "list")
    if listed is None:
        raise Failure(EXIT_HERDR, f"workspace list: {err}")
    same = [w["workspace_id"] for w in listed.get("workspaces", []) if w.get("label") == label]
    repo, trees = checkouts(session, folder)
    here = at(trees, folder)
    main = next((t for t in trees if not t["is_linked_worktree"]), {})
    parent = main.get("open_workspace_id")
    shown = here.get("open_workspace_id") if here else None
    if shown and (not named or shown in same):
        report = {"session": session, "path": str(folder), "workspace_id": shown, "already_open": True}
        if here["is_linked_worktree"]:
            report.update(worktrees_opened=[], worktrees_failed=[])
        else:
            report.update(open_missing(session, repo, trees, shown, dry))
        if focus and not dry:
            done, err = herdr(session, "workspace", "focus", shown)
            if done is None:
                raise Failure(EXIT_HERDR, f"workspace focus: {err}", workspace_id=shown)
        return {"dry_run": True, **report} if dry else report
    nested = bool(here and here["is_linked_worktree"] and parent and not shown)
    if nested and not named:
        label = worktree_label(repo, here)
        same = [w["workspace_id"] for w in listed.get("workspaces", []) if w.get("label") == label]
    if same:
        raise Failure(EXIT_TAKEN, f"session '{session}' already has a workspace '{label}'",
                      workspace_id=same[0])
    agents, _ = herdr(session, "agent", "list")
    taken = {a.get("name") for a in (agents or {}).get("agents", []) if a.get("name")}
    name = agent_name(label, taken)
    kind = str(conf["HERDR_ADD_AGENT"])
    report = {"session": session, "label": label, "path": str(folder), "agent": name, "kind": kind}
    if nested:
        report["nested_under"] = parent
    if dry:
        return {"dry_run": True, **report}

    how = (["worktree", "open", "--workspace", parent, "--path", str(folder)] if nested
           else ["workspace", "create", "--cwd", str(folder)])
    created, err = herdr(session, *how, "--label", label, "--focus" if focus else "--no-focus")
    if created is None:
        raise Failure(EXIT_HERDR, f"{how[0]} {how[1]}: {err}")
    workspace = created["workspace"]["workspace_id"]
    top = created["root_pane"]["pane_id"]
    split, err = herdr(session, "pane", "split", top, "--direction", "down",
                       "--ratio", str(conf["HERDR_ADD_RATIO"]), "--cwd", str(folder), "--no-focus")
    if split is None:
        raise Failure(EXIT_HERDR, f"pane split: {err}", workspace_id=workspace)
    bottom = split["pane"]["pane_id"]

    # A new shell may need a moment before it reaches its prompt.
    status = "failed"
    for _ in range(AGENT_TRIES):
        result, err = herdr(session, "agent", "start", name, "--kind", kind, "--pane", top)
        if result is not None:
            status = "ready"
            break
        if "agent_not_ready" in err:
            status = "blocked"
            break
        status = f"failed: {err}"
        time.sleep(1)
    return {**report, "workspace_id": workspace, "top_pane": top, "bottom_pane": bottom,
            "agent_status": status, "session_started": started}


def main(argv: list[str]) -> int:
    if argv and argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    try:
        print(json.dumps(run(argv), indent=1, ensure_ascii=False))
        return 0
    except Failure as failure:
        print(json.dumps({"error": str(failure), **failure.extra}, indent=1, ensure_ascii=False),
              file=sys.stderr)
        return failure.code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
