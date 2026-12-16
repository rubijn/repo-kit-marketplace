"""Tests of shared/tools/vendor.py. Stdlib only, no network: upstreams are throwaway local
repositories reached through file:// URLs.

Run: python3 -I -m unittest discover -s tools/tests -t tools/tests -v
"""
from __future__ import annotations

import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "shared" / "tools"))
import validate  # noqa: E402
import vendor  # noqa: E402

IDENTITY = ["-c", "user.name=t", "-c", "user.email=t@example.com"]


def run(args: list[str], cwd: Path) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def commit(repo: Path, files: dict[str, str], msg: str) -> str:
    for rel, text in files.items():
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    run(["add", "-A"], repo)
    run([*IDENTITY, "commit", "-q", "-m", msg], repo)
    return run(["rev-parse", "HEAD"], repo)


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def call(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = vendor.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class UpstreamStateTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.up = self.tmp / "up"
        self.up.mkdir()
        run(["init", "-q", "-b", "main"], self.up)
        self.pin = commit(self.up, {"skills/a/SKILL.md": "a1", "skills/b/SKILL.md": "b1"}, "init")
        self.url = self.up.as_uri()
        self.work = self.tmp / "work"
        self.work.mkdir()
        self.cache: dict[str, Path] = {}

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def state(self, **entry) -> dict:
        base = {"url": self.url, "ref": "main", "path": "skills/a", "sha": self.pin}
        return vendor.upstream_state("a", {**base, **entry}, self.cache, self.work)

    def test_current_when_head_is_the_pin(self) -> None:
        self.assertEqual(self.state()["status"], "current")

    def test_moved_when_only_another_path_changed(self) -> None:
        commit(self.up, {"skills/b/SKILL.md": "b2"}, "touch b")
        self.assertEqual(self.state()["status"], "moved")

    def test_outdated_lists_commits_and_files(self) -> None:
        commit(self.up, {"skills/a/SKILL.md": "a2"}, "touch a")
        result = self.state()
        self.assertEqual(result["status"], "outdated")
        self.assertEqual(result["files"], ["skills/a/SKILL.md"])
        self.assertEqual(len(result["commits"]), 1)
        self.assertTrue(result["commits"][0].endswith("touch a"))

    def test_excluded_files_do_not_count(self) -> None:
        commit(self.up, {"skills/a/.github/ci.yml": "x", "skills/a/demo/x": "y"}, "noise")
        self.assertEqual(self.state(exclude=["demo"])["status"], "moved")

    def test_sha_ref_is_pinned_and_still_reports_upstream(self) -> None:
        commit(self.up, {"skills/a/SKILL.md": "a2"}, "touch a")
        result = self.state(ref=self.pin)
        self.assertEqual(result["status"], "pinned")
        self.assertEqual(result["files"], ["skills/a/SKILL.md"])

    def test_unknown_pin_is_an_error(self) -> None:
        self.assertEqual(self.state(sha="0" * 40)["status"], "error")

    def test_unreachable_upstream_is_an_error(self) -> None:
        self.assertEqual(self.state(url=(self.tmp / "nope").as_uri())["status"], "error")


UPSTREAM_SKILL = """---
name: upstream-name
description: Use when the user asks: say hello
tools: Read, Bash
---

Say hello.
"""

SETTINGS = {
    "MARKETPLACE_VENDOR_PLUGIN": "ext",
    "MARKETPLACE_VENDOR_DIRECTIVE_HEADING": "## House directive",
    "MARKETPLACE_VENDOR_DIRECTIVE_PREAMBLE": "Added by the house when vendoring.",
}


class SyncTest(unittest.TestCase):
    """add, sync, check and bump on a marketplace whose vendored plugin is `ext`."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp = Path(self._tmp.name)
        self.up = tmp / "up"
        self.up.mkdir()
        run(["init", "-q", "-b", "main"], self.up)
        commit(self.up, {"skills/hello/SKILL.md": UPSTREAM_SKILL, "skills/hello/helper.py": "print(1)\n",
                         "LICENSE": "MIT License\n"}, "init")
        self.root = tmp / "market"
        write(self.root / ".claude-plugin" / "marketplace.json", json.dumps({
            "name": "m", "owner": {"name": "t"},
            "plugins": [{"name": "ext", "source": "./plugins/ext", "version": "0.1.0", "license": "MIT",
                         "description": "Third-party skills, vendored at pinned commits and reviewed."}],
        }, indent=2) + "\n")
        write(self.root / "plugins" / "ext" / ".claude-plugin" / "plugin.json",
              json.dumps({"name": "ext", "version": "0.1.0"}, indent=2) + "\n")
        write(self.root / "plugins" / "ext" / "README.md", "# ext\n")
        write(self.root / "marketplace.config.json", json.dumps(SETTINGS))

    def skill_md(self) -> str:
        return (self.root / "plugins" / "ext" / "skills" / "hello" / "SKILL.md").read_text()

    def add_and_sync(self, *sync_args: str) -> tuple[int, str, str]:
        code, _, err = call("--root", str(self.root), "add", self.up.as_uri(), "--as", "hello",
                            "--path", "skills/hello", "--license", "MIT")
        self.assertEqual(code, 0, err)
        return call("--root", str(self.root), "sync", "hello", *sync_args)

    def test_refuses_without_a_vendored_plugin(self) -> None:
        write(self.root / "marketplace.config.json", "{}")
        code, _, err = call("--root", str(self.root), "list")
        self.assertEqual(code, 1)
        self.assertIn("MARKETPLACE_VENDOR_PLUGIN", err)

    def test_refuses_a_misspelled_setting(self) -> None:
        write(self.root / "marketplace.config.json", json.dumps({**SETTINGS, "MARKETPLACE_VENDOR_PLUGN": "x"}))
        self.assertEqual(call("--root", str(self.root), "list")[0], 1)

    def test_sync_normalizes_pins_licenses_and_bumps(self) -> None:
        code, out, err = self.add_and_sync("--bump", "minor")
        self.assertEqual(code, 0, out + err)
        text = self.skill_md()
        self.assertIn("name: hello\n", text)
        self.assertIn("description: 'Use when the user asks: say hello'", text)
        self.assertIn("allowed-tools: Read, Bash", text)
        self.assertIn("disable-model-invocation: true", text)
        self.assertIn("  vendored-sha: ", text)
        self.assertTrue((self.root / "plugins" / "ext" / "skills" / "hello" / "helper.py").is_file())
        self.assertTrue((self.root / "plugins" / "ext" / "licenses" / "hello.LICENSE").is_file())
        self.assertIn("# Vendored content — `ext`", (self.root / "plugins" / "ext" / "VENDOR.md").read_text())
        self.assertIn('"version": "0.2.0"', (self.root / "plugins" / "ext" / ".claude-plugin" / "plugin.json").read_text())
        self.assertIn("grants unscoped bash", out)
        self.assertEqual(call("--root", str(self.root), "check")[0], 0)
        report = validate.run(self.root, use_git=False)
        self.assertEqual([f.code for f in report.errors], [])

    def test_slash_only_false_removes_the_upstream_flag(self) -> None:
        entry = {"url": "https://git.example.com/x.git", "path": "skills/hello", "slash_only": False}
        text = ("---\nname: hello\ndescription: Say hello.\ndisable-model-invocation: true\n"
                "allowed-tools: Read\n---\n\nBody.\n")
        out, notes = vendor.normalize(text, "hello", entry, "a" * 40, "skill", [])
        self.assertNotIn("disable-model-invocation", out)
        self.assertIn("allowed-tools: Read\n", out)
        self.assertTrue(any("removed upstream" in note for note in notes))
        kept, _ = vendor.normalize(text, "hello", {**entry, "slash_only": True}, "a" * 40, "skill", [])
        self.assertIn("disable-model-invocation: true", kept)

    def test_unbumped_content_change_is_refused(self) -> None:
        code, out, _ = self.add_and_sync()
        self.assertEqual(code, 1)
        self.assertIn("ext is still 0.1.0", out)

    def test_directive_uses_the_configured_heading_and_passes_validate(self) -> None:
        self.add_and_sync("--bump", "patch")
        sources = self.root / "tools" / "vendor" / "sources.json"
        data = json.loads(sources.read_text())
        data["targets"]["hello"]["directive"] = ["Write reports under reports/."]
        sources.write_text(json.dumps(data, indent=2))
        # Edited without a re-sync: the vendored check sees the stale section.
        self.assertIn("E-VENDOR-DIRECTIVE-STALE", [f.code for f in validate.run(self.root, use_git=False).errors])
        code, out, err = call("--root", str(self.root), "sync", "hello", "--bump", "patch")
        self.assertEqual(code, 0, out + err)
        self.assertTrue(self.skill_md().rstrip("\n").endswith(
            "## House directive\n\nAdded by the house when vendoring.\n\nWrite reports under reports/."))
        self.assertIn("`## House directive`", (self.root / "plugins" / "ext" / "VENDOR.md").read_text())
        self.assertEqual([f.code for f in validate.run(self.root, use_git=False).errors], [])

    def test_local_edit_is_refused_then_discarded_with_force(self) -> None:
        self.add_and_sync("--bump", "patch")
        helper = self.root / "plugins" / "ext" / "skills" / "hello" / "helper.py"
        helper.write_text("print(2)\n")
        self.assertEqual(call("--root", str(self.root), "check")[0], 1)
        code, out, _ = call("--root", str(self.root), "sync", "hello")
        self.assertEqual(code, 1)
        self.assertIn("local edits detected", out)
        code, out, err = call("--root", str(self.root), "sync", "hello", "--force")
        self.assertEqual(code, 0, out + err)
        self.assertEqual(helper.read_text(), "print(1)\n")

    def test_bundled_hooks_are_refused_without_the_flag(self) -> None:
        commit(self.up, {"skills/hello/hooks/hooks.json": "{}"}, "hooks")
        code, out, _ = self.add_and_sync("--bump", "patch")
        self.assertEqual(code, 1)
        self.assertIn("REFUSED", out)
        self.assertIn('"allow_hooks": true', out)

    def test_missing_license_is_refused(self) -> None:
        run(["rm", "-q", "LICENSE"], self.up)
        run([*IDENTITY, "commit", "-q", "-m", "no license"], self.up)
        code, out, _ = self.add_and_sync("--bump", "patch")
        self.assertEqual(code, 1)
        self.assertIn("no 'LICENSE' found", out)


if __name__ == "__main__":
    unittest.main()
