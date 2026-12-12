"""Tests of init_marketplace.py. Stdlib, no network, no git.

A scaffolded marketplace must pass the check shipped beside the script, with the copies it
received.
"""
import contextlib
import importlib.util
import io
import json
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


if __name__ == "__main__":
    unittest.main()
