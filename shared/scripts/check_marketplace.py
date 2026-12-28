#!/usr/bin/env python3
# check_marketplace 2.2.0 - edit shared/scripts/check_marketplace.py only; tools/sync-shared.py writes the copies
"""Check a Claude Code / Codex plugin marketplace against the marketplace rules.

The rules, their IDs and the reason for each are in ../references/marketplace-rules.md.
Stdlib only. Read-only: it never writes to the marketplace.

Usage:
    check_marketplace.py [ROOT] [--json] [--reference AI_CONFIG] [--layout CHECK_LAYOUT] [--tools DIR]

One line per finding, `FAIL|WARN <ID> <path> <message>`, then one `PASS <ID>` line per rule
that found nothing. --reference and --layout default to ai_config.py and check_layout.py beside
this script; `none` skips either. --tools is the folder of the reference repository tools
and their releases.json, by default ../references/tools of this skill; absent or `none`, TLS-01
checks nothing. A marketplace states its own choices (the license of its
plugins, a closed list of categories, former names of the resolver) in marketplace.config.json
at its root; without that file those rules check nothing more than "a license is declared".

Exit codes: 0 no FAIL, 1 at least one FAIL, 2 could not run.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_REFERENCE = HERE / "ai_config.py"
DEFAULT_LAYOUT = HERE / "check_layout.py"
DEFAULT_TOOLS = HERE.parent / "references" / "tools"
TOOLS = ("validate.py", "bump.py", "pack.py", "vendor.py")
TOOL_VERSION = re.compile(rb'(?m)^TOOL_VERSION = "(\d+\.\d+\.\d+)"$')
RESOLVER = "ai_config.py"
SETTINGS_FILE = "marketplace.config.json"
# key -> (expected type, what it means); None always allowed: the rule then checks nothing more
SETTINGS = {
    "MARKETPLACE_LICENSE": (str, "license expected of first-party plugins, an SPDX id or LicenseRef-…"),
    "MARKETPLACE_CATEGORIES": (list, "closed list of catalog categories"),
    "MARKETPLACE_FORMER_RESOLVERS": (list, "file names the resolver had before ai_config.py"),
    # read by tools/validate.py only; listed so that a misspelling is reported
    "MARKETPLACE_RESOLVER_REFERENCE": (str, "repo-relative path of the reference ai_config.py"),
    "MARKETPLACE_INVENTORY": (bool, "README tables list exactly the skills on disk"),
    "MARKETPLACE_VENDOR_PLUGIN": (str, "the plugin that holds vendored third-party content"),
    "MARKETPLACE_VENDOR_DIRECTIVE_HEADING": (str, "heading of the local directive of a vendored skill"),
    "MARKETPLACE_VENDOR_DIRECTIVE_PREAMBLE": (str, "first paragraph of that section"),
    "MARKETPLACE_LEAK_PATTERNS": (str, "file of private leak patterns; set: the leak gate runs"),
    "MARKETPLACE_LEAK_RECORDS_ALLOWED": (list, "path prefixes allowed to name decision records"),
}

RULES = {
    "MKT-01": "catalog parses, with name and owner",
    "MKT-02": "every relative source is a plugin directory",
    "MKT-03": "plugin.json and catalog version agree, semver",
    "MKT-04": "every first-party plugin declares a license",
    "MKT-05": "category from the marketplace's closed list, when it has one",
    "MKT-06": "no commands/ directory",
    "MKT-07": "no .agents/plugins/marketplace.json",
    "MKT-08": "marketplace.config.json, when present, holds known settings",
    "SKL-01": "SKILL.md name equals its directory",
    "SKL-02": "description present, without < or >",
    "SKL-03": "allowed-tools in skills, tools in agents",
    "DOC-01": "every skill is in the README inventory (root or its plugin's)",
    "DOC-02": "each plugin has README.md and CHANGELOG.md",
    "DOC-03": "a hello plugin exists",
    "DOC-04": "CI (GitLab or GitHub) runs the checks",
    "LAY": "repository layout (repo-layout rules)",
    "CFG-01": "shipped config.json: flat UPPER_SNAKE keys, no secret",
    "CFG-02": "ai_config.py copies identical and current",
    "CFG-03": "no dotenv in the shell, no credential in argv",
    "CFG-04": "no configuration root outside ~/.config/ai/",
    "TLS-01": "repository tools are the current generic release",
}

SEMVER = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$")
KEY_SHAPE = re.compile(r"^[A-Z][A-Z0-9_]*$")
SECRET_KEY = re.compile(r"(_TOKEN|_API_KEY|_SECRET|_PASSWORD|_PRIVATE_KEY)$")
SHELL_SECRET = re.compile(
    r"^\s*(set -a;\s*)?(source|\.)\s+\S*\.env\b|^\s*(curl\b.*\s)?-u\s+\"?\$\{?\w+\}?:\$\{?\w+")
ARGV_SECRET = re.compile(r"""add_argument\(\s*["']--(token|api-key|password|secret)\b""")
FOREIGN_CONFIG = re.compile(r"\.config/(?!ai(?![\w.-]))[\w.-]+|\.claude/skills/\.env")
DECLARED_FORMER = re.compile(r"former|legacy|deprecat", re.IGNORECASE)
FRONTMATTER = re.compile(r"\A---\n(.*?)\n---\n", re.DOTALL)
BLOCK_SCALAR = re.compile(r"^[>|][-+]?\d*$")  # `description: >-`: the text is on the lines below


@dataclass
class Finding:
    level: str
    rule: str
    path: str
    message: str


@dataclass
class Report:
    root: str
    findings: list[Finding] = field(default_factory=list)

    def fail(self, rule, path, message):
        self.findings.append(Finding("FAIL", rule, path, message))

    def warn(self, rule, path, message):
        self.findings.append(Finding("WARN", rule, path, message))


def read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8")), None
    except FileNotFoundError:
        return None, "missing"
    except json.JSONDecodeError as exc:
        return None, f"invalid JSON at line {exc.lineno} column {exc.colno}"


def frontmatter(text: str) -> dict[str, str]:
    match = FRONTMATTER.match(text)
    if not match:
        return {}
    keys, current = {}, None
    for line in match.group(1).splitlines():
        top = re.match(r"^([A-Za-z0-9_-]+)\s*:\s*(.*)$", line)
        if top:
            current = top.group(1)
            value = top.group(2).strip()
            keys[current] = "" if BLOCK_SCALAR.match(value) else value
        elif current and line.startswith((" ", "\t")):
            keys[current] += " " + line.strip()
    return keys


def unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
        return value[1:-1]
    return value


def rel(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def first_party_plugins(root: Path, catalog: dict, rep: Report) -> list[tuple[dict, Path]]:
    out = []
    for i, entry in enumerate(catalog.get("plugins") or []):
        source = entry.get("source")
        if not isinstance(source, str):
            continue  # an external source (git, github): not this repository's files
        plugin = (root / source).resolve()
        if not (plugin / ".claude-plugin" / "plugin.json").is_file():
            rep.fail("MKT-02", f".claude-plugin/marketplace.json plugins[{i}]",
                     f"source {source!r} has no .claude-plugin/plugin.json")
            continue
        out.append((entry, plugin))
    return out


def vendored(plugin: Path) -> bool:
    return (plugin / "VENDOR.md").is_file()


def read_settings(root: Path, rep: Report) -> dict:
    """The marketplace's own choices, from marketplace.config.json. Absent: no choice made."""
    path = root / SETTINGS_FILE
    if not path.is_file():
        return {}
    data, err = read_json(path)
    if not isinstance(data, dict):
        rep.fail("MKT-08", SETTINGS_FILE, err or "must hold a JSON object")
        return {}
    out = {}
    for key, value in data.items():
        if key not in SETTINGS:
            rep.fail("MKT-08", SETTINGS_FILE, f"unknown key {key!r}: known keys are {', '.join(SETTINGS)}")
        elif value is not None and not isinstance(value, SETTINGS[key][0]):
            rep.fail("MKT-08", SETTINGS_FILE, f"{key} must be {SETTINGS[key][0].__name__} or null")
        elif isinstance(value, list) and not all(isinstance(v, str) for v in value):
            rep.fail("MKT-08", SETTINGS_FILE, f"{key} must list strings")
        else:
            out[key] = value
    return out


def check_catalog(root: Path, settings: dict, rep: Report):
    expected = settings.get("MARKETPLACE_LICENSE")
    categories = settings.get("MARKETPLACE_CATEGORIES")
    catalog, err = read_json(root / ".claude-plugin" / "marketplace.json")
    if catalog is None:
        return None
    if not isinstance(catalog, dict):
        rep.fail("MKT-01", ".claude-plugin/marketplace.json", "must hold a JSON object")
        return None
    for key in ("name", "owner"):
        if not catalog.get(key):
            rep.fail("MKT-01", ".claude-plugin/marketplace.json", f"'{key}' is required")
    plugins = first_party_plugins(root, catalog, rep)
    for entry, plugin in plugins:
        where = rel(root, plugin / ".claude-plugin" / "plugin.json")
        manifest, err = read_json(plugin / ".claude-plugin" / "plugin.json")
        if not isinstance(manifest, dict):
            rep.fail("MKT-03", where, err or "must hold a JSON object")
            continue
        version, listed = manifest.get("version"), entry.get("version")
        if not isinstance(version, str) or not SEMVER.match(version):
            rep.fail("MKT-03", where, f"version {version!r} is not semver")
        elif listed != version:
            rep.fail("MKT-03", where, f"version {version} but the catalog lists {listed!r}")
        license_ = manifest.get("license") or entry.get("license")
        if not license_ and not vendored(plugin):
            rep.fail("MKT-04", where, "no license" + (f": this marketplace expects {expected}" if expected else ""))
        elif expected and license_ != expected and not vendored(plugin):
            rep.warn("MKT-04", where, f"license {license_!r}: {SETTINGS_FILE} expects {expected}; "
                                      "fine for a plugin that keeps its own license")
        if categories is not None and entry.get("category") not in categories:
            rep.fail("MKT-05", f".claude-plugin/marketplace.json {entry.get('name')}",
                     f"category {entry.get('category')!r} is not in MARKETPLACE_CATEGORIES")
        if (plugin / "commands").is_dir():
            rep.fail("MKT-06", rel(root, plugin / "commands"), "skills only: move to skills/<name>/SKILL.md")
    if (root / ".agents" / "plugins" / "marketplace.json").exists():
        rep.fail("MKT-07", ".agents/plugins/marketplace.json",
                 "Codex prefers it over .claude-plugin/: one catalog only")
    return catalog, plugins


def check_skills(root: Path, plugins, rep: Report) -> list[tuple[Path, str]]:
    names = []
    for _, plugin in plugins:
        if vendored(plugin):
            continue
        for skill in sorted((plugin / "skills").glob("*/SKILL.md")):
            names.append((plugin, skill.parent.name))
            where = rel(root, skill)
            keys = frontmatter(skill.read_text(encoding="utf-8"))
            if unquote(keys.get("name", "")) != skill.parent.name:
                rep.fail("SKL-01", where, f"name {keys.get('name')!r} differs from the directory")
            desc = unquote(keys.get("description", ""))
            if not desc:
                rep.fail("SKL-02", where, "no description: it is the skill's trigger contract")
            elif "<" in desc or ">" in desc:
                rep.fail("SKL-02", where, "description holds < or >: claude.ai strips them; write {topic}")
            if "tools" in keys:
                rep.fail("SKL-03", where, "skills use allowed-tools, not tools")
        for agent in sorted((plugin / "agents").glob("*.md")):
            if "allowed-tools" in frontmatter(agent.read_text(encoding="utf-8")):
                rep.fail("SKL-03", rel(root, agent), "agents use tools, not allowed-tools: it gets none")
    return names


def check_docs(root: Path, plugins, skills: list[tuple[Path, str]], rep: Report) -> None:
    readme = root / "README.md"
    text = readme.read_text(encoding="utf-8") if readme.is_file() else ""
    if not text:
        rep.fail("DOC-01", "README.md", "missing: it carries the plugin and skill inventory")
    else:
        for plugin, name in skills:
            pattern = rf"(?<![\w-]){re.escape(name)}(?![\w-])"
            own = plugin / "README.md"
            if not re.search(pattern, text) and not (
                    own.is_file() and re.search(pattern, own.read_text(encoding="utf-8"))):
                rep.fail("DOC-01", "README.md",
                         f"skill {name!r} is in neither README.md nor {rel(root, own)}")
    for _, plugin in plugins:
        for doc in ("README.md", "CHANGELOG.md"):
            if not (plugin / doc).is_file():
                rep.fail("DOC-02", rel(root, plugin), f"no {doc}")
    if not any(plugin.name.endswith("hello") for _, plugin in plugins):
        rep.warn("DOC-03", ".claude-plugin/marketplace.json",
                 "no hello plugin: a smoke-test skill proves an install end to end")
    cis = [p for p in [root / ".gitlab-ci.yml", *sorted((root / ".github" / "workflows").glob("*.y*ml"))]
           if p.is_file()]
    if not cis:
        rep.fail("DOC-04", ".gitlab-ci.yml", "no CI: neither .gitlab-ci.yml nor .github/workflows/")
    elif not any(re.search(r"claude plugin validate|validate\.py|check_marketplace\.py|unittest|pytest",
                           p.read_text("utf-8")) for p in cis):
        rep.fail("DOC-04", rel(root, cis[0]), "the CI runs no validator nor test")


def check_layout(root: Path, layout: Path | None, rep: Report) -> None:
    if not layout or not layout.is_file():
        rep.warn("LAY", "-", "check_layout.py not available: layout not checked")
        return
    spec = importlib.util.spec_from_file_location("check_layout", layout)
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_layout"] = module  # dataclasses look their module up there
    spec.loader.exec_module(module)
    lay = module.Report(root=str(root))
    entry = module.check_entry(root, lay)
    module.check_okf(root, entry, lay)
    module.check_ai(root, lay)
    module.check_adrs(root, lay)
    module.check_records(root, entry, lay)
    module.check_state(entry, lay)
    for f in lay.findings:
        if f.severity == "error":
            rep.fail("LAY", f.path or "-", f"{f.rule}: {f.message}")
        elif f.severity == "warn":
            rep.warn("LAY", f.path or "-", f"{f.rule}: {f.message}")


def version_of(data: bytes) -> str:
    match = re.match(rb"# \w+ (\S+)", data)
    return match.group(1).decode() if match else "?"


def resolver_copies(plugin: Path, name: str) -> list[Path]:
    """Every file of that name in the plugin, whether it sits at plugin or skill level."""
    return sorted(p for p in plugin.rglob(name) if "tests" not in p.relative_to(plugin).parts)


def check_config(root: Path, plugins, reference: Path | None, settings: dict, rep: Report) -> None:
    own = [p for _, p in plugins if not vendored(p)]
    former_names = settings.get("MARKETPLACE_FORMER_RESOLVERS") or []
    for plugin in own:
        for path in [plugin / "config.json", *sorted((plugin / "skills").glob("*/config.json"))]:
            if not path.is_file():
                continue
            data, err = read_json(path)
            if not isinstance(data, dict):
                rep.fail("CFG-01", rel(root, path), err or "must hold a JSON object")
                continue
            for key in data:
                if not KEY_SHAPE.match(key):
                    rep.fail("CFG-01", rel(root, path), f"key {key!r} is not UPPER_SNAKE_CASE")
                elif SECRET_KEY.search(key):
                    rep.fail("CFG-01", rel(root, path), f"{key} names a secret: never in a shipped file")

    copies = [c for p in own for c in resolver_copies(p, RESOLVER)]
    ref = reference.read_bytes() if reference and reference.is_file() else None
    for plugin in own:
        for name in former_names:
            for former in resolver_copies(plugin, name):
                rep.warn("CFG-02", rel(root, former),
                         f"{name} is replaced by {RESOLVER}: copy the reference under the new "
                         "name, import ai_config, and read AI_CONFIG_HOME for the config home")
    if copies:
        first = copies[0].read_bytes()
        for copy in copies:
            body = copy.read_bytes()
            if body != first:
                rep.fail("CFG-02", rel(root, copy), f"differs from {rel(root, copies[0])}")
            elif ref is not None and body != ref:
                if version_of(body) == version_of(ref):
                    rep.fail("CFG-02", rel(root, copy),
                             f"modified copy of ai_config {version_of(ref)}: copy the reference again")
                else:
                    rep.warn("CFG-02", rel(root, copy),
                             f"ai_config {version_of(body)}, reference is {version_of(ref)}")

    for plugin in own:
        for path in sorted(plugin.rglob("*")):
            if not path.is_file() or "tests" in path.relative_to(plugin).parts:
                continue
            is_code = path.suffix in (".py", ".sh")
            is_prompt = path.name == "SKILL.md" or (path.suffix == ".md" and path.parent.name == "agents")
            if not (is_code or is_prompt):
                continue
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
            for number, line in enumerate(lines, 1):
                where = f"{rel(root, path)}:{number}"
                if SHELL_SECRET.search(line):
                    rep.fail("CFG-03", where, "a dotenv sourced into the shell, or a credential in argv")
                if is_code and ARGV_SECRET.search(line):
                    rep.fail("CFG-03", where, "a secret as a command-line option: read it in-process")
                declared = DECLARED_FORMER.search(line) or (number > 1 and DECLARED_FORMER.search(lines[number - 2]))
                if is_code and path.name not in (RESOLVER, *former_names) and FOREIGN_CONFIG.search(line) \
                        and not declared:
                    rep.fail("CFG-04", where, "configuration outside ~/.config/ai/: use ai_config.py, or "
                                              "say on the line, or the one above, that it is a former path")


def check_tools(root: Path, reference: Path | None, rep: Report) -> None:
    """tools/<tool>.py of the marketplace against the reference release shipped with this skill."""
    if reference is None or not (reference / "releases.json").is_file():
        return
    releases, err = read_json(reference / "releases.json")
    if not isinstance(releases, dict):
        rep.warn("TLS-01", "-", f"releases.json of the reference tools is unreadable: {err}")
        return
    update = "refresh it with the marketplace-init skill's --update-tools"
    for tool in TOOLS:
        path = root / "tools" / tool
        ref_path = reference / tool
        if not path.is_file():
            if tool == "validate.py":
                rep.warn("TLS-01", "tools/validate.py",
                         "absent: the generic house checks can be added with --update-tools --with validate")
            continue
        if not ref_path.is_file():
            continue
        body, ref = path.read_bytes(), ref_path.read_bytes()
        if body == ref:
            continue
        mine, current = TOOL_VERSION.search(body), TOOL_VERSION.search(ref)
        current_version = current.group(1).decode() if current else "?"
        if mine is None:
            rep.warn("TLS-01", f"tools/{tool}", f"a local tool; the generic {tool} {current_version} "
                                                 f"can replace it once its checks are covered")
            continue
        version = mine.group(1).decode()
        digest = hashlib.sha256(body).hexdigest()
        if (releases.get(tool) or {}).get(version) == digest:
            rep.warn("TLS-01", f"tools/{tool}", f"{tool} {version}, the current release is "
                                                 f"{current_version}: {update}")
        else:
            rep.fail("TLS-01", f"tools/{tool}", f"modified copy of {tool} {version}: a copy is never "
                                                 f"edited; propose the change upstream, then {update}")


def render(rep: Report) -> str:
    lines = [f"{f.level} {f.rule} {f.path} {f.message}" for f in rep.findings]
    seen = {f.rule for f in rep.findings}
    lines += [f"PASS {rule} {label}" for rule, label in RULES.items() if rule not in seen]
    fails = sum(f.level == "FAIL" for f in rep.findings)
    warns = sum(f.level == "WARN" for f in rep.findings)
    lines.append(f"\n{'conforms' if not fails else f'{fails} FAIL'}, {warns} WARN — {rep.root}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("root", nargs="?", default=".")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--reference", type=Path, default=DEFAULT_REFERENCE,
                    help="the ai_config.py every copy must equal; `none` compares the copies with each other only")
    ap.add_argument("--layout", type=Path, default=DEFAULT_LAYOUT,
                    help="check_layout.py of the repo-layout skill; `none` skips the layout rules")
    ap.add_argument("--tools", type=Path, default=DEFAULT_TOOLS,
                    help="folder of the reference repository tools and releases.json; `none` skips TLS-01")
    args = ap.parse_args(argv)
    root = Path(args.root).resolve()
    if not (root / ".claude-plugin" / "marketplace.json").is_file():
        print(f"not a marketplace: no .claude-plugin/marketplace.json in {root}", file=sys.stderr)
        return 2
    rep = Report(root=str(root))
    settings = read_settings(root, rep)
    result = check_catalog(root, settings, rep)
    if result is None:
        print("the catalog cannot be read: .claude-plugin/marketplace.json", file=sys.stderr)
        return 2
    _, plugins = result
    skills = check_skills(root, plugins, rep)
    check_docs(root, plugins, skills, rep)
    check_layout(root, args.layout, rep)
    check_config(root, plugins, args.reference, settings, rep)
    check_tools(root, None if str(args.tools) == "none" else args.tools, rep)
    if args.json:
        print(json.dumps({"root": rep.root, "findings": [asdict(f) for f in rep.findings],
                          "pass": [r for r in RULES if r not in {f.rule for f in rep.findings}]},
                         indent=2, ensure_ascii=False))
    else:
        print(render(rep))
    return 1 if any(f.level == "FAIL" for f in rep.findings) else 0


if __name__ == "__main__":
    sys.exit(main())
