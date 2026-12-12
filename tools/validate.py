#!/usr/bin/env python3
"""House checks the official validator does not make. Standard library only.

    python3 tools/validate.py

Run it before every commit, next to `claude plugin validate . --strict` and
`claude plugin validate plugins/<name> --strict`.

Leak gate: this repository is public. Besides the generic patterns below, it reads
private patterns, one regular expression per line, from `.leak-patterns` at the repo
root (gitignored) or from the file named by $LEAK_PATTERNS_FILE. Keep the names you
never want published there, never in this file.
"""
from __future__ import annotations

import json
import os
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SEMVER = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$")
GENERIC_LEAKS = {
    "absolute home path": r"/Users/[A-Za-z]|/home/[a-z][a-z0-9_-]+/",
    "e-mail address": r"[A-Za-z0-9._%+-]+@(?!users\.noreply\.github\.com)[A-Za-z0-9-]+\.[A-Za-z0-9.-]*[A-Za-z]{2,}",
    "decision record of another repo": r"\bADR[ -]?\d{3,4}\b|docs/adr/",
}
# Skills whose job is to read a repository's own decision records: they name the folder and
# show numbered examples, which is not a reference to the records of another repository.
RECORD_READERS = ("plugins/session/skills/resume/", "plugins/session/skills/whereami/",
                  "plugins/session/README.md", "plugins/conventions/",
                  "shared/scripts/check_layout.py", "shared/scripts/check_marketplace.py",
                  "shared/references/marketplace-rules.md",
                  "AGENTS.md", "README.md",
                  # This repository's own records, and the agent material that cites them.
                  "docs/adr/", ".ai/")
ALLOWED_EMAIL = re.compile(r"noreply@anthropic\.com|@([a-z0-9-]+\.)*example\.(com|org)|git@github\.com|@AGENTS\.md")
TEXT_SUFFIXES = {".md", ".py", ".sh", ".json", ".yaml", ".yml", ".toml", ".mjs", ".js", ".html", ".css", ".swift", ".txt", ".base"}

errors: list[str] = []


def err(msg: str) -> None:
    errors.append(msg)


def frontmatter(path: pathlib.Path) -> dict[str, str]:
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        err(f"{path.relative_to(ROOT)}: no frontmatter")
        return {}
    block = text[4:].split("\n---", 1)[0]
    keys: dict[str, str] = {}
    current = None
    for line in block.splitlines():
        m = re.match(r"^([A-Za-z_-]+):\s*(.*)$", line)
        if m:
            current = m.group(1)
            keys[current] = m.group(2)
        elif current and line.startswith(" "):
            keys[current] += " " + line.strip()
    return keys


def check_catalog() -> list[str]:
    cat = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text())
    names = []
    for entry in cat.get("plugins", []):
        name = entry["name"]
        names.append(name)
        pdir = ROOT / "plugins" / name
        if entry.get("source") != f"./plugins/{name}":
            err(f"catalog {name}: source must be ./plugins/{name}")
        manifest = pdir / ".claude-plugin/plugin.json"
        if not manifest.exists():
            err(f"{name}: missing .claude-plugin/plugin.json")
            continue
        pj = json.loads(manifest.read_text())
        if pj.get("name") != name:
            err(f"{name}: plugin.json name is {pj.get('name')!r}")
        if pj.get("version") != entry.get("version"):
            err(f"{name}: version {pj.get('version')} in plugin.json, {entry.get('version')} in the catalog")
        if not SEMVER.match(str(pj.get("version", ""))):
            err(f"{name}: version is not semver")
        for where, lic in (("plugin.json", pj.get("license")), ("catalog", entry.get("license"))):
            if lic != "MIT":
                err(f"{name}: license in {where} is {lic!r}, expected MIT")
        if not (pdir / "README.md").exists():
            err(f"{name}: missing README.md")
        if (pdir / "commands").exists():
            err(f"{name}: commands/ is not used here, write skills")
    on_disk = sorted(p.name for p in (ROOT / "plugins").iterdir() if p.is_dir())
    for extra in set(on_disk) - set(names):
        err(f"plugins/{extra}: not listed in the catalog")
    return names


def check_components(names: list[str]) -> None:
    for name in names:
        pdir = ROOT / "plugins" / name
        for skill in sorted((pdir / "skills").glob("*/SKILL.md")):
            fm = frontmatter(skill)
            rel = skill.relative_to(ROOT)
            if fm.get("name") != skill.parent.name:
                err(f"{rel}: name {fm.get('name')!r} differs from its folder")
            desc = fm.get("description", "")
            if not desc.strip():
                err(f"{rel}: no description")
            if re.search(r"<[^>]*>", desc):
                err(f"{rel}: description holds <...>, write {{...}} instead")
            if "tools" in fm and "allowed-tools" not in fm:
                err(f"{rel}: a skill uses allowed-tools, not tools")
        for agent in sorted((pdir / "agents").glob("*.md")):
            if "allowed-tools" in frontmatter(agent):
                err(f"{agent.relative_to(ROOT)}: an agent uses tools, not allowed-tools")


SECRET_KEY = re.compile(r"(_TOKEN|_API_KEY|_SECRET|_PASSWORD|_PRIVATE_KEY)$")
KEY_SHAPE = re.compile(r"^[A-Z][A-Z0-9_]*$")


def check_shipped_config(names: list[str]) -> None:
    """A shipped config.json holds flat UPPER_SNAKE settings, never a secret."""
    for name in names:
        pdir = ROOT / "plugins" / name
        for path in [pdir / "config.json", *sorted(pdir.glob("skills/*/config.json"))]:
            if not path.exists():
                continue
            rel = path.relative_to(ROOT)
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                err(f"{rel}: invalid JSON")
                continue
            if not isinstance(data, dict):
                err(f"{rel}: must hold a JSON object")
                continue
            for key in data:
                if not KEY_SHAPE.match(key):
                    err(f"{rel}: key {key!r} is not UPPER_SNAKE_CASE")
                elif SECRET_KEY.search(key):
                    err(f"{rel}: {key} names a secret, which never ships in a config.json")


def check_leaks() -> None:
    patterns = dict(GENERIC_LEAKS)
    private = pathlib.Path(os.environ.get("LEAK_PATTERNS_FILE", ROOT / ".leak-patterns"))
    if private.exists():
        for i, line in enumerate(private.read_text().splitlines(), 1):
            line = line.strip()
            if line and not line.startswith("#"):
                patterns[f"private pattern #{i}"] = line
    else:
        print("note: no .leak-patterns file, only generic leak patterns checked", file=sys.stderr)
    compiled = {label: re.compile(rx, re.IGNORECASE if label.startswith("private") else 0) for label, rx in patterns.items()}
    files = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"],
                           cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
    for rel in files:
        path = ROOT / rel
        if path.suffix not in TEXT_SUFFIXES or rel.startswith("tools/validate.py") or not path.is_file():
            continue
        for n, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            for label, rx in compiled.items():
                for m in rx.finditer(line):
                    if label == "e-mail address" and ALLOWED_EMAIL.search(m.group(0)):
                        continue
                    if label.startswith("decision record") and rel.startswith(RECORD_READERS):
                        continue
                    err(f"{rel}:{n}: {label}")


def main() -> int:
    names = check_catalog()
    check_components(names)
    check_shipped_config(names)
    if subprocess.run([sys.executable, str(ROOT / "tools/sync-shared.py"), "--check"], cwd=ROOT).returncode:
        err("shared copies are stale")
    check_leaks()
    for e in errors:
        print("ERROR", e)
    print(f"{len(errors)} error(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
