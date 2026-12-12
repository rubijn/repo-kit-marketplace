"""Tests of shared/tools/validate.py, the generic house checks of a marketplace. Stdlib, no network.

Run: python3 -I -m unittest discover -s tools/tests -t tools/tests -v
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "shared" / "tools"))
import validate  # noqa: E402

GIT_ENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com",
           "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}


def write(path: Path, data) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data if isinstance(data, str) else json.dumps(data, indent=2), encoding="utf-8")
    return path


def sha(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


MAIL = "bob" + "@" + "corp.test"  # built from pieces so the leak gate of this repository passes
SKILL = "---\nname: {name}\ndescription: Use when the user asks to say hello to the marketplace.\n---\n\nBody.\n"
DESCRIPTION = "A plugin that says hello, to prove an install works end to end."


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.plugins = []
        self.add_plugin("hello")

    def add_plugin(self, name, **entry):
        base = {"name": name, "source": f"./plugins/{name}", "description": DESCRIPTION,
                "version": "0.1.0", "license": "MIT", "category": "development"}
        base.update(entry)
        self.plugins.append(base)
        write(self.root / "plugins" / name / ".claude-plugin" / "plugin.json",
              {"name": name, "version": base["version"], "license": base.get("license") or "MIT"})
        write(self.root / "plugins" / name / "README.md", f"# {name}\n")
        write(self.root / "plugins" / name / "skills" / f"{name}-skill" / "SKILL.md", SKILL.format(name=f"{name}-skill"))
        self.save_catalog()

    def save_catalog(self, **extra):
        write(self.root / ".claude-plugin" / "marketplace.json",
              {"name": "test-marketplace", "owner": {"name": "t"}, "plugins": self.plugins, **extra})

    def settings(self, **keys):
        write(self.root / "marketplace.config.json", keys)

    def run_checks(self, use_git=False):
        return validate.run(self.root, use_git=use_git)

    def codes(self, report, kind="errors"):
        return sorted(f.code for f in getattr(report, kind))


class CatalogTest(Base):
    def test_clean_marketplace_passes(self):
        report = self.run_checks()
        self.assertEqual(self.codes(report), [])
        self.assertEqual(self.codes(report, "warnings"), ["W-SLUG-CHECK-SKIPPED"])

    def test_version_mismatch_and_bad_semver(self):
        self.plugins[0]["version"] = "0.2.0"
        self.save_catalog()
        self.add_plugin("other", version="1.0")
        self.assertIn("E-VERSION-MISMATCH", self.codes(self.run_checks()))
        self.assertIn("E-SEMVER", self.codes(self.run_checks()))

    def test_unlisted_plugin_and_missing_readme(self):
        write(self.root / "plugins" / "orphan" / ".claude-plugin" / "plugin.json", {"name": "orphan"})
        (self.root / "plugins" / "hello" / "README.md").unlink()
        self.assertEqual(self.codes(self.run_checks()), ["E-PLUGIN-README", "E-PLUGIN-UNLISTED"])

    def test_unpinned_external_source(self):
        self.plugins.append({"name": "ext", "source": {"source": "github", "repo": "o/r"},
                             "description": DESCRIPTION, "version": "1.0.0", "license": "Apache-2.0"})
        self.save_catalog()
        self.assertEqual(self.codes(self.run_checks()), ["E-SOURCE-UNPINNED"])

    def test_wrong_side_and_commands_dir(self):
        self.plugins[0]["agents"] = "./agents"
        self.save_catalog()
        (self.root / "plugins" / "hello" / "commands").mkdir()
        self.assertEqual(self.codes(self.run_checks()), ["E-COMMANDS-DIR", "E-WRONG-SIDE"])


class SettingsTest(Base):
    def test_no_settings_file_means_no_category_rule(self):
        self.plugins[0]["category"] = "anything"
        self.save_catalog()
        self.assertEqual(self.codes(self.run_checks()), [])

    def test_closed_category_list(self):
        self.settings(MARKETPLACE_CATEGORIES=["data"])
        self.assertEqual(self.codes(self.run_checks()), ["E-CATEGORY"])
        del self.plugins[0]["category"]
        self.save_catalog()
        self.assertEqual(self.codes(self.run_checks()), ["E-CATEGORY-MISSING"])

    def test_license_differs_from_house_license_is_a_warning(self):
        self.settings(MARKETPLACE_LICENSE="LicenseRef-Internal")
        report = self.run_checks()
        self.assertEqual(self.codes(report), [])
        self.assertEqual(self.codes(report, "warnings").count("W-LICENSE"), 2)  # catalog and plugin.json

    def test_missing_license_is_an_error(self):
        self.plugins[0]["license"] = ""
        self.save_catalog()
        self.assertEqual(self.codes(self.run_checks()), ["E-LICENSE"])

    def test_unknown_key_and_wrong_type(self):
        self.settings(MARKETPLACE_LICENCE="MIT", MARKETPLACE_INVENTORY="yes", MARKETPLACE_CATEGORIES=None)
        self.assertEqual(self.codes(self.run_checks()), ["E-SETTINGS-KEY", "E-SETTINGS-TYPE"])

    def test_unparseable_settings(self):
        write(self.root / "marketplace.config.json", "{nope")
        self.assertEqual(self.codes(self.run_checks()), ["E-SETTINGS"])


class SkillTest(Base):
    def skill(self, text):
        write(self.root / "plugins" / "hello" / "skills" / "hello-skill" / "SKILL.md", text)

    def test_name_must_match_directory(self):
        self.skill(SKILL.format(name="other"))
        self.assertEqual(self.codes(self.run_checks()), ["E-SKILL-NAME-DIR"])

    def test_angle_brackets_tools_key_model_effort(self):
        self.skill("---\nname: hello-skill\ndescription: Use for <topic>.\ntools: Read\n"
                   "model: sonnnet\neffort: huge\n---\n")
        self.assertEqual(self.codes(self.run_checks()),
                         ["E-SKILL-DESC-ANGLE", "E-SKILL-EFFORT", "E-SKILL-MODEL", "E-SKILL-TOOLS-KEY"])

    def test_yaml_breaking_description(self):
        self.skill("---\nname: hello-skill\ndescription: Trigger on: hello\n---\n")
        self.assertEqual(self.codes(self.run_checks()), ["E-SKILL-YAML"])

    def test_pinned_model_on_auto_invocable_skill_warns(self):
        self.skill("---\nname: hello-skill\ndescription: Use when asked.\nmodel: opus\n---\n")
        self.assertIn("W-SKILL-MODEL-AUTO", self.codes(self.run_checks(), "warnings"))

    def test_agent_with_allowed_tools(self):
        write(self.root / "plugins" / "hello" / "agents" / "helper.md",
              "---\nname: helper\ndescription: Helps.\nallowed-tools: Read\n---\n")
        self.assertEqual(self.codes(self.run_checks()), ["E-AGENT-TOOLS-KEY"])


class VendorTest(Base):
    def setUp(self):
        super().setUp()
        self.add_plugin("ext")
        skill = self.root / "plugins" / "ext" / "skills" / "ext-skill"
        self.skill_md = skill / "SKILL.md"
        write(self.root / "plugins" / "ext" / "licenses" / "ext-skill.LICENSE", "MIT")
        self.entry = {"url": "https://example.com/r.git", "path": "skills/ext-skill", "sha": "a" * 40,
                      "license": "MIT"}

    def lock(self):
        self.entry["hashes"] = {"SKILL.md": sha(self.skill_md)}
        write(self.root / "tools" / "vendor" / "sources.json", {"targets": {"ext-skill": self.entry}})

    def test_off_without_setting(self):
        write(self.skill_md, self.skill_md.read_text() + "edited\n")
        self.assertEqual(self.codes(self.run_checks()), [])

    def test_modified_file_and_undeclared_skill(self):
        self.settings(MARKETPLACE_VENDOR_PLUGIN="ext")
        self.lock()
        write(self.skill_md, self.skill_md.read_text() + "local edit\n")
        write(self.root / "plugins" / "ext" / "skills" / "stray" / "SKILL.md", SKILL.format(name="stray"))
        self.assertEqual(self.codes(self.run_checks()), ["E-VENDOR-MODIFIED", "E-VENDOR-UNDECLARED"])

    def test_directive_uses_the_configured_heading(self):
        self.settings(MARKETPLACE_VENDOR_PLUGIN="ext", MARKETPLACE_VENDOR_DIRECTIVE_HEADING="## House note",
                      MARKETPLACE_VENDOR_DIRECTIVE_PREAMBLE="Added here.")
        self.entry["directive"] = ["Save reports under reports/."]
        section = "\n".join(["## House note", "", "Added here.", "", "Save reports under reports/."])
        write(self.skill_md, self.skill_md.read_text().rstrip("\n") + "\n\n" + section + "\n")
        self.lock()
        self.assertEqual(self.codes(self.run_checks()), [])
        self.entry["directive"] = ["Changed without a re-sync."]
        self.lock()
        self.assertEqual(self.codes(self.run_checks()), ["E-VENDOR-DIRECTIVE-STALE"])

    def test_vendored_plugin_is_exempt_from_config_rules(self):
        self.settings(MARKETPLACE_VENDOR_PLUGIN="ext")
        write(self.root / "plugins" / "ext" / "skills" / "ext-skill" / "scripts" / "run.sh", "source .env\n")
        self.lock()
        self.entry["hashes"]["scripts/run.sh"] = sha(self.root / "plugins/ext/skills/ext-skill/scripts/run.sh")
        write(self.root / "tools" / "vendor" / "sources.json", {"targets": {"ext-skill": self.entry}})
        self.assertEqual(self.codes(self.run_checks()), [])


class ConfigTest(Base):
    def copy(self, rel, text):
        return write(self.root / rel, text)

    def test_copies_compared_with_each_other(self):
        self.copy("plugins/hello/scripts/ai_config.py", "# v1\n")
        self.copy("plugins/hello/skills/hello-skill/scripts/ai_config.py", "# v2\n")
        self.assertEqual(self.codes(self.run_checks()), ["E-CONFIG-COPY"])

    def test_copies_compared_with_the_reference(self):
        self.settings(MARKETPLACE_RESOLVER_REFERENCE="shared/scripts/ai_config.py")
        self.copy("shared/scripts/ai_config.py", "# v2\n")
        self.copy("plugins/hello/scripts/ai_config.py", "# v2\n")
        self.assertEqual(self.codes(self.run_checks()), [])
        self.copy("plugins/hello/scripts/ai_config.py", "# v1\n")
        self.assertEqual(self.codes(self.run_checks()), ["E-CONFIG-COPY"])

    def test_former_resolver_secret_key_and_sourced_dotenv(self):
        self.settings(MARKETPLACE_FORMER_RESOLVERS=["old_config.py"])
        self.copy("plugins/hello/scripts/old_config.py", "# old\n")
        write(self.root / "plugins" / "hello" / "config.json", {"HELLO_TOKEN": "x", "lower": 1})
        self.copy("plugins/hello/scripts/run.sh", "set -a; source ~/.env\n")
        self.assertEqual(self.codes(self.run_checks()),
                         ["E-CONFIG-FORMER", "E-CONFIG-KEY", "E-CONFIG-SECRET", "E-CONFIG-SHELL-SECRET"])


class InventoryTest(Base):
    def test_inventory_lists_exactly_the_skills(self):
        self.settings(MARKETPLACE_INVENTORY=True)
        write(self.root / "README.md", "| Skill |\n| --- |\n| `/hello:gone` |\n")
        self.assertEqual(self.codes(self.run_checks()), ["E-INVENTORY-EXTRA", "E-INVENTORY-MISSING"])
        write(self.root / "README.md", "| Skill |\n| --- |\n| `/hello:hello-skill` |\n")
        self.assertEqual(self.codes(self.run_checks()), [])


class GitBase(Base):
    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.root, env=GIT_ENV, check=True, capture_output=True)

    def commit(self, message="c"):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)


class LeakTest(GitBase):
    def setUp(self):
        super().setUp()
        self.git("init", "-q")

    def test_off_without_setting(self):
        write(self.root / "notes.md", f"mail {MAIL}\n")
        self.assertEqual(self.codes(self.run_checks()), [])

    def test_generic_and_private_patterns(self):
        self.settings(MARKETPLACE_LEAK_PATTERNS=".leak-patterns")
        write(self.root / ".leak-patterns", "# names\nacme-internal\n")
        write(self.root / ".gitignore", ".leak-patterns\n")
        home = "/" + "Users/bob/x"
        write(self.root / "notes.md", f"mail {MAIL}\npath {home}\nsee ACME-Internal\nci git@github.com\n")
        report = self.run_checks()
        self.assertEqual([f.where for f in report.errors], ["notes.md:1", "notes.md:2", "notes.md:3"])

    def test_missing_pattern_file_warns(self):
        self.settings(MARKETPLACE_LEAK_PATTERNS=".leak-patterns")
        self.assertIn("W-LEAK-PATTERNS", self.codes(self.run_checks(), "warnings"))

    def test_decision_records_allowed_only_under_listed_prefixes(self):
        self.settings(MARKETPLACE_LEAK_PATTERNS=".leak-patterns", MARKETPLACE_LEAK_RECORDS_ALLOWED=["docs/"])
        record = "docs/" + "adr/0001-x.md"
        write(self.root / "docs" / "index.md", f"see {record}\n")
        write(self.root / "plugins" / "hello" / "notes.md", f"see {record}\n")
        report = self.run_checks()
        self.assertEqual([f.where for f in report.errors], ["plugins/hello/notes.md:1"])


class SlugTest(GitBase):
    def setUp(self):
        super().setUp()
        self.add_plugin("gone")
        self.git("init", "-q", "-b", "main")
        self.commit()
        self.git("branch", "base")

    def drop_gone(self):
        self.plugins = [p for p in self.plugins if p["name"] != "gone"]
        self.save_catalog()
        shutil.rmtree(self.root / "plugins" / "gone")

    def test_removed_slug_without_renames(self):
        self.drop_gone()
        report = validate.run(self.root, base_ref="base")
        self.assertEqual(self.codes(report), ["E-SLUG-REMOVED"])

    def test_removed_slug_with_renames(self):
        self.drop_gone()
        self.save_catalog(renames={"gone": "hello"})
        self.assertEqual(self.codes(validate.run(self.root, base_ref="base")), [])
        self.save_catalog(renames={"gone": "nowhere"})
        self.assertEqual(self.codes(validate.run(self.root, base_ref="base")), ["E-RENAME-DANGLING"])

    def test_unknown_base_ref_warns(self):
        report = validate.run(self.root, base_ref="no-such-ref")
        self.assertEqual(self.codes(report), [])
        self.assertIn("W-NO-BASE-REF", self.codes(report, "warnings"))


class CliTest(Base):
    def test_exit_codes(self):
        script = REPO / "shared" / "tools" / "validate.py"
        ok = subprocess.run([sys.executable, "-I", str(script), "--root", str(self.root), "--no-git"],
                            capture_output=True, text=True)
        self.assertEqual(ok.returncode, 0, ok.stdout)
        (self.root / ".claude-plugin" / "marketplace.json").write_text("{", encoding="utf-8")
        fatal = subprocess.run([sys.executable, "-I", str(script), "--root", str(self.root), "--no-git"],
                               capture_output=True, text=True)
        self.assertEqual(fatal.returncode, 2)

    def test_version_line(self):
        text = (REPO / "shared" / "tools" / "validate.py").read_text(encoding="utf-8")
        self.assertRegex(text, r'(?m)^TOOL_VERSION = "\d+\.\d+\.\d+"$')


if __name__ == "__main__":
    unittest.main()
