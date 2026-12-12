#!/usr/bin/env python3
"""Pack plugins (or the whole marketplace) into zips for upload to claude.ai.

Standard library only, like the rest of tools/: no network, no third-party
packages, no Claude CLI. Imports bump.py beside it and runs validate.py first.

This file is generic: the marketplace-init skill writes it into `tools/` and the
marketplace-lint skill reports a copy that is stale or modified. Do not edit a copy; propose
the change where the skill comes from.

claude.ai organization settings take an uploaded archive rather than a git
remote, so installing from a private git host does not apply there. This script
produces that archive from the working tree, with the same content a
`claude plugin install` would copy and none of the repo scaffolding around it
(`.git/`, CI config, `tools/`, gitignored scratch).

Two shapes, because the two upload surfaces want different things:

    plugin       one zip per plugin, rooted at `<name>/.claude-plugin/plugin.json`
    marketplace  one zip for the catalog, rooted at `<catalog>/.claude-plugin/marketplace.json`

Usage:
    python3 tools/pack.py                        # every plugin -> dist/
    python3 tools/pack.py <plugin> [<plugin> ...] # only these
    python3 tools/pack.py --marketplace          # the whole catalog as one zip
    python3 tools/pack.py --list                 # what would be packed, writes nothing
    python3 tools/pack.py --flat                 # no top-level directory inside the zip
    python3 tools/pack.py --out ../upload        # somewhere other than dist/

File selection follows git: tracked files plus untracked-but-not-ignored ones,
so an uncommitted new skill is packed and `samples/`, `__pycache__/`, and
`.claude/settings.local.json` never are. Without git (or with --no-git) it falls
back to a walk with the same exclusions spelled out.

Zips are byte-identical for identical content — entries are sorted and stamped
with a fixed timestamp — so re-running does not produce a "new" artifact that
differs only in mtime.

Exit codes:
    0  wrote every requested zip
    1  refused: validation failed, or a named plugin does not exist
    2  the script could not run at all (catalog missing or unparseable)
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from bump import CATALOG_REL, MANIFEST_REL, Plugin, load_plugins  # noqa: E402  — same directory

TOOL_VERSION = "1.0.0"

# Fixed DOS timestamp (1980-01-01 00:00:00), the earliest a zip can carry.
# Content-addressable output matters more here than real mtimes: the upload is
# manual, and a diff that is only timestamps hides whether anything changed.
FIXED_TIME = (1980, 1, 1, 0, 0, 0)

# Only consulted when git cannot be. Kept in step with .gitignore by hand;
# git is the real source of truth and the default path.
EXCLUDED_NAMES = {
    ".git",
    ".DS_Store",
    "__pycache__",
    "node_modules",
    "samples",
    ".env",
    ".env.local",
}
EXCLUDED_SUFFIXES = (".pyc",)

# Repo scaffolding that is not part of what a client installs. Only applied to
# the marketplace zip; a plugin directory holds none of it.
MARKETPLACE_ONLY = (".claude-plugin", "plugins", "README.md", "LICENSE")


def git(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, timeout=30, check=False
    )


def git_files(root: Path, rel: str) -> list[Path] | None:
    """Paths under `rel` that git considers part of the project, or None if git is unusable.

    Tracked plus untracked-not-ignored, matching bump.py's change detection: the
    uncommitted skill is exactly the thing someone is trying to hand to a
    colleague, and a gitignored one is exactly the thing that must not leave.
    """
    # An empty pathspec is an error in modern git, so "the whole repo" means no pathspec.
    pathspec = ["--", rel] if rel else []
    tracked = git(root, "ls-files", "-z", *pathspec)
    if tracked.returncode != 0:
        return None
    untracked = git(root, "ls-files", "-z", "--others", "--exclude-standard", *pathspec)
    if untracked.returncode != 0:
        return None
    names = set(tracked.stdout.split("\0")) | set(untracked.stdout.split("\0"))
    # ls-files still lists a tracked file deleted in the working tree.
    return sorted(root / name for name in names if name and (root / name).is_file())


def walked_files(root: Path, rel: str) -> list[Path]:
    """git-free fallback: everything under `rel` minus the exclusion list."""
    found: list[Path] = []
    for path in (root / rel).rglob("*"):
        if not path.is_file():
            continue
        parts = path.relative_to(root).parts
        if any(part in EXCLUDED_NAMES for part in parts):
            continue
        if path.name.endswith(EXCLUDED_SUFFIXES):
            continue
        found.append(path)
    return sorted(found)


def collect(root: Path, rel: str, use_git: bool) -> list[Path]:
    if use_git:
        files = git_files(root, rel)
        if files is not None:
            return files
    return walked_files(root, rel)


def write_zip(dest: Path, root: Path, files: list[Path], strip: str, prefix: str) -> int:
    """Write `files` into `dest`, rewriting `strip/...` paths to `prefix/...`.

    `prefix` empty means a flat zip whose first entry is `.claude-plugin/`.
    Returns the number of entries written.
    """
    dest.parent.mkdir(parents=True, exist_ok=True)
    strip_parts = Path(strip).parts if strip else ()
    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            parts = path.relative_to(root).parts
            if strip_parts:
                parts = parts[len(strip_parts) :]
            arcname = "/".join(((prefix,) if prefix else ()) + parts)
            info = zipfile.ZipInfo(arcname, date_time=FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            # Preserve the executable bit — hook scripts stop being hooks without it.
            mode = 0o755 if path.stat().st_mode & 0o100 else 0o644
            info.external_attr = (0o100000 | mode) << 16
            archive.writestr(info, path.read_bytes())
    return len(files)


def check_hooks(root: Path, plugin: Plugin) -> list[str]:
    """Components that execute or move data, called out before a manual upload."""
    notes = []
    if (plugin.directory / "hooks" / "hooks.json").exists():
        notes.append("ships hooks/hooks.json (executes commands on the host)")
    if (plugin.directory / ".mcp.json").exists():
        notes.append("ships .mcp.json (starts MCP servers)")
    return notes


def run_validate(root: Path) -> bool:
    result = subprocess.run(
        [sys.executable, str(Path(__file__).with_name("validate.py")), "--root", str(root)],
        check=False,
    )
    return result.returncode == 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Pack plugins or the marketplace into zips for upload to claude.ai.",
    )
    parser.add_argument("names", nargs="*", help="plugin slugs to pack (default: all of them)")
    parser.add_argument(
        "--root", default=".", help="marketplace root (the directory containing .claude-plugin/)"
    )
    parser.add_argument("--out", default="dist", help="output directory (default: dist)")
    parser.add_argument(
        "--marketplace",
        action="store_true",
        help="pack the whole catalog as one zip instead of one zip per plugin",
    )
    parser.add_argument(
        "--flat",
        action="store_true",
        help="omit the top-level directory inside the zip (.claude-plugin/ at the root)",
    )
    parser.add_argument("--list", action="store_true", help="show what would be packed, write nothing")
    parser.add_argument("--no-validate", action="store_true", help="skip tools/validate.py first")
    parser.add_argument("--no-git", action="store_true", help="select files by walking, not by git")
    parser.add_argument("--version", action="version", version=f"pack.py {TOOL_VERSION}")
    args = parser.parse_args(argv)

    root = Path(args.root).resolve()
    if not (root / CATALOG_REL).exists():
        print(f"error: no {CATALOG_REL} under {root} — run from the marketplace root or pass --root",
              file=sys.stderr)
        return 2

    plugins = load_plugins(root)
    if args.names:
        known = {p.name: p for p in plugins}
        unknown = [name for name in args.names if name not in known]
        if unknown:
            print(f"error: not in the catalog: {', '.join(unknown)}", file=sys.stderr)
            print(f"       known plugins: {', '.join(sorted(known))}", file=sys.stderr)
            return 1
        plugins = [known[name] for name in args.names]

    if not args.no_validate and not args.list:
        if not run_validate(root):
            print("\nrefusing to pack a catalog that does not validate "
                  "(pass --no-validate to override)", file=sys.stderr)
            return 1
        print()

    out = Path(args.out)
    if not out.is_absolute():
        out = root / out
    use_git = not args.no_git

    targets: list[tuple[str, str, str, str]] = []  # label, source rel, zip stem, prefix
    if args.marketplace:
        version = json.loads((root / CATALOG_REL).read_text(encoding="utf-8")).get(
            "metadata", {}
        ).get("version", "0.0.0")
        stem = f"{root.name}-{version}"
        targets.append((root.name, "", stem, "" if args.flat else root.name))
    else:
        for plugin in plugins:
            version = plugin.manifest_version or plugin.catalog_version or "0.0.0"
            if not plugin.consistent:
                print(f"warning: {plugin.name} version drift — plugin.json {plugin.manifest_version!r} "
                      f"vs catalog {plugin.catalog_version!r}; packing the plugin.json one. "
                      f"Fix with tools/bump.py bump <X.Y.Z> {plugin.name}.", file=sys.stderr)
            targets.append(
                (plugin.name, plugin.rel, f"{plugin.name}-{version}", "" if args.flat else plugin.name)
            )

    for plugin in plugins if not args.marketplace else []:
        for note in check_hooks(root, plugin):
            print(f"note: {plugin.name} {note}")

    for label, rel, stem, prefix in targets:
        files = collect(root, rel, use_git)
        if args.marketplace:
            files = [f for f in files if f.relative_to(root).parts[0] in MARKETPLACE_ONLY]
        if not files:
            print(f"warning: {label} matched no files — nothing packed", file=sys.stderr)
            continue
        if args.list:
            print(f"{label}: {len(files)} file(s) -> {out.name}/{stem}.zip")
            for path in files:
                print(f"  {path.relative_to(root)}")
            continue
        dest = out / f"{stem}.zip"
        count = write_zip(dest, root, files, rel, prefix)
        size = dest.stat().st_size
        print(f"{dest.relative_to(root) if dest.is_relative_to(root) else dest}"
              f"  ({count} files, {size / 1024:.0f} KiB)")

    if not args.list:
        print("\nUpload these in claude.ai -> Settings -> Capabilities (organization).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
