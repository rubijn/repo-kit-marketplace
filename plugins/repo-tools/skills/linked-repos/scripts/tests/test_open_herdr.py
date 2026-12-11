"""Tests of open-herdr.py's planning: workspace labels, duplicates, skipped entries. No herdr run.

    python3 -m unittest discover -s plugins/repo-tools/skills/linked-repos/scripts/tests -v
"""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location("open_herdr", SCRIPTS / "open-herdr.py")
oh = importlib.util.module_from_spec(spec)
spec.loader.exec_module(oh)


def entry(key: str, path: str | None, error: str | None = None) -> dict:
    return {"key": key, "name": key, "path": Path(path) if path else None, "error": error}


class Plan(unittest.TestCase):
    def test_one_workspace_per_checkout_labelled_by_folder(self):
        todo, warnings = oh.plan([entry(".", "/p/site"), entry("mk", "/q/toolbox")], set())
        self.assertEqual(todo, [("site", Path("/p/site")), ("toolbox", Path("/q/toolbox"))])
        self.assertEqual(warnings, [])

    def test_existing_labels_are_not_created_again(self):
        todo, _ = oh.plan([entry(".", "/p/site"), entry("mk", "/q/toolbox")], {"site"})
        self.assertEqual(todo, [("toolbox", Path("/q/toolbox"))])

    def test_same_folder_name_gets_the_key(self):
        todo, _ = oh.plan([entry(".", "/a/infra"), entry("prod", "/b/infra")], set())
        self.assertEqual([label for label, _ in todo], ["infra", "infra-prod"])

    def test_missing_checkout_is_a_warning_not_a_workspace(self):
        todo, warnings = oh.plan([entry(".", "/p/site"), entry("gone", None, "missing GONE_PATH in .env")],
                                 set())
        self.assertEqual(len(todo), 1)
        self.assertEqual(warnings, ["gone: missing GONE_PATH in .env, no workspace"])


class SessionName(unittest.TestCase):
    def test_folder_name_is_normalised(self):
        self.assertEqual(oh.session_name(Path("/x/My Project.v2")), "my-project-v2")

    def test_empty_result_falls_back(self):
        self.assertEqual(oh.session_name(Path("/x/...")), "project")


if __name__ == "__main__":
    unittest.main()
