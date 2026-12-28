"""Tests of the journal: transcripts, checks, private paths, page and theme."""
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPTS))
import journal  # noqa: E402
import journal_page  # noqa: E402
from journal_project import JournalError, Project  # noqa: E402

ENTRY = """---
day: 2026-03-14
until: 2026-03-14T18:00+00:00
---

# Saturday 14 March 2026: the cache lied

## The day in three sentences

We wanted a fast page.

## The thread

### 14:00 to 18:00: looking for it

- **14:05, first try.** See batch 2 and `x < y`.
- **15:10.** Nothing.

## Image batches

| Batch | Images | Sought | Verdict |
| --- | --- | --- | --- |
| [2](../art/sheet.png) | 4 | A face | Kept |

## Quotes

> “it is the cache, again”

At 15:10.

## Worth showing

| Before | After |
| --- | --- |
| Slow: `art/sheet.png` | Fast: [clip](../art/gone.mp4) |

## Figures

- 1 200 requests, <b>12</b> tries

## Weather

{{TITLE}} and [bad](javascript:alert(1)).
"""


class JournalCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.root, self.home = base / "app", base / "home"
        self.root.mkdir()
        env = {"HOME": str(self.home), "AI_CONFIG_HOME": str(self.home / "ai"), "CLAUDE_CONFIG_DIR": str(self.home / "claude"),
               "CLAUDE_PROJECT_DIR": str(self.root), "GIT_CONFIG_GLOBAL": os.devnull}
        patch = mock.patch.dict(os.environ, env)
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.root)
        self.git("init", "-q")
        self.git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "--allow-empty", "-m", "start")

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True)

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = journal.main(list(args))
        return code, out.getvalue() + err.getvalue()

    def start(self, **changes):
        self.assertEqual(self.run_cli("init", "--language", "en", "--title", "How it was made")[0], 0)
        self.change(media=["art"], since="", **changes)
        (self.root / "art").mkdir()
        (self.root / "art/sheet.png").write_bytes(b"png")
        (self.root / "journal/2026-03-14.md").write_text(ENTRY, encoding="utf-8")

    def change(self, **changes):
        path = self.root / "journal/journal.json"
        path.write_text(json.dumps({**json.loads(path.read_text(encoding="utf-8")), **changes}), encoding="utf-8")

    def session(self, cwd, *texts, name="s", hour=15, kind="human"):
        folder = self.home / "claude/projects" / re.sub(r"[^A-Za-z0-9]", "-", str(cwd))
        folder.mkdir(parents=True, exist_ok=True)
        rows = [{"type": "user", "cwd": str(cwd), "timestamp": f"2026-03-14T{hour}:{i:02d}:00Z", "origin": {"kind": kind},
                 "message": {"content": t}} for i, t in enumerate(texts)]
        (folder / f"{name}.jsonl").write_text("\n".join(map(json.dumps, rows)) + '\n{"cut', encoding="utf-8")

    def page(self, *args):
        code, out = self.run_cli("page", *args)
        self.assertEqual(code, 0, out)
        return (self.root / "journal/index.html").read_text(encoding="utf-8")


class Init(JournalCase):
    def test_writes_once_and_ignores_the_page(self):
        (self.root / ".gitignore").write_text("dist", encoding="utf-8")
        self.start()
        self.assertEqual((self.root / ".gitignore").read_text(encoding="utf-8"), "dist\njournal/index*.html\n")
        self.assertEqual(self.run_cli("init", "--language", "fr", "--title", "x")[0], 2)

    def test_other_commands_need_the_project_file(self):
        code, out = self.run_cli("page")
        self.assertEqual(code, 2)
        self.assertIn("init", out)


class Sessions(JournalCase):
    def test_only_the_sessions_of_this_project(self):
        self.start()
        self.session(self.root, "mine")
        self.session(self.root / "docs", "from a folder")
        self.session(self.root.parent / "app-docs", "a neighbour whose folder has the same name", name="other")
        self.session(self.root, "written by a script", name="auto", kind="hook")
        self.assertEqual(sorted(t for _, _, t in journal.events(Project.find())), ["from a folder", "mine"])

    def test_a_picked_option_is_not_a_quote(self):
        self.start()
        self.session(self.root, "hello")
        path = next((self.home / "claude/projects").glob("*/s.jsonl"))
        result = {"answers": {"Which?": "Blue", "Why?": "my own words"}, "questions": [{"options": [{"label": "Blue"}]}]}
        path.write_text(json.dumps({"type": "user", "cwd": str(self.root), "timestamp": "2026-03-14T15:00:00Z", "toolUseResult": result}) + "\n",
                        encoding="utf-8")
        self.assertEqual([t for _, k, t in journal.events(Project.find()) if k == "user"], ["my own words"])

    def test_missing_late_and_since(self):
        self.start()
        self.session(self.root, "still working", hour=20)
        self.assertIn("written up to", self.run_cli("missing")[1])
        (self.root / "journal/2026-03-14.md").unlink()
        self.assertIn("no entry", self.run_cli("missing")[1])
        self.change(since="2026-03-15")
        self.assertIn("up to date", self.run_cli("missing")[1])

    def test_material_stays_out_of_the_repository(self):
        self.start()
        self.session(self.root, "a private sentence")
        code, out = self.run_cli("material", "2026-03-14")
        self.assertEqual(code, 0, out)
        path = Path(out.rsplit(" (", 1)[0])
        self.assertIn("a private sentence", path.read_text(encoding="utf-8"))
        self.assertFalse(path.is_relative_to(self.root))
        self.assertEqual(self.run_cli("material", "../../x")[0], 2)

    def test_material_refuses_a_tracked_path(self):
        self.start(material="raw")
        code, out = self.run_cli("material", "2026-03-14")
        self.assertEqual(code, 2)
        self.assertIn("not ignored by git", out)
        with (self.root / ".gitignore").open("a", encoding="utf-8") as f:
            f.write("raw\n")
        self.assertEqual(self.run_cli("material", "2026-03-14")[0], 0)


class Reminder(JournalCase):
    def test_silent_without_a_journal_and_when_turned_off(self):
        self.assertEqual(self.run_cli("remind"), (0, ""))
        self.start()
        self.session(self.root, "still working", hour=20)
        self.assertIn("2026-03-14", json.loads(self.run_cli("remind")[1])["systemMessage"])
        self.change(reminder=False)
        self.assertEqual(self.run_cli("remind"), (0, ""))
        (self.root / "journal/journal.json").write_text("{", encoding="utf-8")
        self.assertEqual(self.run_cli("remind"), (0, ""))


class Verify(JournalCase):
    def test_quotes_links_and_names(self):
        self.start()
        self.session(self.root, "It is the cache,   again and again")
        code, out = self.run_cli("verify", "2026-03-14")
        self.assertEqual(code, 1)
        self.assertNotIn("quote", out)
        self.assertIn("broken link: ../art/gone.mp4", out)
        own = self.home / "ai/repo-kit/journal/journal/forbidden-words.txt"
        own.parent.mkdir(parents=True)
        own.write_text("# names\nVerdict\n", encoding="utf-8")
        out = self.run_cli("verify", "2026-03-14")[1]
        self.assertIn("forbidden word (forbidden-words.txt, line 2)", out)
        self.assertNotIn("Verdict", out)

    def test_an_invented_quote_is_reported(self):
        self.start()
        self.session(self.root, "something else")
        self.assertIn("quote not found", self.run_cli("verify")[1])

    def test_french_quotes(self):
        self.assertEqual(["".join(g) for g in journal.QUOTE.findall("> « on\u00a0y va »")], ["on\u00a0y va"])


class ThePage(JournalCase):
    def test_sections_media_and_escaping(self):
        self.start()
        page = self.page()
        for expected in ('class="s-timeline"', "<time>14:05</time>", "<h4>First try</h4>", "Batch 02", 'class="s-quotes"',
                         'src="../art/sheet.png"', "<code>x &lt; y</code>", "File not on this machine:", 'class="s-text"',
                         "{{TITLE}} and bad", "<b>1 200</b>", "&lt;b&gt;"):
            self.assertIn(expected, page)
        self.assertNotIn("javascript:", page)

    def test_neutral_without_theme_then_the_theme_of_the_project(self):
        self.start()
        self.assertNotIn("stylesheet", self.page())
        (self.root / "journal/style").mkdir()
        (self.root / "journal/style/theme.css").write_text(":root{--paper:red}", encoding="utf-8")
        self.assertIn('<link rel="stylesheet" href="style/theme.css">', self.page())

    def test_a_draft_does_not_touch_the_page(self):
        self.start()
        (self.root / "journal/draft.css").write_text("", encoding="utf-8")
        self.assertEqual(self.run_cli("page", "--theme", "draft.css", "--out", "index-a.html")[0], 0)
        self.assertTrue((self.root / "journal/index-a.html").exists())
        self.assertFalse((self.root / "journal/index.html").exists())
        self.assertEqual(self.run_cli("page", "--theme", "none.css")[0], 2)
        self.assertEqual(self.run_cli("page", "--out", "../README.md")[0], 2)

    def test_french_typography_and_ranges(self):
        self.start(language="fr", sections={"Le fil": "timeline"})
        page = journal_page.Page(Project.find())
        self.assertIn("«\u00a0oui\u00a0»", page.line("« oui »"))
        self.assertEqual(page.batches_named("lots 3 à 5, lot 9 et 11"), [3, 4, 5, 9, 11])
        self.assertTrue(journal_page.TIME.match("18 h 32 à 19 h 10, essai"))

    def test_every_variable_of_the_guide_exists(self):
        base = (SCRIPTS.parent / "assets/base.css").read_text(encoding="utf-8")
        guide = (SCRIPTS.parent / "references/theme.md").read_text(encoding="utf-8")
        table = guide.split("| Group | Variables |")[1].split("\n\n")[0]
        for name in re.findall(r"`(--[\w-]+)`", table):
            self.assertRegex(base, rf"{name}: ")
        for name in set(re.findall(r"var\((--[\w-]+)", base)):
            self.assertRegex(base, rf"{name}: ", "used but not defined")

    def test_unknown_kind(self):
        self.start(sections={"X": "carousel"})
        with self.assertRaises(JournalError):
            Project.find()


if __name__ == "__main__":
    unittest.main()
