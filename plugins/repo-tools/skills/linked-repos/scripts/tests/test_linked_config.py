"""Tests of linked_config.py: the levels a setting comes from, and what the commands receive.

    python3 -m unittest discover -s plugins/repo-tools/skills/linked-repos/scripts/tests -v
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import linked_config as lc  # noqa: E402


class ReadConfig(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = {"AI_CONFIG_HOME": self.tmp.name}

    def write(self, *parts: str, data) -> Path:
        path = Path(self.tmp.name).joinpath(*parts, "config.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data))
        os.chmod(path, 0o600)
        return path

    def test_user_file_follows_the_convention(self):
        self.assertEqual(lc.user_file(self.env),
                         Path(self.tmp.name) / "repo-kit/repo-tools/linked-repos/config.json")

    def test_no_file_gives_the_default_editor_only(self):
        self.assertEqual(lc.read_config(self.env), {"editor": "cursor"})

    def test_skill_file_wins_over_marketplace_file(self):
        self.write("repo-kit", data={"LINKED_REPOS_EDITOR": "code"})
        self.assertEqual(lc.read_config(self.env)["editor"], "code")
        self.write("repo-kit", "repo-tools", "linked-repos",
                   data={"LINKED_REPOS_EDITOR": "zed -n",
                         "LINKED_REPOS_FORGES": {"git.example.com": "github"}})
        self.assertEqual(lc.read_config(self.env),
                         {"editor": "zed -n", "forges": {"git.example.com": "github"}})

    def test_environment_wins_and_reads_json(self):
        self.write("repo-kit", "repo-tools", "linked-repos", data={"LINKED_REPOS_EDITOR": "zed"})
        env = {**self.env, "LINKED_REPOS_EDITOR": "code -n",
               "LINKED_REPOS_WORKTREES": '{"new": ["x"], "add": ["x", "-a"]}'}
        conf = lc.settings(env)
        self.assertEqual(conf.sources["LINKED_REPOS_EDITOR"], "environment")
        self.assertEqual(lc.read_config(env),
                         {"editor": "code -n", "worktrees": {"new": ["x"], "add": ["x", "-a"]}})

    def test_secret_shaped_key_is_refused(self):
        self.write("repo-kit", "repo-tools", "linked-repos", data={"LINKED_REPOS_TOKEN": "x"})
        with self.assertRaises(SystemExit):
            lc.read_config(self.env)


if __name__ == "__main__":
    unittest.main()
