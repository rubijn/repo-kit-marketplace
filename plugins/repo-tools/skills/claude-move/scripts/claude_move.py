#!/usr/bin/env python3
"""Move a project directory and repoint Claude Code's local state at the new path.

Claude Code keys local state by absolute path, so a plain `mv` orphans it: the
session transcripts and auto-memory under ~/.claude/projects/<encoded-path>/, the
per-project trust/permissions/MCP block in ~/.claude.json, and the prompt history
in ~/.claude/history.jsonl. This script moves the directory and rewrites all of it.

    claude_move.py <source> <dest>            # dry run: print the plan, change nothing
    claude_move.py <source> <dest> --apply    # do it
    claude_move.py <old> <new> --after-move   # the directory was already moved: state only

Stdlib only. Every file it rewrites is copied first to
~/.claude/backups/claude-move-<timestamp>/. Exit 0 ok, 1 refused, 2 failed mid-way.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

# Claude Code's project-dir encoding: every non-alphanumeric becomes '-'. Past this
# length it truncates and appends a runtime-specific hash we cannot reproduce.
MAX_ENCODED = 200

CLAUDE_DIR = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude").expanduser()
GLOBAL_CONFIG = (
    CLAUDE_DIR / ".claude.json" if os.environ.get("CLAUDE_CONFIG_DIR") else Path.home() / ".claude.json"
)
PROJECTS = CLAUDE_DIR / "projects"

# Global files that hold absolute project paths. ~/.claude.json is handled apart,
# because its `projects` map is keyed by path and keys can collide.
GLOBAL_TEXT_FILES = [
    CLAUDE_DIR / "history.jsonl",
    CLAUDE_DIR / "settings.json",
    CLAUDE_DIR / "settings.local.json",
    CLAUDE_DIR / "plugins" / "known_marketplaces.json",
    CLAUDE_DIR / "plugins" / "installed_plugins.json",
]

# Files inside the moved project that may hold the old absolute path. Reported, not
# rewritten: they are usually committed and belong to the repo.
IN_PROJECT_CHECK = [".claude/settings.json", ".claude/settings.local.json", ".mcp.json", "CLAUDE.md"]

TEXT_SUFFIXES = {".jsonl", ".json", ".md", ".txt"}


def encode(path: str) -> str:
    return re.sub(r"[^a-zA-Z0-9]", "-", path)


class Mover:
    def __init__(self, src: Path, dest: Path, here: Path | None = None) -> None:
        self.src = str(src)
        self.here = here or src  # where the source's files are now (its destination with --after-move)
        self.dest = str(dest)
        # An absolute path, not followed by more of the same path component.
        self.path_re = re.compile(re.escape(self.src) + r"(?![A-Za-z0-9._\-])")
        self.dir_renames: list[tuple[Path, Path]] = []
        self.enc_re: re.Pattern[str] | None = None
        self.enc_map: dict[str, str] = {}
        self.warnings: list[str] = []
        self.notes: list[str] = []

    def warn(self, message: str) -> None:
        if message not in self.warnings:
            self.warnings.append(message)

    # --- path mapping --------------------------------------------------------

    def remap(self, path: str) -> str | None:
        if path == self.src:
            return self.dest
        if path.startswith(self.src + "/"):
            return self.dest + path[len(self.src):]
        return None

    def rewrite(self, text: str) -> str:
        text = self.path_re.sub(lambda _: self.dest, text)
        if self.enc_re is not None:
            text = self.enc_re.sub(lambda m: self.enc_map[m.group(0)], text)
        return text

    # --- discovery -----------------------------------------------------------

    @staticmethod
    def launch_cwds(project_dir: Path) -> set[str]:
        """First `cwd` of each top-level session transcript: the dir it was started in."""
        found: set[str] = set()
        for jsonl in project_dir.glob("*.jsonl"):
            try:
                with jsonl.open(encoding="utf-8", errors="replace") as fh:
                    for line in fh:
                        m = re.search(r'"cwd":"((?:[^"\\]|\\.)*)"', line)
                        if m:
                            found.add(json.loads(f'"{m.group(1)}"'))
                            break
            except OSError:
                continue
        return found

    def known_paths(self) -> set[str]:
        paths: set[str] = set()
        try:
            paths.update(json.loads(GLOBAL_CONFIG.read_text(encoding="utf-8")).get("projects", {}))
        except (OSError, ValueError):
            pass
        history = CLAUDE_DIR / "history.jsonl"
        if history.is_file():
            with history.open(encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    try:
                        project = json.loads(line).get("project")
                    except ValueError:
                        continue
                    if isinstance(project, str):
                        paths.add(project)
        return paths

    @staticmethod
    def dirs_encoded_as(name: str, folder: Path, path: str) -> list[str]:
        """Paths of `folder`, read as if it were at `path`, and below it, that encode to `name`."""
        encoded = encode(path)
        if encoded == name:
            return [path]
        if not name.startswith(encoded + "-"):
            return []
        try:
            children = [c for c in folder.iterdir() if c.is_dir() and not c.is_symlink()]
        except OSError:
            return []
        return [p for c in children for p in Mover.dirs_encoded_as(name, c, f"{path}/{c.name}")]

    def owner_on_disk(self, name: str, known_outside: set[str]) -> str | None:
        """The source path a state dir without a transcript belongs to. The encoding is lossy
        (`app/web` and `app-web` give the same name), so a folder outside the source that fits
        too makes it undecidable: warn, and leave the state dir where it is."""
        encoded = encode(self.src)
        if name != encoded and not name.startswith(encoded + "-"):
            return None
        inside = self.dirs_encoded_as(name, self.here, self.src)
        outside = name in known_outside
        try:
            siblings = [c for c in Path(self.src).parent.iterdir() if c.is_dir() and str(c) != self.src]
        except OSError:
            siblings = []
        outside = outside or any(self.dirs_encoded_as(name, c, str(c)) for c in siblings)
        if len(inside) == 1 and not outside:
            return inside[0]
        if inside:
            self.warn(f"{name}: no session says which folder it belongs to, and several fit; left in place.")
        elif not outside:
            self.warn(f"{name}: may belong to a folder of the source that no longer exists; left in place.")
        return None

    def plan_project_dirs(self) -> None:
        if not PROJECTS.is_dir():
            return
        by_encoding: dict[str, str] = {}
        known_outside: set[str] = set()
        for path in self.known_paths():
            if self.remap(path) is not None:
                by_encoding.setdefault(encode(path), path)
            else:
                known_outside.add(encode(path))

        for project_dir in sorted(p for p in PROJECTS.iterdir() if p.is_dir()):
            cwds = self.launch_cwds(project_dir)
            moved = {c for c in cwds if self.remap(c) is not None}
            if cwds:
                if not moved:
                    continue
                # A state dir is named after the folder it belongs to; a session can still have
                # started elsewhere (a resumed one, for example).
                owners = sorted(c for c in moved if encode(c) == project_dir.name)
                outside = cwds - moved
                if outside and (not owners or any(encode(c) == project_dir.name for c in outside)):
                    self.warn(
                        f"{project_dir.name}: holds sessions from inside and outside the source; left in place."
                    )
                    continue
                if outside:
                    self.notes.append(
                        f"{project_dir.name}: also holds sessions started in {', '.join(sorted(outside))}; "
                        "they move along, that path unchanged."
                    )
                old_path = owners[0] if owners else sorted(moved)[0]
            elif project_dir.name in by_encoding:
                old_path = by_encoding[project_dir.name]
            else:
                owner = self.owner_on_disk(project_dir.name, known_outside)
                if owner is None:
                    continue
                old_path = owner

            new_name = encode(self.remap(old_path))
            if len(new_name) > MAX_ENCODED:
                self.warn(
                    f"{project_dir.name}: new path encodes past {MAX_ENCODED} chars (Claude hashes it); left in place."
                )
                continue
            self.dir_renames.append((project_dir, PROJECTS / new_name))

        self.enc_map = {old.name: new.name for old, new in self.dir_renames}
        if self.enc_map:
            alternatives = "|".join(re.escape(k) for k in sorted(self.enc_map, key=len, reverse=True))
            self.enc_re = re.compile(rf"(?<![A-Za-z0-9\-])(?:{alternatives})(?![A-Za-z0-9\-])")

    def live_sessions(self) -> list[str]:
        live = []
        for session in (CLAUDE_DIR / "sessions").glob("*.json"):
            try:
                data = json.loads(session.read_text(encoding="utf-8"))
                pid, cwd = int(data["pid"]), data["cwd"]
                os.kill(pid, 0)
            except (OSError, ValueError, KeyError, TypeError):
                continue
            if self.remap(cwd) is not None:
                live.append(f"pid {pid} in {cwd}")
        return live


# --- file helpers ------------------------------------------------------------


def atomic_write(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".claude-move.tmp")
    tmp.write_text(text, encoding="utf-8")
    shutil.copymode(path, tmp)
    os.replace(tmp, path)


def new_backup_root() -> Path:
    """One folder per run, also for two runs in the same second."""
    stamp = CLAUDE_DIR / "backups" / f"claude-move-{time.strftime('%Y%m%d-%H%M%S')}"
    root, n = stamp, 2
    while True:
        try:
            root.mkdir(parents=True)
            return root
        except FileExistsError:
            root, n = stamp.with_name(f"{stamp.name}-{n}"), n + 1


def backup(path: Path, backup_root: Path) -> None:
    target = backup_root / path.relative_to(Path("/"))
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, target)


def read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def rewrite_config(mover: Mover) -> tuple[str, str] | None:
    """~/.claude.json, structurally: remap every key and string, keep the moved entry on a collision."""
    original = read_text(GLOBAL_CONFIG)
    if original is None:
        return None
    data = json.loads(original)

    def walk(node):
        if isinstance(node, dict):
            moved = {new for k in node if (new := mover.rewrite(k)) != k}
            out = {}
            for key, value in node.items():
                if key in moved:  # a stale entry already at the destination loses to the moved one
                    mover.warn(f"~/.claude.json: dropped the existing entry for {key}.")
                    continue
                out[mover.rewrite(key)] = walk(value)
            return out
        if isinstance(node, list):
            return [walk(v) for v in node]
        if isinstance(node, str):
            return mover.rewrite(node)
        return node

    remapped = walk(data)
    if remapped == data:  # the source is not named: leave the file, and its formatting, alone
        return None
    return original, json.dumps(remapped, indent=2, ensure_ascii=False) + "\n"


def count(mover: Mover, text: str) -> int:
    n = len(mover.path_re.findall(text))
    if mover.enc_re is not None:
        n += len(mover.enc_re.findall(text))
    return n


# --- main ----------------------------------------------------------------------


def resolve_args(src_arg: str, dest_arg: str) -> tuple[Path, Path]:
    src = Path(src_arg).expanduser()
    if not src.is_dir():
        sys.exit(f"refused: source {src} is not a directory.")
    src = src.resolve()

    dest = Path(dest_arg).expanduser()
    if dest.is_dir():  # `mv` semantics: into an existing directory
        dest = dest / src.name
    if dest.exists():
        sys.exit(f"refused: destination {dest} already exists.")
    if not dest.parent.is_dir():
        sys.exit(f"refused: destination parent {dest.parent} does not exist. Create it first.")
    dest = dest.parent.resolve() / dest.name

    if dest == src or str(dest).startswith(str(src) + "/"):
        sys.exit("refused: destination is inside the source.")
    for protected in (Path.home(), Path("/"), CLAUDE_DIR, GLOBAL_CONFIG):
        if protected == src or str(protected).startswith(str(src) + "/"):
            sys.exit(f"refused: moving {src} would move {protected}.")
    return src, dest


def resolve_after_move(src_arg: str, dest_arg: str) -> tuple[Path, Path]:
    """The directory is already at `dest`: `src` is where it was, and no longer exists."""
    dest = Path(dest_arg).expanduser()
    if not dest.is_dir():
        sys.exit(f"refused: {dest} is not a directory. With --after-move, it is where the project is now.")
    dest = dest.resolve()

    # The old path cannot be resolved any more: take it as written, made absolute.
    src = Path(os.path.abspath(Path(src_arg).expanduser()))
    if src.exists():
        sys.exit(f"refused: {src} still exists, so it was not moved. Run without --after-move.")
    if src == dest or str(dest).startswith(str(src) + "/") or str(src).startswith(str(dest) + "/"):
        sys.exit("refused: the old path and the new one are inside each other.")
    for protected in (Path.home(), Path("/"), CLAUDE_DIR, GLOBAL_CONFIG):
        if protected == src or str(protected).startswith(str(src) + "/"):
            sys.exit(f"refused: {src} holds {protected}.")
    return src, dest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("source")
    parser.add_argument("dest")
    parser.add_argument("--apply", action="store_true", help="perform the move (default: dry run)")
    parser.add_argument(
        "--force", action="store_true", help="proceed although a live Claude session is inside the source"
    )
    parser.add_argument(
        "--after-move", action="store_true",
        help="the directory was already moved from <source> to <dest>: repoint the state only",
    )
    args = parser.parse_args()

    if args.after_move:
        src, dest = resolve_after_move(args.source, args.dest)
    else:
        src, dest = resolve_args(args.source, args.dest)
    here = dest if args.after_move else src  # where the project's files are right now
    mover = Mover(src, dest, here)
    mover.plan_project_dirs()

    live = mover.live_sessions()
    cwd = os.getcwd()
    if mover.remap(cwd) is not None:
        live.append(f"this process, in {cwd}")

    print(f"{'APPLY' if args.apply else 'DRY RUN'}: {src}  ->  {dest}"
          f"{'   (directory already moved: state only)' if args.after_move else ''}\n")
    print("Project state dirs (~/.claude/projects):")
    for old, new in mover.dir_renames:
        print(f"  {old.name}\n    -> {new.name}{'   (merge into existing)' if new.exists() else ''}")
    if not mover.dir_renames:
        print("  none")
    for note in mover.notes:
        print(f"  note: {note}")

    # Rewrites, planned against the post-rename names.
    planned: list[tuple[Path, str, str]] = []
    config_change = rewrite_config(mover)
    if config_change:
        planned.append((GLOBAL_CONFIG, *config_change))
    for path in GLOBAL_TEXT_FILES:
        text = read_text(path)
        if text is not None and count(mover, text):
            planned.append((path, text, mover.rewrite(text)))

    print("\nGlobal files rewritten:")
    for path, before, _ in planned:
        hits = count(mover, before) if path != GLOBAL_CONFIG else "keys + values"
        print(f"  {path}  ({hits})")
    if not planned:
        print("  none")

    in_project = [rel for rel in IN_PROJECT_CHECK if (t := read_text(here / rel)) and mover.path_re.search(t)]
    if in_project:
        print("\nInside the project, still naming the old path (not rewritten — review by hand):")
        for rel in in_project:
            print(f"  {rel}")
    git = here / ".git"
    if git.is_file() or (git / "worktrees").is_dir():
        print(f"\nGit worktrees involved: run `git -C {dest} worktree repair` after the move.")
    if args.after_move and not mover.dir_renames and not planned:
        print(f"\nNothing in Claude Code's state names {src}: check the old path, as it was written then.")

    for warning in mover.warnings:
        print(f"\nwarning: {warning}")

    if live:
        print("\nLive Claude sessions inside the source:")
        for entry in live:
            print(f"  {entry}")
        if not args.force:
            print("refused: quit them first (or run from a session started elsewhere). --force overrides.")
            return 1

    if not args.apply:
        print("\nNothing changed. Re-run with --apply.")
        return 0

    planned_warnings = len(mover.warnings)
    backup_root = new_backup_root()
    for path, _, _ in planned:
        backup(path, backup_root)

    # 1. The directory itself. Nothing has changed yet if this fails.
    if not args.after_move:
        try:
            shutil.move(str(src), str(dest))
        except OSError as exc:
            print(f"\nfailed: could not move the directory: {exc}")
            return 1

    try:
        # 2. Project state dirs, then their contents.
        rewritten_files = 0
        for old, new in mover.dir_renames:
            if new.exists():
                clashes = [c.name for c in old.iterdir() if (new / c.name).exists()]
                if clashes:
                    mover.warn(f"{old.name}: not merged, {new.name} already has {clashes[:3]}.")
                    continue
                for child in old.iterdir():
                    shutil.move(str(child), str(new / child.name))
                old.rmdir()
            else:
                old.rename(new)
            for path in new.rglob("*"):
                if path.is_file() and path.suffix in TEXT_SUFFIXES:
                    text = read_text(path)
                    if text is not None and count(mover, text):
                        backup(path, backup_root)
                        atomic_write(path, mover.rewrite(text))
                        rewritten_files += 1

        # 3. Global files, re-read: live sessions elsewhere keep appending to history.jsonl.
        for path, _, _ in planned:
            if path == GLOBAL_CONFIG:
                change = rewrite_config(mover)
                after = change[1] if change else None
            else:
                after = mover.rewrite(read_text(path) or "")
            if after:
                if path.suffix == ".json":
                    json.loads(after)  # never write a config Claude cannot parse
                atomic_write(path, after)
    except Exception as exc:  # noqa: BLE001 — report and point at the backup
        print(f"\nfailed mid-way: {exc}\nThe directory is at {dest}. Backups: {backup_root}")
        return 2

    print(f"\nDone. {'Repointed' if args.after_move else 'Moved the directory,'} "
          f"{len(mover.dir_renames)} state dir(s), "
          f"rewrote {rewritten_files} transcript/memory file(s) and {len(planned)} global file(s).")
    print(f"Backups: {backup_root}")
    for warning in mover.warnings[planned_warnings:]:
        print(f"warning: {warning}")
    print(f"\nResume there with:  cd {dest} && claude --resume")
    return 0


if __name__ == "__main__":
    sys.exit(main())
