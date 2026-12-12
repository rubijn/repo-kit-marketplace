#!/usr/bin/env python3
"""Scaffold a new plugin marketplace that passes the marketplace rules of check_marketplace.py.

Usage:
    init_marketplace.py PATH --name NAME --owner-name N --owner-email E --purpose TEXT
                        --repo-url https://host/group/project [--license ID] [--hello PLUGIN]
                        [--category C] [--categories A,B,C] [--forge gitlab|github] [--dry-run]

Writes, from ../references/templates/, into PATH, which must be absent or empty: the catalog,
marketplace.config.json, one hello plugin with a config.json and a copy of ai_config.py,
AGENTS.md, CLAUDE.md, README.md, docs/adr/0001, .ai/, the CI file of the forge, .gitignore,
tools/check_marketplace.py and tools/check_layout.py. It never overwrites a file, never runs
git, never commits or pushes. Stdlib only.

--forge defaults to github when the host of --repo-url contains "github", else gitlab.
--categories writes a closed list of categories into marketplace.config.json; without it the
marketplace sets none.

Exit codes: 0 written (or listed with --dry-run), 1 refused, 2 could not run.
"""
from __future__ import annotations

import argparse
import datetime
import json
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
TEMPLATES = SKILL / "references" / "templates"
# Shipped beside this script, so that the skill folder is self-contained.
AI_CONFIG = HERE / "ai_config.py"
CHECKER = HERE / "check_marketplace.py"
LAYOUT = HERE / "check_layout.py"

SLUG = re.compile(r"^[a-z][a-z0-9]*(-[a-z0-9]+)*$")
EMAIL = re.compile(r"^[^@\s<>]+@[^@\s<>]+\.[a-z]{2,}$", re.IGNORECASE)
URL = re.compile(r"^https://[\w.-]+(:\d+)?/[\w./-]+$")
LICENSE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.+-]*$")  # an SPDX id or LicenseRef-<name>
CI = {"gitlab": ("gitlab-ci.yml.tmpl", ".gitlab-ci.yml"),
      "github": ("github-ci.yml.tmpl", ".github/workflows/validate.yml")}


def plan(hello: str, forge: str) -> list[tuple[str, str]]:
    """(template, destination) pairs; destinations relative to the new marketplace."""
    p = f"plugins/{hello}"
    return [
        ("marketplace.json.tmpl", ".claude-plugin/marketplace.json"),
        ("marketplace.config.json.tmpl", "marketplace.config.json"),
        ("plugin.json.tmpl", f"{p}/.claude-plugin/plugin.json"),
        ("config.json.tmpl", f"{p}/config.json"),
        ("hello-SKILL.md.tmpl", f"{p}/skills/hello/SKILL.md"),
        ("hello-marketplace.md.tmpl", f"{p}/skills/hello/references/marketplace.md"),
        ("hello-README.md.tmpl", f"{p}/README.md"),
        ("CHANGELOG.md.tmpl", f"{p}/CHANGELOG.md"),
        ("AGENTS.md.tmpl", "AGENTS.md"),
        ("CLAUDE.md.tmpl", "CLAUDE.md"),
        ("README.md.tmpl", "README.md"),
        ("adr-0001.md.tmpl", "docs/adr/0001-marketplace-conventions.md"),
        ("ai-README.md.tmpl", ".ai/README.md"),
        CI[forge],
        ("gitignore.tmpl", ".gitignore"),
    ]


def render(text: str, values: dict[str, str]) -> str:
    out = re.sub(r"\{\{([A-Z_]+)\}\}", lambda m: values[m.group(1)], text)
    left = re.findall(r"\{\{[A-Z_]+\}\}", out)
    if left:
        raise KeyError(f"unfilled placeholders {sorted(set(left))}")
    return out


def check_args(args) -> list[str]:
    problems = []
    if not SLUG.match(args.name):
        problems.append(f"--name {args.name!r}: lowercase slug, e.g. ops-marketplace")
    if not SLUG.match(args.hello):
        problems.append(f"--hello {args.hello!r}: lowercase slug ending in -hello")
    elif not args.hello.endswith("hello"):
        problems.append(f"--hello {args.hello!r}: must end in 'hello' (rule DOC-03)")
    if not EMAIL.match(args.owner_email):
        problems.append(f"--owner-email {args.owner_email!r} is not an e-mail address")
    if not URL.match(args.repo_url):
        problems.append(f"--repo-url {args.repo_url!r}: https://host/group/project, without .git")
    if not LICENSE.match(args.license):
        problems.append(f"--license {args.license!r}: an SPDX id such as MIT, or LicenseRef-<name>")
    for value in [args.category, *args.categories]:
        if not SLUG.match(value):
            problems.append(f"category {value!r}: lowercase slug")
    if args.categories and args.category not in args.categories:
        problems.append(f"--category {args.category!r} is not in --categories")
    for label, value in (("--purpose", args.purpose), ("--owner-name", args.owner_name)):
        if not value.strip() or "<" in value or ">" in value or '"' in value:
            problems.append(f"{label}: required, without <, > or double quotes")
    return problems


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("path", type=Path)
    ap.add_argument("--name", required=True)
    ap.add_argument("--owner-name", required=True)
    ap.add_argument("--owner-email", required=True)
    ap.add_argument("--purpose", required=True, help="one or two sentences, ending with a period")
    ap.add_argument("--repo-url", required=True)
    ap.add_argument("--license", default="MIT", help="license of the first-party plugins (default: MIT)")
    ap.add_argument("--hello", help="hello plugin name (default: <name without -marketplace>-hello)")
    ap.add_argument("--category", default="development", help="catalog category of the hello plugin")
    ap.add_argument("--categories", default="", help="closed list of categories, comma-separated (default: none)")
    ap.add_argument("--forge", choices=sorted(CI), help="which CI file to write (default: from --repo-url)")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    args.hello = args.hello or f"{re.sub(r'-marketplace$', '', args.name)}-hello"
    args.repo_url = args.repo_url.rstrip("/").removesuffix(".git")
    args.categories = [c.strip() for c in args.categories.split(",") if c.strip()]
    host = args.repo_url.split("/")[2] if args.repo_url.count("/") >= 2 else ""
    args.forge = args.forge or ("github" if "github" in host else "gitlab")

    for needed in (TEMPLATES, AI_CONFIG, CHECKER, LAYOUT):
        if not needed.exists():
            print(f"cannot run: {needed} is missing from the skill folder", file=sys.stderr)
            return 2
    problems = check_args(args)
    if problems:
        print("refused:\n  " + "\n  ".join(problems), file=sys.stderr)
        return 1
    root = args.path.expanduser().resolve()
    if root.exists() and (not root.is_dir() or any(p.name != ".git" for p in root.iterdir())):
        print(f"refused: {root} exists and is not empty", file=sys.stderr)
        return 1

    purpose = args.purpose.strip()
    values = {
        "NAME": args.name, "HELLO": args.hello, "OWNER_NAME": args.owner_name.strip(),
        "OWNER_EMAIL": args.owner_email, "PURPOSE": purpose if purpose.endswith(".") else purpose + ".",
        "REPO_URL": args.repo_url, "GROUP_PROJECT": args.repo_url.split("/", 3)[3],
        "DATE": datetime.date.today().isoformat(),
        "LICENSE": args.license, "CATEGORY": args.category,
        "CATEGORIES_JSON": json.dumps(args.categories) if args.categories else "null",
    }
    files = [(TEMPLATES / src, dst) for src, dst in plan(args.hello, args.forge)]
    copies = [(AI_CONFIG, f"plugins/{args.hello}/scripts/ai_config.py"),
              (CHECKER, "tools/check_marketplace.py"),
              (LAYOUT, "tools/check_layout.py")]
    prompt = (f"# marketplace-init — {values['DATE']}\n\n"
              f"The `marketplace-init` skill, run for `{args.name}` with:\n\n"
              + "".join(f"- {k.lower()}: {v}\n" for k, v in values.items()
                        if k not in ("DATE", "CATEGORIES_JSON"))
              + f"- categories: {', '.join(args.categories) or 'none set'}\n- forge: {args.forge}\n",
              ".ai/prompts/0001-marketplace-init.prompt.md")  # (text, dst), like rendered

    if args.dry_run:
        for _, dst in files + copies + [prompt]:
            print(f"would write {root / dst}")
        return 0
    try:
        rendered = [(render(src.read_text(encoding="utf-8"), values), dst) for src, dst in files]
    except KeyError as exc:
        print(f"cannot run: template {exc}", file=sys.stderr)
        return 2
    for text, dst in rendered + [prompt]:
        target = root / dst
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "x", encoding="utf-8") as handle:
            handle.write(text)
        print(f"wrote {dst}")
    for src, dst in copies:
        target = root / dst
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, target)
        print(f"copied {dst}")
    for path in root.rglob("*.json"):
        json.loads(path.read_text(encoding="utf-8"))  # a template that renders invalid JSON is a bug
    return 0


if __name__ == "__main__":
    sys.exit(main())
