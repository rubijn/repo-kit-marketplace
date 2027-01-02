"""Tests of shared/scripts/ai_config.py. Stdlib, no network.

Run: python3 -I -m unittest discover -s tools/tests -t tools/tests -v
"""
import io
import json
import os
import stat
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "shared" / "scripts"))
import ai_config  # noqa: E402

SECRET_VALUE = "s3cr3t-value-never-printed"


def write(path: Path, data, mode=0o600):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
    os.chmod(path, mode)
    return path


class Base(unittest.TestCase):
    def setUp(self):
        ai_config._warned.clear()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / "home"
        self.plugin = self.root / "plugin"
        self.env = {"AI_CONFIG_HOME": str(self.home)}

    def load(self, skill="sk", **kw):
        kw.setdefault("env", self.env)
        kw.setdefault("plugin_dir", self.plugin)
        with redirect_stderr(io.StringIO()) as err:
            settings = ai_config.load("mp", "pl", skill, **kw)
        self.stderr = err.getvalue()
        return settings


class Precedence(Base):
    def test_each_level_overrides_the_one_below(self):
        write(self.plugin / "config.json", {"A": "plugin-default", "B": "plugin-default"})
        write(self.plugin / "skills/sk/config.json", {"B": "skill-default", "C": "skill-default"})
        write(self.home / "mp/config.json", {"C": "mp-user", "D": "mp-user"})
        write(self.home / "mp/pl/config.json", {"D": "pl-user", "E": "pl-user"})
        write(self.home / "mp/pl/sk/config.json", {"E": "sk-user", "F": "sk-user"})
        self.env.update(F="env", G="env")
        s = self.load(defaults={"A": "code", "G": "code", "H": "code"}, args={"H": "arg", "A": None})
        self.assertEqual(dict(s), {"A": "plugin-default", "B": "skill-default", "C": "mp-user",
                                   "D": "pl-user", "E": "sk-user", "F": "env", "G": "env",
                                   "H": "arg"})
        self.assertEqual(s.sources["A"], "plugin default")
        self.assertEqual(s.sources["G"], "environment")
        self.assertEqual(s.sources["H"], "argument")
        self.assertEqual(s.sources["E"], str(self.home / "mp/pl/sk/config.json"))

    def test_higher_level_replaces_whole_object(self):
        write(self.plugin / "config.json", {"M": {"a": 1, "b": 2}})
        write(self.home / "mp/pl/config.json", {"M": {"c": 3}})
        self.assertEqual(self.load()["M"], {"c": 3})

    def test_env_json_for_non_string(self):
        self.env["N"] = "[1, 2]"
        self.assertEqual(self.load(defaults={"N": []})["N"], [1, 2])

    def test_env_bad_json_names_variable_not_value(self):
        self.env["N"] = SECRET_VALUE
        with self.assertRaises(ai_config.ConfigError) as cm:
            self.load(defaults={"N": 3})
        self.assertIn("N", str(cm.exception))
        self.assertNotIn(SECRET_VALUE, str(cm.exception))

    def test_env_ignored_for_unknown_key(self):
        self.env["UNKNOWN"] = "x"
        self.assertNotIn("UNKNOWN", self.load())

    def test_no_skill_level_without_skill(self):
        write(self.home / "mp/pl/sk/config.json", {"X": 1})
        self.assertNotIn("X", self.load(skill=None))


class Refusals(Base):
    def test_secret_key_refused_without_value(self):
        write(self.home / "mp/pl/config.json", {"GITLAB_TOKEN": SECRET_VALUE})
        with self.assertRaises(ai_config.ConfigError) as cm:
            self.load()
        self.assertIn("GITLAB_TOKEN", str(cm.exception))
        self.assertNotIn(SECRET_VALUE, str(cm.exception))

    def test_secret_key_refused_in_shipped_default(self):
        write(self.plugin / "config.json", {"X_API_KEY": ""})
        with self.assertRaises(ai_config.ConfigError):
            self.load()

    def test_lowercase_key_refused(self):
        write(self.home / "mp/config.json", {"output_dir": "x"})
        with self.assertRaises(ai_config.ConfigError):
            self.load()

    def test_invalid_json_does_not_quote_content(self):
        write(self.home / "mp/config.json", '{"A": "' + SECRET_VALUE)
        with self.assertRaises(ai_config.ConfigError) as cm:
            self.load()
        self.assertIn("line 1", str(cm.exception))
        self.assertNotIn(SECRET_VALUE, str(cm.exception))

    def test_loose_settings_file_warns(self):
        write(self.home / "mp/config.json", {"A": 1}, mode=0o644)
        self.assertEqual(self.load()["A"], 1)
        self.assertIn("chmod 600", self.stderr)

    def test_shipped_default_mode_not_checked(self):
        write(self.plugin / "config.json", {"A": 1}, mode=0o644)
        self.assertEqual(self.load()["A"], 1)
        self.assertNotIn("chmod", self.stderr)

    def test_bad_names(self):
        with self.assertRaises(ai_config.ConfigError):
            ai_config.user_path("../x", env=self.env)


class LegacyFallback(Base):
    def test_former_json_with_prefix(self):
        old = write(self.root / "old/actitime.json", {"output_dir": "~/x", "hours_per_day": 7.5})
        s = self.load(legacy=[ai_config.Legacy(str(old), "skill", "ACTITIME_")])
        self.assertEqual(s["ACTITIME_OUTPUT_DIR"], "~/x")
        self.assertEqual(s["ACTITIME_HOURS_PER_DAY"], 7.5)
        self.assertIn("deprecated", self.stderr)

    def test_new_file_wins_and_former_is_not_read(self):
        old = write(self.root / "old.json", {"editor": "zed"})
        write(self.home / "mp/pl/sk/config.json", {"LINKED_REPOS_EDITOR": "cursor"})
        s = self.load(legacy=[ai_config.Legacy(str(old), "skill", {"editor": "LINKED_REPOS_EDITOR"})])
        self.assertEqual(s["LINKED_REPOS_EDITOR"], "cursor")
        self.assertNotIn("deprecated", self.stderr)

    def test_former_dotenv_drops_secrets(self):
        old = write(self.root / "skills.env",
                    f"# c\nexport JIRA_INSTANCE='https://x'\nATLASSIAN_TOKEN={SECRET_VALUE}\n")
        s = self.load(skill=None, legacy=[ai_config.Legacy(str(old), "plugin", None, "dotenv")])
        self.assertEqual(s["JIRA_INSTANCE"], "https://x")
        self.assertNotIn("ATLASSIAN_TOKEN", s)
        self.assertNotIn(SECRET_VALUE, repr(s) + self.stderr)


class Adopt(Base):
    def test_copies_renamed_and_keeps_former(self):
        old = write(self.root / "old.json", {"editor": "zed", "TOKEN_ISH_PASSWORD": "x"})
        got = ai_config.adopt("mp", "pl", "sk", [ai_config.Legacy(str(old), "skill", "LR_")],
                              env=self.env)
        new = self.home / "mp/pl/sk/config.json"
        self.assertEqual(got, (str(old), new))
        self.assertEqual(json.loads(new.read_text()), {"LR_EDITOR": "zed"})
        self.assertEqual(stat.S_IMODE(new.stat().st_mode), 0o600)
        self.assertTrue(old.exists())

    def test_refuses_existing_target(self):
        write(self.home / "mp/pl/sk/config.json", {})
        with self.assertRaises(ai_config.ConfigError):
            ai_config.adopt("mp", "pl", "sk", [], env=self.env)

    def test_prefix_not_doubled(self):
        old = write(self.root / "old.json", {"LR_EDITOR": "zed", "worktrees": "w"})
        s = self.load(legacy=[ai_config.Legacy(str(old), "skill", "LR_")])
        self.assertEqual((s["LR_EDITOR"], s["LR_WORKTREES"]), ("zed", "w"))


class SecretsTests(Base):
    def test_first_run_creates_empty_file_600_and_asks(self):
        with self.assertRaises(ai_config.ActionNeeded) as cm:
            ai_config.secrets("svc", required=["SVC_API_KEY"], optional=["SVC_SITE"], env=self.env)
        path = self.home / "svc/default.json"
        self.assertEqual(cm.exception.path, path)
        self.assertEqual(json.loads(path.read_text()), {"SVC_API_KEY": "", "SVC_SITE": ""})
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(path.parent.stat().st_mode), 0o700)

    def test_env_wins_per_key_and_repr_hides_values(self):
        write(self.home / "svc/default.json", {"SVC_API_KEY": "from-file", "SVC_SITE": "file"})
        self.env["SVC_API_KEY"] = SECRET_VALUE
        sec = ai_config.secrets("svc", required=["SVC_API_KEY"], optional=["SVC_SITE"], env=self.env)
        self.assertEqual(sec["SVC_API_KEY"], SECRET_VALUE)
        self.assertEqual(sec["SVC_SITE"], "file")
        self.assertNotIn(SECRET_VALUE, repr(sec) + str(sec))

    def test_loose_secret_file_refused(self):
        write(self.home / "svc/default.json", {"SVC_API_KEY": "x"}, mode=0o644)
        with self.assertRaises(ai_config.ConfigError) as cm:
            ai_config.secrets("svc", required=["SVC_API_KEY"], env=self.env)
        self.assertIn("chmod 600", str(cm.exception))

    def test_path_override_variable(self):
        alt = write(self.root / "alt.json", {"SVC_API_KEY": "x"})
        self.env["AI_SVC_CREDENTIALS"] = str(alt)
        self.assertEqual(ai_config.secrets("svc", required=["SVC_API_KEY"], env=self.env).source,
                         str(alt))

    def test_ci_env_only_creates_nothing(self):
        self.env["SVC_API_KEY"] = "x"
        sec = ai_config.secrets("svc", required=["SVC_API_KEY"], env=self.env)
        self.assertEqual(sec.source, "environment")
        self.assertFalse((self.home / "svc").exists())

    def test_legacy_secret_file_renamed(self):
        old = write(self.root / "old-api.json", {"url": "u", "username": "n", "password": SECRET_VALUE})
        with redirect_stderr(io.StringIO()) as err:
            sec = ai_config.secrets(
                "actitime", required=["ACTITIME_PASSWORD"], optional=["ACTITIME_URL"], env=self.env,
                legacy=[ai_config.Legacy(str(old), rename={"password": "ACTITIME_PASSWORD",
                                                           "url": "ACTITIME_URL"})])
        self.assertEqual(sec["ACTITIME_PASSWORD"], SECRET_VALUE)
        self.assertIn("deprecated", err.getvalue())
        self.assertNotIn(SECRET_VALUE, err.getvalue())

    def test_optional_only_creates_nothing(self):
        sec = ai_config.secrets("svc", optional=["SVC_API_KEY"], env=self.env)
        self.assertEqual(sec.status(), {"SVC_API_KEY": "not set"})
        self.assertFalse((self.home / "svc").exists())


class Accounts(Base):
    """The `accounts` command, replaced by a small script; the real one is never on the PATH here."""

    def install(self, body, name="accounts"):
        tool = self.root / "bin" / name
        write(tool, f"#!{sys.executable}\nimport json, os, sys, time\n{body}\n", mode=0o700)
        self.env["PATH"] = str(tool.parent)
        return tool

    def give(self, **values):
        return self.install(f"assert sys.argv[1:] == ['get', 'svc/main', '--json']\nprint(json.dumps({values!r}))")

    def read(self, **kw):
        kw.setdefault("required", ["T_API_KEY"])
        with redirect_stderr(io.StringIO()) as err:
            try:
                return ai_config.secrets("svc", "main", env=self.env, **kw)
            finally:
                self.stderr = err.getvalue()

    def file(self, **values):
        return write(self.home / "svc/main.json", values)

    def test_accounts_wins_over_the_file(self):
        self.give(T_API_KEY=SECRET_VALUE)
        self.file(T_API_KEY="old")
        s = self.read()
        self.assertEqual((s["T_API_KEY"], s.source, self.stderr), (SECRET_VALUE, "accounts svc/main", ""))
        self.assertNotIn(SECRET_VALUE, repr(s))

    def test_a_missing_key_names_the_command_when_accounts_is_there(self):
        self.install("sys.exit(3)")
        for create in (False, True):
            with self.subTest(create=create), self.assertRaises(ai_config.ActionNeeded) as caught:
                self.read(create=create)
            self.assertIn("run `accounts connect svc/main` in your own terminal, or ", str(caught.exception))

    def test_a_missing_key_does_not_name_an_absent_command(self):
        with self.assertRaises(ai_config.ActionNeeded) as caught:
            self.read(create=False)
        self.assertNotIn("connect", str(caught.exception))

    def test_environment_wins_and_accounts_is_not_called(self):
        self.install(f"open({str(self.root / 'called')!r}, 'w')")
        self.env["T_API_KEY"] = "from-env"
        self.assertEqual(self.read()["T_API_KEY"], "from-env")
        self.assertFalse((self.root / "called").exists())

    def test_unknown_connection_reads_the_file_silently(self):
        self.install("sys.exit(2)")
        self.file(T_API_KEY="file")
        self.assertEqual((self.read()["T_API_KEY"], self.stderr), ("file", ""))

    def test_failure_warns_without_quoting_and_reads_the_file(self):
        for body in (f"print({SECRET_VALUE!r}); print({SECRET_VALUE!r}, file=sys.stderr); sys.exit(1)",
                     f"print({SECRET_VALUE!r})", "print('[]')"):
            ai_config._warned.clear()
            self.install(body)
            self.file(T_API_KEY="file")
            self.assertEqual(self.read()["T_API_KEY"], "file")
            self.assertIn("accounts knows svc/main but gave no key", self.stderr)
            self.assertNotIn(SECRET_VALUE, self.stderr)

    def test_never_mixes_two_sources(self):
        self.give(T_EMAIL="new@example.com")
        self.file(T_EMAIL="old@example.com", T_API_KEY="old")
        s = self.read(required=["T_EMAIL", "T_API_KEY"])
        self.assertEqual((s["T_EMAIL"], s["T_API_KEY"]), ("old@example.com", "old"))
        self.assertIn("T_API_KEY", self.stderr)

    def test_no_answer_in_time(self):
        self.install("time.sleep(5)")
        self.file(T_API_KEY="file")
        self.addCleanup(setattr, ai_config, "ACCOUNTS_TIMEOUT", ai_config.ACCOUNTS_TIMEOUT)
        ai_config.ACCOUNTS_TIMEOUT = 0.2
        self.assertEqual(self.read()["T_API_KEY"], "file")
        self.assertIn("did not answer", self.stderr)

    def test_off_and_other_name(self):
        self.give(T_API_KEY="tool")
        self.file(T_API_KEY="file")
        self.env["AI_ACCOUNTS"] = "off"
        self.assertEqual(self.read()["T_API_KEY"], "file")
        self.env["AI_ACCOUNTS"] = str(self.install("print(json.dumps({'T_API_KEY': 'other'}))", name="my-accounts"))
        self.assertEqual(self.read()["T_API_KEY"], "other")

    def test_nothing_anywhere_still_creates_the_empty_file(self):
        self.install("sys.exit(2)")
        with self.assertRaises(ai_config.ActionNeeded):
            self.read()
        self.assertTrue((self.home / "svc/main.json").is_file())


class Cli(Base):
    def run_cli(self, *argv):
        old = os.environ.get("AI_CONFIG_HOME")
        os.environ["AI_CONFIG_HOME"] = str(self.home)
        try:
            with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
                code = ai_config._main(list(argv))
        finally:
            if old is None:
                del os.environ["AI_CONFIG_HOME"]
            else:
                os.environ["AI_CONFIG_HOME"] = old
        return code, out.getvalue(), err.getvalue()

    def test_init_then_show(self):
        code, out, _ = self.run_cli("init", "mp", "pl", "sk")
        self.assertEqual(code, 0)
        path = self.home / "mp/pl/sk/config.json"
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        write(path, {"K": "v"})
        code, out, _ = self.run_cli("show", "mp", "pl", "sk")
        self.assertEqual(code, 0)
        self.assertIn('K = "v"', out)

    def test_check_reports_secret_key(self):
        write(self.home / "mp/config.json", {"X_TOKEN": SECRET_VALUE})
        code, out, err = self.run_cli("check", "mp", "pl")
        self.assertEqual(code, 1)
        self.assertNotIn(SECRET_VALUE, out + err)


if __name__ == "__main__":
    unittest.main()
