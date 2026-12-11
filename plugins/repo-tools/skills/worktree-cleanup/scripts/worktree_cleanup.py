#!/usr/bin/env python3
"""Find the git worktrees and local branches that can go, say why the others stay, delete on request.

Installed as `git-wt-clean` by the `worktree-cleanup` skill (`install`), so `git wt-clean` runs it.

Usage
  git wt-clean                    report, then ask before deleting (in a terminal)
  git wt-clean --report           report only, delete nothing
  git wt-clean --yes              delete what the report marks DELETE, no question
  git wt-clean --include-ignored  also delete worktrees whose only obstacle is ignored files
  git wt-clean --no-fetch         skip `git fetch --prune` (the remote state may be stale)
  git wt-clean --no-mr            skip the lookup of merged merge or pull requests (glab, gh)

A worktree or branch is deleted only when all of this holds:
  - its branch is merged into origin/<default>: an ancestor of it, every commit already
    there by content (rebase), or a merged GitLab MR or GitHub PR whose head is the branch
    head (squash);
  - the branch no longer exists on origin (it does: the local/remote status is shown);
  - no modified or untracked file, no stash made on the branch;
  - no ignored file other than caches (__pycache__, node_modules, dist...), unless
    --include-ignored;
  - it is not the main checkout, the current directory, a locked worktree, or a directory
    a running process sits in (an agent pane, a shell).
A branch with no commit of its own since it was created is new work, not merged work: kept.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

# Runs glab against the instance of `origin` with that instance's own token (see gitlab_auth.py).
GLAB_RUN = Path(__file__).resolve().parent / "glab_run.py"


# ignored paths that a build or a tool recreates: never a reason to keep a worktree
CACHE_NAMES = {
    "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".venv", "venv", "node_modules",
    "dist", "build", ".astro", ".next", ".turbo", ".cache", ".parcel-cache", ".svelte-kit",
    ".DS_Store", ".wrangler", "coverage", ".tox", ".gradle", "target",
}
CACHE_SUFFIXES = (".pyc", ".pyo", ".log")

DELETE, KEEP, WARN = "DELETE", "KEEP", "WARN"


@dataclass
class Item:
    """One worktree (path set) or one local branch without a worktree (path None)."""
    branch: str | None
    path: Path | None
    head: str = ""
    verdict: str = KEEP
    reasons: list[str] = field(default_factory=list)
    details: list[str] = field(default_factory=list)
    ignored_only: bool = False  # kept only because of non-cache ignored files

    def label(self) -> str:
        where = str(self.path) if self.path else "(no worktree)"
        return f"{self.branch or 'detached ' + self.head[:8]}  {where}"


def git(repo: Path, *args: str, check: bool = False) -> str | None:
    """`git -C repo args` stripped stdout, or None when it fails (raises with check)."""
    result = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    if result.returncode != 0:
        if check:
            raise RuntimeError(f"git {' '.join(args)}: {result.stderr.strip()}")
        return None
    return result.stdout.strip()


def default_branch(repo: Path) -> str:
    ref = git(repo, "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
    return ref.removeprefix("origin/") if ref else "main"


def list_worktrees(repo: Path) -> list[dict]:
    """`git worktree list --porcelain` as dicts, main checkout first."""
    out = git(repo, "worktree", "list", "--porcelain", check=True) or ""
    worktrees = []
    for block in out.split("\n\n"):
        fields: dict[str, str] = {}
        for line in block.splitlines():
            key, _, value = line.partition(" ")
            fields[key] = value
        if "worktree" in fields:
            worktrees.append(fields)
    return worktrees


def local_branches(repo: Path) -> list[str]:
    out = git(repo, "for-each-ref", "--format=%(refname:short)", "refs/heads/") or ""
    return [b for b in out.splitlines() if b]


def process_cwds() -> list[Path] | None:
    """Current directory of every process we can see (lsof), or None when lsof is missing."""
    try:
        result = subprocess.run(["lsof", "-a", "-d", "cwd", "-Fn"], capture_output=True, text=True)
    except FileNotFoundError:
        return None
    return [Path(line[1:]) for line in result.stdout.splitlines() if line.startswith("n/")]


def inside(path: Path, root: Path) -> bool:
    return path == root or root in path.parents


def is_cache(rel: str) -> bool:
    parts = Path(rel.rstrip("/")).parts
    return any(p in CACHE_NAMES for p in parts) or rel.rstrip("/").endswith(CACHE_SUFFIXES)


def size_of(path: Path) -> int:
    if path.is_file() or path.is_symlink():
        return path.lstat().st_size
    total = 0
    for root, _, files in os.walk(path):
        for name in files:
            try:
                total += (Path(root) / name).lstat().st_size
            except OSError:
                pass
    return total


def human(size: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return ""


def tree_state(path: Path) -> tuple[list[str], list[str]]:
    """(modified or untracked entries, non-cache ignored entries with their size)."""
    out = git(path, "status", "--porcelain", "--ignored=matching", "--untracked-files=all") or ""
    dirty, ignored = [], []
    for line in out.splitlines():
        code, rel = line[:2], line[3:]
        if code == "!!":
            if not is_cache(rel):
                ignored.append(f"{rel} ({human(size_of(path / rel))})")
        else:
            dirty.append(f"{code} {rel}")
    return dirty, ignored


def stashes_of(repo: Path, branch: str) -> list[str]:
    out = git(repo, "stash", "list", "--format=%gd %gs") or ""
    return [line for line in out.splitlines()
            if f" on {branch}:" in line or f" On {branch}:" in line]


def parse_merged(forge: str, stdout: str) -> dict | None:
    """The first request of a `glab mr list` or `gh pr list` JSON answer as {iid, sha, ref}."""
    try:
        found = json.loads(stdout or "[]")
    except json.JSONDecodeError:
        return None
    if not isinstance(found, list) or not found or not isinstance(found[0], dict):
        return None
    first = found[0]
    if forge == "github":
        return {"iid": first.get("number"), "sha": first.get("headRefOid"),
                "ref": f"PR #{first.get('number')}"}
    return {"iid": first.get("iid"), "sha": first.get("sha"), "ref": f"MR !{first.get('iid')}"}


def merged_mr(repo: Path, branch: str) -> dict | None:
    """The most recent merged GitLab MR or GitHub PR whose source is `branch`, or None.

    Asked to the forge's own CLI: `gh` when the host of `origin` contains `github`, `glab`
    otherwise, run through glab_run.py so that the token is the one of that GitLab instance.
    No CLI on PATH, not logged in, any failure: None, so the branch is judged on its commits
    alone and kept when in doubt.
    """
    url = git(repo, "remote", "get-url", "origin") or ""
    if "github" in url:
        forge = "github"
        command = ["gh", "pr", "list", "--state", "merged", "--head", branch,
                   "--json", "number,headRefOid", "--limit", "1"]
    else:
        forge = "gitlab"
        command = ["glab", "mr", "list", "--merged", "--source-branch", branch, "-F", "json"]
    if shutil.which(command[0]) is None:
        return None
    if forge == "gitlab" and GLAB_RUN.is_file():
        command = [sys.executable, "-I", str(GLAB_RUN), *command[1:]]
    result = subprocess.run(command, cwd=repo, capture_output=True, text=True)
    if result.returncode != 0:
        return None
    return parse_merged(forge, result.stdout)


def request_name(mr: dict) -> str:
    return mr.get("ref") or f"MR !{mr.get('iid')}"


def judge_branch(repo: Path, item: Item, base: str, use_mr: bool) -> bool:
    """True when the branch is merged and gone from origin; else set item.verdict and say why."""
    branch, head = item.branch, item.head
    remote_ref = f"refs/remotes/origin/{branch}"
    if git(repo, "rev-parse", "--verify", "--quiet", remote_ref):
        counts = git(repo, "rev-list", "--left-right", "--count", f"{head}...{remote_ref}") or "0 0"
        ahead, behind = counts.split()
        item.verdict = KEEP
        item.reasons.append(f"still on origin: {ahead} ahead, {behind} behind origin/{branch}")
        return False

    if git(repo, "merge-base", "--is-ancestor", head, base) is not None:
        reflog = git(repo, "reflog", "show", "--format=%gs", f"refs/heads/{branch}") or ""
        entries = [e for e in reflog.splitlines() if e]
        # one reflog entry, "branch: Created from main": nothing committed on it since
        if (len(entries) == 1 and entries[0].startswith("branch: Created from")
                and f"origin/{branch}" not in entries[0]):
            item.verdict = KEEP
            item.reasons.append(f"new branch, no commit of its own yet (created from {base})")
            return False
        item.details.append(f"merged into {base}")
        return True

    cherry = git(repo, "cherry", base, head) or ""
    unique = [line[2:] for line in cherry.splitlines() if line.startswith("+")]
    if not unique:
        item.details.append(f"merged into {base} (every commit there by content)")
        return True

    mr = merged_mr(repo, branch) if use_mr else None
    if mr and mr.get("sha") == head:
        item.details.append(f"merged by {request_name(mr)} (squash)")
        return True
    after = []
    if mr and mr.get("sha") and git(repo, "merge-base", "--is-ancestor", mr["sha"], head) is not None:
        after = (git(repo, "log", "--format=%h %s", f"{mr['sha']}..{head}") or "").splitlines()

    item.verdict = WARN
    if after:
        item.reasons.append(f"{request_name(mr)} merged, but {len(after)} commit(s) made after it "
                            f"exist only here: deleting the branch loses them")
        item.details.extend(after)
        return False
    local = (git(repo, "log", "--format=%h %s", head, "--not", "--remotes") or "").splitlines()
    if local:
        item.reasons.append(f"{len(local)} commit(s) only in this clone, on no remote branch: "
                            f"deleting the branch loses them")
        item.details.extend(local)
    else:
        item.reasons.append(f"not merged into {base}; its commits are on another remote branch")
    return False


def analyse(repo: Path, cwd: Path, use_mr: bool) -> tuple[str, list[Item]]:
    base = f"origin/{default_branch(repo)}"
    worktrees = list_worktrees(repo)
    main_path = Path(worktrees[0]["worktree"])
    cwds = process_cwds()
    items: list[Item] = []
    in_worktree: set[str] = set()

    for wt in worktrees:
        path = Path(wt["worktree"])
        branch = wt.get("branch", "").removeprefix("refs/heads/") or None
        if branch:
            in_worktree.add(branch)
        if path == main_path:
            continue
        item = Item(branch, path, wt.get("HEAD", ""))
        items.append(item)
        if "prunable" in wt or not path.is_dir():
            item.verdict = KEEP
            item.reasons.append("directory gone: `git worktree prune` forgets it")
            continue
        blockers: list[str] = []
        if "locked" in wt:
            blockers.append("locked (git worktree unlock to allow)")
        if inside(cwd, path):
            blockers.append("you are in it")
        busy = [p for p in (cwds or []) if inside(p, path)]
        if busy:
            blockers.append(f"{len(busy)} running process(es) have their current directory in it")
        if branch is None:
            blockers.append("detached HEAD: no branch to check")
        else:
            stash = stashes_of(repo, branch)
            if stash:
                blockers.append(f"{len(stash)} stash(es) made on this branch")
                item.details.extend(stash)
        dirty, ignored = tree_state(path)
        if dirty:
            blockers.append(f"{len(dirty)} modified or untracked file(s): removing the worktree loses them")
            item.details.extend(dirty[:15] + ([f"... {len(dirty) - 15} more"] if len(dirty) > 15 else []))
        merged = judge_branch(repo, item, base, use_mr) if branch else False
        item.reasons[:0] = blockers
        if merged:
            item.verdict = WARN if blockers else DELETE
        elif branch is None:
            item.verdict = KEEP
        elif dirty and item.verdict == KEEP:
            item.verdict = WARN
        if ignored:
            item.details.extend(f"ignored: {i}" for i in ignored[:15])
            if item.verdict == DELETE:
                item.verdict = WARN
                item.ignored_only = True
                item.reasons.append(f"{len(ignored)} ignored file(s) that are not caches "
                                    f"(.env, renders...): --include-ignored deletes them too")

    for branch in local_branches(repo):
        if branch in in_worktree or f"origin/{branch}" == base:
            continue
        item = Item(branch, None, git(repo, "rev-parse", branch) or "")
        stash = stashes_of(repo, branch)
        if stash:
            item.reasons.append(f"{len(stash)} stash(es) made on this branch")
            item.details.extend(stash)
        if judge_branch(repo, item, base, use_mr):
            item.verdict = WARN if stash else DELETE
        items.append(item)
    return base, items


def report(base: str, items: list[Item]) -> None:
    titles = {DELETE: "To delete", WARN: "Kept: would lose work (warning)",
              KEEP: "Kept: still in use"}
    for verdict in (DELETE, WARN, KEEP):
        group = [i for i in items if i.verdict == verdict]
        if not group:
            continue
        print(f"\n{titles[verdict]} ({len(group)})")
        for item in sorted(group, key=lambda i: (i.path is None, i.branch or "")):
            print(f"  {item.label()}")
            for reason in item.reasons:
                print(f"    - {reason}")
            for detail in item.details:
                print(f"      {detail}")
    if not items:
        print("Nothing besides the main checkout and the default branch.")
    print(f"\nCompared with {base}.")


def deletable(item: Item, include_ignored: bool) -> bool:
    return item.verdict == DELETE or (include_ignored and item.ignored_only)


def apply(repo: Path, items: list[Item], include_ignored: bool) -> int:
    failures = 0
    for item in items:
        if not deletable(item, include_ignored):
            continue
        if item.path:
            force = ["--force"] if item.ignored_only else []
            if git(repo, "worktree", "remove", *force, str(item.path)) is None:
                print(f"  failed: git worktree remove {item.path}", file=sys.stderr)
                failures += 1
                continue
            print(f"  removed worktree {item.path}")
        if item.branch:
            # -D: a squash-merged branch is not an ancestor of the base, -d would refuse it
            if git(repo, "branch", "-D", item.branch) is None:
                print(f"  failed: git branch -D {item.branch}", file=sys.stderr)
                failures += 1
                continue
            print(f"  deleted branch {item.branch} (was {item.head[:8]})")
    git(repo, "worktree", "prune")
    return failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="git wt-clean", description=__doc__.split("\n\n")[0])
    parser.add_argument("--report", action="store_true", help="report only, delete nothing")
    parser.add_argument("--yes", action="store_true", help="delete without asking")
    parser.add_argument("--include-ignored", action="store_true",
                        help="also delete worktrees kept only for non-cache ignored files")
    parser.add_argument("--no-fetch", action="store_true", help="skip git fetch --prune origin")
    parser.add_argument("--no-mr", action="store_true", help="skip the merged MR or PR lookup")
    args = parser.parse_args(argv)

    cwd = Path.cwd().resolve()
    if git(cwd, "rev-parse", "--git-dir") is None:
        print("Not inside a git repository.", file=sys.stderr)
        return 1
    repo = Path(list_worktrees(cwd)[0]["worktree"])
    if not args.no_fetch and git(repo, "fetch", "--prune", "--quiet", "origin") is None:
        print("warning: git fetch --prune origin failed, the remote state may be stale", file=sys.stderr)

    base, items = analyse(repo, cwd, use_mr=not args.no_mr)
    report(base, items)
    todo = [i for i in items if deletable(i, args.include_ignored)]
    if args.report or not todo:
        return 0
    if not args.yes:
        if not sys.stdin.isatty():
            print("\nNo terminal to ask: pass --yes to delete, or --report.")
            return 0
        answer = input(f"\nDelete {len(todo)} item(s) listed above? [y/N] ").strip().lower()
        if answer not in ("y", "yes", "o", "oui"):
            print("Nothing deleted.")
            return 0
    print()
    return 1 if apply(repo, items, args.include_ignored) else 0


if __name__ == "__main__":
    raise SystemExit(main())
