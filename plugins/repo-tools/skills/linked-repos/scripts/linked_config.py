#!/usr/bin/env python3
"""Settings of the linked-repos commands, read with the marketplace resolver (ai_config.py).

Keys, see references/config.md for the levels they can be set at:

    LINKED_REPOS_EDITOR      the command open-editor runs, "cursor" by default
    LINKED_REPOS_WORKTREES   {"new": [...], "add": [...]} for an editor with no preset
    LINKED_REPOS_FORGES      {"git.example.com": "github"}: host -> github | gitlab

    linked_config.py show    the skill-level user file and every setting with its source (JSON)
    linked_config.py path    the skill-level user file

No secret is ever stored there.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # python3 -I drops the script dir
import ai_config  # noqa: E402

# The names of the marketplace this skill comes from. They stay the same when the skill is
# vendored into another plugin, so the user's settings follow the skill.
MARKETPLACE, PLUGIN, SKILL = "repo-kit", "repo-tools", "linked-repos"
PREFIX = "LINKED_REPOS_"
DEFAULTS = {"LINKED_REPOS_EDITOR": "cursor", "LINKED_REPOS_WORKTREES": {}, "LINKED_REPOS_FORGES": {}}


def user_file(env=None) -> Path:
    return ai_config.user_path(MARKETPLACE, PLUGIN, SKILL, env=env)


CONFIG = user_file()


def settings(env=None) -> ai_config.Settings:
    # <plugin>/skills/<skill>/scripts/: the plugin that holds this skill, whichever it is
    return ai_config.load(MARKETPLACE, PLUGIN, SKILL, defaults=DEFAULTS, env=env,
                          plugin_dir=HERE.parents[2])


def read_config(env=None) -> dict:
    """The settings as {editor, worktrees, forges}; an empty worktrees or forges is left out."""
    try:
        conf = settings(env)
    except ai_config.ConfigError as exc:
        sys.exit(f"error: {exc}")
    found = {k[len(PREFIX):].lower(): v for k, v in conf.items() if k.startswith(PREFIX)}
    return {k: v for k, v in found.items() if v or k == "editor"}


def main(argv: list[str]) -> int:
    if argv == ["path"]:
        print(user_file())
        return 0
    if argv != ["show"]:
        print("usage: linked_config.py {show|path}", file=sys.stderr)
        return 2
    try:
        conf = settings()
    except ai_config.ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return ai_config.EXIT_ERROR
    print(json.dumps({"file": str(user_file()),
                      "settings": {k: {"value": conf[k], "source": conf.sources[k]}
                                   for k in sorted(conf) if k.startswith(PREFIX)}},
                     indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
