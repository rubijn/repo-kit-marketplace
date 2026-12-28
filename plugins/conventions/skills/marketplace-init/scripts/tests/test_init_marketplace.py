"""Tests of init_marketplace.py. Stdlib, no network, no git.

A scaffolded marketplace must pass the check shipped beside the script, with the copies it
received.
"""
import contextlib
import importlib.util
import io
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]


def load(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


init = load("init_marketplace")
check = load("check_marketplace")

ARGS = ["--name", "demo-marketplace", "--owner-name", "Demo Owner",
        "--owner-email", "demo@example.com", "--purpose", "Tools for the demo team"]
GITLAB = ["--repo-url", "https://gitlab.example.com/ai/demo-marketplace"]
GITHUB = ["--repo-url", "https://github.com/demo/demo-marketplace"]


def quiet(fn, *a):
    with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
        code = fn(*a)
    return code, out.getvalue()


class Scaffold(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "demo-marketplace"

    def init(self, *extra):
        return quiet(init.main, [str(self.root), *ARGS, *extra])

    def lint(self):
        code, out = quiet(check.main, [str(self.root), "--json", "--layout", "none"])
        return code, json.loads(out)

    def test_gitlab_marketplace_conforms_with_its_own_copies(self):
        self.assertEqual(self.init(*GITLAB)[0], 0)
        code, report = self.lint()
        self.assertEqual(code, 0, report["findings"])
        self.assertTrue((self.root / ".gitlab-ci.yml").is_file())
        self.assertFalse((self.root / ".github").exists())
        for copied in ("tools/check_marketplace.py", "tools/check_layout.py",
                       "plugins/demo-hello/scripts/ai_config.py"):
            self.assertEqual((self.root / copied).read_bytes(),
                             (SCRIPTS / Path(copied).name).read_bytes(), copied)

    def test_github_url_writes_a_workflow(self):
        self.assertEqual(self.init(*GITHUB)[0], 0)
        self.assertTrue((self.root / ".github/workflows/validate.yml").is_file())
        self.assertFalse((self.root / ".gitlab-ci.yml").exists())
        self.assertEqual(self.lint()[0], 0)

    def test_forge_option_overrides_the_url(self):
        self.assertEqual(self.init(*GITLAB, "--forge", "github")[0], 0)
        self.assertTrue((self.root / ".github/workflows/validate.yml").is_file())

    def test_license_and_categories_reach_the_settings_and_the_manifests(self):
        self.assertEqual(self.init(*GITLAB, "--license", "LicenseRef-Demo-Internal",
                                   "--categories", "operations,quality", "--category", "quality")[0], 0)
        settings = json.loads((self.root / "marketplace.config.json").read_text())
        self.assertEqual(settings, {"MARKETPLACE_LICENSE": "LicenseRef-Demo-Internal",
                                    "MARKETPLACE_CATEGORIES": ["operations", "quality"]})
        manifest = json.loads((self.root / "plugins/demo-hello/.claude-plugin/plugin.json").read_text())
        catalog = json.loads((self.root / ".claude-plugin/marketplace.json").read_text())
        self.assertEqual(manifest["license"], "LicenseRef-Demo-Internal")
        self.assertEqual(catalog["plugins"][0]["category"], "quality")
        code, report = self.lint()
        self.assertEqual(code, 0, report["findings"])
        self.assertNotIn("MKT-04", {f["rule"] for f in report["findings"]})

    def test_default_license_is_mit_and_no_category_list(self):
        self.assertEqual(self.init(*GITLAB)[0], 0)
        settings = json.loads((self.root / "marketplace.config.json").read_text())
        self.assertEqual(settings, {"MARKETPLACE_LICENSE": "MIT", "MARKETPLACE_CATEGORIES": None})

    def test_refuses_non_empty_folder(self):
        self.assertEqual(self.init(*GITLAB)[0], 0)
        self.assertEqual(self.init(*GITLAB)[0], 1)

    def test_dry_run_lists_paths_and_writes_nothing(self):
        code, out = self.init(*GITLAB, "--dry-run")
        self.assertEqual(code, 0)
        lines = out.splitlines()
        self.assertTrue(all(l.startswith(f"would write {self.root}/") for l in lines), lines)
        self.assertIn(f"would write {self.root}/.ai/prompts/0001-marketplace-init.prompt.md", lines)
        self.assertIn(f"would write {self.root}/marketplace.config.json", lines)
        self.assertFalse(self.root.exists())

    def test_bad_values_refused(self):
        bad = [str(self.root), "--name", "Bad Name", "--owner-name", "A", "--owner-email", "nope",
               "--purpose", "has <tag>", "--repo-url", "git@x:y", "--license", "not a license"]
        self.assertEqual(quiet(init.main, bad)[0], 1)
        self.assertFalse(self.root.exists())

    def test_category_outside_the_list_refused(self):
        self.assertEqual(self.init(*GITLAB, "--categories", "operations")[0], 1)
        self.assertFalse(self.root.exists())


TOOLS = SCRIPTS.parent / "references" / "tools"


class Tools(unittest.TestCase):
    """The generic repository tools: written by the scaffold, refreshed by --update-tools."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.root = self.tmp / "demo-marketplace"

    def init(self, *extra):
        return quiet(init.main, [str(self.root), *ARGS, *GITLAB, *extra])

    def update(self, *extra):
        return quiet(init.main, ["--update-tools", str(self.root), *extra])

    def tools(self):
        return sorted(p.name for p in (self.root / "tools").glob("*.py")
                      if p.name not in ("check_marketplace.py", "check_layout.py"))

    def test_scaffold_writes_validate_and_bump(self):
        self.assertEqual(self.init()[0], 0)
        self.assertEqual(self.tools(), ["bump.py", "validate.py"])
        for tool in self.tools():
            self.assertEqual((self.root / "tools" / tool).read_bytes(), (TOOLS / tool).read_bytes())

    def test_with_adds_a_tool_and_what_it_imports(self):
        self.assertEqual(self.init("--with", "pack,vendor")[0], 0)
        self.assertEqual(self.tools(), ["bump.py", "pack.py", "validate.py", "vendor.py"])
        self.assertEqual(self.init("--with", "nope")[0], 1)

    def test_a_new_marketplace_passes_its_own_validate(self):
        self.assertEqual(self.init()[0], 0)
        run = subprocess.run([sys.executable, "-I", str(self.root / "tools" / "validate.py"),
                              "--root", str(self.root), "--no-git"], capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stdout)
        self.assertIn("OK — 0 errors", run.stdout)

    def test_the_lint_of_this_skill_finds_current_tools(self):
        self.assertEqual(self.init()[0], 0)
        code, out = quiet(check.main, [str(self.root), "--json", "--layout", "none", "--tools", str(TOOLS)])
        self.assertNotIn("TLS-01", {f["rule"] for f in json.loads(out)["findings"]})

    def fake_release(self, tool):
        """A reference folder where the current tool is 9.9.9 and the shipped one an older release."""
        ref = self.tmp / "ref"
        shutil.copytree(TOOLS, ref)
        old = (TOOLS / tool).read_bytes()
        version = re.search(rb'(?m)^TOOL_VERSION = "(.+)"$', old).group(1)
        (ref / tool).write_bytes(old.replace(b'TOOL_VERSION = "%s"' % version, b'TOOL_VERSION = "9.9.9"'))
        releases = json.loads((ref / "releases.json").read_text())
        releases[tool][version.decode()] = hashlib.sha256(old).hexdigest()
        (ref / "releases.json").write_text(json.dumps(releases))
        self.addCleanup(setattr, init, "TOOLS_DIR", init.TOOLS_DIR)
        init.TOOLS_DIR = ref
        return ref

    def test_update_refreshes_an_unmodified_older_release(self):
        self.assertEqual(self.init()[0], 0)
        ref = self.fake_release("bump.py")
        code, out = self.update()
        self.assertEqual(code, 0)
        self.assertIn("updated  tools/bump.py -> 9.9.9", out)
        self.assertIn("current  tools/validate.py", out)
        self.assertEqual((self.root / "tools/bump.py").read_bytes(), (ref / "bump.py").read_bytes())

    def test_update_keeps_a_modified_copy(self):
        self.assertEqual(self.init()[0], 0)
        self.fake_release("bump.py")
        target = self.root / "tools/bump.py"
        target.write_bytes(target.read_bytes() + b"# local edit\n")
        before = target.read_bytes()
        code, out = self.update()
        self.assertEqual(code, 0)
        self.assertIn("KEPT     tools/bump.py: modified copy", out)
        self.assertEqual(target.read_bytes(), before)

    def test_update_replaces_a_local_tool_only_when_asked(self):
        self.assertEqual(self.init()[0], 0)
        target = self.root / "tools/validate.py"
        target.write_text("# a repository's own validator\n")
        self.assertIn("KEPT     tools/validate.py: a local tool", self.update()[1])
        self.assertEqual(target.read_text(), "# a repository's own validator\n")
        self.assertIn("replaced tools/validate.py", self.update("--replace-local", "validate")[1])
        self.assertEqual(target.read_bytes(), (TOOLS / "validate.py").read_bytes())

    def test_update_adds_with_dry_run_and_refusals(self):
        self.assertEqual(self.init()[0], 0)
        code, out = self.update("--with", "vendor", "--dry-run")
        self.assertIn("would be added    tools/vendor.py", out)
        self.assertFalse((self.root / "tools/vendor.py").exists())
        self.assertEqual(self.update("--with", "vendor")[0], 0)
        self.assertTrue((self.root / "tools/vendor.py").is_file())
        self.assertEqual(quiet(init.main, ["--update-tools", str(self.tmp / "nowhere")])[0], 1)
        self.assertEqual(self.update("--with", "nope")[0], 1)

if __name__ == "__main__":
    unittest.main()
