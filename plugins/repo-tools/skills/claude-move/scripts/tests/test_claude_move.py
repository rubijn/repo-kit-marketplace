"""Tests of claude_move.py on a throwaway Claude config directory. No real state is touched.

    python3 -m unittest discover -s plugins/repo-tools/skills/claude-move/scripts/tests -v

The script reads $CLAUDE_CONFIG_DIR when it starts, so each test runs it as a child process.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "claude_move.py"


def encode(path: Path) -> str:
    return re.sub(r"[^a-zA-Z0-9]", "-", str(path))


class Move(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.claude = self.base / "claude"
        self.work = self.base / "work"
        self.src = self.work / "app"
        self.sibling = self.work / "app2"
        self.dest = self.work / "moved" / "app"
        for folder in (self.src, self.sibling, self.dest.parent, self.claude / "projects"):
            folder.mkdir(parents=True)
        (self.src / "README.md").write_text("hello\n")
        self.state = self.claude / "projects" / encode(self.src)
        self.sibling_state = self.claude / "projects" / encode(self.sibling)
        self.transcript(self.state, self.src)
        self.transcript(self.sibling_state, self.sibling)
        (self.claude / ".claude.json").write_text(json.dumps({"projects": {
            str(self.src): {"hasTrustDialogAccepted": True},
            str(self.sibling): {"hasTrustDialogAccepted": True}}}))
        (self.claude / "history.jsonl").write_text(
            json.dumps({"display": "hi", "project": str(self.src)}) + "\n"
            + json.dumps({"display": "yo", "project": str(self.sibling)}) + "\n")

    @staticmethod
    def transcript(state: Path, cwd: Path) -> None:
        state.mkdir(parents=True)
        (state / "session.jsonl").write_text(
            json.dumps({"type": "user", "cwd": str(cwd)}, separators=(",", ":")) + "\n")

    def run_script(self, *args: str) -> subprocess.CompletedProcess:
        env = {**os.environ, "CLAUDE_CONFIG_DIR": str(self.claude), "HOME": str(self.base)}
        return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=self.base, env=env,
                              capture_output=True, text=True)

    def test_dry_run_changes_nothing(self):
        result = self.run_script(str(self.src), str(self.dest))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("DRY RUN", result.stdout)
        self.assertIn(encode(self.dest), result.stdout)
        self.assertTrue(self.src.is_dir())
        self.assertTrue(self.state.is_dir())
        self.assertFalse(self.dest.exists())

    def test_apply_moves_the_directory_and_its_state(self):
        result = self.run_script(str(self.src), str(self.dest), "--apply")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(self.src.exists())
        self.assertEqual((self.dest / "README.md").read_text(), "hello\n")
        new_state = self.claude / "projects" / encode(self.dest)
        self.assertFalse(self.state.exists())
        line = json.loads((new_state / "session.jsonl").read_text())
        self.assertEqual(line["cwd"], str(self.dest))
        projects = json.loads((self.claude / ".claude.json").read_text())["projects"]
        self.assertIn(str(self.dest), projects)
        self.assertNotIn(str(self.src), projects)
        history = (self.claude / "history.jsonl").read_text()
        self.assertIn(json.dumps(str(self.dest)), history)
        backups = list((self.claude / "backups").glob("claude-move-*"))
        self.assertEqual(len(backups), 1)

    def test_a_sibling_with_the_same_prefix_is_left_alone(self):
        self.run_script(str(self.src), str(self.dest), "--apply")
        self.assertTrue(self.sibling_state.is_dir())
        line = json.loads((self.sibling_state / "session.jsonl").read_text())
        self.assertEqual(line["cwd"], str(self.sibling))
        projects = json.loads((self.claude / ".claude.json").read_text())["projects"]
        self.assertIn(str(self.sibling), projects)
        self.assertIn(json.dumps(str(self.sibling)), (self.claude / "history.jsonl").read_text())

    def test_a_project_claude_does_not_know_leaves_the_config_alone(self):
        stranger = self.work / "stranger"
        stranger.mkdir()
        before = (self.claude / ".claude.json").read_text()
        result = self.run_script(str(stranger), str(self.work / "elsewhere"), "--apply")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn(".claude.json", result.stdout)
        self.assertEqual((self.claude / ".claude.json").read_text(), before)
        self.assertTrue((self.work / "elsewhere").is_dir())

    def test_destination_that_is_a_directory_means_move_into_it(self):
        result = self.run_script(str(self.src), str(self.dest.parent), "--apply")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue((self.dest / "README.md").is_file())

    def test_refusals(self):
        self.dest.mkdir()
        cases = {
            # an existing directory means "move into it": the target is then <dir>/app
            "already exists": (str(self.src), str(self.dest.parent)),
            "does not exist": (str(self.src), str(self.work / "nowhere" / "app")),
            "inside the source": (str(self.src), str(self.src / "inner")),
            "not a directory": (str(self.work / "ghost"), str(self.work / "x")),
        }
        for message, args in cases.items():
            result = self.run_script(*args, "--apply")
            self.assertNotEqual(result.returncode, 0, message)
            self.assertIn(message, result.stdout + result.stderr)
        self.assertTrue(self.src.is_dir())

    def test_a_live_session_inside_the_source_refuses(self):
        sessions = self.claude / "sessions"
        sessions.mkdir()
        (sessions / "one.json").write_text(json.dumps({"pid": os.getpid(), "cwd": str(self.src)}))
        result = self.run_script(str(self.src), str(self.dest), "--apply")
        self.assertEqual(result.returncode, 1)
        self.assertIn("refused", result.stdout)
        self.assertTrue(self.src.is_dir())

    def test_after_move_repoints_the_state_of_a_directory_already_moved(self):
        self.src.rename(self.dest)
        dry = self.run_script(str(self.src), str(self.dest), "--after-move")
        self.assertEqual(dry.returncode, 0, dry.stdout + dry.stderr)
        self.assertIn("state only", dry.stdout)
        self.assertTrue(self.state.is_dir())

        result = self.run_script(str(self.src), str(self.dest), "--after-move", "--apply")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((self.dest / "README.md").read_text(), "hello\n")
        self.assertFalse(self.src.exists())
        self.assertFalse(self.state.exists())
        new_state = self.claude / "projects" / encode(self.dest)
        self.assertEqual(json.loads((new_state / "session.jsonl").read_text())["cwd"], str(self.dest))
        projects = json.loads((self.claude / ".claude.json").read_text())["projects"]
        self.assertIn(str(self.dest), projects)
        self.assertNotIn(str(self.src), projects)
        self.assertIn(str(self.sibling), projects)
        self.assertIn(json.dumps(str(self.dest)), (self.claude / "history.jsonl").read_text())

    def test_after_move_refusals(self):
        still_there = self.run_script(str(self.src), str(self.sibling), "--after-move", "--apply")
        self.assertEqual(still_there.returncode, 1)
        self.assertIn("still exists", still_there.stderr)
        missing = self.run_script(str(self.work / "gone"), str(self.work / "nowhere"), "--after-move")
        self.assertEqual(missing.returncode, 1)
        self.assertIn("is not a directory", missing.stderr)
        self.assertTrue(self.state.is_dir())

    def test_after_move_says_when_the_old_path_is_unknown(self):
        result = self.run_script(str(self.work / "never-was"), str(self.sibling), "--after-move")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Nothing in Claude Code's state names", result.stdout)


if __name__ == "__main__":
    unittest.main()
