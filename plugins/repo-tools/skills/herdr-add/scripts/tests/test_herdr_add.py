"""Tests of herdr_add.py: arguments, target resolution, agent names. No herdr run.

    python3 -m unittest discover -s plugins/repo-tools/skills/herdr-add/scripts/tests -v
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
import herdr_add as ha  # noqa: E402


class SplitArgs(unittest.TestCase):
    def test_one_argument_is_the_target(self):
        self.assertEqual(ha.split_args(["billing-api"], {"work"}), (None, None, "billing-api"))

    def test_two_arguments_first_is_a_session_when_one_exists(self):
        self.assertEqual(ha.split_args(["work", "~/src/x"], {"work"}), ("work", None, "~/src/x"))

    def test_two_arguments_first_is_a_label_otherwise(self):
        self.assertEqual(ha.split_args(["toto", "~/src/x"], {"work"}), (None, "toto", "~/src/x"))

    def test_three_arguments(self):
        self.assertEqual(ha.split_args(["work", "toto", "~/src/x"], set()), ("work", "toto", "~/src/x"))

    def test_too_many(self):
        with self.assertRaises(ha.Failure) as ctx:
            ha.split_args(["a", "b", "c", "d"], set())
        self.assertEqual(ctx.exception.code, ha.EXIT_USAGE)


class IsPath(unittest.TestCase):
    def test_kinds(self):
        for target in ("~/src/x", "./x", "..", "/abs", "a/b"):
            self.assertTrue(ha.is_path(target), target)
        for target in ("billing-api", "x"):
            self.assertFalse(ha.is_path(target), target)


class Resolve(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        (self.tmp / "code" / "group" / "billing-api").mkdir(parents=True)
        (self.tmp / "code" / "a" / "dup").mkdir(parents=True)
        (self.tmp / "code" / "b" / "dup").mkdir(parents=True)
        self.hub = self.tmp / "hub"
        self.hub.mkdir()
        (self.hub / "context.json").write_text(json.dumps({"dependencies": {
            "site": {"name": "site", "local": "${SITE_PATH}"}}}))
        (self.hub / ".env").write_text(f"SITE_PATH={self.tmp / 'code' / 'a' / 'dup'}\n")
        self.outside = self.tmp / "elsewhere"
        self.outside.mkdir()

    def test_path_relative_to_cwd(self):
        self.assertEqual(ha.resolve("../code/group/billing-api", self.outside, [], []),
                         self.tmp / "code" / "group" / "billing-api")

    def test_missing_path(self):
        with self.assertRaises(ha.Failure) as ctx:
            ha.resolve("./nope", self.outside, [], [])
        self.assertEqual(ctx.exception.code, ha.EXIT_NOT_FOUND)

    def test_name_from_the_current_project_context(self):
        self.assertEqual(ha.resolve("site", self.hub, [], []), self.tmp / "code" / "a" / "dup")

    def test_name_from_a_configured_context_root(self):
        self.assertEqual(ha.resolve("site", self.outside, [self.hub], []),
                         self.tmp / "code" / "a" / "dup")

    def test_name_found_by_search(self):
        self.assertEqual(ha.resolve("billing-api", self.outside, [], [self.tmp / "code"]),
                         self.tmp / "code" / "group" / "billing-api")

    def test_ambiguous_name_lists_candidates(self):
        with self.assertRaises(ha.Failure) as ctx:
            ha.resolve("dup", self.outside, [], [self.tmp / "code"])
        self.assertEqual(len(ctx.exception.extra["candidates"]), 2)

    def test_unknown_name(self):
        with self.assertRaises(ha.Failure) as ctx:
            ha.resolve("ghost", self.outside, [self.hub], [self.tmp / "code"])
        self.assertEqual(ctx.exception.code, ha.EXIT_NOT_FOUND)

    def test_search_skips_dependency_folders(self):
        (self.tmp / "code" / "node_modules" / "ghost").mkdir(parents=True)
        self.assertEqual(ha.search([self.tmp / "code"], "ghost"), [])


class AgentName(unittest.TestCase):
    def test_sanitised(self):
        self.assertEqual(ha.agent_name("My Repo.v2", set()), "my-repo-v2")

    def test_must_start_with_a_letter(self):
        self.assertEqual(ha.agent_name("2026_notes", set()), "notes")
        self.assertEqual(ha.agent_name("123", set()), "ws")

    def test_unique(self):
        self.assertEqual(ha.agent_name("site", {"site", "site-2"}), "site-3")

    def test_length(self):
        self.assertLessEqual(len(ha.agent_name("x" * 60, set())), 32)


if __name__ == "__main__":
    unittest.main()
