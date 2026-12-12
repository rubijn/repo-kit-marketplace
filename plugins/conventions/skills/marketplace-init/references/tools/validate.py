#!/usr/bin/env python3
"""Offline house checks for a Claude Code / Codex plugin marketplace.

Standard library only: no network, no third-party package, no Claude CLI, so it runs on an
air-gapped CI runner. `claude plugin validate --strict` covers the manifest spec as Anthropic
extends it; this file covers what that command does not check (SKILL.md frontmatter, slug
immutability, vendored content, configuration, leaks).

This file is generic: the marketplace-init skill writes it into `tools/` and the
marketplace-lint skill reports a copy that is stale or modified. Do not edit a copy; propose
the change where the skill comes from. Everything a repository chooses is a key of
`marketplace.config.json` at its root; a key that is absent or null turns its check off or
leaves a neutral default:

    MARKETPLACE_LICENSE                    license expected of first-party plugins (warning when
                                           one differs); absent: any non-empty license
    MARKETPLACE_CATEGORIES                 closed list of categories; absent: category optional
    MARKETPLACE_FORMER_RESOLVERS           former file names of ai_config.py, an error if present
    MARKETPLACE_RESOLVER_REFERENCE         repo-relative path of the reference ai_config.py;
                                           absent: the copies are compared with each other
    MARKETPLACE_INVENTORY                  true: README.md tables list exactly the skills on disk
    MARKETPLACE_VENDOR_PLUGIN              the plugin that holds vendored third-party content,
                                           pinned in tools/vendor/sources.json
    MARKETPLACE_VENDOR_DIRECTIVE_HEADING   heading of the local directive appended when vendoring
    MARKETPLACE_VENDOR_DIRECTIVE_PREAMBLE  first paragraph of that section
    MARKETPLACE_LEAK_PATTERNS              file of private leak patterns (gitignored, one regular
                                           expression per line); set: the leak gate runs, with
                                           the generic patterns even when the file is absent.
                                           $LEAK_PATTERNS_FILE names another file.
    MARKETPLACE_LEAK_RECORDS_ALLOWED       with the leak gate: path prefixes allowed to name
                                           decision records; set: any other file that does is a leak

Usage:
    python3 tools/validate.py                          # the repository root
    python3 tools/validate.py --root path/to/repo
    python3 tools/validate.py --base-ref origin/main   # base of the slug-immutability check
    python3 tools/validate.py --no-git                 # skip that check

Exit codes: 0 no error (warnings may be printed), 1 at least one error, 2 could not run
(catalog missing or unparseable).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

TOOL_VERSION = "1.0.0"

SETTINGS_FILE = "marketplace.config.json"
# key -> expected type; None (null) is always allowed and means "not set"
SETTINGS_TYPES: dict[str, type] = {
    "MARKETPLACE_LICENSE": str,
    "MARKETPLACE_CATEGORIES": list,
    "MARKETPLACE_FORMER_RESOLVERS": list,
    "MARKETPLACE_RESOLVER_REFERENCE": str,
    "MARKETPLACE_INVENTORY": bool,
    "MARKETPLACE_VENDOR_PLUGIN": str,
    "MARKETPLACE_VENDOR_DIRECTIVE_HEADING": str,
    "MARKETPLACE_VENDOR_DIRECTIVE_PREAMBLE": str,
    "MARKETPLACE_LEAK_PATTERNS": str,
    "MARKETPLACE_LEAK_RECORDS_ALLOWED": list,
}

# Plugin and skill slugs. Matches the regex the CLI itself enforces.
SLUG_RE = re.compile(r"^[a-z][a-z0-9]*(-[a-z0-9]+)*$")

# Official semver.org recommended regex, anchored.
SEMVER_RE = re.compile(
    r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-((?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*)"
    r"(?:\.(?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*))*))?"
    r"(?:\+([0-9a-zA-Z-]+(?:\.[0-9a-zA-Z-]+)*))?$"
)

# plugin.json fields that carry component paths. `hooks` and `mcpServers` may also
# be inline objects rather than paths, which the path check below tolerates.
COMPONENT_PATH_FIELDS = ("commands", "agents", "skills", "hooks", "mcpServers")

# A top-level YAML key at column 0 inside SKILL.md frontmatter.
FRONTMATTER_KEY_RE = re.compile(r"^([A-Za-z0-9_-]+)\s*:\s*(.*)$")

# `model:` and `effort:` in SKILL.md frontmatter. `claude plugin validate --strict` never opens
# SKILL.md, so a typo like `model: sonnnet` ships silently. Values are those the CLI's own
# frontmatter schema documents.
MODEL_ALIASES = frozenset({"haiku", "sonnet", "opus", "fable", "inherit"})

# A full model ID is legal but dates: aliases float to the next generation, an ID
# does not. Warned, not rejected.
MODEL_FULL_ID_RE = re.compile(r"^claude-[a-z0-9][a-z0-9.\-]*(\[[a-z0-9]+\])?$")

EFFORT_WORDS = frozenset({"low", "medium", "high", "xhigh", "max"})

DESCRIPTION_MIN = 50
DESCRIPTION_MAX = 200

# --- vendored third-party content --------------------------------------------

VENDOR_SOURCES = "tools/vendor/sources.json"

# Never hashed and never vendored. tools/vendor.py imports it so the two cannot drift: a
# mismatch would make every hash comparison fail.
VENDOR_EXCLUDE_NAMES = frozenset(
    {".git", ".github", ".gitlab", ".DS_Store", "node_modules", "__pycache__", ".claude-plugin"}
)

FULL_SHA_RE = re.compile(r"^[0-9a-f]{40}$")

# The section the sync appends to a vendored component that carries a local directive.
# Defined here, not in tools/vendor.py, so the vendored check can re-render it and compare:
# the content hashes alone cannot tell a stale directive from a fresh one, because they hash
# whatever the last sync wrote.
DEFAULT_DIRECTIVE_HEADING = "## Local directive"
DEFAULT_DIRECTIVE_PREAMBLE = (
    "This section is added when vendoring. Where it conflicts with any instruction above, "
    "this section wins."
)


class DirectiveError(ValueError):
    """A target's 'directive' or 'directive_file' cannot be rendered."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def directive_lines(entry: dict, root: Path) -> list[str]:
    """Return the lines the sync appends under the directive heading; [] when there are none.

    'directive' comes first: a string, or a list of strings, because a JSON string cannot
    span lines. Then the content of 'directive_file', a repo-relative path, which lets a
    first-party skill and a vendored one share one text: the first-party skill reads it in
    place, the vendored copy is rendered from it.
    """
    raw = entry.get("directive")
    if not raw:
        lines: list[str] = []
    elif isinstance(raw, str):
        lines = raw.strip("\n").splitlines()
    elif isinstance(raw, list) and all(isinstance(line, str) for line in raw):
        lines = list(raw)
    else:
        raise DirectiveError("E-VENDOR-FIELD", "'directive' must be a string or a list of strings.")

    rel = entry.get("directive_file")
    if rel is None or rel == "":
        return lines
    if not isinstance(rel, str):
        raise DirectiveError("E-VENDOR-FIELD", "'directive_file' must be a repo-relative path string.")
    path = Path(rel)
    if path.is_absolute() or ".." in path.parts:
        raise DirectiveError("E-VENDOR-DIRECTIVE-FILE", f"'directive_file' {rel!r} must be repo-relative, without '..'.")
    if not (root / path).is_file():
        raise DirectiveError("E-VENDOR-DIRECTIVE-FILE", f"'directive_file' {rel!r} does not exist.")
    if lines:
        lines.append("")
    return lines + (root / path).read_text(encoding="utf-8").strip("\n").splitlines()


def directive_heading(settings: dict) -> str:
    return settings.get("MARKETPLACE_VENDOR_DIRECTIVE_HEADING") or DEFAULT_DIRECTIVE_HEADING


def directive_section(lines: list[str], settings: dict) -> list[str]:
    """The rendered section, heading included, for a non-empty directive_lines() result."""
    preamble = settings.get("MARKETPLACE_VENDOR_DIRECTIVE_PREAMBLE") or DEFAULT_DIRECTIVE_PREAMBLE
    return [directive_heading(settings), "", preamble, "", *lines]


# --- findings ----------------------------------------------------------------


@dataclass(frozen=True)
class Finding:
    """One rule violation, carrying enough context to fix it without re-deriving."""

    code: str  # stable machine-readable id, e.g. "E-CATEGORY"
    where: str  # repo-relative path, plus a locator when useful
    message: str


@dataclass
class Report:
    errors: list[Finding] = field(default_factory=list)
    warnings: list[Finding] = field(default_factory=list)

    def error(self, code: str, where: str, message: str) -> None:
        self.errors.append(Finding(code, where, message))

    def warn(self, code: str, where: str, message: str) -> None:
        self.warnings.append(Finding(code, where, message))

    def render(self) -> None:
        for finding in self.warnings:
            print(f"warning {finding.code}  {finding.where}\n          {finding.message}")
        for finding in self.errors:
            print(f"ERROR   {finding.code}  {finding.where}\n          {finding.message}")

        if self.errors:
            print(f"\n{len(self.errors)} error(s), {len(self.warnings)} warning(s)")
        else:
            print(f"\nOK — 0 errors, {len(self.warnings)} warning(s)")


# --- small helpers -----------------------------------------------------------


def read_json(path: Path) -> tuple[dict | None, str | None]:
    """Return (parsed, error_message). Exactly one is None."""
    try:
        return json.loads(path.read_text(encoding="utf-8")), None
    except FileNotFoundError:
        return None, "file does not exist"
    except json.JSONDecodeError as exc:
        return None, f"invalid JSON at line {exc.lineno} column {exc.colno}: {exc.msg}"
    except OSError as exc:
        return None, f"could not read: {exc}"


def sha256_file(path: Path) -> str:
    """Content hash in the `sha256:<hex>` form recorded in the vendor lockfile."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return "sha256:" + digest.hexdigest()


def load_settings(report: Report, root: Path) -> dict:
    """The keys of marketplace.config.json that are set; {} when the file is absent.

    An unknown key or a wrong type is an error: a misspelled key would switch a check off
    without a word.
    """
    path = root / SETTINGS_FILE
    if not path.exists():
        return {}
    data, error = read_json(path)
    if not isinstance(data, dict):
        report.error("E-SETTINGS", SETTINGS_FILE, error or "must hold a JSON object.")
        return {}
    settings: dict = {}
    for key, value in data.items():
        expected = SETTINGS_TYPES.get(key)
        if expected is None:
            report.error("E-SETTINGS-KEY", SETTINGS_FILE,
                         f"unknown key {key!r}; known keys: {', '.join(SETTINGS_TYPES)}.")
        elif value is None:
            continue
        elif not isinstance(value, expected) or (expected is list and not all(isinstance(v, str) for v in value)):
            kind = "a list of strings" if expected is list else expected.__name__
            report.error("E-SETTINGS-TYPE", SETTINGS_FILE, f"{key} must be {kind}, or null.")
        else:
            settings[key] = value
    return settings


def parse_frontmatter(text: str) -> tuple[dict[str, str] | None, str | None]:
    """Extract top-level scalar keys from a YAML frontmatter block.

    Deliberately not a YAML parser: the standard library has none, and the checks below only
    need top-level scalars (`name`, `description`) plus the presence of a bare `tools` key.
    Nested keys and multi-line values are ignored rather than misread.
    """
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None, "missing YAML frontmatter (file must start with '---')"

    keys: dict[str, str] = {}
    for index in range(1, len(lines)):
        line = lines[index]
        if line.strip() == "---":
            return keys, None
        if not line or line[0] in (" ", "\t", "#", "-"):
            continue  # nested value, comment, or list item — not a top-level key
        match = FRONTMATTER_KEY_RE.match(line)
        if match:
            keys[match.group(1)] = match.group(2).strip().strip("\"'")

    return None, "unterminated YAML frontmatter (no closing '---')"


def find_yaml_breaking_scalars(text: str) -> list[tuple[str, str]]:
    """Return (key, reason) for frontmatter values that a real YAML parser rejects.

    A `description` containing `Trigger on: "investigate"` is an unquoted plain scalar with an
    embedded ': ', which YAML reads as a nested mapping and then fails on. Claude Code then
    loads the skill with empty metadata: it never triggers, and nothing says why. The
    line-oriented parse_frontmatter() reads such files happily, hence this separate check.
    """
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return []

    problems: list[tuple[str, str]] = []
    for line in lines[1:]:
        if line.strip() == "---":
            break
        if not line or line[0] in (" ", "\t", "#", "-"):
            continue
        match = FRONTMATTER_KEY_RE.match(line)
        if not match:
            continue

        key, value = match.group(1), match.group(2).strip()
        # Quoted scalars, block scalars (| >), and flow collections ([ {) are all
        # parsed by YAML as a unit and may legally contain ': '.
        if not value or value[0] in "\"'|>[{":
            continue
        if ": " in value:
            problems.append(
                (
                    key,
                    "unquoted value contains ': ', which YAML parses as a nested "
                    "mapping and then rejects. Wrap the whole value in single quotes.",
                )
            )
        elif value.endswith(":"):
            problems.append((key, "unquoted value ends with ':', which YAML reads as an empty mapping."))

    return problems


def check_relative_path(report: Report, where: str, label: str, value: str) -> None:
    """Relative paths start with './' and never contain '..'."""
    if ".." in Path(value).parts:
        report.error(
            "E-PATH-PARENT",
            where,
            f"{label} is {value!r}; a path containing '..' escapes the plugin root. "
            "Note that plugin sources resolve relative to the marketplace root, not "
            "to marketplace.json — write './plugins/x', never '../plugins/x'.",
        )
        return

    is_absolute_or_remote = value.startswith("/") or "://" in value
    if not is_absolute_or_remote and not value.startswith("./"):
        report.error(
            "E-PATH-PREFIX",
            where,
            f"{label} is {value!r}; every relative path must start with './'.",
        )


# --- the catalog and its plugin manifests ------------------------------------


def validate_catalog(report: Report, root: Path, settings: dict) -> dict:
    """Parse and validate marketplace.json plus every plugin it references."""
    catalog_path = root / ".claude-plugin" / "marketplace.json"
    catalog, error = read_json(catalog_path)
    if catalog is None:
        print(f"FATAL  .claude-plugin/marketplace.json: {error}", file=sys.stderr)
        sys.exit(2)

    if not isinstance(catalog.get("name"), str):
        report.error("E-CATALOG-NAME", ".claude-plugin/marketplace.json", "top-level 'name' is required and must be a string.")

    entries = catalog.get("plugins")
    if not isinstance(entries, list):
        print("FATAL  .claude-plugin/marketplace.json: top-level 'plugins' must be an array.", file=sys.stderr)
        sys.exit(2)

    seen_names: dict[str, int] = {}
    listed_dirs: set[Path] = set()

    for index, entry in enumerate(entries):
        where = f".claude-plugin/marketplace.json → plugins[{index}]"

        if not isinstance(entry, dict):
            report.error("E-ENTRY-TYPE", where, "each entry must be a JSON object.")
            continue

        name = entry.get("name")
        if not isinstance(name, str) or not name:
            report.error("E-ENTRY-NAME", where, "'name' is required and must be a non-empty string.")
            continue

        where = f".claude-plugin/marketplace.json → plugins[{index}] ({name})"

        # Slug shape and uniqueness.
        if not SLUG_RE.match(name):
            report.error(
                "E-NAME-SHAPE",
                where,
                f"name {name!r} does not match ^[a-z][a-z0-9]*(-[a-z0-9]+)*$. "
                "Non-kebab-case names also break claude.ai marketplace sync.",
            )
        if name in seen_names:
            report.error("E-NAME-DUPLICATE", where, f"name {name!r} already used by plugins[{seen_names[name]}].")
        else:
            seen_names[name] = index

        validate_entry_metadata(report, where, entry, settings)
        plugin_dir = validate_entry_source(report, root, where, name, entry, settings)
        if plugin_dir is not None:
            listed_dirs.add(plugin_dir)

    # The reverse direction: a plugin folder the catalog does not list is never installed.
    plugins_root = root / "plugins"
    if plugins_root.is_dir():
        for folder in sorted(p for p in plugins_root.iterdir() if p.is_dir()):
            if (folder / ".claude-plugin").is_dir() and folder.resolve() not in listed_dirs:
                report.error("E-PLUGIN-UNLISTED", f"plugins/{folder.name}/",
                             "has a plugin manifest but no catalog entry: no client can install it.")

    return catalog


def validate_entry_metadata(report: Report, where: str, entry: dict, settings: dict) -> None:
    """Semver, category, license and the fields that make an entry reviewable."""
    description = entry.get("description")
    if not isinstance(description, str) or not description:
        report.error("E-ENTRY-DESC", where, "'description' is required.")
    elif not DESCRIPTION_MIN <= len(description) <= DESCRIPTION_MAX:
        report.warn(
            "W-DESC-LENGTH",
            where,
            f"description is {len(description)} chars; {DESCRIPTION_MIN}-{DESCRIPTION_MAX} is recommended.",
        )

    # `version` is optional to the CLI but required here, to be matched against plugin.json.
    version = entry.get("version")
    if version is None:
        report.error("E-ENTRY-VERSION", where, "'version' is required so it can be matched against plugin.json.")
    elif not isinstance(version, str) or not SEMVER_RE.match(version):
        report.error("E-SEMVER", where, f"version {version!r} is not valid semver (MAJOR.MINOR.PATCH).")

    # A closed category list, when the marketplace set one, keeps the catalog browsable.
    categories = settings.get("MARKETPLACE_CATEGORIES")
    category = entry.get("category")
    if categories is not None:
        if category is None:
            report.error("E-CATEGORY-MISSING", where, f"'category' is required, from {SETTINGS_FILE}.")
        elif category not in categories:
            report.error(
                "E-CATEGORY",
                where,
                f"category {category!r} is not in the closed list of {SETTINGS_FILE}: {', '.join(categories)}.",
            )

    check_license(report, where, entry, settings)

    # Component path overrides belong in plugin.json. The CLI warns and then
    # ignores them here, so a silent no-op is exactly what this catches.
    for wrong_side in ("commands", "agents", "hooks", "mcpServers"):
        if wrong_side in entry:
            report.error(
                "E-WRONG-SIDE",
                where,
                f"'{wrong_side}' belongs in plugin.json, not in a marketplace entry. "
                "The CLI warns and then ignores it, so this would silently do nothing.",
            )


def check_license(report: Report, where: str, holder: dict, settings: dict, first_party: bool | None = None) -> None:
    """A license is required; a first-party one that differs from the house license is warned."""
    license_id = holder.get("license")
    if not license_id:
        report.error("E-LICENSE", where, "'license' is required: an SPDX id, or a LicenseRef-… for internal code.")
        return
    expected = settings.get("MARKETPLACE_LICENSE")
    if first_party is None:
        first_party = isinstance(holder.get("source"), str)
    if expected and first_party and license_id != expected:
        report.warn("W-LICENSE", where,
                    f"license is {license_id!r}, the house license in {SETTINGS_FILE} is {expected!r}.")


def validate_entry_source(report: Report, root: Path, where: str, name: str, entry: dict,
                          settings: dict) -> Path | None:
    """The source resolves, and a non-relative one is SHA-pinned. Returns the plugin folder."""
    source = entry.get("source")
    if source is None:
        report.error("E-SOURCE-MISSING", where, "'source' is required.")
        return None

    if isinstance(source, dict):
        # A non-relative source must be SHA-pinned, or an upstream force-push silently
        # changes what runs on every machine that installs it.
        if not source.get("sha") and not source.get("commit"):
            report.error(
                "E-SOURCE-UNPINNED",
                where,
                f"source kind {source.get('source')!r} is not SHA-pinned; add 'sha'.",
            )
        if isinstance(source.get("path"), str):
            check_relative_path(report, where, "source.path", source["path"])
        return None

    if not isinstance(source, str):
        report.error("E-SOURCE-TYPE", where, "'source' must be a string path or an object.")
        return None

    check_relative_path(report, where, "source", source)

    plugin_dir = (root / source).resolve()
    if not plugin_dir.is_dir():
        report.error("E-SOURCE-MISSING-DIR", where, f"source {source!r} does not resolve to a directory.")
        return None

    # `strict: false` is the manifest-less skill-bundle escape hatch. First-party
    # plugins always ship a real manifest, so only skip the check when asked.
    if entry.get("strict") is False:
        report.warn("W-NON-STRICT", where, "entry sets 'strict': false, so plugin.json is not required. Expected only for vendored skill bundles.")
        return plugin_dir

    validate_plugin(report, root, where, name, entry, plugin_dir, source, settings)
    return plugin_dir


def validate_plugin(
    report: Report,
    root: Path,
    entry_where: str,
    entry_name: str,
    entry: dict,
    plugin_dir: Path,
    source: str,
    settings: dict,
) -> None:
    """The manifest is present and agrees with the catalog; its paths, skills and agents."""
    base = source.rstrip("/")
    manifest_path = plugin_dir / ".claude-plugin" / "plugin.json"
    rel = f"{base}/.claude-plugin/plugin.json"

    manifest, error = read_json(manifest_path)
    if manifest is None:
        report.error("E-PLUGIN-MANIFEST", rel, f"{error} (referenced by {entry_where}).")
        return

    # The two manifests must agree. `claude plugin tag` refuses to tag when they disagree,
    # so catching it here saves a failed release.
    manifest_name = manifest.get("name")
    if manifest_name != entry_name:
        report.error(
            "E-NAME-MISMATCH",
            rel,
            f"plugin.json name is {manifest_name!r} but the catalog entry says {entry_name!r}. "
            "These must agree, and both must equal the directory name.",
        )

    directory_name = plugin_dir.name
    if manifest_name != directory_name:
        report.error(
            "E-NAME-DIR",
            rel,
            f"plugin.json name is {manifest_name!r} but its directory is {directory_name!r}.",
        )

    manifest_version = manifest.get("version")
    entry_version = entry.get("version")
    if manifest_version is None:
        report.error("E-PLUGIN-VERSION", rel, "'version' is required.")
    elif not isinstance(manifest_version, str) or not SEMVER_RE.match(manifest_version):
        report.error("E-SEMVER", rel, f"version {manifest_version!r} is not valid semver.")
    elif entry_version is not None and manifest_version != entry_version:
        report.error(
            "E-VERSION-MISMATCH",
            rel,
            f"plugin.json version is {manifest_version!r} but the catalog entry says {entry_version!r}. "
            "Bump both in the same commit.",
        )

    if manifest.get("license"):
        check_license(report, rel, manifest, settings, first_party=True)

    # Declared component paths.
    for field_name in COMPONENT_PATH_FIELDS:
        value = manifest.get(field_name)
        if isinstance(value, str):
            check_relative_path(report, rel, field_name, value)
        elif isinstance(value, list):
            for position, item in enumerate(value):
                if isinstance(item, str):
                    check_relative_path(report, rel, f"{field_name}[{position}]", item)
        # dict is the inline-object form for hooks/mcpServers — no path to check.

    if not (plugin_dir / "README.md").is_file():
        report.error("E-PLUGIN-README", f"{base}/README.md", "missing: each plugin says what it does and how to call it.")

    # Skills only: `commands/*.md` is a legacy format loaded identically, and two
    # mechanisms for one job drift apart.
    if (plugin_dir / "commands").is_dir():
        report.error(
            "E-COMMANDS-DIR",
            f"{base}/commands/",
            "skills only — move these to skills/<name>/SKILL.md.",
        )

    validate_skills(report, root, plugin_dir, source)
    validate_agents(report, plugin_dir, source)


def validate_agents(report: Report, plugin_dir: Path, source: str) -> None:
    """`agents/*.md` frontmatter.

    An agent is a system prompt plus a tool grant, so a dropped `name` or a wrong tool key
    must not reach a client. Note the inverted tool-key rule: skills use `allowed-tools`,
    agents really do use bare `tools`. Both files are markdown with frontmatter, which makes
    this the easiest pair of rules to apply to the wrong one.
    """
    agents_dir = plugin_dir / "agents"
    if not agents_dir.is_dir():
        return

    for agent_file in sorted(agents_dir.glob("*.md")):
        rel = f"{source.rstrip('/')}/agents/{agent_file.name}"
        stem = agent_file.stem

        try:
            text = agent_file.read_text(encoding="utf-8")
        except OSError as exc:
            report.error("E-AGENT-READ", rel, f"could not read: {exc}")
            continue

        for key, reason in find_yaml_breaking_scalars(text):
            report.error("E-AGENT-YAML", rel, f"frontmatter key '{key}': {reason}")

        keys, error = parse_frontmatter(text)
        if keys is None:
            report.error("E-AGENT-FRONTMATTER", rel, error or "unparseable frontmatter.")
            continue

        name = keys.get("name")
        if not name:
            report.error("E-AGENT-NAME", rel, "frontmatter 'name' is required.")
        elif not SLUG_RE.match(name):
            report.error("E-AGENT-NAME-SHAPE", rel, f"name {name!r} must be kebab-case.")
        elif name != stem:
            report.error(
                "E-AGENT-NAME-FILE",
                rel,
                f"frontmatter name is {name!r} but the file is {agent_file.name!r}; these must match.",
            )

        if not keys.get("description"):
            report.error(
                "E-AGENT-DESC",
                rel,
                "frontmatter 'description' is required — it is how the model decides to delegate.",
            )

        if "allowed-tools" in keys and "tools" not in keys:
            report.error(
                "E-AGENT-TOOLS-KEY",
                rel,
                "uses 'allowed-tools:'; agents take a bare 'tools:' key. That spelling is the "
                "skills rule, and an agent carrying it grants no tools at all.",
            )

        model = keys.get("model")
        if model is not None and model not in MODEL_ALIASES and not MODEL_FULL_ID_RE.match(model):
            report.error(
                "E-AGENT-MODEL",
                rel,
                f"model {model!r} is not resolvable — use one of {', '.join(sorted(MODEL_ALIASES))}, "
                "or a full 'claude-*' ID.",
            )


def validate_skills(report: Report, root: Path, plugin_dir: Path, source: str) -> None:
    """Every SKILL.md has name and description, the name matches its directory, and no
    bare `tools:` key."""
    skills_dir = plugin_dir / "skills"
    if not skills_dir.is_dir():
        report.warn("W-NO-SKILLS", source, "plugin has no skills/ directory.")
        return

    found_any = False
    for skill_dir in sorted(p for p in skills_dir.iterdir() if p.is_dir()):
        skill_file = skill_dir / "SKILL.md"
        rel = f"{source.rstrip('/')}/skills/{skill_dir.name}/SKILL.md"

        if not skill_file.is_file():
            report.error("E-SKILL-MISSING", rel, "skill directory has no SKILL.md.")
            continue

        found_any = True

        try:
            text = skill_file.read_text(encoding="utf-8")
        except OSError as exc:
            report.error("E-SKILL-READ", rel, f"could not read: {exc}")
            continue

        # Run this before the key checks: if YAML cannot parse the block, every
        # field below is silently dropped at runtime and the skill never loads.
        for key, reason in find_yaml_breaking_scalars(text):
            report.error("E-SKILL-YAML", rel, f"frontmatter key '{key}': {reason}")

        keys, error = parse_frontmatter(text)
        if keys is None:
            report.error("E-SKILL-FRONTMATTER", rel, error or "unparseable frontmatter.")
            continue

        name = keys.get("name")
        if not name:
            report.error("E-SKILL-NAME", rel, "frontmatter 'name' is required.")
        else:
            if not SLUG_RE.match(name):
                report.error("E-SKILL-NAME-SHAPE", rel, f"name {name!r} must be kebab-case.")
            if name != skill_dir.name:
                report.error(
                    "E-SKILL-NAME-DIR",
                    rel,
                    f"frontmatter name is {name!r} but the directory is {skill_dir.name!r}. "
                    "Directory name, frontmatter name, and the /plugin:skill invocation must all match.",
                )

        if not keys.get("description"):
            report.error(
                "E-SKILL-DESC",
                rel,
                "frontmatter 'description' is required — it is the entire basis on which "
                "the model decides the skill applies.",
            )

        # claude.ai rejects a description holding XML-like tags and stores it with the angle
        # brackets stripped, so `<topic>` silently becomes `topic` there. Write `{topic}`.
        description = full_description(text, keys.get("description") or "")
        if re.search(r"[<>]", description):
            report.error(
                "E-SKILL-DESC-ANGLE",
                rel,
                "description contains '<' or '>'; claude.ai rejects XML tags in a skill "
                "description and strips the brackets. Use {placeholder} instead of <placeholder>.",
            )

        # Both spellings appear in real skills in the wild; only one works.
        if "tools" in keys and "allowed-tools" not in keys:
            report.error(
                "E-SKILL-TOOLS-KEY",
                rel,
                "uses a bare 'tools:' key; the correct key is 'allowed-tools:'.",
            )

        validate_skill_model(report, rel, keys)

    if not found_any:
        report.warn("W-EMPTY-SKILLS", f"{source.rstrip('/')}/skills/", "skills/ directory contains no skills.")


BLOCK_SCALAR_RE = re.compile(r"^[>|][-+]?\d*$")


def full_description(text: str, value: str) -> str:
    """The description's text, including a `>`/`|` block scalar's indented
    lines, which `parse_frontmatter` reports only as the indicator."""
    if not BLOCK_SCALAR_RE.match(value.strip()):
        return value
    lines = text.splitlines()
    out: list[str] = []
    for i, line in enumerate(lines):
        if re.match(r"^description:\s*[>|]", line):
            for cont in lines[i + 1:]:
                if cont.strip() and not cont[:1].isspace():
                    break
                out.append(cont.strip())
            break
    return " ".join(out)


def validate_skill_model(report: Report, rel: str, keys: dict[str, str]) -> None:
    """`model:` and `effort:` name something the CLI can resolve.

    Skills and commands share one frontmatter schema, which is why both fields work although
    the skill-authoring docs list only `name` and `description`. Nothing upstream validates
    them, so a typo is invisible until someone notices the wrong model answered.
    """
    model = keys.get("model")
    if model is not None:
        resolvable = True
        if not model:
            resolvable = False
            report.error("E-SKILL-MODEL", rel, "'model:' is present but empty — remove the key or give it a value.")
        elif model in MODEL_ALIASES:
            pass
        elif MODEL_FULL_ID_RE.match(model):
            report.warn(
                "W-SKILL-MODEL-PINNED",
                rel,
                f"model {model!r} is a dated full ID; it will not float to the next model "
                "generation. Prefer an alias (haiku, sonnet, opus, fable) unless the pin is deliberate.",
            )
        else:
            resolvable = False
            report.error(
                "E-SKILL-MODEL",
                rel,
                f"model {model!r} is not resolvable — use one of "
                f"{', '.join(sorted(MODEL_ALIASES))}, or a full 'claude-*' ID.",
            )

        # A user-invoked skill overrides the model for an invocation the user asked for. A
        # model-invoked one fires on its own description, so the pin lands in whatever task
        # happens to be in flight. Warned, not rejected.
        auto_invocable = keys.get("disable-model-invocation", "").lower() not in ("true", "yes", "on")
        if resolvable and model != "inherit" and auto_invocable:
            report.warn(
                "W-SKILL-MODEL-AUTO",
                rel,
                f"pins model {model!r} but is model-invocable, so the override can land mid-task "
                "in a session the user did not scope. Add 'disable-model-invocation: true' to make "
                "it slash-command-only, or drop the pin.",
            )

    effort = keys.get("effort")
    if effort is not None and effort not in EFFORT_WORDS and not effort.isdigit():
        report.error(
            "E-SKILL-EFFORT",
            rel,
            f"effort {effort!r} is not resolvable — use one of {', '.join(sorted(EFFORT_WORDS))}, "
            "or an integer.",
        )


# --- vendored third-party integrity (MARKETPLACE_VENDOR_PLUGIN) --------------


def validate_vendored(report: Report, root: Path, settings: dict) -> None:
    """Every vendored component is declared, unmodified, and licensed.

    Offline by construction: it compares content hashes against the lockfile and never touches
    the network. `tools/vendor.py check` calls this function, so there is exactly one
    definition of "the vendored tree is intact".

    What it defends against: a hand-edit to a vendored file. Upstream content is a strict
    mirror, and a local fix applied here would be lost by the next sync while looking, in the
    diff, exactly like a legitimate update.
    """
    vendor_plugin = settings.get("MARKETPLACE_VENDOR_PLUGIN")
    if not vendor_plugin:
        return
    sources_path = root / VENDOR_SOURCES
    plugin_dir = root / "plugins" / vendor_plugin
    heading = directive_heading(settings)

    if not sources_path.is_file():
        if plugin_dir.is_dir():
            report.error(
                "E-VENDOR-NO-SOURCES",
                VENDOR_SOURCES,
                f"plugins/{vendor_plugin}/ exists but its lockfile does not; nothing records "
                "where this content came from or at which SHA.",
            )
        return

    data, error = read_json(sources_path)
    if data is None:
        report.error("E-VENDOR-SOURCES", VENDOR_SOURCES, error or "unreadable.")
        return

    targets = data.get("targets")
    if not isinstance(targets, dict):
        report.error("E-VENDOR-TARGETS", VENDOR_SOURCES, "top-level 'targets' must be an object.")
        return

    declared_skills: set[str] = set()
    declared_agents: set[str] = set()

    for name, entry in sorted(targets.items()):
        where = f"{VENDOR_SOURCES} → targets.{name}"

        if not isinstance(entry, dict):
            report.error("E-VENDOR-ENTRY", where, "each target must be a JSON object.")
            continue
        if not SLUG_RE.match(name):
            report.error("E-VENDOR-NAME", where, f"{name!r} must be kebab-case.")

        kind = entry.get("type", "skill")
        if kind not in ("skill", "agent"):
            report.error("E-VENDOR-TYPE", where, f"type {kind!r} must be 'skill' or 'agent'.")
            continue
        (declared_agents if kind == "agent" else declared_skills).add(name)

        for required in ("url", "path"):
            if not isinstance(entry.get(required), str) or not entry[required]:
                report.error("E-VENDOR-FIELD", where, f"{required!r} is required.")

        # The same rule as a non-relative marketplace source: an unpinned upstream means a
        # force-push changes what runs on every machine.
        sha = entry.get("sha")
        if not isinstance(sha, str) or not FULL_SHA_RE.match(sha or ""):
            report.error(
                "E-VENDOR-SHA",
                where,
                f"sha {sha!r} is not a full 40-character hex commit. Run "
                f"'python3 tools/vendor.py sync {name}' to pin it.",
            )

        if not entry.get("license"):
            report.error("E-VENDOR-LICENSE", where, "'license' is required — record the upstream SPDX id.")

        license_file = plugin_dir / "licenses" / f"{name}.LICENSE"
        if not license_file.is_file():
            report.error(
                "E-VENDOR-LICENSE-FILE",
                f"plugins/{vendor_plugin}/licenses/{name}.LICENSE",
                "missing. Most licenses require retaining the notice, so the text must be "
                "vendored alongside the content.",
            )

        notice_name = entry.get("notice_file")
        if notice_name is not None and not isinstance(notice_name, str):
            report.error("E-VENDOR-FIELD", where, "'notice_file' must be a filename string, or empty.")
        elif notice_name:
            notice_file = plugin_dir / "licenses" / f"{name}.NOTICE"
            if not notice_file.is_file():
                report.error(
                    "E-VENDOR-NOTICE-FILE",
                    f"plugins/{vendor_plugin}/licenses/{name}.NOTICE",
                    f"missing, but the entry declares notice_file {notice_name!r}. Licenses such "
                    "as Apache-2.0 require the upstream NOTICE to travel with the content; run "
                    f"'python3 tools/vendor.py sync {name}' to restore it.",
                )

        directive: list[str] | None
        try:
            directive = directive_lines(entry, root)
        except DirectiveError as exc:
            report.error(exc.code, where, str(exc))
            directive = None

        if entry.get("allow_hooks") or entry.get("allow_mcp"):
            report.warn(
                "W-VENDOR-EXECUTES",
                where,
                "allows vendored hooks or MCP servers. These execute arbitrary commands and can "
                "move data off the machine: have them reviewed before they ship.",
            )

        # The integrity comparison itself.
        hashes = entry.get("hashes")
        if not isinstance(hashes, dict) or not hashes:
            report.error("E-VENDOR-HASHES", where, "'hashes' is empty; nothing pins this content.")
            continue

        base = plugin_dir / "agents" / f"{name}.md" if kind == "agent" else plugin_dir / "skills" / name
        if not base.exists():
            report.error(
                "E-VENDOR-MISSING",
                where,
                f"declared but {base.relative_to(root)} does not exist. Run "
                f"'python3 tools/vendor.py sync {name}'.",
            )
            continue

        # The hashes pin whatever the last sync wrote, so editing 'directive' or the
        # 'directive_file' text without a re-sync passes them. Re-render the section and
        # compare, so the source of truth and the shipped copy cannot silently diverge.
        rendered = base if kind == "agent" else base / "SKILL.md"
        if directive is not None and rendered.is_file():
            text = rendered.read_text(encoding="utf-8").rstrip("\n")
            if directive:
                fresh = text.endswith("\n" + "\n".join(directive_section(directive, settings)))
            else:
                fresh = heading not in text.splitlines()
            if not fresh:
                report.error(
                    "E-VENDOR-DIRECTIVE-STALE",
                    str(rendered.relative_to(root)),
                    f"the '{heading}' section does not match 'directive' and "
                    f"'directive_file' in {VENDOR_SOURCES}. Re-render it without moving "
                    f"upstream: 'python3 tools/vendor.py sync {name} --ref {sha}', then "
                    "restore the entry's 'ref' (the sync records the ref it used), and bump.",
                )

        if kind == "agent":
            actual = {base.name: sha256_file(base)}
        else:
            actual = {
                str(p.relative_to(base)): sha256_file(p)
                for p in sorted(base.rglob("*"))
                if p.is_file() and not set(p.relative_to(base).parts) & VENDOR_EXCLUDE_NAMES
            }

        for rel in sorted(set(hashes) | set(actual)):
            location = f"plugins/{vendor_plugin}/{'agents' if kind == 'agent' else f'skills/{name}'}/{rel}"
            if rel not in actual:
                report.error("E-VENDOR-FILE-GONE", location, "recorded in the lockfile but not on disk.")
            elif rel not in hashes:
                report.error(
                    "E-VENDOR-FILE-EXTRA",
                    location,
                    "present on disk but not recorded. Either it was added by hand, or the "
                    "lockfile was committed without re-running sync.",
                )
            elif hashes[rel] != actual[rel]:
                report.error(
                    "E-VENDOR-MODIFIED",
                    location,
                    "content differs from the vendored hash. Vendored files are a strict mirror: "
                    "send the fix upstream, or wrap this component in a first-party skill.",
                )

    # The reverse direction: content in the tree that nothing declares.
    for skill_dir in sorted(p for p in (plugin_dir / "skills").glob("*") if p.is_dir()):
        if skill_dir.name not in declared_skills:
            report.error(
                "E-VENDOR-UNDECLARED",
                f"plugins/{vendor_plugin}/skills/{skill_dir.name}/",
                f"no target in {VENDOR_SOURCES}. Every component in this plugin is third-party "
                "and must carry provenance; first-party skills belong in another plugin.",
            )
    for agent_file in sorted((plugin_dir / "agents").glob("*.md")):
        if agent_file.stem not in declared_agents:
            report.error(
                "E-VENDOR-UNDECLARED",
                f"plugins/{vendor_plugin}/agents/{agent_file.name}",
                f"no target in {VENDOR_SOURCES}.",
            )


# --- configuration convention ------------------------------------------------

RESOLVER = "ai_config.py"
CONFIG_KEY_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")
CONFIG_SECRET_KEY_RE = re.compile(r"(_TOKEN|_API_KEY|_SECRET|_PASSWORD|_PRIVATE_KEY)$")
# A dotenv loaded into the shell, or a credential in argv. Anchored at the start of a line so
# that prose saying "never `source .env`" is not caught.
CONFIG_SHELL_SECRET_RE = re.compile(
    r"^\s*(set -a;\s*)?(source|\.)\s+\S*\.env\b|^\s*(curl\b.*\s)?-u\s+\"?\$\{?\w+\}?:\$\{?\w+"
)


def validate_config(report: Report, root: Path, settings: dict) -> None:
    """Resolver copies identical, shipped config.json clean, no dotenv sourced into a shell.

    Settings are flat UPPER_SNAKE_CASE keys of a config.json; secrets live in one file per
    service under ~/.config/ai/<service>/, never in a settings file. Every plugin or skill that
    reads configuration carries a byte-identical copy of ai_config.py.
    """
    plugins = root / "plugins"
    vendor_plugin = settings.get("MARKETPLACE_VENDOR_PLUGIN")
    vendored = f"plugins/{vendor_plugin}/" if vendor_plugin else None

    def own(path: Path) -> bool:
        return not (vendored and path.relative_to(root).as_posix().startswith(vendored))

    copies = [p for p in sorted(plugins.glob(f"*/scripts/{RESOLVER}"))
              + sorted(plugins.glob(f"*/skills/*/scripts/{RESOLVER}")) if own(p)]
    reference_rel = settings.get("MARKETPLACE_RESOLVER_REFERENCE")
    if reference_rel:
        reference = root / reference_rel
        if not reference.is_file():
            if copies:
                report.error("E-CONFIG-REFERENCE", SETTINGS_FILE,
                             f"MARKETPLACE_RESOLVER_REFERENCE names {reference_rel}, which is missing.")
            ref_bytes, ref_label = None, reference_rel
        else:
            ref_bytes, ref_label = reference.read_bytes(), reference_rel
    elif copies:
        ref_bytes, ref_label = copies[0].read_bytes(), copies[0].relative_to(root).as_posix()
    else:
        ref_bytes, ref_label = None, ""
    for copy in copies:
        if ref_bytes is not None and copy.read_bytes() != ref_bytes:
            report.error("E-CONFIG-COPY", copy.relative_to(root).as_posix(),
                         f"differs from {ref_label}: every copy of {RESOLVER} must be identical.")

    for former_name in settings.get("MARKETPLACE_FORMER_RESOLVERS") or []:
        for former in sorted(plugins.glob(f"*/scripts/{former_name}")) + sorted(plugins.glob(f"*/skills/*/scripts/{former_name}")):
            if own(former):
                report.error("E-CONFIG-FORMER", former.relative_to(root).as_posix(),
                             f"{former_name} is replaced by {RESOLVER}: delete it and copy the reference.")

    shipped = list(plugins.glob("*/config.json")) + list(plugins.glob("*/skills/*/config.json"))
    for path in sorted(shipped):
        if not own(path):
            continue
        rel = path.relative_to(root).as_posix()
        data, err = read_json(path)
        if err or not isinstance(data, dict):
            report.error("E-CONFIG-JSON", rel, err or "must hold a JSON object.")
            continue
        for key in data:
            if not CONFIG_KEY_RE.match(key):
                report.error("E-CONFIG-KEY", rel, f"key {key!r} is not UPPER_SNAKE_CASE.")
            elif CONFIG_SECRET_KEY_RE.search(key):
                report.error("E-CONFIG-SECRET", rel,
                             f"{key} names a secret: secrets live in ~/.config/ai/<service>/, never "
                             "in a shipped config.json.")

    for path in sorted(plugins.rglob("*")):
        if path.suffix not in (".md", ".py", ".sh") or not path.is_file() or not own(path):
            continue
        rel = path.relative_to(root).as_posix()
        if "/tests/" in rel:
            continue
        if path.suffix == ".md" and path.name != "SKILL.md" and "/agents/" not in rel:
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if CONFIG_SHELL_SECRET_RE.search(line):
                report.error("E-CONFIG-SHELL-SECRET", f"{rel}:{number}",
                             "sources a dotenv into the shell or puts a credential in argv: "
                             f"read it in-process with {RESOLVER}.")


# --- README inventories (MARKETPLACE_INVENTORY) ------------------------------

# Every Markdown table that lists skills by invocation. The root README is read by people,
# each hello skill's marketplace.md by the hello skill itself; both go stale silently when a
# skill is added, renamed or removed.
INVENTORY_GLOBS = ("README.md", "plugins/*/skills/*/references/marketplace.md")
INVOCATION_RE = re.compile(r"`/([a-z][a-z0-9-]*):([a-z][a-z0-9-]*)`")


def skills_on_disk(root: Path) -> set[tuple[str, str]]:
    """(plugin, skill) for every SKILL.md under a plugin the catalog references."""
    catalog, _ = read_json(root / ".claude-plugin" / "marketplace.json")
    found: set[tuple[str, str]] = set()
    for entry in (catalog or {}).get("plugins", []):
        source = entry.get("source") if isinstance(entry, dict) else None
        name = entry.get("name") if isinstance(entry, dict) else None
        if not isinstance(source, str) or not isinstance(name, str):
            continue
        skills_dir = root / source / "skills"
        if skills_dir.is_dir():
            for skill_file in sorted(skills_dir.glob("*/SKILL.md")):
                found.add((name, skill_file.parent.name))
    return found


def validate_inventory(report: Report, root: Path, settings: dict) -> None:
    """Each inventory table lists exactly the skills on disk.

    Only table rows count (lines starting with '|'): an invocation quoted in prose, such as an
    install example, is not an inventory claim.
    """
    if not settings.get("MARKETPLACE_INVENTORY"):
        return
    on_disk = skills_on_disk(root)
    files = sorted({p for pattern in INVENTORY_GLOBS for p in root.glob(pattern) if p.is_file()})
    if not any(p.name == "README.md" and p.parent == root for p in files):
        report.error("E-INVENTORY-README", "README.md", "the root README.md is missing; it carries the plugin and skill inventory.")

    for path in files:
        rel = str(path.relative_to(root))
        listed: set[tuple[str, str]] = set()
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.lstrip().startswith("|"):
                listed.update(INVOCATION_RE.findall(line))
        for plugin, skill in sorted(listed - on_disk):
            report.error(
                "E-INVENTORY-EXTRA",
                rel,
                f"lists /{plugin}:{skill}, but no plugins/{plugin}/skills/{skill}/SKILL.md "
                "exists under a catalog entry.",
            )
        for plugin, skill in sorted(on_disk - listed):
            report.error(
                "E-INVENTORY-MISSING",
                rel,
                f"plugins/{plugin}/skills/{skill}/SKILL.md exists but /{plugin}:{skill} is not "
                "in this file's inventory table.",
            )


# --- leaks (MARKETPLACE_LEAK_PATTERNS) ---------------------------------------

# Built from pieces so that this file does not match its own patterns.
GENERIC_LEAKS = {
    "absolute home path": "/" + r"Users/[A-Za-z]|/" + r"home/[a-z][a-z0-9_-]+/",
    "e-mail address": r"[A-Za-z0-9._%+-]+" + "@" + r"(?!users\.noreply\.github\.com)[A-Za-z0-9-]+\.[A-Za-z0-9.-]*[A-Za-z]{2,}",
}
RECORD_LEAK = r"\b" + "A" + r"DR[ -]?\d{3,4}\b|" + "docs/" + "adr/"
ALLOWED_EMAIL_RE = re.compile(
    r"noreply@anthropic\.com|@([a-z0-9-]+\.)*example\.(com|org)|git@github\.com|git@gitlab\.com|@AGENTS\.md"
)
TEXT_SUFFIXES = {".md", ".py", ".sh", ".json", ".yaml", ".yml", ".toml", ".mjs", ".js", ".html",
                 ".css", ".swift", ".txt", ".base", ".tmpl"}


def validate_leaks(report: Report, root: Path, settings: dict) -> None:
    """No home path, e-mail address or private name in a tracked or unignored text file.

    For a public repository. The private patterns live in a gitignored file, never in a tracked
    one; CI, which has no such file, runs the generic patterns only.
    """
    patterns_rel = settings.get("MARKETPLACE_LEAK_PATTERNS")
    if not patterns_rel:
        return
    patterns = dict(GENERIC_LEAKS)
    allowed_records = settings.get("MARKETPLACE_LEAK_RECORDS_ALLOWED")
    if allowed_records is not None:
        patterns["decision record of another repository"] = RECORD_LEAK
    private = Path(os.environ.get("LEAK_PATTERNS_FILE") or root / patterns_rel)
    if private.is_file():
        for number, line in enumerate(private.read_text(encoding="utf-8").splitlines(), 1):
            line = line.strip()
            if line and not line.startswith("#"):
                patterns[f"private pattern #{number}"] = line
    else:
        report.warn("W-LEAK-PATTERNS", patterns_rel, "absent: only the generic leak patterns are checked.")
    compiled = {label: re.compile(rx, re.IGNORECASE if label.startswith("private") else 0)
                for label, rx in patterns.items()}
    try:
        listed = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"],
                                cwd=root, capture_output=True, text=True, check=True, timeout=60).stdout.splitlines()
    except (OSError, subprocess.SubprocessError) as exc:
        report.error("E-LEAK-GIT", ".", f"could not list the files with git ({exc}).")
        return
    for rel in listed:
        path = root / rel
        if path.suffix not in TEXT_SUFFIXES or rel.endswith("tools/validate.py") or not path.is_file():
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            for label, rx in compiled.items():
                for match in rx.finditer(line):
                    if label == "e-mail address" and ALLOWED_EMAIL_RE.search(match.group(0)):
                        continue
                    if label.startswith("decision record") and (
                            rel == SETTINGS_FILE or rel.startswith(tuple(allowed_records or ()))):
                        continue
                    report.error("E-LEAK", f"{rel}:{number}", f"{label}.")
                    break


# --- slug immutability --------------------------------------------------------


def validate_slug_immutability(report: Report, root: Path, base_ref: str) -> None:
    """No published slug may vanish or change without a `renames` entry.

    The most valuable check here. Every other failure is fixable in a follow-up commit; a
    renamed slug breaks every existing install with `plugin-not-found` and cannot be undone
    once anyone has pulled it.
    """
    target = f"{base_ref}:.claude-plugin/marketplace.json"
    try:
        completed = subprocess.run(
            ["git", "show", target],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        report.warn("W-GIT-UNAVAILABLE", "slug immutability", f"could not run git ({exc}); check skipped.")
        return

    if completed.returncode != 0:
        # A fresh repo with no commits, or a runner that fetched too little history. Warn
        # rather than fail: this must not block the first commit, but silence would hide a
        # mis-scoped CI checkout.
        report.warn(
            "W-NO-BASE-REF",
            "slug immutability",
            f"could not read {target} ({completed.stderr.strip() or 'no such ref'}); "
            "check skipped. In CI this usually means the clone is too shallow — fetch the "
            "target branch with its history.",
        )
        return

    try:
        base_catalog = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        report.warn("W-BASE-UNPARSEABLE", "slug immutability", f"{target} is not valid JSON ({exc.msg}); check skipped.")
        return

    base_names = {
        entry["name"]
        for entry in base_catalog.get("plugins", [])
        if isinstance(entry, dict) and isinstance(entry.get("name"), str)
    }

    head_catalog, _ = read_json(root / ".claude-plugin" / "marketplace.json")
    head_names = {
        entry["name"]
        for entry in (head_catalog or {}).get("plugins", [])
        if isinstance(entry, dict) and isinstance(entry.get("name"), str)
    }

    renames = (head_catalog or {}).get("renames") or {}
    if not isinstance(renames, dict):
        report.error("E-RENAMES-TYPE", ".claude-plugin/marketplace.json", "'renames' must be an object.")
        renames = {}

    for lost in sorted(base_names - head_names):
        new_name = renames.get(lost)
        if new_name is None:
            report.error(
                "E-SLUG-REMOVED",
                ".claude-plugin/marketplace.json",
                f"plugin {lost!r} exists in {base_ref} but not here, and there is no "
                f"renames entry for it. This breaks every existing install with "
                f"plugin-not-found. Either restore the entry, or add "
                f'"renames": {{"{lost}": "<new-name>"}}.',
            )
        elif new_name not in head_names:
            report.error(
                "E-RENAME-DANGLING",
                ".claude-plugin/marketplace.json",
                f"renames maps {lost!r} to {new_name!r}, but no plugin named {new_name!r} exists in the catalog.",
            )


# --- entry point -------------------------------------------------------------


def run(root: Path, base_ref: str = "origin/main", use_git: bool = True) -> Report:
    """All the checks on one repository; the report, not printed."""
    report = Report()
    settings = load_settings(report, root)
    validate_catalog(report, root, settings)
    validate_vendored(report, root, settings)
    validate_config(report, root, settings)
    validate_inventory(report, root, settings)
    validate_leaks(report, root, settings)
    if use_git:
        validate_slug_immutability(report, root, base_ref)
    else:
        report.warn("W-SLUG-CHECK-SKIPPED", "slug immutability", "check disabled via --no-git.")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate a plugin marketplace offline.")
    parser.add_argument("--root", default=".", help="marketplace root (the directory containing .claude-plugin/)")
    parser.add_argument("--base-ref", default="origin/main", help="git ref to diff slugs against")
    parser.add_argument("--no-git", action="store_true", help="skip the slug-immutability check")
    parser.add_argument("--version", action="version", version=f"validate.py {TOOL_VERSION}")
    args = parser.parse_args(argv)

    report = run(Path(args.root).resolve(), args.base_ref, not args.no_git)
    report.render()
    return 1 if report.errors else 0


if __name__ == "__main__":
    sys.exit(main())
