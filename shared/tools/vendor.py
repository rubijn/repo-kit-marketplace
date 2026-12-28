#!/usr/bin/env python3
"""Vendor curated external skills and agents into the marketplace's vendored plugin.

The plugin is the one named by MARKETPLACE_VENDOR_PLUGIN in marketplace.config.json; the
heading and first paragraph of a local directive come from
MARKETPLACE_VENDOR_DIRECTIVE_HEADING and MARKETPLACE_VENDOR_DIRECTIVE_PREAMBLE. Without the
first key the script refuses to run.

This file is generic: the marketplace-init skill writes it into `tools/` and the
marketplace-lint skill reports a copy that is stale or modified. Do not edit a copy; propose
the change where the skill comes from. It imports validate.py beside it.

Run by hand, never by CI. `tools/vendor/sources.json` declares every upstream and
the SHA actually vendored; this script fetches that SHA, copies the component in,
normalizes it to our house rules, and records content hashes so a later hand-edit
cannot pass unnoticed.

Why vendor instead of pointing a marketplace entry at the upstream repo: a plugin
installed from an external source keeps *upstream's* slug, so `shadcn/improve`
would install as `/improve:improve`. The whole point of the vendored plugin is that the
marketplace owns the namespace and the review gate.

Usage:
    python3 tools/vendor.py list
    python3 tools/vendor.py check                       # offline; the CI gate
    python3 tools/vendor.py outdated [name ...] [--json] # network, read-only
    python3 tools/vendor.py add <url> --as <name> --path <p> [--type skill|agent]
    python3 tools/vendor.py sync [name ...] [--dry-run] [--force] [--ref REF]
    python3 tools/vendor.py bump <patch|minor|major>

Exit codes:
    0  success (for outdated: every target is current)
    1  a check failed, a sync was refused, or outdated found a target behind
    2  the script could not run at all (bad sources.json, git missing, or an
       upstream unreachable during outdated)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from validate import (  # noqa: E402  — same directory, stdlib-only like this file
    FRONTMATTER_KEY_RE,
    FULL_SHA_RE,
    SEMVER_RE,
    SLUG_RE,
    VENDOR_EXCLUDE_NAMES,
    DirectiveError,
    Report,
    directive_heading,
    directive_lines,
    directive_section,
    find_yaml_breaking_scalars,
    load_settings,
    sha256_file,
    validate_vendored,
)

TOOL_VERSION = "1.1.1"

SOURCES_REL = "tools/vendor/sources.json"

# Set by configure() from marketplace.config.json before any command runs.
SETTINGS: dict = {}
PLUGIN_NAME = ""
PLUGIN_REL = ""
VENDOR_DOC_REL = ""


def configure(root: Path) -> None:
    """Read the vendored plugin and the directive text from marketplace.config.json."""
    global SETTINGS, PLUGIN_NAME, PLUGIN_REL, VENDOR_DOC_REL
    report = Report()
    settings = load_settings(report, root)
    if report.errors:
        raise VendorError("; ".join(f"{f.where}: {f.message}" for f in report.errors))
    plugin = settings.get("MARKETPLACE_VENDOR_PLUGIN")
    if not plugin:
        raise VendorError(
            "marketplace.config.json sets no MARKETPLACE_VENDOR_PLUGIN: name the plugin that "
            "holds vendored content first."
        )
    if not SLUG_RE.match(plugin):
        raise VendorError(f"MARKETPLACE_VENDOR_PLUGIN {plugin!r} must be a kebab-case plugin name")
    SETTINGS, PLUGIN_NAME = settings, plugin
    PLUGIN_REL = f"plugins/{PLUGIN_NAME}"
    VENDOR_DOC_REL = f"{PLUGIN_REL}/VENDOR.md"

COMPONENT_TYPES = ("skill", "agent")

# A skill directory is copied whole. It was briefly an allowlist of known sibling
# directories (references/, scripts/, …) on the theory that upstream repo roots
# carry junk — but skills routinely keep a helper script or a config file loose
# beside SKILL.md, and dropping those ships a skill that loads and then fails at
# the first thing it tries to do. Silently. Completeness is the safer default:
# an extra README costs nothing, a missing fetch_feeds.py breaks the skill.
#
# Set "exclude": ["…"] on a target for the rare noisy upstream, typically one
# where `path` is the repository root.
DEFAULT_EXCLUDE = ()

# Never copied and never hashed, at any depth. Defined in validate.py so gate 9
# and this script cannot disagree about which files count.
EXCLUDE_NAMES = VENDOR_EXCLUDE_NAMES

# Tools broad enough that a vendored component holding them deserves a second look.
BROAD_TOOLS = ("bash", "write", "edit", "webfetch", "websearch")

# Crude but effective: a bundled script that reaches the network is the single
# thing a vendoring review most wants surfaced.
NETWORK_MARKERS = ("curl ", "wget ", "urllib", "requests.", "http://", "https://", "fetch(", "socket.")


class VendorError(Exception):
    """A condition the operator must resolve; never raised for upstream content alone."""


# --- shell -------------------------------------------------------------------


def git(args: list[str], cwd: Path, capture: bool = True) -> str:
    completed = subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=capture,
        text=True,
        timeout=180,
        check=False,
    )
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()
        raise VendorError(f"git {' '.join(args)} failed: {detail}")
    return completed.stdout or ""


# --- frontmatter editing -----------------------------------------------------


class Frontmatter:
    """Line-oriented editor for a YAML frontmatter block.

    Deliberately not a YAML parser — stdlib has none, and rewriting through one
    would reflow the upstream block and make every future diff unreadable. Edits
    are surgical: only the lines we touch change.
    """

    def __init__(self, text: str) -> None:
        lines = text.splitlines()
        if not lines or lines[0].strip() != "---":
            raise VendorError("file does not start with a '---' frontmatter block")
        close = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
        if close is None:
            raise VendorError("unterminated frontmatter (no closing '---')")
        self.head = lines[1:close]
        self.body = lines[close + 1 :]

    # -- lookup

    def _index(self, key: str) -> int | None:
        for i, line in enumerate(self.head):
            if not line or line[0] in (" ", "\t", "#", "-"):
                continue
            match = FRONTMATTER_KEY_RE.match(line)
            if match and match.group(1) == key:
                return i
        return None

    def _span(self, index: int) -> int:
        """Return the exclusive end of the key at `index`, including indented children."""
        end = index + 1
        while end < len(self.head) and self.head[end][:1] in (" ", "\t"):
            end += 1
        return end

    def has(self, key: str) -> bool:
        return self._index(key) is not None

    def get(self, key: str) -> str | None:
        index = self._index(key)
        if index is None:
            return None
        match = FRONTMATTER_KEY_RE.match(self.head[index])
        return match.group(2).strip().strip("\"'") if match else None

    # -- mutation

    def set_scalar(self, key: str, literal: str) -> None:
        """Set `key` to a literal already in its final YAML form."""
        index = self._index(key)
        if index is None:
            self.head.append(f"{key}: {literal}")
            return
        self.head[index : self._span(index)] = [f"{key}: {literal}"]

    def rename(self, old: str, new: str) -> None:
        index = self._index(old)
        if index is None:
            return
        match = FRONTMATTER_KEY_RE.match(self.head[index])
        self.head[index] = f"{new}: {match.group(2)}" if match else self.head[index]

    def remove(self, key: str) -> None:
        index = self._index(key)
        if index is not None:
            del self.head[index : self._span(index)]

    def quote(self, key: str) -> bool:
        """Single-quote an unquoted scalar. Returns True when it changed something."""
        index = self._index(key)
        if index is None:
            return False
        match = FRONTMATTER_KEY_RE.match(self.head[index])
        if not match:
            return False
        value = match.group(2).strip()
        if not value or value[0] in "\"'|>[{":
            return False
        self.head[index] = f"{key}: '{value.replace(chr(39), chr(39) * 2)}'"
        return True

    def nested_set(self, parent: str, child: str, literal: str) -> None:
        """Set `parent.child`, creating the parent block if absent, preserving siblings."""
        index = self._index(parent)
        if index is None:
            self.head.extend([f"{parent}:", f"  {child}: {literal}"])
            return

        end = self._span(index)
        indent = "  "
        for line in self.head[index + 1 : end]:
            stripped = line.lstrip()
            if stripped:
                indent = line[: len(line) - len(stripped)]
                break

        for i in range(index + 1, end):
            stripped = self.head[i].lstrip()
            match = FRONTMATTER_KEY_RE.match(stripped)
            if match and match.group(1) == child:
                self.head[i] = f"{indent}{child}: {literal}"
                return

        self.head.insert(end, f"{indent}{child}: {literal}")

    def render(self) -> str:
        return "\n".join(["---", *self.head, "---", *self.body]) + "\n"


def yaml_literal(value: str) -> str:
    """Quote a value only when it needs it, so simple values stay readable."""
    if value and not re.search(r"[:#\"'{}\[\],&*?|>%@`]|^\s|\s$", value):
        return value
    return "'" + value.replace("'", "''") + "'"


# --- sources.json ------------------------------------------------------------


def load_sources(root: Path) -> dict:
    path = root / SOURCES_REL
    if not path.is_file():
        return {"targets": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise VendorError(f"{SOURCES_REL}: {exc}") from exc
    if not isinstance(data.get("targets"), dict):
        raise VendorError(f"{SOURCES_REL}: top-level 'targets' must be an object")
    return data


def save_sources(root: Path, data: dict) -> None:
    path = root / SOURCES_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    ordered = {"$comment": data.get("$comment", comment()), "targets": {}}
    for name in sorted(data["targets"]):
        ordered["targets"][name] = data["targets"][name]
    path.write_text(json.dumps(ordered, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def comment() -> str:
    """The $comment of a new sources.json; an existing one is kept as written."""
    return (
        f"Curated external components vendored into {PLUGIN_REL}. Managed by "
        "tools/vendor.py — a change that moves a 'sha' is the audit trail. Hand-editing "
        "'hashes' defeats drift detection; re-run 'vendor.py sync' instead."
    )


# --- hashing and drift -------------------------------------------------------


def target_root(root: Path, name: str, kind: str) -> Path:
    if kind == "agent":
        return root / PLUGIN_REL / "agents" / f"{name}.md"
    return root / PLUGIN_REL / "skills" / name


def hash_target(root: Path, name: str, kind: str) -> dict[str, str]:
    """Content hashes, keyed by path relative to the component root."""
    base = target_root(root, name, kind)
    if kind == "agent":
        return {base.name: sha256_file(base)} if base.is_file() else {}
    if not base.is_dir():
        return {}
    return {
        str(p.relative_to(base)): sha256_file(p)
        for p in sorted(base.rglob("*"))
        if p.is_file() and not set(p.relative_to(base).parts) & EXCLUDE_NAMES
    }


def drift(root: Path, name: str, entry: dict) -> list[str]:
    recorded = entry.get("hashes") or {}
    actual = hash_target(root, name, entry.get("type", "skill"))
    problems = []
    for rel in sorted(set(recorded) | set(actual)):
        if rel not in actual:
            problems.append(f"missing: {rel}")
        elif rel not in recorded:
            problems.append(f"untracked: {rel}")
        elif recorded[rel] != actual[rel]:
            problems.append(f"modified: {rel}")
    return problems


# --- normalization -----------------------------------------------------------


def entry_directive(root: Path, name: str, entry: dict) -> list[str]:
    """directive_lines() with the error a sync reports. Rendering lives in validate.py
    so its vendored check can re-render the section and catch a stale copy."""
    try:
        return directive_lines(entry, root)
    except DirectiveError as exc:
        raise VendorError(f"{name}: {exc}") from exc


def normalize(
    text: str, name: str, entry: dict, sha: str, kind: str, directive: list[str]
) -> tuple[str, list[str]]:
    """Bridge upstream frontmatter to the house rules in tools/validate.py.

    Three of these failures are silent at runtime, which is the whole reason this
    is mechanical rather than a review checklist.
    """
    notes: list[str] = []
    frontmatter = Frontmatter(text)

    # Must run first. An unquoted value containing ': ' makes YAML read a nested
    # mapping and drop *every* frontmatter field, so the component loads with empty
    # metadata and never triggers — with nothing at runtime saying why.
    for key, _ in find_yaml_breaking_scalars(text):
        if frontmatter.quote(key):
            notes.append(f"quoted '{key}:' — embedded ': ' would have voided the frontmatter")

    if frontmatter.get("name") != name:
        notes.append(f"name {frontmatter.get('name')!r} -> {name!r}")
        frontmatter.set_scalar("name", name)

    if not frontmatter.get("description"):
        raise VendorError("upstream component has no 'description' — it would never trigger")

    if kind == "skill":
        # Skills use allowed-tools; agents legitimately use bare `tools:`.
        if frontmatter.has("tools") and not frontmatter.has("allowed-tools"):
            frontmatter.rename("tools", "allowed-tools")
            notes.append("renamed 'tools:' -> 'allowed-tools:'")

        # The one rewrite that changes behaviour, so it is per-entry and explicit.
        # A vendored skill's description competes with our own for model invocation;
        # curated external tools stay predictable when they are slash-only.
        # `slash_only: false` states the opposite choice, so it also wins over upstream's own flag.
        if entry.get("slash_only", True):
            if frontmatter.get("disable-model-invocation") != "true":
                frontmatter.set_scalar("disable-model-invocation", "true")
                notes.append("set 'disable-model-invocation: true' (slash_only)")
        elif frontmatter.has("disable-model-invocation"):
            frontmatter.remove("disable-model-invocation")
            notes.append("removed upstream 'disable-model-invocation' (slash_only is false)")

    frontmatter.nested_set("metadata", "vendored-from", yaml_literal(entry["url"]))
    frontmatter.nested_set("metadata", "vendored-path", yaml_literal(entry["path"]))
    frontmatter.nested_set("metadata", "vendored-sha", sha)

    # The sanctioned way to change a vendored component's behaviour locally. It is
    # applied by the sync, so it is re-applied on every upstream bump and covered by
    # the content hashes — unlike a hand-edit, which the next sync silently discards.
    if directive:
        while frontmatter.body and not frontmatter.body[-1].strip():
            frontmatter.body.pop()
        frontmatter.body += ["", *directive_section(directive, SETTINGS)]
        notes.append(f"appended a {len(directive)}-line local directive")

    out = frontmatter.render()
    residual = find_yaml_breaking_scalars(out)
    if residual:
        raise VendorError(
            "frontmatter still breaks YAML after normalization: "
            + "; ".join(f"{key}: {reason}" for key, reason in residual)
        )
    return out, notes


# --- safety report -----------------------------------------------------------


def safety_report(checkout: Path, component: Path, entry: dict, kind: str) -> tuple[list[str], list[str]]:
    """Return (refusals, warnings): what a vendoring review must see before anything lands."""
    refusals: list[str] = []
    warnings: list[str] = []

    # Distinguish what would land in *our* tree from what merely exists upstream.
    # Inside the copied component, a hooks or MCP file is ours to ship and needs an
    # explicit flag. Elsewhere in the repo it is context for the reviewer.
    for rel, flag in (("hooks/hooks.json", "allow_hooks"), (".mcp.json", "allow_mcp")):
        inside = component / rel if component.is_dir() else None
        if inside is not None and inside.exists() and not entry.get(flag):
            refusals.append(
                f"component ships {rel}, which executes arbitrary commands or moves data off "
                f"the machine. Have it reviewed, then set "
                f'"{flag}": true in {SOURCES_REL}.'
            )
        elsewhere = checkout / rel
        if elsewhere.exists() and (inside is None or not inside.exists()):
            warnings.append(f"upstream repo contains {rel} outside the vendored path (not copied)")

    files = [component] if component.is_file() else [p for p in component.rglob("*") if p.is_file()]

    # The tool grant, which is the part of a third-party component that can actually
    # do something to the machine.
    entry_file = component if component.is_file() else component / "SKILL.md"
    parts = entry_file.read_text(encoding="utf-8", errors="replace").split("---", 2)
    block = parts[1] if len(parts) > 2 else ""
    grant = re.search(r"^(?:allowed-tools|tools)\s*:\s*(.*)$", block, re.MULTILINE)
    if grant is None:
        warnings.append(
            "declares no tool restriction, so it inherits the full tool set. Consider adding "
            "an 'allowed-tools' line upstream, or accept it deliberately."
        )
    else:
        broad = [t for t in BROAD_TOOLS if re.search(rf"\b{t}\b(?!\()", grant.group(1), re.IGNORECASE)]
        if broad:
            warnings.append(f"grants unscoped {', '.join(sorted(broad))}")

    # Every copied non-prose file, not just scripts/. A skill's helper often sits
    # loose beside SKILL.md — `digest`'s fetch_feeds.py is a urllib fetcher that a
    # scripts/-only scan missed entirely, which defeats the point of this report.
    base = component.parent if component.is_file() else component
    for path in files:
        if path.suffix.lower() in (".md", ".txt") or path.name == "SKILL.md":
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        hits = sorted({marker for marker in NETWORK_MARKERS if marker in text})
        if hits:
            warnings.append(
                f"{path.relative_to(base)} reaches the network ({', '.join(hits)})"
            )

    total = sum(p.stat().st_size for p in files)
    warnings.append(f"{len(files)} file(s), {total:,} bytes")
    return refusals, warnings


# --- fetch and copy ----------------------------------------------------------


def fetch(url: str, ref: str, subpath: str, dest: Path) -> str:
    """Shallow sparse checkout into `dest`. Returns the resolved SHA."""
    git(["init", "-q", "."], cwd=dest)
    git(["remote", "add", "origin", url], cwd=dest)
    git(["fetch", "-q", "--depth", "1", "origin", ref], cwd=dest)
    if subpath not in (".", ""):
        # Cone mode needs git >= 2.25; already a documented client prerequisite.
        git(["sparse-checkout", "set", "--cone", subpath], cwd=dest)
    git(["checkout", "-q", "FETCH_HEAD"], cwd=dest)
    return git(["rev-parse", "FETCH_HEAD"], cwd=dest).strip()


def copy_skill(src: Path, dst: Path, exclude: tuple[str, ...] = DEFAULT_EXCLUDE) -> list[str]:
    """Copy the whole skill directory. Returns the names deliberately skipped.

    Modes are preserved (shutil.copy2 / copytree), because a helper script that
    arrives without its executable bit fails in a way that looks nothing like the
    cause.
    """
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True)

    skipped = []
    for child in sorted(src.iterdir()):
        if child.name in EXCLUDE_NAMES:
            continue
        if child.name == "SKILL.md":
            continue  # written separately, after normalization
        if child.name in exclude:
            skipped.append(child.name)
            continue
        if child.is_dir():
            shutil.copytree(
                child,
                dst / child.name,
                ignore=shutil.ignore_patterns(*EXCLUDE_NAMES, *exclude),
            )
        else:
            shutil.copy2(child, dst / child.name)
    return skipped


# --- version bumping ---------------------------------------------------------


def bump_string(version: str, kind: str) -> str:
    if not SEMVER_RE.match(version):
        raise VendorError(f"current version {version!r} is not semver")
    major, minor, patch = (int(part) for part in version.split("-")[0].split("+")[0].split("."))
    if kind == "major":
        return f"{major + 1}.0.0"
    if kind == "minor":
        return f"{major}.{minor + 1}.0"
    return f"{major}.{minor}.{patch + 1}"


def read_plugin_version(root: Path) -> str:
    manifest = root / PLUGIN_REL / ".claude-plugin" / "plugin.json"
    return json.loads(manifest.read_text(encoding="utf-8"))["version"]


def write_versions(root: Path, new_version: str) -> None:
    """Update plugin.json and the catalog entry together.

    Both must agree or `claude plugin tag` refuses to release, and a content change
    that ships without a bump is invisible to clients: the install cache is keyed by
    version, so `plugin update` sees no change and skips the re-copy.

    Edited as text rather than through json.dumps to keep the hand-formatted inline
    arrays in marketplace.json intact — a reformatted catalog buries the one-line
    change every reviewer is actually looking for.
    """
    manifest_path = root / PLUGIN_REL / ".claude-plugin" / "plugin.json"
    text = manifest_path.read_text(encoding="utf-8")
    patched, count = re.subn(r'("version"\s*:\s*")[^"]+(")', rf"\g<1>{new_version}\g<2>", text, count=1)
    if count != 1:
        raise VendorError(f"could not find a 'version' field in {manifest_path}")
    manifest_path.write_text(patched, encoding="utf-8")

    catalog_path = root / ".claude-plugin" / "marketplace.json"
    text = catalog_path.read_text(encoding="utf-8")
    anchor = text.find(f'"name": "{PLUGIN_NAME}"')
    if anchor == -1:
        raise VendorError(f"{PLUGIN_NAME} has no entry in .claude-plugin/marketplace.json")
    match = re.search(r'("version"\s*:\s*")[^"]+(")', text[anchor:])
    if not match:
        raise VendorError(f"the {PLUGIN_NAME} catalog entry has no 'version' field")
    start = anchor + match.start()
    end = anchor + match.end()
    catalog_path.write_text(
        text[:start] + f'"version": "{new_version}"' + text[end:],
        encoding="utf-8",
    )


# --- VENDOR.md ---------------------------------------------------------------


def write_vendor_doc(root: Path, data: dict) -> None:
    targets = data["targets"]
    lines = [
        f"# Vendored content — `{PLUGIN_NAME}`",
        "",
        "Generated by `tools/vendor.py`. Do not edit by hand.",
        "",
        "Every component here is maintained outside this repository, vendored at a pinned",
        "SHA and normalized to the house rules. The Upstream column says where each one",
        f"comes from. `{SOURCES_REL}` is the source of truth; the license texts",
        f"are retained verbatim under `{PLUGIN_REL}/licenses/`.",
        "",
        "| Component | Kind | Upstream | Path | Pinned SHA | License | Slash-only |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for name in sorted(targets):
        entry = targets[name]
        url = entry.get("url", "")
        pretty = re.sub(r"^https?://(www\.)?|\.git$", "", url)
        sha = entry.get("sha", "")
        slash = "yes" if entry.get("slash_only", True) and entry.get("type") == "skill" else "—"
        lines.append(
            f"| `{name}` | {entry.get('type', 'skill')} | [{pretty}]({url}) | "
            f"`{entry.get('path', '.')}` | `{sha[:12]}` | {entry.get('license', '?')} | {slash} |"
        )

    directed = [
        name for name in sorted(targets) if targets[name].get("directive") or targets[name].get("directive_file")
    ]
    if directed:
        lines += [
            "",
            "## Local directives",
            "",
            "These components carry a `directive` from `sources.json`, appended by the sync",
            f"under a `{directive_heading(SETTINGS)}` heading. It overrides upstream where they conflict.",
            "",
        ]
        for name in directed:
            shared = targets[name].get("directive_file")
            lines.append(f"- `{name}`" + (f", including the shared text in `{shared}`" if shared else ""))

    lines += [
        "",
        "## Updating",
        "",
        "```bash",
        "python3 tools/vendor.py sync <name> --dry-run   # read the safety report first",
        "python3 tools/vendor.py sync <name>",
        "python3 tools/vendor.py bump minor              # clients never see an unbumped change",
        "```",
        "",
        "Vendored files are a strict mirror. Hand-edit one and the next `sync` refuses",
        "until you pass `--force`; upstream fixes belong upstream, and a small local",
        "behaviour change belongs in the entry's `directive`. Anything larger belongs in",
        "a first-party skill that wraps this one.",
        "",
    ]
    (root / VENDOR_DOC_REL).write_text("\n".join(lines), encoding="utf-8")


# --- subcommands -------------------------------------------------------------


def cmd_list(root: Path, args: argparse.Namespace) -> int:
    data = load_sources(root)
    if not data["targets"]:
        print(f"no targets declared in {SOURCES_REL}")
        return 0
    for name in sorted(data["targets"]):
        entry = data["targets"][name]
        problems = drift(root, name, entry)
        state = "clean" if not problems else f"DRIFT ({len(problems)})"
        print(f"{name:<24} {entry.get('type', 'skill'):<6} {entry.get('sha', '')[:12]}  {entry.get('ref', ''):<10} {state}")
        for problem in problems:
            print(f"    {problem}")
    return 0


def cmd_check(root: Path, args: argparse.Namespace) -> int:
    """Offline integrity check. Delegates to the validator so CI has one gate."""
    report = Report()
    validate_vendored(report, root, SETTINGS)
    report.render()
    return 1 if report.errors else 0


# --- outdated: is upstream ahead of the pin? ----------------------------------
#
# `list` and `check` only prove the vendored files match their hashes. Neither can
# say whether upstream moved: that needs the network. `outdated` does, and writes
# nothing in the tree. It is the question to ask before a sync.
#
# An upstream HEAD that moved is not enough to call a target outdated. Most of
# these repositories hold many skills, so the test is whether a commit since the
# pin changed a file under the vendored path that a sync would actually copy.

STAMP_NAME = "vendor-last-check.json"


def stamp_path(root: Path) -> Path | None:
    """Where the last full `outdated` result is kept: the git common dir, shared by
    every worktree of the clone and never committed. None outside a git repo."""
    try:
        common = git(["rev-parse", "--git-common-dir"], cwd=root).strip()
    except (VendorError, OSError):
        return None
    path = Path(common)
    return (path if path.is_absolute() else root / path) / STAMP_NAME


def mirror(url: str, cache: dict[str, Path], tmp: Path) -> Path:
    """One bare, blob-less clone per upstream URL: commits and trees only, which is
    all `log` and `diff --name-only` read. Several targets share one repository."""
    if url not in cache:
        dest = tmp / f"m{len(cache)}"
        git(["clone", "-q", "--bare", "--filter=blob:none", url, str(dest)], cwd=tmp)
        cache[url] = dest
    return cache[url]


def counted(rel: str, subpath: str, exclude: tuple[str, ...]) -> bool:
    """Would a sync copy this upstream file? Mirrors copy_skill's exclusions."""
    path = Path(rel)
    if set(path.parts) & EXCLUDE_NAMES:
        return False
    if subpath not in (".", ""):
        try:
            path = path.relative_to(subpath)
        except ValueError:
            return False
    return not (path.parts and path.parts[0] in exclude)


def upstream_state(name: str, entry: dict, cache: dict[str, Path], tmp: Path) -> dict:
    ref = entry.get("ref") or "main"
    pin = entry.get("sha", "")
    subpath = entry.get("path", ".") or "."
    pinned = bool(FULL_SHA_RE.match(ref))
    result: dict = {
        "name": name, "url": entry["url"], "ref": ref, "path": subpath, "sha": pin,
        "head": "", "status": "", "commits": [], "files": [],
    }
    try:
        repo = mirror(entry["url"], cache, tmp)
        # A target whose ref is a SHA is compared with upstream's default branch,
        # for information only: that pin is a decision, not a lag.
        head = git(["rev-parse", "--verify", f"{'HEAD' if pinned else ref}^{{commit}}"], cwd=repo).strip()
        result["head"] = head
        if not pin:
            result["status"] = "unpinned"
            return result
        git(["cat-file", "-e", f"{pin}^{{commit}}"], cwd=repo)
        if head != pin:
            spec = [] if subpath in (".", "") else ["--", subpath]
            exclude = tuple(entry.get("exclude", DEFAULT_EXCLUDE))
            changed = git(["diff", "--name-only", pin, head, *spec], cwd=repo).splitlines()
            result["files"] = [f for f in changed if f and counted(f, subpath, exclude)]
            if result["files"]:
                log = git(["log", "--format=%h %s", f"{pin}..{head}", *spec], cwd=repo)
                result["commits"] = [line for line in log.splitlines() if line]
    except VendorError as exc:
        result["status"] = "error"
        result["error"] = str(exc)
        return result

    if pinned:
        result["status"] = "pinned"
    elif head == pin:
        result["status"] = "current"
    elif result["files"]:
        result["status"] = "outdated"
    else:
        result["status"] = "moved"
    return result


STATUS_TEXT = {
    "current": "current",
    "moved": "current (upstream moved, not this path)",
    "outdated": "OUTDATED",
    "pinned": "pinned (ref is a SHA)",
    "unpinned": "UNPINNED (never synced)",
    "error": "ERROR",
}


def write_stamp(root: Path, behind: list[str]) -> None:
    from datetime import datetime, timezone

    stamp = stamp_path(root)
    if stamp is None:
        return
    record = {"checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "outdated": behind}
    stamp.write_text(json.dumps(record) + "\n")


def cmd_outdated(root: Path, args: argparse.Namespace) -> int:
    data = load_sources(root)
    targets = data["targets"]
    names = args.names or sorted(targets)
    unknown = [n for n in names if n not in targets]
    if unknown:
        raise VendorError(f"not declared in {SOURCES_REL}: {', '.join(unknown)}")

    cache: dict[str, Path] = {}
    with tempfile.TemporaryDirectory(prefix="vendor-outdated-") as tmp:
        results = [upstream_state(n, targets[n], cache, Path(tmp)) for n in names]

    behind = [r["name"] for r in results if r["status"] in ("outdated", "unpinned")]
    errors = [r["name"] for r in results if r["status"] == "error"]

    if args.json:
        print(json.dumps({"targets": results, "outdated": behind, "errors": errors}, indent=2))
    else:
        for r in results:
            moved = r["head"] and r["head"] != r["sha"]
            pins = f"{r['sha'][:12]} -> {r['head'][:12]}" if moved else r["sha"][:12]
            print(f"{r['name']:<16} {pins:<28} {STATUS_TEXT[r['status']]}")
            if r["status"] == "error":
                print(f"    {r['error']}")
            if r["files"]:
                label = "upstream default branch is ahead by" if r["status"] == "pinned" else "pending:"
                print(f"    {label} {len(r['commits'])} commit(s), {len(r['files'])} file(s)")
                for line in r["commits"][:10]:
                    print(f"      {line}")
                if len(r["commits"]) > 10:
                    print(f"      ... {len(r['commits']) - 10} more")
        print()
        if behind:
            print(f"behind: {' '.join(behind)}")
            print(f"next:   python3 tools/vendor.py sync {' '.join(behind)} --bump minor   (on a branch)")
        elif not errors:
            print("every target is current")

    # Only a full, error-free run counts as a check: a partial or failed one must
    # not silence a reminder that reads the stamp.
    if not errors and not args.names:
        write_stamp(root, behind)

    if errors:
        print(f"{len(errors)} upstream(s) could not be checked: {', '.join(errors)}", file=sys.stderr)
        return 2
    return 1 if behind else 0


def cmd_add(root: Path, args: argparse.Namespace) -> int:
    data = load_sources(root)
    name = args.name
    if not SLUG_RE.match(name):
        raise VendorError(f"{name!r} must be kebab-case to be a valid component name")
    if name in data["targets"] and not args.force:
        raise VendorError(f"{name!r} already exists in {SOURCES_REL}; pass --force to redeclare")

    data["targets"][name] = {
        "type": args.type,
        "url": args.url,
        "ref": args.ref or "main",
        "path": args.path,
        "sha": "",
        "license": args.license or "",
        "license_file": args.license_file or "LICENSE",
        "notice_file": args.notice_file or "",
        "group": args.group or "general",
        "slash_only": not args.model_invocable,
        "allow_hooks": False,
        "allow_mcp": False,
        "hashes": {},
    }
    save_sources(root, data)
    print(f"declared {name!r} in {SOURCES_REL}")
    print(f"next: python3 tools/vendor.py sync {name} --dry-run")
    return 0


def sync_one(root: Path, name: str, entry: dict, args: argparse.Namespace) -> tuple[bool, list[str], bool]:
    """Returns (content_changed, messages, ok). `ok` is False when the sync refused."""
    kind = entry.get("type", "skill")
    if kind not in COMPONENT_TYPES:
        raise VendorError(f"{name}: unknown type {kind!r}")

    messages: list[str] = []
    # Before the fetch: a missing directive_file should not cost a clone to find out.
    directive = entry_directive(root, name, entry)
    existing = drift(root, name, entry)

    # Only refuse when the sync would *destroy* something. A file that is merely
    # absent has nothing to discard — restoring it is the whole job, and gate 9
    # tells people to run sync for exactly that. Demanding --force there would
    # teach the reflex that defeats the check below.
    destructive = [problem for problem in existing if not problem.startswith("missing:")]
    if destructive and not args.force:
        raise VendorError(
            f"{name}: local edits detected — "
            + "; ".join(destructive)
            + ". Vendored files are a strict mirror; re-run with --force to discard them."
        )
    if destructive:
        messages.append(f"discarding local edits: {', '.join(destructive)}")
    if len(existing) > len(destructive):
        messages.append(f"restoring {len(existing) - len(destructive)} missing file(s)")

    ref = args.ref or entry.get("ref") or "main"
    before_sha = entry.get("sha", "")
    notice_changed = False

    with tempfile.TemporaryDirectory(prefix="vendor-") as tmp:
        checkout = Path(tmp)
        sha = fetch(entry["url"], ref, entry.get("path", "."), checkout)
        messages.append(f"{ref} resolves to {sha[:12]}" + (" (unchanged)" if sha == before_sha else f" (was {before_sha[:12] or 'unpinned'})"))

        subpath = entry.get("path", ".")
        component = checkout if subpath in (".", "") else checkout / subpath
        if kind == "skill":
            if not component.is_dir():
                raise VendorError(f"{name}: path {subpath!r} is not a directory in {ref}")
            if not (component / "SKILL.md").is_file():
                raise VendorError(f"{name}: no SKILL.md at {subpath!r}")
        else:
            if not component.is_file():
                raise VendorError(f"{name}: path {subpath!r} is not a file in {ref}")

        refusals, warnings = safety_report(checkout, component, entry, kind)
        for warning in warnings:
            messages.append(f"note: {warning}")
        if refusals:
            for refusal in refusals:
                messages.append(f"REFUSED: {refusal}")
            return False, messages, False

        source_file = component / "SKILL.md" if kind == "skill" else component
        normalized, notes = normalize(source_file.read_text(encoding="utf-8"), name, entry, sha, kind, directive)
        messages.extend(f"normalized: {note}" for note in notes)

        license_text = None
        license_name = entry.get("license_file") or "LICENSE"
        for candidate in (checkout / license_name, component / license_name):
            if candidate.is_file():
                license_text = candidate.read_text(encoding="utf-8")
                break
        if license_text is None:
            raise VendorError(
                f"{name}: no {license_name!r} found in the upstream checkout. Most licenses "
                "require retaining the notice, so vendoring without it is not an option — "
                "set 'license_file' to the real filename."
            )

        # Apache-2.0 §4(d) and similar: a NOTICE shipped upstream must travel with
        # any redistribution. Optional per entry, but once declared it is as
        # mandatory as the license — and an undeclared one upstream is flagged, so
        # nobody has to remember which licenses carry the obligation.
        notice_text = None
        notice_name = entry.get("notice_file") or ""
        if notice_name:
            for candidate in (checkout / notice_name, component / notice_name):
                if candidate.is_file():
                    notice_text = candidate.read_text(encoding="utf-8")
                    break
            if notice_text is None:
                raise VendorError(
                    f"{name}: 'notice_file' is {notice_name!r} but no such file exists in the "
                    "upstream checkout. Fix the filename, or clear 'notice_file' if upstream "
                    "dropped it."
                )
        else:
            for candidate in (checkout / "NOTICE", component / "NOTICE"):
                if candidate.is_file():
                    messages.append(
                        f"note: upstream ships {candidate.relative_to(checkout)} but 'notice_file' "
                        "is not set. Apache-2.0 requires the NOTICE to travel with the content; "
                        f"set \"notice_file\": \"NOTICE\" on this entry in {SOURCES_REL}."
                    )
                    break

        if args.dry_run:
            messages.append("dry run — nothing written")
            return False, messages, True

        destination = target_root(root, name, kind)
        if kind == "skill":
            skipped = copy_skill(component, destination, tuple(entry.get("exclude") or ()))
            if skipped:
                messages.append(f"excluded by the target's 'exclude' list: {', '.join(skipped)}")
            (destination / "SKILL.md").write_text(normalized, encoding="utf-8")
        else:
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(normalized, encoding="utf-8")

        licenses = root / PLUGIN_REL / "licenses"
        licenses.mkdir(parents=True, exist_ok=True)
        (licenses / f"{name}.LICENSE").write_text(license_text, encoding="utf-8")

        notice_path = licenses / f"{name}.NOTICE"
        previous_notice = notice_path.read_text(encoding="utf-8") if notice_path.is_file() else None
        if notice_text is not None:
            notice_path.write_text(notice_text, encoding="utf-8")
        elif previous_notice is not None:
            notice_path.unlink()
        notice_changed = previous_notice != notice_text
        if notice_changed:
            messages.append(f"notice {'removed' if notice_text is None else 'updated'}: licenses/{name}.NOTICE")

    new_hashes = hash_target(root, name, kind)
    # The NOTICE ships in the package, so a change to it needs a version bump too.
    changed = new_hashes != (entry.get("hashes") or {}) or notice_changed
    entry["sha"] = sha
    entry["ref"] = ref
    entry["hashes"] = new_hashes
    messages.append("content changed" if changed else "content identical")
    return changed, messages, True


def cmd_sync(root: Path, args: argparse.Namespace) -> int:
    data = load_sources(root)
    targets = data["targets"]
    names = args.names or sorted(targets)
    unknown = [n for n in names if n not in targets]
    if unknown:
        raise VendorError(f"not declared in {SOURCES_REL}: {', '.join(unknown)}")

    any_changed = False
    failures: list[str] = []

    for name in names:
        print(f"\n=== {name}")
        try:
            changed, messages, ok = sync_one(root, name, targets[name], args)
        except VendorError as exc:
            print(f"  ERROR  {exc}")
            failures.append(name)
            continue
        for message in messages:
            print(f"  {message}")
        if not ok:
            failures.append(name)
        any_changed = any_changed or changed

    if not args.dry_run:
        save_sources(root, data)
        write_vendor_doc(root, data)

    print()
    if failures:
        print(f"{len(failures)} target(s) failed: {', '.join(failures)}")
        return 1

    if any_changed and not args.dry_run:
        current = read_plugin_version(root)
        if args.bump:
            new_version = bump_string(current, args.bump)
            write_versions(root, new_version)
            print(f"bumped {PLUGIN_NAME} {current} -> {new_version} in plugin.json and marketplace.json")
        else:
            print(
                f"ERROR  content changed but {PLUGIN_NAME} is still {current}. Clients cache by\n"
                f"       version, so an unbumped change is invisible to every existing install.\n"
                f"       Run: python3 tools/vendor.py bump minor"
            )
            return 1

    print("done" + (" (dry run)" if args.dry_run else ""))
    return 0


def cmd_bump(root: Path, args: argparse.Namespace) -> int:
    current = read_plugin_version(root)
    new_version = bump_string(current, args.kind)
    write_versions(root, new_version)
    print(f"{PLUGIN_NAME} {current} -> {new_version} (plugin.json + marketplace.json)")
    return 0


# --- entry point -------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--root", default=".", help="marketplace root")
    parser.add_argument("--version", action="version", version=f"vendor.py {TOOL_VERSION}")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("list", help="show every target, its pin, and drift status")
    sub.add_parser("check", help="offline hash verification (the CI gate)")

    outdated = sub.add_parser("outdated", help="is upstream ahead of each pin? (network, read-only)")
    outdated.add_argument("names", nargs="*", help="targets to check (default: all)")
    outdated.add_argument("--json", action="store_true", help="machine-readable output")

    add = sub.add_parser("add", help="declare a new upstream")
    add.add_argument("url")
    add.add_argument("--as", dest="name", required=True, help="component name inside the vendored plugin")
    add.add_argument("--path", required=True, help="path within the upstream repo")
    add.add_argument("--type", choices=COMPONENT_TYPES, default="skill")
    add.add_argument("--ref", help="branch or tag to track (default main)")
    add.add_argument("--license", help="SPDX id, e.g. MIT")
    add.add_argument("--license-file", help="license filename upstream (default LICENSE)")
    add.add_argument("--notice-file", help="NOTICE filename upstream, e.g. NOTICE (Apache-2.0); unset by default")
    add.add_argument("--group", help="theme, for a later split of the vendored plugin by group")
    add.add_argument("--model-invocable", action="store_true", help="do NOT force slash-only")
    add.add_argument("--force", action="store_true", help="redeclare an existing target")

    sync = sub.add_parser("sync", help="fetch, normalize and vendor")
    sync.add_argument("names", nargs="*", help="targets to sync (default: all)")
    sync.add_argument("--dry-run", action="store_true", help="fetch and report, write nothing")
    sync.add_argument("--force", action="store_true", help="discard local edits to vendored files")
    sync.add_argument("--ref", help="override the declared ref for this run")
    sync.add_argument("--bump", choices=("patch", "minor", "major"), help="bump the vendored plugin when content changed")

    bump = sub.add_parser("bump", help="bump the vendored plugin in plugin.json and marketplace.json together")
    bump.add_argument("kind", choices=("patch", "minor", "major"))

    args = parser.parse_args(argv)
    root = Path(args.root).resolve()

    handlers = {"list": cmd_list, "check": cmd_check, "outdated": cmd_outdated, "add": cmd_add, "sync": cmd_sync, "bump": cmd_bump}
    try:
        configure(root)
        return handlers[args.command](root, args)
    except VendorError as exc:
        print(f"ERROR  {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
