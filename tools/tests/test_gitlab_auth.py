"""Tests of shared/scripts/gitlab_auth.py and glab_run.py: fictional hosts and tokens, no network.

    python3 -I -m unittest discover -s tools/tests -t tools/tests -v
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "shared" / "scripts"))
import gitlab_auth as ga  # noqa: E402
import glab_run  # noqa: E402

CORP = "https://gitlab.example.com"
PUBLIC = "https://gitlab.example.org"
TWO = {CORP: {"token": "corp-token", "user_id": 7, "default": True},
       PUBLIC: {"token": "public-token", "user_id": None, "default": False}}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.config = os.path.join(self.tmp.name, "default.json")
        p = mock.patch.object(ga, "CONFIG", self.config)
        p.start()
        self.addCleanup(p.stop)
        e = mock.patch.dict(os.environ, {}, clear=False)
        e.start()
        self.addCleanup(e.stop)
        for name in ga.GLAB_ENV:
            os.environ.pop(name, None)

    def write(self, data):
        Path(self.config).write_text(data if isinstance(data, str) else json.dumps(data))


class ReadConfig(Base):
    def test_missing_file_is_empty(self):
        self.assertEqual(ga.read_config(), {})

    def test_multi_host_form(self):
        self.write(TWO)
        hosts = ga.read_config()
        self.assertEqual(set(hosts), {CORP, PUBLIC})
        self.assertTrue(hosts[CORP]["default"])
        self.assertFalse(hosts[PUBLIC]["default"])

    def test_former_single_host_form_is_one_default_entry(self):
        self.write({"url": CORP + "/", "token": "corp-token", "user_id": 7})
        self.assertEqual(ga.read_config(),
                         {CORP: {"token": "corp-token", "user_id": 7, "default": True}})

    def test_keys_are_normalised(self):
        self.write({"HTTPS://GitLab.Example.com/": {"token": "x", "default": True}})
        self.assertEqual(list(ga.read_config()), [CORP])

    def test_two_defaults_are_refused(self):
        self.write({CORP: {"token": "a", "default": True}, PUBLIC: {"token": "b", "default": True}})
        with self.assertRaises(ga.ConfigError):
            ga.read_config()

    def test_invalid_json_does_not_quote_the_file(self):
        self.write('{"https://gitlab.example.com": {"token": "corp-token",}')
        with self.assertRaises(ga.ConfigError) as cm:
            ga.read_config()
        self.assertNotIn("corp-token", str(cm.exception))
        self.assertIn("line", str(cm.exception))


class ParseRemote(unittest.TestCase):
    def test_forms(self):
        for remote, want in [
            ("git@gitlab.example.com:group/project.git", CORP),
            ("ssh://git@gitlab.example.com:2222/group/project.git", CORP),
            ("https://gitlab.example.com/group/project.git", CORP),
            ("https://user@gitlab.example.com:8443/group/project", CORP + ":8443"),
            ("http://gitlab.example.com/group/project", "http://gitlab.example.com"),
            ("", None),
        ]:
            self.assertEqual(ga.parse_remote(remote), want, remote)


class Load(Base):
    def test_default_entry_without_arguments(self):
        self.write(TWO)
        gl = ga.load()
        self.assertEqual((gl.url, gl.token_source, gl.user_id), (CORP, "gitlab.json", 7))

    def test_url_picks_its_own_token(self):
        self.write(TWO)
        gl = ga.load(url=PUBLIC + "/group/project")
        self.assertEqual((gl.url, gl._token), (PUBLIC, "public-token"))

    def test_env_token_of_another_host_is_never_used(self):
        self.write({CORP: {"token": "corp-token", "default": True},
                    PUBLIC: {"token": "", "default": False}})
        os.environ["GITLAB_URL"] = CORP
        os.environ["GITLAB_TOKEN"] = "corp-env-token"
        gl = ga.load(url=PUBLIC)
        self.assertEqual((gl.token_source, gl._token), ("glab", None))

    def test_file_wins_over_env_for_the_same_host(self):
        self.write(TWO)
        os.environ["GITLAB_URL"] = CORP
        os.environ["GITLAB_TOKEN"] = "corp-env-token"
        self.assertEqual(ga.load()._token, "corp-token")

    def test_env_token_used_when_env_url_matches_and_file_has_none(self):
        self.write({CORP: {"token": "", "default": True}})
        os.environ["GITLAB_URL"] = CORP
        os.environ["GITLAB_TOKEN"] = "corp-env-token"
        gl = ga.load()
        self.assertEqual((gl.token_source, gl._token), ("env", "corp-env-token"))

    def test_env_token_without_url_is_ignored_when_a_file_exists(self):
        self.write({CORP: {"token": "", "default": True}})
        os.environ["GITLAB_TOKEN"] = "some-token"
        self.assertEqual(ga.load().token_source, "glab")

    def test_ci_has_no_file_and_uses_the_environment(self):
        os.environ["GITLAB_TOKEN"] = "ci-token"
        gl = ga.load()
        self.assertEqual((gl.url, gl.token_source), (ga.DEFAULT_URL, "env"))

    def test_repo_remote_selects_the_host(self):
        self.write(TWO)
        repo = os.path.join(self.tmp.name, "repo")
        subprocess.run(["git", "init", "-q", repo], check=True)
        subprocess.run(["git", "-C", repo, "remote", "add", "origin",
                        "git@gitlab.example.org:group/project.git"], check=True)
        gl = ga.load(repo=repo)
        self.assertEqual((gl.url, gl._token), (PUBLIC, "public-token"))

    def test_repo_without_remote_falls_back_to_the_default(self):
        self.write(TWO)
        self.assertEqual(ga.load(repo=self.tmp.name).url, CORP)

    def test_repr_hides_the_token(self):
        self.write(TWO)
        self.assertNotIn("corp-token", repr(ga.load()))


class ChildEnv(Base):
    def test_child_env_replaces_inherited_gitlab_variables(self):
        self.write(TWO)
        env = ga.load(url=PUBLIC).child_env({"GITLAB_TOKEN": "stale", "GITLAB_URL": CORP,
                                             "OAUTH_TOKEN": "stale", "PATH": "/usr/bin"})
        self.assertEqual(env, {"PATH": "/usr/bin", "GITLAB_HOST": PUBLIC,
                               "GITLAB_TOKEN": "public-token"})

    def test_child_env_without_token_lets_glab_use_its_own_login(self):
        self.write({PUBLIC: {"token": "", "default": True}})
        env = ga.load().child_env({"GITLAB_TOKEN": "stale", "PATH": "/usr/bin"})
        self.assertEqual(env, {"PATH": "/usr/bin", "GITLAB_HOST": PUBLIC})


class GlabRun(unittest.TestCase):
    def test_allowed(self):
        for args in (["auth", "status"], ["mr", "list", "--source-branch", "x"],
                     ["mr", "create", "--yes"], ["api", "/user"], ["repo", "view"]):
            self.assertIsNone(glab_run.refused(args), args)

    def test_refused(self):
        for args in ([], ["auth", "login"], ["auth", "status", "--show-token"],
                     ["auth", "status", "-t"], ["config", "get", "token"], ["repo", "delete"],
                     ["token", "create"]):
            self.assertIsNotNone(glab_run.refused(args), args)


class ConfigPath(unittest.TestCase):
    """~/.config/ai/gitlab/default.json, unless $AI_GITLAB_CONFIG names another file."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        e = mock.patch.dict(os.environ, {"HOME": self.tmp.name}, clear=False)
        e.start()
        self.addCleanup(e.stop)
        os.environ.pop("AI_GITLAB_CONFIG", None)
        self.new = Path(self.tmp.name, ".config/ai/gitlab/default.json")

    def put(self, path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data))

    def resolve(self):
        ga._SAID.clear()
        with redirect_stderr(io.StringIO()) as err:
            path = ga.config_path()
        return path, err.getvalue()

    def test_default_path(self):
        self.put(self.new, TWO)
        self.assertEqual(self.resolve(), (str(self.new), ""))

    def test_foreign_file_is_ignored_and_never_quoted(self):
        self.put(self.new, {"GITLAB_PRIVATE_TOKEN": "x"})
        path, err = self.resolve()
        self.assertNotEqual(path, str(self.new))
        self.assertIn("ignored", err)
        self.assertNotIn('"x"', err)
        with mock.patch.object(ga, "CONFIG", None):
            self.assertEqual(ga.read_config(), {})

    def test_single_instance_form(self):
        self.put(self.new, {"url": CORP, "token": "t"})
        self.assertEqual(self.resolve()[0], str(self.new))

    def test_env_override(self):
        os.environ["AI_GITLAB_CONFIG"] = str(Path(self.tmp.name, "other.json"))
        self.assertEqual(self.resolve()[0], os.environ["AI_GITLAB_CONFIG"])


if __name__ == "__main__":
    unittest.main()
