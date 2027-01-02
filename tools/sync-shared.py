#!/usr/bin/env python3
"""Copy the files under shared/ into every skill that uses them.

A skill folder is self-contained (other marketplaces vendor skills one at a time), so a file
several skills need is kept once under shared/ and copied into each of them. The generic
repository tools under shared/tools/ are also copied to this repository's own tools/. Edit the copy
under shared/, never the one inside a skill, then run this script.

    python3 tools/sync-shared.py           # copy
    python3 tools/sync-shared.py --check   # exit 1 if a copy differs (CI, validate.py)
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import re
import shutil
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent

# shared file -> skill folders that receive it, at the same relative path
COPIES: dict[str, tuple[str, ...]] = {
    "scripts/ai_config.py": ("plugins/repo-tools/skills/linked-repos",
                             "plugins/repo-tools/skills/commit-mr",
                             "plugins/repo-tools/skills/herdr-add",
                             "plugins/conventions/skills/marketplace-lint",
                             "plugins/conventions/skills/marketplace-init"),
    "references/config.md": ("plugins/repo-tools/skills/linked-repos",
                             "plugins/repo-tools/skills/commit-mr",
                             "plugins/repo-tools/skills/herdr-add"),
    "scripts/context_picker.py": ("plugins/repo-tools/skills/linked-repos",
                                  "plugins/repo-tools/skills/herdr-add"),
    "scripts/check_layout.py": ("plugins/conventions/skills/repo-layout",
                                "plugins/conventions/skills/marketplace-lint",
                                "plugins/conventions/skills/marketplace-init"),
    "scripts/check_marketplace.py": ("plugins/conventions/skills/marketplace-lint",
                                     "plugins/conventions/skills/marketplace-init"),
    "references/marketplace-rules.md": ("plugins/conventions/skills/marketplace-lint",
                                        "plugins/conventions/skills/marketplace-init"),
    "scripts/gitlab_auth.py": ("plugins/repo-tools/skills/commit-mr",
                               "plugins/repo-tools/skills/worktree-cleanup",
                               "plugins/session/skills/whereami"),
    "scripts/glab_run.py": ("plugins/repo-tools/skills/commit-mr",
                            "plugins/repo-tools/skills/worktree-cleanup",
                            "plugins/session/skills/whereami"),
    "references/templates/idea.template.md": ("plugins/conventions/skills/repo-layout",
                                              "plugins/conventions/skills/idea"),
    "references/commit-message.md": ("plugins/repo-tools/skills/commit",
                                     "plugins/repo-tools/skills/commit-mr"),
    "scripts/render.py": ("plugins/explain/skills/explain-diagram",
                          "plugins/explain/skills/explain-webpage",
                          "plugins/explain/skills/adr-explain"),
}


# The generic repository tools. Each is copied into references/tools/ of marketplace-init (which
# writes them into a marketplace) and of marketplace-lint (which compares a marketplace's copies
# with them), with releases.json; validate.py and bump.py also to this repository's own tools/.
TOOLS = ("validate.py", "bump.py", "pack.py", "vendor.py")
TOOL_SKILLS = ("plugins/conventions/skills/marketplace-init", "plugins/conventions/skills/marketplace-lint")
RELEASES = "tools/releases.json"

# shared file -> repository paths that receive it
FILE_COPIES: dict[str, tuple[str, ...]] = {
    **{f"tools/{tool}": tuple(f"{skill}/references/tools/{tool}" for skill in TOOL_SKILLS)
       for tool in TOOLS},
    RELEASES: tuple(f"{skill}/references/{RELEASES}" for skill in TOOL_SKILLS),
}
FILE_COPIES["tools/validate.py"] += ("tools/validate.py",)
FILE_COPIES["tools/bump.py"] += ("tools/bump.py",)

VERSION_LINE = re.compile(r'(?m)^TOOL_VERSION = "(\d+\.\d+\.\d+)"$')


def releases(check: bool) -> list[str]:
    """Record the SHA-256 of each tool under its TOOL_VERSION in shared/tools/releases.json.

    A release is immutable: a tool whose content changed while its TOOL_VERSION did not is an
    error, so a copy in a marketplace can always be told apart from a modified one.
    Returns the problems found; writes the file unless `check`.
    """
    path = ROOT / "shared" / RELEASES
    known = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    problems, changed = [], False
    for tool in TOOLS:
        body = (ROOT / "shared" / "tools" / tool).read_bytes()
        match = VERSION_LINE.search(body.decode("utf-8"))
        if not match:
            problems.append(f"shared/tools/{tool}: no TOOL_VERSION line")
            continue
        version, digest = match.group(1), hashlib.sha256(body).hexdigest()
        recorded = known.setdefault(tool, {}).get(version)
        if recorded is None:
            known[tool][version] = digest
            changed = True
            if check:
                problems.append(f"{RELEASES}: {tool} {version} is not recorded (run python3 tools/sync-shared.py)")
        elif recorded != digest:
            problems.append(f"shared/tools/{tool}: content changed but TOOL_VERSION is still {version}; raise it")
    if changed and not check and not problems:
        ordered = {tool: dict(sorted(known[tool].items(), key=lambda kv: [int(x) for x in kv[0].split(".")]))
                   for tool in sorted(known)}
        path.write_text(json.dumps(ordered, indent=2) + "\n", encoding="utf-8")
        print(f"recorded {RELEASES}")
    return problems


def main() -> int:
    check = "--check" in sys.argv[1:]
    problems = releases(check)
    if problems:
        print("tool releases:", *problems, sep="\n  ")
        return 1
    stale = []
    pairs = [(rel, f"{skill}/{rel}") for rel, skills in COPIES.items() for skill in skills]
    pairs += [(rel, dst) for rel, dsts in FILE_COPIES.items() for dst in dsts]
    for rel, dst_rel in pairs:
        src = ROOT / "shared" / rel
        dst = ROOT / dst_rel
        if dst.exists() and dst.read_bytes() == src.read_bytes():
            continue
        if check:
            stale.append(str(dst.relative_to(ROOT)))
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        print(f"copied {rel} -> {dst_rel}")
    if stale:
        print("stale copies (run python3 tools/sync-shared.py):", *stale, sep="\n  ")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
