"""Tests of worktree_cleanup.py on a throwaway clone of a local bare `origin`, no network.

    python3 -m unittest discover -s plugins/repo-tools/skills/worktree-cleanup/scripts/tests -v
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import worktree_cleanup as wc  # noqa: E402

ENV = ["-c", "user.name=t", "-c", "user.email=t@example.com"]


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *ENV, *args], check=True,
                          capture_output=True, text=True).stdout.strip()


class Cleanup(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        origin = self.base / "origin.git"
        git(self.base, "init", "-q", "--bare", "-b", "main", str(origin))
        self.repo = self.base / "app"
        git(self.base, "clone", "-q", str(origin), str(self.repo))
        (self.repo / ".gitignore").write_text(".env\n__pycache__/\n")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "init")
        git(self.repo, "push", "-q", "origin", "main")
        git(self.repo, "remote", "set-head", "origin", "main")
        for patch in (mock.patch.object(wc, "process_cwds", return_value=[]),
                      mock.patch.object(wc, "merged_mr", return_value=None)):
            patch.start()
            self.addCleanup(patch.stop)

    # helpers ------------------------------------------------------------------------------
    def worktree(self, branch: str, commits: int = 1) -> Path:
        path = self.base / f"app-{branch.replace('/', '-')}"
        git(self.repo, "worktree", "add", "-q", "--no-track", "-b", branch, str(path), "origin/main")
        for n in range(commits):
            (path / f"{branch.replace('/', '-')}-{n}.txt").write_text(str(n))
            git(path, "add", ".")
            git(path, "commit", "-q", "-m", f"{branch} {n}")
        return path

    def merge(self, branch: str) -> None:
        """Merge `branch` into origin/main the way a merged MR does, and delete it on origin."""
        git(self.repo, "push", "-q", "origin", f"{branch}:refs/heads/{branch}")
        git(self.repo, "merge", "-q", "--no-ff", "-m", f"merge {branch}", branch)
        git(self.repo, "push", "-q", "origin", "main", f":refs/heads/{branch}")
        git(self.repo, "fetch", "-q", "--prune", "origin")

    def run_analysis(self, cwd: Path | None = None) -> dict[str, wc.Item]:
        _, items = wc.analyse(self.repo, cwd or self.base, use_mr=True)
        return {i.branch: i for i in items}

    # cases --------------------------------------------------------------------------------
    def test_merged_and_gone_is_deleted(self):
        path = self.worktree("feat/a")
        self.merge("feat/a")
        items = self.run_analysis()
        self.assertEqual(items["feat/a"].verdict, wc.DELETE)
        self.assertEqual(wc.apply(self.repo, list(items.values()), False), 0)
        self.assertFalse(path.exists())
        self.assertNotIn("feat/a", git(self.repo, "branch"))

    def test_still_on_origin_is_kept_with_status(self):
        self.worktree("feat/b", commits=2)
        git(self.repo, "push", "-q", "origin", "feat/b:refs/heads/feat/b")
        git(self.repo, "fetch", "-q", "origin")
        item = self.run_analysis()["feat/b"]
        self.assertEqual(item.verdict, wc.KEEP)
        self.assertIn("still on origin: 0 ahead, 0 behind", item.reasons[0])

    def test_local_only_commits_warn(self):
        self.worktree("feat/c", commits=2)
        item = self.run_analysis()["feat/c"]
        self.assertEqual(item.verdict, wc.WARN)
        self.assertIn("2 commit(s) only in this clone", item.reasons[0])

    def test_new_branch_without_commit_is_kept(self):
        self.worktree("feat/new", commits=0)
        item = self.run_analysis()["feat/new"]
        self.assertEqual(item.verdict, wc.KEEP)
        self.assertIn("new branch", item.reasons[0])

    def test_rebased_branch_is_merged_by_content(self):
        path = self.worktree("feat/r")
        git(self.repo, "cherry-pick", "feat/r")  # same change, another commit on main
        git(self.repo, "push", "-q", "origin", "main")
        git(self.repo, "fetch", "-q", "origin")
        item = self.run_analysis()["feat/r"]
        self.assertEqual(item.verdict, wc.DELETE, item.reasons)
        self.assertTrue(path.exists())

    def test_squash_merge_via_mr(self):
        self.worktree("feat/s", commits=2)
        head = git(self.repo, "rev-parse", "feat/s")
        with mock.patch.object(wc, "merged_mr", return_value={"iid": 7, "sha": head}):
            self.assertEqual(self.run_analysis()["feat/s"].verdict, wc.DELETE)

    def test_commit_after_squash_merge_warns(self):
        path = self.worktree("feat/t", commits=1)
        merged_head = git(self.repo, "rev-parse", "feat/t")
        (path / "late.txt").write_text("late")
        git(path, "add", ".")
        git(path, "commit", "-q", "-m", "late fix")
        with mock.patch.object(wc, "merged_mr", return_value={"iid": 8, "sha": merged_head}):
            item = self.run_analysis()["feat/t"]
        self.assertEqual(item.verdict, wc.WARN)
        self.assertIn("1 commit(s) made after it", item.reasons[0])
        self.assertTrue(item.details[0].endswith("late fix"))

    def test_untracked_file_warns(self):
        path = self.worktree("feat/u")
        self.merge("feat/u")
        (path / "notes.md").write_text("draft")
        item = self.run_analysis()["feat/u"]
        self.assertEqual(item.verdict, wc.WARN)
        self.assertIn("untracked", item.reasons[0])

    def test_ignored_files_need_include_ignored(self):
        path = self.worktree("feat/i")
        self.merge("feat/i")
        (path / "__pycache__").mkdir()
        (path / "__pycache__" / "x.pyc").write_text("cache")
        (path / ".env").write_text("SECRET=1")
        items = self.run_analysis()
        item = items["feat/i"]
        self.assertEqual(item.verdict, wc.WARN)
        self.assertTrue(item.ignored_only)
        self.assertIn("ignored: .env", item.details[-1])
        wc.apply(self.repo, list(items.values()), False)
        self.assertTrue(path.exists())
        wc.apply(self.repo, list(items.values()), True)
        self.assertFalse(path.exists())

    def test_cache_only_is_deleted(self):
        path = self.worktree("feat/k")
        self.merge("feat/k")
        (path / "__pycache__").mkdir()
        (path / "__pycache__" / "x.pyc").write_text("cache")
        items = self.run_analysis()
        self.assertEqual(items["feat/k"].verdict, wc.DELETE)
        self.assertEqual(wc.apply(self.repo, list(items.values()), False), 0)
        self.assertFalse(path.exists())

    def test_in_use_and_stash_warn(self):
        path = self.worktree("feat/w")
        self.merge("feat/w")
        self.assertEqual(self.run_analysis(cwd=path / "sub")["feat/w"].verdict, wc.WARN)
        with mock.patch.object(wc, "process_cwds", return_value=[path]):
            self.assertIn("running process", self.run_analysis()["feat/w"].reasons[0])
        (path / "a.txt").write_text("x")
        git(path, "stash", "-q", "-u")
        self.assertIn("stash", self.run_analysis()["feat/w"].reasons[0])

    def test_branch_without_worktree(self):
        self.worktree("feat/x")
        self.merge("feat/x")
        git(self.repo, "worktree", "remove", str(self.base / "app-feat-x"))
        items = self.run_analysis()
        self.assertIsNone(items["feat/x"].path)
        self.assertEqual(items["feat/x"].verdict, wc.DELETE)
        self.assertNotIn("main", items)

    def test_main_checkout_never_listed(self):
        self.worktree("feat/y")
        self.assertNotIn(self.repo, [i.path for i in self.run_analysis().values()])

    def test_cache_names(self):
        self.assertTrue(wc.is_cache("app/node_modules/"))
        self.assertTrue(wc.is_cache("a/b.pyc"))
        self.assertFalse(wc.is_cache(".env"))
        self.assertFalse(wc.is_cache("voix.final.wav"))


class ParseMerged(unittest.TestCase):
    def test_gitlab_answer(self):
        self.assertEqual(wc.parse_merged("gitlab", '[{"iid": 7, "sha": "abc"}, {"iid": 3}]'),
                         {"iid": 7, "sha": "abc", "ref": "MR !7"})

    def test_github_answer(self):
        self.assertEqual(wc.parse_merged("github", '[{"number": 12, "headRefOid": "def"}]'),
                         {"iid": 12, "sha": "def", "ref": "PR #12"})

    def test_nothing_merged_or_not_json(self):
        for stdout in ("[]", "", "not json", '{"message": "401"}'):
            self.assertIsNone(wc.parse_merged("gitlab", stdout), stdout)

    def test_request_name_without_ref(self):
        self.assertEqual(wc.request_name({"iid": 7, "sha": "abc"}), "MR !7")


if __name__ == "__main__":
    unittest.main()
