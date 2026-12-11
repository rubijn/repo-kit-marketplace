#!/usr/bin/env python3
"""Helpers for moving files during a repo-layout migration. Stdlib only.

    migrate.py refs OLD NEW [--root DIR] [--exclude GLOB ...] [--keep FILE:LINE ...] [--apply]
        Find references to OLD in tracked text files and, with --apply, replace them with NEW.
        Only references to THIS repository are replaced: OLD must start a path, so it is
        preceded by the start of the line, a space, a quote, a backtick, `(`, `[`, `<`, `@`, `=`,
        optionally through `./` or `../` segments. `on-call-team/.ai/adr/…` (another
        repository's path) is reported as skipped and left alone. A bare `.ai/adr/` in a file
        that DESCRIBES another repository (an inventory, a catalog entry) cannot be told apart
        by text: review the list and pass --exclude for those files. Without --apply nothing
        is written.

    migrate.py links [--root DIR] [--json]
        List relative Markdown links in tracked .md files whose target does not exist.
        Run it before and after the moves; any new broken link was caused by the migration.

    migrate.py prompts [--root DIR] [--apply]
        Number the prompts of .ai/prompts/ as NNNN-<slug>.md (rule AI-08). A prompt and its
        .prompt.md share one number. Files already numbered keep their number; the others are
        numbered after the highest one, oldest first, by the date git first added them (the file
        time when untracked). A placeholder prefix such as `00XX-` is dropped. With --apply the
        files are renamed (`git mv` when tracked) and references `.ai/prompts/<old>` in tracked
        files are rewritten; a bare file name elsewhere is listed, not changed.

Exit codes: 0 done, 1 `links` found broken links, 2 could not run.
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote

MAX_BYTES = 2_000_000
PREFIX_OK = set(" \t\"'`([<@=")
LINK = re.compile(r"(?<!!)\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)|!\[[^\]]*\]\(([^)\s]+)\)")


def tracked_files(root: Path) -> list[Path]:
    proc = subprocess.run(["git", "-C", str(root), "ls-files", "-z"], capture_output=True, check=False)
    if proc.returncode != 0:
        raise SystemExit(f"not a git repository: {root}")
    return [root / p for p in proc.stdout.decode("utf-8", "replace").split("\0") if p]


def read_text(path: Path) -> str | None:
    try:
        if not path.is_file() or path.stat().st_size > MAX_BYTES:
            return None
        data = path.read_bytes()
    except OSError:
        return None
    if b"\0" in data[:4096]:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def own_reference(line: str, start: int) -> bool:
    """True when the match at `start` begins a path of this repository.

    Leading `./` and `../` segments are skipped first: `../AGENT.md` in a link is still this
    repository. `on-call-team/.ai/adr` is not.
    """
    i = start
    while True:
        if line[max(0, i - 3):i] == "../":
            i -= 3
        elif line[max(0, i - 2):i] == "./":
            i -= 2
        else:
            break
    return i == 0 or line[i - 1] in PREFIX_OK


def cmd_refs(root: Path, old: str, new: str, apply: bool, exclude: list[str], keep: list[str]) -> int:
    """One output line per occurrence, so the review can keep single lines (`--keep FILE:LINE`)."""
    pattern = re.compile(re.escape(old))
    keep_set = set(keep)
    changed_files = replaced = skipped = kept = excluded = 0
    for path in tracked_files(root):
        text = read_text(path)
        if text is None or old not in text:
            continue
        rel = path.relative_to(root).as_posix()
        if any(fnmatch.fnmatch(rel, g) for g in exclude):
            excluded += 1
            print(f"excluded    {rel}")
            continue
        out_lines = []
        file_hits = 0
        for lineno, line in enumerate(text.split("\n"), 1):
            pieces, last = [], 0
            for m in pattern.finditer(line):
                ctx = line[max(0, m.start() - 40):m.end() + 20].strip()
                where = f"{rel}:{lineno}"
                if not own_reference(line, m.start()):
                    skipped += 1
                    print(f"skip        {where}  …{ctx}…  (path of another repository?)")
                elif where in keep_set:
                    kept += 1
                    print(f"keep        {where}  …{ctx}…")
                else:
                    pieces.append(line[last:m.start()] + new)
                    last = m.end()
                    file_hits += 1
                    print(f"{'edit' if apply else 'would edit':10}  {where}  …{ctx}…")
            pieces.append(line[last:])
            out_lines.append("".join(pieces))
        if file_hits:
            changed_files += 1
            replaced += file_hits
            if apply:
                path.write_text("\n".join(out_lines), encoding="utf-8")
    verb = "replaced" if apply else "to replace"
    print(f"\n{replaced} reference(s) {verb} in {changed_files} file(s); {skipped} skipped (other repository); "
          f"{kept} kept (--keep); {excluded} file(s) excluded.")
    return 0


PROMPT_NUMBERED = re.compile(r"^(\d{4})-(.+)$")
PROMPT_PLACEHOLDER = re.compile(r"^(?![0-9]{4}-)[0-9xXnN#?]{4}-")


def prompt_stem(name: str) -> tuple[str, str]:
    """`0001-a.prompt.md` -> (`0001-a`, `.prompt.md`)."""
    for ext in (".prompt.md", ".md"):
        if name.endswith(ext):
            return name[: -len(ext)], ext
    return name, ""


def first_added(root: Path, path: Path) -> float:
    proc = subprocess.run(
        ["git", "-C", str(root), "log", "--diff-filter=A", "--follow", "--format=%at", "--",
         path.relative_to(root).as_posix()],
        capture_output=True, text=True, check=False,
    )
    lines = proc.stdout.split()
    return float(lines[-1]) if proc.returncode == 0 and lines else path.stat().st_mtime


def plan_prompts(root: Path) -> list[tuple[Path, str]]:
    """(file, new name) for every prompt whose name changes."""
    prompts = root / ".ai" / "prompts"
    if not prompts.is_dir():
        return []
    groups: dict[str, list[Path]] = {}
    keep: dict[str, str] = {}
    for path in sorted(prompts.glob("*.md")):
        if path.name == "README.md" or not path.is_file():
            continue
        stem, _ = prompt_stem(path.name)
        m = PROMPT_NUMBERED.match(stem)
        if m and m.group(1) != "0000":
            slug = m.group(2)
            keep.setdefault(slug, m.group(1))
        else:
            slug = PROMPT_PLACEHOLDER.sub("", stem)
        groups.setdefault(slug, []).append(path)
    used = {int(n) for n in keep.values()}
    todo = sorted((s for s in groups if s not in keep),
                  key=lambda s: (min(first_added(root, p) for p in groups[s]), s))
    nxt = max(used, default=0) + 1
    plan = []
    for slug in sorted(groups):
        if slug in keep:
            number = keep[slug]
        else:
            continue
        for path in groups[slug]:
            new = f"{number}-{slug}{prompt_stem(path.name)[1]}"
            if new != path.name:
                plan.append((path, new))
    for slug in todo:
        for path in groups[slug]:
            plan.append((path, f"{nxt:04d}-{slug}{prompt_stem(path.name)[1]}"))
        nxt += 1
    return plan


def cmd_prompts(root: Path, apply: bool) -> int:
    plan = plan_prompts(root)
    targets = [new for _, new in plan]
    if len(set(targets)) != len(targets) or any((p.parent / n).exists() for p, n in plan):
        print("two prompts would get the same name; rename one by hand first", file=sys.stderr)
        return 2
    tracked = {p.resolve() for p in tracked_files(root)}
    for path, new in plan:
        print(f"{'rename' if apply else 'would rename':12}  .ai/prompts/{path.name} -> {new}")
    if not apply:
        print(f"\n{len(plan)} prompt(s) to rename.")
        return 0
    for path, new in plan:
        if path.resolve() in tracked:
            subprocess.run(["git", "-C", str(root), "mv", str(path), str(path.parent / new)], check=True)
        else:
            path.rename(path.parent / new)
    for path, new in plan:
        cmd_refs(root, f".ai/prompts/{path.name}", f".ai/prompts/{new}", True, [], [])
    for path, _ in plan:
        bare = re.compile(rf"(?<![\w./-]){re.escape(path.name)}")
        for file in tracked_files(root):
            text = read_text(file)
            if text is None or path.name not in text:
                continue
            for lineno, line in enumerate(text.split("\n"), 1):
                if bare.search(line):
                    print(f"check       {file.relative_to(root).as_posix()}:{lineno}  bare name {path.name}")
    print(f"\n{len(plan)} prompt(s) renamed.")
    return 0


def cmd_links(root: Path, as_json: bool) -> int:
    broken = []
    for path in tracked_files(root):
        if path.suffix.lower() != ".md":
            continue
        text = read_text(path)
        if text is None:
            continue
        in_fence = False
        for lineno, line in enumerate(text.splitlines(), 1):
            if line.lstrip().startswith(("```", "~~~")):
                in_fence = not in_fence
            if in_fence:
                continue
            for m in LINK.finditer(line):
                target = m.group(1) or m.group(2)
                if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", target) or target.startswith(("#", "/")):
                    continue
                target_path = unquote(target.split("#", 1)[0])
                if not target_path:
                    continue
                if not (path.parent / target_path).exists():
                    broken.append({"file": path.relative_to(root).as_posix(), "line": lineno, "target": target})
    if as_json:
        print(json.dumps(broken, indent=2))
    else:
        for b in broken:
            print(f"{b['file']}:{b['line']}  {b['target']}")
        print(f"\n{len(broken)} broken relative link(s).")
    return 1 if broken else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("refs")
    r.add_argument("old")
    r.add_argument("new")
    r.add_argument("--root", default=".")
    r.add_argument("--apply", action="store_true")
    r.add_argument("--exclude", action="append", default=[], metavar="GLOB",
                   help="repo-relative glob of files to leave alone (files that describe another repository)")
    r.add_argument("--keep", action="append", default=[], metavar="FILE:LINE",
                   help="leave the occurrences on this line alone (a file that mixes both kinds of path)")
    li = sub.add_parser("links")
    li.add_argument("--root", default=".")
    li.add_argument("--json", action="store_true")
    pr = sub.add_parser("prompts")
    pr.add_argument("--root", default=".")
    pr.add_argument("--apply", action="store_true")
    args = ap.parse_args(argv)

    root = Path(args.root).resolve()
    if not root.is_dir():
        print(f"not a directory: {root}", file=sys.stderr)
        return 2
    if args.cmd == "refs":
        if not args.old or args.old == args.new:
            print("OLD must be non-empty and differ from NEW", file=sys.stderr)
            return 2
        return cmd_refs(root, args.old, args.new, args.apply, args.exclude, args.keep)
    if args.cmd == "prompts":
        return cmd_prompts(root, args.apply)
    return cmd_links(root, args.json)


if __name__ == "__main__":
    sys.exit(main())
