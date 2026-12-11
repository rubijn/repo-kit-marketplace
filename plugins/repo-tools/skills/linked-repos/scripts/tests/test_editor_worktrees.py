"""Tests of editor_worktrees.py (open-editor --worktrees), on a throwaway git repo, no editor run.

    python3 -m unittest discover -s plugins/repo-tools/skills/linked-repos/scripts/tests -v
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import editor_worktrees as ew  # noqa: E402


def git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True)


class Repo(unittest.TestCase):
    """A repo `app` with two worktrees beside it, one of them then deleted from disk."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.main = self.base / "app"
        self.main.mkdir()
        git(self.main, "init", "-q", "-b", "main")
        git(self.main, "-c", "user.name=t", "-c", "user.email=t@example.com",
            "commit", "-q", "--allow-empty", "-m", "init")
        git(self.main, "worktree", "add", "-q", "-b", "feat/a", str(self.base / "app-a"))
        git(self.main, "worktree", "add", "-q", "-b", "feat/gone", str(self.base / "app-gone"))
        subprocess.run(["rm", "-rf", str(self.base / "app-gone")], check=True)
        workspaces = mock.patch.object(ew, "WORKSPACES", self.base / "workspaces")
        workspaces.start()
        self.addCleanup(workspaces.stop)

    def test_lists_main_first_and_skips_missing(self):
        worktrees = ew.list_worktrees(self.base / "app-a")  # from a linked worktree too
        self.assertEqual([w["path"] for w in worktrees], [self.main, self.base / "app-a"])
        self.assertEqual([w["branch"] for w in worktrees], ["main", "feat/a"])

    def test_not_a_repo(self):
        plain = self.base / "plain"
        plain.mkdir()
        self.assertEqual(ew.list_worktrees(plain), [])

    def test_zed_new_and_add(self):
        worktrees = ew.list_worktrees(self.main)
        folders = [str(self.main), str(self.base / "app-a")]
        self.assertEqual(ew.command(["zed", "-n"], None, worktrees, add=False), ["zed", "-n", *folders])
        self.assertEqual(ew.command(["/usr/local/bin/zed"], None, worktrees, add=True),
                         ["/usr/local/bin/zed", "-a", *folders])

    def test_vscode_family_writes_workspace_and_keeps_settings(self):
        worktrees = ew.list_worktrees(self.main)
        target = ew.workspace_file(self.main)
        target.parent.mkdir(parents=True)
        target.write_text(json.dumps({"folders": [{"path": "/old"}], "settings": {"x": 1}}))
        for editor in ("code", "cursor"):
            argv = ew.command([editor, "-n"], None, worktrees, add=False)
            self.assertEqual(argv, [editor, str(target)])
        data = json.loads(target.read_text())
        self.assertEqual(data["settings"], {"x": 1})
        self.assertEqual(data["folders"], [{"path": str(self.main), "name": "app (main)"},
                                           {"path": str(self.base / "app-a"), "name": "app-a (feat/a)"}])

    def test_config_wins_over_preset(self):
        worktrees = ew.list_worktrees(self.main)
        config = ew.validate_config({"new": ["ed", "--win"], "add": ["ed", "--add"]}, Path("cfg"))
        self.assertEqual(ew.command(["zed"], config, worktrees, add=True)[:2], ["ed", "--add"])

    def test_unknown_editor_opens_main_only(self):
        worktrees = ew.list_worktrees(self.main)
        with mock.patch("sys.stderr"):
            self.assertEqual(ew.command(["vim"], None, worktrees, add=False), ["vim", str(self.main)])

    def test_linked_folders_get_their_own_workspace_file(self):
        """open-editor --all: same first folder as --worktrees, another .code-workspace file."""
        folders = [{"path": self.main, "branch": "main"}, {"path": self.base / "lib", "branch": "dev"}]
        argv = ew.command(["cursor"], None, folders, add=False, kind="linked")
        linked = ew.workspace_file(self.main, "linked")
        self.assertNotEqual(linked, ew.workspace_file(self.main))
        self.assertEqual(argv, ["cursor", str(linked)])
        self.assertEqual([f["name"] for f in json.loads(linked.read_text())["folders"]],
                         ["app (main)", "lib (dev)"])
        self.assertEqual(ew.command(["zed"], None, folders, add=True, kind="linked"),
                         ["zed", "-a", str(self.main), str(self.base / "lib")])

    def test_bad_config(self):
        for value in ({"new": ["ed"]}, {"new": [], "add": ["ed"]}, ["ed"], {"new": "ed", "add": "ed"}):
            with self.assertRaises(SystemExit):
                ew.validate_config(value, Path("cfg"))
        self.assertIsNone(ew.validate_config(None, Path("cfg")))


class Porcelain(unittest.TestCase):
    def test_bare_and_detached(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = (f"worktree {tmp}/bare\nbare\n\n"
                   f"worktree {tmp}\nHEAD 0123456789abcdef\ndetached\n")
            self.assertEqual(ew.parse_porcelain(out),
                             [{"path": Path(tmp), "branch": "detached 01234567"}])


if __name__ == "__main__":
    unittest.main()
