"""Tests of herdr_add.py: arguments, target resolution, agent names, worktrees. No herdr run.

    python3 -m unittest discover -s plugins/repo-tools/skills/herdr-add/scripts/tests -v
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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


class Worktrees(unittest.TestCase):
    """run() against a fake herdr: the repository `site`, two worktrees, one already shown."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        for name in ("site", "site-login", "site-cart", "notes"):
            (self.tmp / name).mkdir()
        self.trees = [self.tree("main", "site", linked=False, shown="w1"), self.tree("feat/login", "site-login"),
                      self.tree("feat/cart", "site-cart", shown="w2")]
        self.workspaces = [{"workspace_id": "w1", "label": "site"}, {"workspace_id": "w2", "label": "site : cart"}]
        self.calls, self.refuse = [], None

    def tree(self, branch, name, linked=True, shown=None, gone=False):
        tree = {"branch": branch, "path": str(self.tmp / name), "is_linked_worktree": linked, "is_prunable": gone}
        return {**tree, "open_workspace_id": shown} if shown else tree

    def herdr(self, session, *args):
        self.calls.append(args)
        if args[:2] == ("workspace", "list"):
            return {"workspaces": self.workspaces}, ""
        if args[:2] == ("worktree", "list"):
            if args[3].endswith("notes"):
                return None, "not a git repository"
            return {"source": {"repo_name": "site"}, "worktrees": self.trees}, ""
        if self.refuse and self.refuse in args:
            return None, "refused"
        if args[:2] in (("worktree", "open"), ("workspace", "create")):
            return {"workspace": {"workspace_id": "w9"}, "root_pane": {"pane_id": "p1"}}, ""
        return ({"pane": {"pane_id": "p2"}} if args[:2] == ("pane", "split") else {}), ""

    def add(self, *argv):
        env = {"HERDR_ENV": "1", "HERDR_SESSION": "work"}
        with mock.patch.object(ha, "herdr", self.herdr), mock.patch.object(ha, "sessions", lambda: {"work": True}), \
                mock.patch.object(ha.shutil, "which", lambda _: "herdr"), mock.patch.dict(os.environ, env), \
                mock.patch.object(ha, "settings", lambda: dict(ha.DEFAULTS)):
            return ha.run([str(self.tmp / a) if (self.tmp / a).is_dir() else a for a in argv])

    def made(self, *kind):
        return [c for c in self.calls if c[:2] == kind]

    def test_open_repository_gets_its_missing_worktrees(self):
        out = self.add("site")
        self.assertTrue(out["already_open"])
        self.assertEqual([w["label"] for w in out["worktrees_opened"]], ["site : login"])
        call, = self.made("worktree", "open")
        self.assertEqual(call[call.index("--workspace") + 1], "w1")
        self.assertIn("--no-focus", call)
        self.assertEqual(self.made("workspace", "create") + self.made("agent", "start"), [])

    def test_open_under_another_label_is_recognised_by_its_folder(self):
        self.workspaces[0]["label"] = "my site"
        self.assertEqual(self.add("site")["workspace_id"], "w1")

    def test_gone_and_agent_worktrees_are_left_out(self):
        self.trees = [self.trees[0], self.tree("a", "gone", gone=True), self.tree("b", "site/.claude/worktrees/b")]
        self.assertEqual(self.add("site")["worktrees_opened"], [])

    def test_dry_run_opens_nothing(self):
        out = self.add("--dry-run", "site")
        self.assertEqual(len(out["worktrees_opened"]), 1)
        self.assertEqual(self.made("worktree", "open"), [])

    def test_a_refused_worktree_is_reported(self):
        self.refuse = str(self.tmp / "site-login")
        self.assertEqual(self.add("site")["worktrees_failed"][0]["error"], "refused")

    def test_focus_goes_to_the_open_workspace(self):
        self.add("--focus", "site")
        self.assertEqual(self.made("workspace", "focus"), [("workspace", "focus", "w1")])

    def test_worktree_target_is_nested_with_its_agent(self):
        out = self.add("site-login")
        self.assertEqual((out["nested_under"], out["label"], out["agent_status"]), ("w1", "site : login", "ready"))
        self.assertEqual(len(self.made("worktree", "open")), 1)
        self.assertEqual(self.made("workspace", "create"), [])

    def test_worktree_target_already_shown(self):
        out = self.add("site-cart")
        self.assertEqual((out["workspace_id"], out["worktrees_opened"]), ("w2", []))

    def test_worktree_of_a_closed_repository_is_a_plain_workspace(self):
        self.trees[0].pop("open_workspace_id")
        self.workspaces = []
        self.assertEqual(self.add("site-login")["label"], "site-login")
        self.assertEqual(len(self.made("workspace", "create")), 1)

    def test_a_new_explicit_label_still_adds_a_workspace(self):
        self.assertEqual(self.add("second", "site")["label"], "second")
        self.assertEqual(len(self.made("workspace", "create")), 1)

    def test_label_of_another_folder_is_refused(self):
        self.workspaces.append({"workspace_id": "w3", "label": "notes"})
        with self.assertRaises(ha.Failure) as ctx:
            self.add("notes")
        self.assertEqual(ctx.exception.code, ha.EXIT_TAKEN)


if __name__ == "__main__":
    unittest.main()
