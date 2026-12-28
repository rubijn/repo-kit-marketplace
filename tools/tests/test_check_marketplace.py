"""Tests of shared/scripts/check_marketplace.py. Stdlib, no network, no git.

Each test lints a marketplace freshly scaffolded by the marketplace-init skill, then breaks one
thing in it.

Run: python3 -I -m unittest discover -s tools/tests -t tools/tests -v
"""
import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


check = load(REPO / "shared/scripts/check_marketplace.py", "check_marketplace")
init = load(REPO / "plugins/conventions/skills/marketplace-init/scripts/init_marketplace.py",
            "init_marketplace")

ARGS = ["--name", "demo-marketplace", "--owner-name", "Demo Owner",
        "--owner-email", "demo@example.com", "--purpose", "Tools for the demo team",
        "--repo-url", "https://gitlab.example.com/ai/demo-marketplace"]
REFERENCE = REPO / "shared/scripts/ai_config.py"


def quiet(fn, *a):
    with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
        code = fn(*a)
    return code, out.getvalue()


class Lint(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "demo-marketplace"
        self.assertEqual(quiet(init.main, [str(self.root), *ARGS])[0], 0)

    def lint(self):
        code, out = quiet(check.main, [str(self.root), "--json", "--layout", "none",
                                       "--reference", str(REFERENCE)])
        return code, json.loads(out)

    def rules(self, level=None):
        return {(f["level"], f["rule"]) if level is None else f["rule"]
                for f in self.lint()[1]["findings"] if level in (None, f["level"])}

    def manifest(self, **changes):
        path = self.root / "plugins/demo-hello/.claude-plugin/plugin.json"
        data = json.loads(path.read_text())
        data.update(changes)
        path.write_text(json.dumps(data))

    def settings(self, data):
        (self.root / "marketplace.config.json").write_text(json.dumps(data))

    def test_fresh_marketplace_conforms(self):
        code, report = self.lint()
        self.assertEqual(code, 0, report["findings"])
        self.assertEqual([f for f in report["findings"] if f["level"] == "FAIL"], [])

    def test_secret_key_in_shipped_config_fails(self):
        (self.root / "plugins/demo-hello/config.json").write_text(json.dumps({"DEMO_API_KEY": ""}))
        code, report = self.lint()
        self.assertEqual(code, 1)
        self.assertIn("CFG-01", {f["rule"] for f in report["findings"]})

    def test_modified_resolver_copy_fails(self):
        copy = self.root / "plugins/demo-hello/scripts/ai_config.py"
        copy.write_text(copy.read_text() + "\n# local edit\n")
        self.assertIn("CFG-02", self.rules("FAIL"))

    def test_resolver_copy_at_skill_level_is_compared_too(self):
        copy = self.root / "plugins/demo-hello/skills/hello/scripts/ai_config.py"
        copy.parent.mkdir(parents=True)
        copy.write_text("# ai_config 0.0.1\n")
        found = [f for f in self.lint()[1]["findings"] if f["rule"] == "CFG-02"]
        self.assertEqual([f["path"] for f in found], ["plugins/demo-hello/skills/hello/scripts/ai_config.py"])

    def test_former_resolver_name_warns_only_when_the_marketplace_names_it(self):
        copy = self.root / "plugins/demo-hello/scripts/ai_config.py"
        copy.rename(copy.with_name("old_config.py"))
        self.assertNotIn("CFG-02", self.rules("WARN"))
        self.settings({"MARKETPLACE_FORMER_RESOLVERS": ["old_config.py"]})
        found = [f for f in self.lint()[1]["findings"] if f["rule"] == "CFG-02"]
        self.assertEqual([f["path"] for f in found], ["plugins/demo-hello/scripts/old_config.py"])
        self.assertIn("replaced by ai_config.py", found[0]["message"])

    def test_sourced_dotenv_and_foreign_config_fail(self):
        skill = self.root / "plugins/demo-hello/skills/hello/SKILL.md"
        skill.write_text(skill.read_text() + "\n```bash\nset -a; source ~/.claude/skills/.env; set +a\n```\n")
        script = self.root / "plugins/demo-hello/scripts/x.py"
        script.write_text('P = "~/.config/demo/settings.json"\nOLD = "~/.config/demo/a.json"  # former path\n')
        rules = [(f["rule"], f["path"]) for f in self.lint()[1]["findings"]]
        self.assertIn(("CFG-03", "plugins/demo-hello/skills/hello/SKILL.md"), [(r, p.split(":")[0]) for r, p in rules])
        self.assertIn(("CFG-04", "plugins/demo-hello/scripts/x.py:1"), rules)
        self.assertNotIn(("CFG-04", "plugins/demo-hello/scripts/x.py:2"), rules)

    def test_config_home_without_slash_and_former_path_declared_above_pass(self):
        script = self.root / "plugins/demo-hello/scripts/x.sh"
        script.write_text(
            'HOME_AI="${AI_CONFIG_HOME:-$HOME/.config/ai}"\n'
            'printf "deprecated: move it\\n" >&2\n'
            'printf "%s" "~/.config/demo/.env"\n'
            'echo "~/.config/aim/x"\n'
            'echo "~/.config/demo/y"\n')
        rules = [(f["rule"], f["path"]) for f in self.lint()[1]["findings"] if f["rule"] == "CFG-04"]
        self.assertEqual(rules, [("CFG-04", "plugins/demo-hello/scripts/x.sh:4"),
                                 ("CFG-04", "plugins/demo-hello/scripts/x.sh:5")])

    def test_block_scalar_description_is_read_as_its_text(self):
        skill = self.root / "plugins/demo-hello/skills/hello/SKILL.md"
        text = skill.read_text()
        start = text.index("description:")
        end = text.index("\n", start)
        block = "description: >-\n  Use when the user wants a hello,\n  in a folded block.\n"
        skill.write_text(text[:start] + block + text[end + 1:])
        self.assertNotIn("SKL-02", self.rules("FAIL"))
        skill.write_text(text[:start] + block.replace("a hello", "a <hello>") + text[end + 1:])
        self.assertIn("SKL-02", self.rules("FAIL"))

    def test_version_drift_and_angle_brackets_fail(self):
        self.manifest(version="0.2.0")
        skill = self.root / "plugins/demo-hello/skills/hello/SKILL.md"
        skill.write_text(skill.read_text().replace("Use when", "Use for <topic> when", 1))
        self.assertTrue({"MKT-03", "SKL-02"} <= self.rules("FAIL"))

    def test_another_license_warns_when_one_is_expected(self):
        self.manifest(license="Apache-2.0")
        self.assertIn(("WARN", "MKT-04"), self.rules())
        self.assertEqual(self.lint()[0], 0)

    def test_any_license_passes_when_none_is_expected(self):
        self.manifest(license="Apache-2.0")
        (self.root / "marketplace.config.json").unlink()
        self.assertNotIn("MKT-04", {r for _, r in self.rules()})

    def test_missing_license_fails(self):
        self.manifest(license=None)
        catalog = self.root / ".claude-plugin/marketplace.json"
        data = json.loads(catalog.read_text())
        del data["plugins"][0]["license"]
        catalog.write_text(json.dumps(data))
        self.assertIn("MKT-04", self.rules("FAIL"))

    def test_category_checked_only_against_a_declared_list(self):
        self.assertNotIn("MKT-05", {r for _, r in self.rules()})
        self.settings({"MARKETPLACE_CATEGORIES": ["operations"]})
        self.assertIn("MKT-05", self.rules("FAIL"))

    def test_unknown_or_mistyped_setting_fails(self):
        self.settings({"MARKETPLACE_LICENCE": "MIT"})
        self.assertIn("MKT-08", self.rules("FAIL"))
        self.settings({"MARKETPLACE_CATEGORIES": "development"})
        self.assertIn("MKT-08", self.rules("FAIL"))

    def test_settings_of_the_repository_tools_are_known(self):
        self.settings({"MARKETPLACE_RESOLVER_REFERENCE": "shared/scripts/ai_config.py",
                       "MARKETPLACE_INVENTORY": True, "MARKETPLACE_VENDOR_PLUGIN": "ext",
                       "MARKETPLACE_VENDOR_DIRECTIVE_HEADING": "## Note",
                       "MARKETPLACE_VENDOR_DIRECTIVE_PREAMBLE": "Added here.",
                       "MARKETPLACE_LEAK_PATTERNS": ".leak-patterns",
                       "MARKETPLACE_LEAK_RECORDS_ALLOWED": ["docs/"]})
        self.assertNotIn("MKT-08", self.rules("FAIL"))
        self.settings({"MARKETPLACE_INVENTORY": "yes"})
        self.assertIn("MKT-08", self.rules("FAIL"))

    def lint_tools(self, tools_dir):
        code, out = quiet(check.main, [str(self.root), "--json", "--layout", "none",
                                       "--reference", str(REFERENCE), "--tools", str(tools_dir)])
        return [(f["level"], f["path"], f["message"]) for f in json.loads(out)["findings"] if f["rule"] == "TLS-01"]

    def test_tools_current_pass_and_a_modified_copy_fails(self):
        shared = REPO / "shared/tools"
        self.assertEqual(self.lint_tools(shared), [])
        bump = self.root / "tools/bump.py"
        bump.write_bytes(bump.read_bytes() + b"# edit\n")
        found = self.lint_tools(shared)
        self.assertEqual([(lvl, path) for lvl, path, _ in found], [("FAIL", "tools/bump.py")])

    def test_tools_older_release_and_local_tool_warn(self):
        import hashlib, re, shutil
        ref = self.root.parent / "ref"
        shutil.copytree(REPO / "shared/tools", ref)
        old = (ref / "bump.py").read_bytes()
        version = re.search(rb'(?m)^TOOL_VERSION = "(.+)"$', old).group(1)
        (ref / "bump.py").write_bytes(old.replace(b'TOOL_VERSION = "%s"' % version, b'TOOL_VERSION = "9.9.9"'))
        releases = json.loads((ref / "releases.json").read_text())
        releases["bump.py"][version.decode()] = hashlib.sha256(old).hexdigest()
        (ref / "releases.json").write_text(json.dumps(releases))
        (self.root / "tools/validate.py").write_text("# our own\n")
        found = sorted(self.lint_tools(ref))
        self.assertEqual([(lvl, path) for lvl, path, _ in found], [("WARN", "tools/bump.py"), ("WARN", "tools/validate.py")])
        self.assertIn("current release is 9.9.9", found[0][2])
        self.assertIn("a local tool", found[1][2])

    def test_tools_absent_validate_warns_and_no_reference_skips(self):
        (self.root / "tools/validate.py").unlink()
        self.assertEqual([lvl for lvl, _, _ in self.lint_tools(REPO / "shared/tools")], ["WARN"])
        self.assertEqual(self.lint_tools("none"), [])

    def test_github_workflow_counts_as_ci(self):
        (self.root / ".gitlab-ci.yml").unlink()
        self.assertIn("DOC-04", self.rules("FAIL"))
        wf = self.root / ".github/workflows/ci.yml"
        wf.parent.mkdir(parents=True)
        wf.write_text("jobs:\n  t:\n    steps:\n      - run: python -m unittest\n")
        self.assertNotIn("DOC-04", {r for _, r in self.rules()})

    def test_not_a_marketplace(self):
        self.assertEqual(quiet(check.main, [str(self.root.parent)])[0], 2)


if __name__ == "__main__":
    unittest.main()
