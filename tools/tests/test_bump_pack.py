"""Tests of shared/tools/bump.py and shared/tools/pack.py. Stdlib, no network.

Run: python3 -I -m unittest discover -s tools/tests -t tools/tests -v
"""
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "shared" / "tools"))
import bump  # noqa: E402
import pack  # noqa: E402

GIT_ENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com",
           "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}

# Hand-formatted on purpose: bump.py must change the version and nothing else.
CATALOG = """{
  "name": "test-marketplace",
  "owner": {"name": "t"},
  "metadata": {"version": "1.2.3"},
  "plugins": [
    {"name": "alpha", "source": "./plugins/alpha", "version": "0.1.0", "keywords": ["a", "b"]},
    {"name": "beta", "source": "./plugins/beta", "version": "1.0.0"},
    {"name": "remote", "source": {"source": "github", "repo": "o/r", "sha": "abc"}, "version": "9.0.0"}
  ]
}
"""


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def call(fn, *args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = fn(*args)
    return code, out.getvalue(), err.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        write(self.root / ".claude-plugin" / "marketplace.json", CATALOG)
        for name, version in (("alpha", "0.1.0"), ("beta", "1.0.0")):
            write(self.root / "plugins" / name / ".claude-plugin" / "plugin.json",
                  json.dumps({"name": name, "version": version}, indent=2) + "\n")
            write(self.root / "plugins" / name / "skills" / "s" / "SKILL.md", "---\nname: s\n---\n")
        self.git("init", "-q", "-b", "main")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "base")
        self.git("branch", "base")

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.root, env=GIT_ENV, check=True, capture_output=True)

    def bump(self, *args):
        return call(bump.main, ["--root", str(self.root), *args])

    def versions(self):
        catalog = json.loads((self.root / ".claude-plugin" / "marketplace.json").read_text())
        out = {}
        for entry in catalog["plugins"]:
            manifest = self.root / "plugins" / entry["name"] / ".claude-plugin" / "plugin.json"
            out[entry["name"]] = (entry["version"],
                                  json.loads(manifest.read_text())["version"] if manifest.exists() else None)
        return out


class BumpTest(Base):
    def test_bump_writes_both_files_and_nothing_else(self):
        before = (self.root / ".claude-plugin" / "marketplace.json").read_text()
        code, out, _ = self.bump("bump", "minor", "alpha")
        self.assertEqual(code, 0)
        self.assertEqual(self.versions()["alpha"], ("0.2.0", "0.2.0"))
        after = (self.root / ".claude-plugin" / "marketplace.json").read_text()
        self.assertEqual(after, before.replace('"version": "0.1.0"', '"version": "0.2.0"'))
        self.assertIn("claude plugin tag plugins/alpha", out)

    def test_a_plugin_named_like_its_marketplace_or_an_author(self):
        catalog = self.root / ".claude-plugin" / "marketplace.json"
        before = (CATALOG.replace('"name": "test-marketplace"', '"name": "beta",\n  "version": "3.0.0"')
                  .replace('"owner": {"name": "t"}', '"owner": {"name": "beta"}')
                  .replace('"source": "./plugins/alpha",', '"source": "./plugins/alpha", "author": {"name": "beta"},'))
        catalog.write_text(before)
        self.assertEqual(self.bump("bump", "minor", "beta")[0], 0)
        self.assertEqual(self.versions()["beta"], ("1.1.0", "1.1.0"))
        self.assertEqual(catalog.read_text(), before.replace('"version": "1.0.0"', '"version": "1.1.0"'))

    def test_external_source_is_ignored(self):
        self.assertNotIn("remote", [p.name for p in bump.load_plugins(self.root)])

    def test_changed_selects_and_is_idempotent(self):
        write(self.root / "plugins" / "beta" / "skills" / "new" / "SKILL.md", "---\nname: new\n---\n")
        self.assertEqual(self.bump("bump", "patch", "--changed", "--base-ref", "base")[0], 0)
        self.assertEqual(self.versions(), {"alpha": ("0.1.0", "0.1.0"), "beta": ("1.0.1", "1.0.1"),
                                           "remote": ("9.0.0", None)})
        # A second run sees only the version line and bumps nothing.
        code, out, _ = self.bump("bump", "patch", "--changed", "--base-ref", "base")
        self.assertEqual(code, 0)
        self.assertIn("already bumped", out)
        self.assertEqual(self.versions()["beta"], ("1.0.1", "1.0.1"))

    def test_a_plugin_new_since_the_base_ships_at_its_first_version(self):
        catalog = self.root / ".claude-plugin" / "marketplace.json"
        catalog.write_text(catalog.read_text().replace(
            '    {"name": "beta"', '    {"name": "gamma", "source": "./plugins/gamma", "version": "0.1.0"},\n    {"name": "beta"'))
        write(self.root / "plugins" / "gamma" / ".claude-plugin" / "plugin.json", '{"name": "gamma", "version": "0.1.0"}\n')
        code, out, _ = self.bump("bump", "patch", "--changed", "--base-ref", "base")
        self.assertEqual(code, 0)
        self.assertIn("skip gamma", out)
        self.assertEqual(self.versions()["gamma"], ("0.1.0", "0.1.0"))

    def test_drift_refuses_a_relative_bump_and_list_reports_it(self):
        manifest = self.root / "plugins" / "alpha" / ".claude-plugin" / "plugin.json"
        manifest.write_text(manifest.read_text().replace("0.1.0", "0.1.5"))
        code, _, err = self.bump("bump", "patch", "alpha")
        self.assertEqual(code, 1)
        self.assertIn("explicit version", err)
        self.assertEqual(self.bump("list")[0], 1)
        self.assertEqual(self.bump("bump", "0.2.0", "alpha")[0], 0)
        self.assertEqual(self.versions()["alpha"], ("0.2.0", "0.2.0"))

    def test_refusals(self):
        self.assertEqual(self.bump("bump", "2.0.0", "alpha", "beta")[0], 1)
        self.assertEqual(self.bump("bump", "patch", "nope")[0], 1)
        self.assertEqual(self.bump("bump", "1.x", "alpha")[0], 1)
        self.assertEqual(self.bump("bump", "patch")[0], 1)

    def test_dry_run_writes_nothing(self):
        code, out, _ = self.bump("bump", "major", "--all", "--dry-run")
        self.assertEqual(code, 0)
        self.assertIn("would bump beta 1.0.0 -> 2.0.0", out)
        self.assertEqual(self.versions()["beta"], ("1.0.0", "1.0.0"))


class PackTest(Base):
    def pack(self, *args):
        return call(pack.main, ["--root", str(self.root), "--no-validate", *args])

    def test_one_reproducible_zip_per_plugin(self):
        write(self.root / ".gitignore", "secret.txt\n")
        write(self.root / "plugins" / "alpha" / "secret.txt", "never packed")
        write(self.root / "plugins" / "alpha" / "skills" / "draft" / "SKILL.md", "---\nname: draft\n---\n")
        self.assertEqual(self.pack("alpha")[0], 0)
        first = (self.root / "dist" / "alpha-0.1.0.zip").read_bytes()
        with zipfile.ZipFile(self.root / "dist" / "alpha-0.1.0.zip") as archive:
            names = archive.namelist()
        self.assertIn("alpha/.claude-plugin/plugin.json", names)
        self.assertIn("alpha/skills/draft/SKILL.md", names)  # untracked, not ignored: packed
        self.assertNotIn("alpha/secret.txt", names)
        self.pack("alpha")
        self.assertEqual((self.root / "dist" / "alpha-0.1.0.zip").read_bytes(), first)

    def test_flat_and_marketplace_shapes(self):
        self.pack("beta", "--flat")
        with zipfile.ZipFile(self.root / "dist" / "beta-1.0.0.zip") as archive:
            self.assertIn(".claude-plugin/plugin.json", archive.namelist())
        write(self.root / "tools" / "x.py", "")
        self.pack("--marketplace")
        stem = f"{self.root.name}-1.2.3"
        with zipfile.ZipFile(self.root / "dist" / f"{stem}.zip") as archive:
            names = archive.namelist()
        self.assertIn(f"{self.root.name}/.claude-plugin/marketplace.json", names)
        self.assertFalse(any("/tools/" in n for n in names))

    def test_list_writes_nothing_and_unknown_plugin_refused(self):
        code, out, _ = self.pack("--list")
        self.assertEqual(code, 0)
        self.assertIn("alpha:", out)
        self.assertFalse((self.root / "dist").exists())
        self.assertEqual(self.pack("nope")[0], 1)

    def test_refuses_when_validate_fails(self):
        # bump.py imports SEMVER_RE from it; run as a script, it fails.
        write(self.root / "tools" / "validate.py",
              "import re, sys\nSEMVER_RE = re.compile(r'^\\d+\\.\\d+\\.\\d+$')\n"
              "if __name__ == '__main__':\n    sys.exit(1)\n")
        tools_pack = self.root / "tools" / "pack.py"
        tools_pack.write_bytes((REPO / "shared" / "tools" / "pack.py").read_bytes())
        (self.root / "tools" / "bump.py").write_bytes((REPO / "shared" / "tools" / "bump.py").read_bytes())
        result = subprocess.run([sys.executable, "-I", str(tools_pack), "--root", str(self.root)],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("refusing to pack", result.stderr)


class VersionLineTest(unittest.TestCase):
    def test_each_tool_carries_a_version(self):
        for name in ("validate.py", "bump.py", "pack.py", "vendor.py"):
            text = (REPO / "shared" / "tools" / name).read_text(encoding="utf-8")
            self.assertRegex(text, r'(?m)^TOOL_VERSION = "\d+\.\d+\.\d+"$', name)


if __name__ == "__main__":
    unittest.main()
