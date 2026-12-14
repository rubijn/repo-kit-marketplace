"""Tests of context_picker.py: context.json merged with context.local.json, key by key.

    python3 -m unittest discover -s plugins/repo-tools/skills/linked-repos/scripts/tests -v
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
import context_picker as cp  # noqa: E402


class Project:
    """A temporary project root with optional context.json, context.local.json and .env."""

    def __init__(self, committed: dict | None = None, local: dict | str | None = None,
                 env: str = "") -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        if committed is not None:
            (self.root / "context.json").write_text(json.dumps({"dependencies": committed}))
        if local is not None:
            text = local if isinstance(local, str) else json.dumps({"dependencies": local})
            (self.root / "context.local.json").write_text(text)
        (self.root / ".env").write_text(env)

    def mkdir(self, name: str) -> Path:
        path = self.root / name
        path.mkdir()
        return path

    def close(self) -> None:
        self._tmp.cleanup()


class Merge(unittest.TestCase):
    def setUp(self) -> None:
        self.project: Project | None = None

    def tearDown(self) -> None:
        if self.project:
            self.project.close()

    def make(self, **kwargs) -> Path:
        self.project = Project(**kwargs)
        return self.project.root

    def test_only_committed(self):
        root = self.make(committed={"api": {"name": "billing-api", "local": "../api"}})
        merged = cp.merged_dependencies(root)
        self.assertEqual(list(merged), ["api"])
        self.assertEqual(merged["api"]["entry"], {"name": "billing-api", "local": "../api"})
        self.assertEqual(merged["api"]["source"], "context.json")
        self.assertFalse(merged["api"]["shadowed"])

    def test_only_local_added_after_committed_in_local_order(self):
        root = self.make(committed={"api": {"local": "../api"}},
                         local={"notes": {"local": "${NOTES_PATH}"}, "tools": {"local": "../tools"}})
        merged = cp.merged_dependencies(root)
        self.assertEqual(list(merged), ["api", "notes", "tools"])
        self.assertEqual(merged["notes"]["source"], "context.local.json")
        self.assertFalse(merged["notes"]["shadowed"])

    def test_both_local_fields_override_others_kept(self):
        root = self.make(committed={"chart": {"name": "chart", "local": "../chart", "branch": "main",
                                              "readonly": True, "url": "https://git.example.com/chart"}},
                         local={"chart": {"readonly": False, "branch": "dev"}})
        merged = cp.merged_dependencies(root)
        self.assertEqual(merged["chart"]["entry"],
                         {"name": "chart", "local": "../chart", "branch": "dev", "readonly": False,
                          "url": "https://git.example.com/chart"})
        self.assertEqual(merged["chart"]["source"], "context.local.json")
        self.assertTrue(merged["chart"]["shadowed"])

    def test_unparsable_local_file_names_the_file(self):
        root = self.make(committed={"api": {"local": "../api"}}, local="{not json")
        with self.assertRaises(cp.ContextError) as caught:
            cp.merged_dependencies(root)
        self.assertIn("context.local.json", str(caught.exception))

    def test_local_entry_without_local_names_file_and_key(self):
        root = self.make(committed={"api": {"local": "../api"}}, local={"notes": {"name": "notes"}})
        with self.assertRaises(cp.ContextError) as caught:
            cp.merged_dependencies(root)
        message = str(caught.exception)
        self.assertIn("context.local.json", message)
        self.assertIn("notes", message)

    def test_local_entry_that_is_not_an_object(self):
        root = self.make(committed={}, local={"notes": "../notes"})
        with self.assertRaises(cp.ContextError) as caught:
            cp.merged_dependencies(root)
        self.assertIn("notes", str(caught.exception))

    def test_unparsable_committed_file_names_the_file(self):
        self.project = Project()
        (self.project.root / "context.json").write_text("[1,")
        with self.assertRaises(cp.ContextError) as caught:
            cp.merged_dependencies(self.project.root)
        self.assertIn("context.json", str(caught.exception))

    def test_root_with_only_a_local_file_is_not_a_project(self):
        root = self.make(local={"notes": {"local": "../notes"}})
        self.assertIsNone(cp.find_root(root))

    def test_root_is_still_found_with_both_files(self):
        root = self.make(committed={}, local={"notes": {"local": "../notes"}})
        self.assertEqual(cp.find_root(root), root)


class LoadEntries(unittest.TestCase):
    def test_entries_follow_the_merge_and_resolve_local_paths(self):
        project = Project(committed={"api": {"local": "api", "readonly": True}},
                          local={"api": {"readonly": False}, "notes": {"local": "${NOTES_PATH}"}},
                          env="NOTES_PATH=notes\n")
        try:
            api, notes = project.mkdir("api"), project.mkdir("notes")
            entries = cp.load_entries(project.root)
            self.assertEqual([e["key"] for e in entries], [".", "api", "notes"])
            self.assertEqual(entries[1]["path"], api)
            self.assertFalse(entries[1]["readonly"])
            self.assertEqual(entries[1]["source"], "context.local.json")
            self.assertEqual(entries[2]["path"], notes)
            self.assertTrue(entries[2]["readonly"])
            self.assertEqual(entries[2]["source"], "context.local.json")
        finally:
            project.close()

    def test_no_local_file_changes_nothing(self):
        project = Project(committed={"api": {"local": "api"}})
        try:
            project.mkdir("api")
            entries = cp.load_entries(project.root)
            self.assertEqual([e["key"] for e in entries], [".", "api"])
            self.assertEqual(entries[1]["source"], "context.json")
        finally:
            project.close()


if __name__ == "__main__":
    unittest.main()
