#!/usr/bin/env python3
"""Copy the files under shared/ into every skill that uses them.

A skill folder is self-contained (other marketplaces vendor skills one at a time), so a file
several skills need is kept once under shared/ and copied into each of them. Edit the copy
under shared/, never the one inside a skill, then run this script.

    python3 tools/sync-shared.py           # copy
    python3 tools/sync-shared.py --check   # exit 1 if a copy differs (CI, validate.py)
"""
from __future__ import annotations

import pathlib
import shutil
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent

# shared file -> skill folders that receive it, at the same relative path
COPIES: dict[str, tuple[str, ...]] = {
    "scripts/ai_config.py": ("plugins/repo-tools/skills/linked-repos",
                             "plugins/conventions/skills/marketplace-lint",
                             "plugins/conventions/skills/marketplace-init"),
    "references/config.md": ("plugins/repo-tools/skills/linked-repos",),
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
    "references/commit-message.md": ("plugins/repo-tools/skills/commit",
                                     "plugins/repo-tools/skills/commit-mr"),
    "scripts/render.py": ("plugins/explain/skills/explain-diagram",
                          "plugins/explain/skills/explain-webpage"),
}


def main() -> int:
    check = "--check" in sys.argv[1:]
    stale = []
    for rel, skills in COPIES.items():
        src = ROOT / "shared" / rel
        for skill in skills:
            dst = ROOT / skill / rel
            if dst.exists() and dst.read_bytes() == src.read_bytes():
                continue
            if check:
                stale.append(str(dst.relative_to(ROOT)))
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            print(f"copied {rel} -> {skill}/{rel}")
    if stale:
        print("stale copies (run python3 tools/sync-shared.py):", *stale, sep="\n  ")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
