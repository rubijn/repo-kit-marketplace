#!/usr/bin/env python3
"""Bump plugin versions in plugin.json and the marketplace catalog together.

Standard library only, like the rest of tools/: no network, no third-party
packages, no Claude CLI. Imports SEMVER_RE from validate.py beside it.

This file is generic: the marketplace-init skill writes it into `tools/` and the
marketplace-lint skill reports a copy that is stale or modified. Do not edit a copy; propose
the change where the skill comes from.

Two files carry a plugin's version and they must agree — `claude plugin tag`
refuses to release when they diverge. More importantly, a content change that
ships without a bump is invisible to every existing install: the install cache
`~/.claude/plugins/cache/<marketplace>/<plugin>/<version>/` is keyed by version,
so `plugin update` sees no change and skips the re-copy. Editing one file by hand
and forgetting the other is the failure this script exists to remove.

Usage:
    python3 tools/bump.py list                              # versions + drift
    python3 tools/bump.py bump patch <plugin> [<plugin> ...]
    python3 tools/bump.py bump minor --all
    python3 tools/bump.py bump patch --changed              # only what differs from origin/main
    python3 tools/bump.py bump 1.0.0 <plugin>               # explicit version
    python3 tools/bump.py bump patch --changed --dry-run

Exit codes:
    0  success (or a dry run with nothing to object to)
    1  the bump was refused, or `list` found drift
    2  the script could not run at all (catalog missing or unparseable)
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from validate import SEMVER_RE  # noqa: E402  — same directory, stdlib-only like this file

TOOL_VERSION = "1.0.1"

CATALOG_REL = ".claude-plugin/marketplace.json"
MANIFEST_REL = ".claude-plugin/plugin.json"

KINDS = ("patch", "minor", "major")


class BumpError(Exception):
    """Refuses the operation; never leaves one of the two files written."""


@dataclass
class Plugin:
    name: str
    directory: Path  # absolute
    rel: str  # repo-relative, from the catalog `source`
    catalog_version: str
    manifest_version: str

    @property
    def consistent(self) -> bool:
        return self.catalog_version == self.manifest_version


# --- discovery ---------------------------------------------------------------


def load_plugins(root: Path) -> list[Plugin]:
    catalog_path = root / CATALOG_REL
    try:
        catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise SystemExit(f"error: no {CATALOG_REL} under {root} — run from the marketplace root or pass --root")
    except json.JSONDecodeError as exc:
        raise SystemExit(f"error: {CATALOG_REL} is not valid JSON: {exc}")

    plugins: list[Plugin] = []
    for entry in catalog.get("plugins", []):
        name = entry.get("name")
        source = entry.get("source")
        if not isinstance(name, str) or not isinstance(source, str):
            # Non-local sources (a git URL, SHA-pinned) have no plugin.json here
            # to keep in step, so there is nothing for this script to do.
            continue
        if not source.startswith("./"):
            continue
        rel = source[2:].rstrip("/")
        directory = root / rel
        manifest_path = directory / MANIFEST_REL
        try:
            manifest_version = json.loads(manifest_path.read_text(encoding="utf-8")).get("version", "")
        except (OSError, json.JSONDecodeError):
            manifest_version = ""
        plugins.append(
            Plugin(
                name=name,
                directory=directory,
                rel=rel,
                catalog_version=str(entry.get("version", "")),
                manifest_version=str(manifest_version),
            )
        )
    return plugins


# --- version arithmetic ------------------------------------------------------


def bump_string(version: str, kind: str) -> str:
    if not SEMVER_RE.match(version):
        raise BumpError(f"current version {version!r} is not semver")
    major, minor, patch = (int(part) for part in version.split("-")[0].split("+")[0].split("."))
    if kind == "major":
        return f"{major + 1}.0.0"
    if kind == "minor":
        return f"{major}.{minor + 1}.0"
    return f"{major}.{minor}.{patch + 1}"


def resolve_target(plugin: Plugin, spec: str) -> str:
    """`spec` is patch/minor/major, or an explicit semver to set."""
    if spec in KINDS:
        if not plugin.consistent:
            raise BumpError(
                f"{plugin.name}: plugin.json says {plugin.manifest_version!r} but the catalog says "
                f"{plugin.catalog_version!r}. Resolve the drift with an explicit version "
                f"(tools/bump.py bump <X.Y.Z> {plugin.name}) rather than guessing which one is right."
            )
        return bump_string(plugin.manifest_version, spec)
    if not SEMVER_RE.match(spec):
        raise BumpError(f"{spec!r} is neither patch/minor/major nor a semver version")
    return spec


# --- writing -----------------------------------------------------------------


def entry_span(catalog_text: str, name: str) -> tuple[int, int] | None:
    """Where the entry of plugin `name` starts and ends in the text of the catalog.

    Searching the text for the name is not enough: the marketplace, its owner or another
    plugin's author may carry the same one.
    """
    array = re.search(r'"plugins"\s*:\s*\[', catalog_text)
    if not array:
        return None
    decoder = json.JSONDecoder()
    end = array.end()
    while (start := catalog_text.find("{", end)) != -1:
        entry, end = decoder.raw_decode(catalog_text, start)
        if entry.get("name") == name:
            return start, end
    return None


def set_version(root: Path, plugin: Plugin, new_version: str) -> None:
    """Update plugin.json and the catalog entry together.

    Edited as text rather than through json.dumps to keep the hand-formatted
    inline arrays in marketplace.json intact — a reformatted catalog buries the
    one-line change every reviewer is actually looking for.

    Both edits are computed before either is written, so a failure on the second
    file cannot leave the pair inconsistent.
    """
    manifest_path = plugin.directory / MANIFEST_REL
    manifest_text = manifest_path.read_text(encoding="utf-8")
    manifest_patched, count = re.subn(
        r'("version"\s*:\s*")[^"]+(")', rf"\g<1>{new_version}\g<2>", manifest_text, count=1
    )
    if count != 1:
        raise BumpError(f"could not find a 'version' field in {manifest_path}")

    catalog_path = root / CATALOG_REL
    catalog_text = catalog_path.read_text(encoding="utf-8")
    span = entry_span(catalog_text, plugin.name)
    if span is None:
        raise BumpError(f"{plugin.name} has no entry in {CATALOG_REL}")
    match = re.search(r'("version"\s*:\s*")[^"]+(")', catalog_text[span[0]:span[1]])
    if not match:
        raise BumpError(f"the {plugin.name} catalog entry has no 'version' field")
    start, end = span[0] + match.start(), span[0] + match.end()
    catalog_patched = catalog_text[:start] + f'"version": "{new_version}"' + catalog_text[end:]

    manifest_path.write_text(manifest_patched, encoding="utf-8")
    catalog_path.write_text(catalog_patched, encoding="utf-8")


# --- change detection --------------------------------------------------------


def git(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, timeout=30, check=False
    )


def changed_files(root: Path, base_ref: str, plugin: Plugin) -> list[str]:
    """Repo-relative paths under the plugin that differ from `base_ref`.

    Compares the working tree against the ref, not HEAD against it, so the usual
    "edit a skill, then bump" order works before anything is committed. Untracked
    files count too — a brand new skill is exactly the change that must not ship
    unbumped.
    """
    diff = git(root, "diff", "--name-only", base_ref, "--", plugin.rel)
    if diff.returncode != 0:
        raise BumpError(
            f"could not diff against {base_ref} ({diff.stderr.strip() or 'no such ref'}). "
            f"Fetch it, or name the plugins explicitly instead of --changed."
        )
    paths = set(diff.stdout.split())
    untracked = git(root, "ls-files", "--others", "--exclude-standard", "--", plugin.rel)
    paths.update(untracked.stdout.split())
    return sorted(paths)


def base_version(root: Path, base_ref: str, plugin: Plugin) -> str | None:
    """The plugin's version in `base_ref`, or None when it did not exist there."""
    shown = git(root, "show", f"{base_ref}:{plugin.rel}/{MANIFEST_REL}")
    if shown.returncode != 0:
        return None
    try:
        return str(json.loads(shown.stdout).get("version", ""))
    except json.JSONDecodeError:
        return None


def select_changed(root: Path, base_ref: str, plugins: list[Plugin]) -> tuple[list[Plugin], list[Plugin]]:
    """Returns (needs a bump, changed but already bumped).

    A changed plugin is already bumped when its version differs from the one in `base_ref`,
    whatever else changed: one bump per change set, so running `bump --changed` again after
    a bump does nothing. A plugin new since `base_ref` ships at its first version.
    """
    needs, already = [], []
    for plugin in plugins:
        if not changed_files(root, base_ref, plugin):
            continue
        before = base_version(root, base_ref, plugin)
        if before is None or plugin.manifest_version != before:
            already.append(plugin)
        else:
            needs.append(plugin)
    return needs, already


# --- commands ----------------------------------------------------------------


def cmd_list(root: Path, args: argparse.Namespace) -> int:
    plugins = load_plugins(root)
    if not plugins:
        print("no local plugins in the catalog")
        return 0

    width = max(len(p.name) for p in plugins)
    drift = False
    for plugin in plugins:
        if plugin.consistent:
            status = "ok"
        else:
            drift = True
            status = f"MISMATCH  plugin.json={plugin.manifest_version or '<missing>'}"
        print(f"{plugin.name:<{width}}  {plugin.catalog_version:<10}  {status}")

    if args.base_ref:
        try:
            needs, already = select_changed(root, args.base_ref, plugins)
        except BumpError as exc:
            print(f"\nchanged-since check skipped: {exc}", file=sys.stderr)
        else:
            print(f"\nchanged since {args.base_ref}:")
            if not needs and not already:
                print("  (nothing)")
            for plugin in needs:
                print(f"  {plugin.name} — needs a bump")
            for plugin in already:
                print(f"  {plugin.name} — changed, version already raised since {args.base_ref}")

    if drift:
        sys.stdout.flush()  # keep the message under the table it refers to
        print("\nplugin.json and the catalog disagree; fix with an explicit version.", file=sys.stderr)
        return 1
    return 0


def cmd_bump(root: Path, args: argparse.Namespace) -> int:
    plugins = load_plugins(root)
    by_name = {p.name: p for p in plugins}

    if args.changed:
        if args.names or args.all:
            raise BumpError("--changed selects the plugins itself; do not also name them or pass --all")
        selected, already = select_changed(root, args.base_ref, plugins)
        for plugin in already:
            print(f"skip {plugin.name}: its version already differs from {args.base_ref} — already bumped")
        if not selected:
            print(f"nothing changed under a plugin since {args.base_ref}; no bump needed")
            return 0
    elif args.all:
        if args.names:
            raise BumpError("--all selects every plugin; do not also name them")
        selected = plugins
    else:
        if not args.names:
            raise BumpError("name at least one plugin, or pass --all / --changed")
        unknown = [name for name in args.names if name not in by_name]
        if unknown:
            raise BumpError(
                f"unknown plugin(s) {', '.join(unknown)}. Known: {', '.join(sorted(by_name))}"
            )
        selected = [by_name[name] for name in args.names]

    if args.spec not in KINDS and len(selected) > 1:
        raise BumpError("an explicit version can only target one plugin")

    planned = [(plugin, resolve_target(plugin, args.spec)) for plugin in selected]

    for plugin, new_version in planned:
        # Show both sources when they disagree — an explicit version is how drift
        # gets resolved, and "0.5.0 -> 0.5.0" alone would look like a no-op.
        current = (
            plugin.manifest_version
            if plugin.consistent
            else f"{plugin.manifest_version}/{plugin.catalog_version}"
        )
        if args.dry_run:
            print(f"would bump {plugin.name} {current} -> {new_version}")
            continue
        set_version(root, plugin, new_version)
        print(f"{plugin.name} {current} -> {new_version} (plugin.json + marketplace.json)")

    if args.dry_run:
        print("\ndry run — nothing written")
    elif planned:
        print("\nCommit both files together, then release from main with:")
        for plugin, _ in planned:
            print(f"  claude plugin tag {plugin.rel} --push -m '{plugin.name} %s'")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="tools/bump.py",
        description="Bump plugin versions in plugin.json and marketplace.json together.",
    )
    parser.add_argument("--root", default=".", help="marketplace root (default: cwd)")
    parser.add_argument("--version", action="version", version=f"bump.py {TOOL_VERSION}")
    sub = parser.add_subparsers(dest="command", required=True)

    listing = sub.add_parser("list", help="show each plugin's version and flag drift")
    listing.add_argument(
        "--base-ref",
        nargs="?",
        const="origin/main",
        default=None,
        help="also report which plugins changed since this ref (default when bare: origin/main)",
    )

    bump = sub.add_parser("bump", help="bump or set one or more plugin versions")
    bump.add_argument("spec", help="patch | minor | major | an explicit X.Y.Z")
    bump.add_argument("names", nargs="*", help="plugin slugs to bump")
    bump.add_argument("--all", action="store_true", help="every local plugin in the catalog")
    bump.add_argument("--changed", action="store_true", help="every plugin that differs from --base-ref")
    bump.add_argument("--base-ref", default="origin/main", help="ref --changed diffs against")
    bump.add_argument("--dry-run", action="store_true", help="print the plan, write nothing")

    args = parser.parse_args(argv)
    root = Path(args.root).resolve()

    handlers = {"list": cmd_list, "bump": cmd_bump}
    try:
        return handlers[args.command](root, args)
    except BumpError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
