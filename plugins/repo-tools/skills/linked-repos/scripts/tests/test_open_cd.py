"""Tests of open-cd.py's fallback hint: reload the rc, or add the line to it. No shell run.

    python3 -m unittest discover -s plugins/repo-tools/skills/linked-repos/scripts/tests -v
"""

from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location("open_cd", SCRIPTS / "open-cd.py")
oc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(oc)

LINE = "source ~/.local/share/linked-repos/open-cd.sh\n"


class Hint(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_rc_already_sourcing_says_reload(self):
        (self.home / ".zshrc").write_text("export X=1\n" + LINE)
        self.assertIn("run `source ~/.zshrc`", oc.hint(self.home, "/bin/zsh"))

    def test_bash_rc_is_found_too(self):
        (self.home / ".bashrc").write_text(LINE)
        self.assertIn("run `source ~/.bashrc`", oc.hint(self.home, "/bin/zsh"))

    def test_shell_rc_wins_when_both_source_it(self):
        (self.home / ".zshrc").write_text(LINE)
        (self.home / ".bashrc").write_text(LINE)
        self.assertIn("~/.bashrc", oc.hint(self.home, "/usr/local/bin/bash"))

    def test_no_rc_line_says_add_the_linked_file(self):
        (self.home / ".zshrc").write_text("export X=1\n")
        (self.home / ".local/share/linked-repos").mkdir(parents=True)
        (self.home / ".local/share/linked-repos/open-cd.sh").write_text("")
        self.assertEqual(oc.hint(self.home, "/bin/zsh"),
                         "For a real cd, source ~/.local/share/linked-repos/open-cd.sh in your shell rc.")

    def test_no_rc_no_link_points_at_the_script_dir(self):
        self.assertIn(str(oc.FUNCTION), oc.hint(self.home, "/bin/zsh"))


if __name__ == "__main__":
    unittest.main()
