"""Tests of commit_consent.py: what is remembered, and what always asks.

    python3 -m unittest discover -s plugins/repo-tools/skills/commit-mr/scripts/tests -v
"""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import commit_consent as cc  # noqa: E402

REPO = "git.example.com/team/billing-api"


class RepoId(unittest.TestCase):
    def test_every_form_gives_the_same_id(self):
        for url in ("git@git.example.com:team/billing-api.git",
                    "https://git.example.com/team/billing-api.git",
                    "https://user:x@git.example.com/Team/billing-api/",
                    "ssh://git@git.example.com:2222/team/billing-api.git"):
            self.assertEqual(cc.repo_id(url), REPO, url)

    def test_a_path_has_no_id(self):
        self.assertIsNone(cc.repo_id("/srv/git/x.git"))
        self.assertIsNone(cc.repo_id(""))


class Consent(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.top = self.tmp / "repo"
        self.top.mkdir()
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "t")
        self.git("config", "user.email", "t@example.com")
        self.write("a.txt", "a\n")
        self.commit()
        self.git("remote", "add", "origin", f"git@{REPO.replace('/', ':', 1)}.git")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.git("switch", "-q", "-c", "feat/x")
        self.write("a.txt", "b\n")
        cwd = os.getcwd()
        self.addCleanup(os.chdir, cwd)
        os.chdir(self.top)
        for patch in (mock.patch.dict(os.environ, {"AI_CONFIG_HOME": str(self.tmp / "conf")}),
                      mock.patch.object(cc, "visibility", side_effect=lambda url: self.seen)):
            patch.start()
            self.addCleanup(patch.stop)
        self.seen = "private"

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.top, check=True, capture_output=True)

    def write(self, name, text):
        (self.top / name).write_text(text)

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "x")

    def call(self, *args):
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            code = cc.main(list(args))
        return code, json.loads(out.getvalue()) if out.getvalue() else None

    def check(self, *files, branch="feat/x", project=None):
        extra = ["--project", str(project)] if project else []
        return self.call("check", "--branch", branch, "--base", "main", *extra, "--",
                         *(files or ("a.txt",)))

    def test_asks_by_default_and_may_be_remembered(self):
        code, out = self.check()
        self.assertEqual((code, out["consent"], out["rememberable"]), (3, "none", True))

    def test_allow_for_this_repository(self):
        self.call("allow", "--scope", "repo")
        self.assertEqual(self.check()[0], 0)
        self.git("remote", "set-url", "origin", "git@git.example.com:team/other.git")
        self.assertEqual(self.check()[0], 3)

    def test_allow_everywhere_then_revoke_one_repository(self):
        self.call("allow", "--scope", "all")
        self.assertEqual(self.check()[1]["consent"], "all")
        self.call("revoke", "--scope", "repo")
        self.assertEqual(self.check()[0], 3)
        self.git("remote", "set-url", "origin", "git@git.example.com:team/other.git")
        self.assertEqual(self.check()[0], 0)

    def test_revoke_all_forgets_everything(self):
        self.call("allow", "--scope", "repo")
        self.call("allow", "--scope", "all")
        _, out = self.call("revoke", "--scope", "all")
        self.assertEqual(out["settings"], {})
        self.assertEqual(self.check()[0], 3)

    def test_always_asks(self):
        self.call("allow", "--scope", "all")
        self.assertEqual(self.check(branch="main")[0], 3)
        for seen in ("public", None):
            self.seen = seen
            code, out = self.check()
            self.assertEqual((code, out["rememberable"]), (3, False))

    def test_secrets_always_ask(self):
        self.call("allow", "--scope", "all")
        self.write(".env", "X=1\n")
        self.assertEqual(self.check("a.txt", ".env")[0], 3)
        (self.top / ".env").unlink()
        self.write(".env.example", "X=\n")
        self.assertEqual(self.check(".env.example")[0], 0)
        self.write("new.txt", "key " + "AKIA" + "A" * 16 + "\n")
        self.assertEqual(self.check("new.txt")[1]["reasons"], ["looks like a secret: new.txt"])

    def test_a_secret_in_an_unpushed_commit_asks_even_when_removed_since(self):
        self.call("allow", "--scope", "all")
        self.write("a.txt", "glpat-" + "x" * 20 + "\n")
        self.commit()
        self.write("a.txt", "clean\n")
        self.commit()
        self.write("b.txt", "b\n")
        self.assertEqual(self.check("b.txt")[0], 3)

    def test_readonly_in_the_context_of_the_project(self):
        self.call("allow", "--scope", "all")
        project = self.tmp / "project"
        project.mkdir()
        entry = {"url": f"https://{REPO}.git"}
        (project / "context.json").write_text(json.dumps({"dependencies": {"b": entry}}))
        self.assertEqual(self.check(project=project)[0], 3)  # readonly is the default
        (project / "context.local.json").write_text(
            json.dumps({"dependencies": {"b": {"readonly": False}}}))
        self.assertEqual(self.check(project=project)[0], 0)

    def test_a_repository_cannot_grant_it(self):
        with mock.patch.dict(os.environ, {cc.ALL: "true"}):
            self.assertEqual(self.check()[0], 3)
        with mock.patch.dict(os.environ, {"AI_CONFIG_HOME": str(self.top / "conf")}):
            self.assertEqual(self.check()[0], 2)
            self.assertEqual(self.call("allow", "--scope", "all")[0], 2)

    def test_a_wrong_type_is_an_error_not_a_consent(self):
        path = cc.ai_config.user_path(cc.MARKETPLACE, cc.PLUGIN, cc.SKILL)
        cc.ai_config.write_json(path, {cc.ALL: "false"})
        self.assertEqual(self.check()[0], 2)


if __name__ == "__main__":
    unittest.main()
