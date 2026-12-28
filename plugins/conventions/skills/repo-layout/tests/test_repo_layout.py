"""Tests for check_layout.py and migrate.py. Run: python3 -m unittest discover -s <this dir>."""
from __future__ import annotations

import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import check_layout  # noqa: E402
import migrate  # noqa: E402

GOOD_ADR = """# ADR 0001 — Use docs/adr

- **Status:** Accepted
- **Date:** 2026-11-26

## Decision

Something.

## Tasks

- [x] Done step
- [ ] Open step
"""

GOOD_AGENTS = """# AGENTS.md

## Where things are

| Path | Role |
|---|---|
| `docs/adr/` | decisions |
| `.ai/` | agent material |

## Decided and built

| Topic | ADR | Built now? |
|---|---|---|
| Layout | 0001 | Partly: 1/2 |
"""


GOOD_PRD = "# PRD 0001 — Invoice export\n\n- **Status:** Draft. To be reviewed.\n- **Date:** 2026-12-28\n\n## Problem\n"
GOOD_IDEA = "# IDEA 0001 — Read it on a phone\n\n- **Status:** Raw\n- **Date:** 2026-12-28\n- **Revisit:** 2027-02-01\n- **Became:** —\n"
WITH_DOCS = GOOD_AGENTS.replace("| `.ai/` |", "| `docs/prd/` | PRDs |\n| `docs/ideas/` | ideas |\n| `.ai/` |")
TODAY = date(2027, 1, 1)


def write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def git_init(root: Path) -> None:
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    subprocess.run(["git", "-C", str(root), "add", "-A"], check=True)


def run_check(root: Path) -> check_layout.Report:
    rep = check_layout.Report(root=str(root))
    entry = check_layout.check_entry(root, rep)
    check_layout.check_okf(root, entry, rep)
    check_layout.check_icm(root, entry, rep)
    check_layout.check_ai(root, rep)
    check_layout.check_adrs(root, rep)
    check_layout.check_records(root, entry, rep, today=TODAY)
    check_layout.check_state(entry, rep)
    return rep


def rules(rep: check_layout.Report, severity: str | None = None) -> set[str]:
    return {f.rule for f in rep.findings if severity is None or f.severity == severity}


class CheckLayoutTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def conforming(self) -> None:
        write(self.root, "AGENTS.md", GOOD_AGENTS)
        write(self.root, "CLAUDE.md", "# CLAUDE.md\n\n@AGENTS.md\n")
        write(self.root, "docs/adr/0001-use-docs-adr.md", GOOD_ADR)
        write(self.root, ".ai/README.md", "| `prompts/` | prompts |\n| `handoff/` | handoffs |\n")
        write(self.root, ".ai/prompts/0001-x.md", "a prompt\n")
        write(self.root, ".ai/handoff/2026-11-26-1200-x.md", "memo\n")
        git_init(self.root)

    def test_conforming_repo_has_no_error_or_warning(self) -> None:
        self.conforming()
        rep = run_check(self.root)
        self.assertEqual(rules(rep, "error") | rules(rep, "warn"), set(), rep.findings)
        self.assertEqual((rep.adrs[0].tasks_done, rep.adrs[0].tasks_total), (1, 2))
        self.assertIn("0001", rep.adrs[0].table_row)

    def test_okf_bundle_is_optional(self) -> None:
        self.conforming()
        rep = run_check(self.root)
        okf = [f for f in rep.findings if f.rule == "ENTRY-06"]
        self.assertEqual([(f.severity, f.path) for f in okf], [("info", "docs/okf")])
        self.assertEqual(rep.okf_dir, "")

    def test_okf_bundle_present_but_not_named(self) -> None:
        self.conforming()
        write(self.root, "docs/okf/index.md", '---\nokf_version: "0.2"\n---\n# demo knowledge bundle\n')
        rep = run_check(self.root)
        self.assertEqual(rep.okf_dir, "docs/okf")
        self.assertEqual([f.severity for f in rep.findings if f.rule == "ENTRY-06"], ["warn"])
        write(self.root, "AGENTS.md", GOOD_AGENTS.replace("| `.ai/` |", "| `docs/okf/` | OKF bundle |\n| `.ai/` |"))
        rep = run_check(self.root)
        self.assertEqual([f for f in rep.findings if f.rule == "ENTRY-06"], [])

    def test_okf_bundle_elsewhere_is_found(self) -> None:
        self.conforming()
        write(self.root, "knowledge/index.md", "---\nokf_version: 0.2\n---\n# x\n")
        write(self.root, "docs/other/index.md", "---\ntitle: not okf\n---\n")
        rep = run_check(self.root)
        self.assertEqual(rep.okf_dir, "knowledge")
        self.assertNotIn("ENTRY-06", rules(rep, "error"))

    def test_icm_workspace_is_optional(self) -> None:
        self.conforming()
        rep = run_check(self.root)
        icm = [f for f in rep.findings if f.rule == "ENTRY-07"]
        self.assertEqual([(f.severity, f.path) for f in icm], [("info", "CONTEXT.md")])
        self.assertEqual(rep.icm_dir, "")

    def test_icm_contract_present_but_not_routed(self) -> None:
        self.conforming()
        write(self.root, "pipeline/01_draft/CONTEXT.md", "# Draft stage\n")
        write(self.root, ".hidden/CONTEXT.md", "# ignored\n")
        rep = run_check(self.root)
        self.assertEqual(rep.icm_dir, "pipeline/01_draft")
        self.assertEqual([f.severity for f in rep.findings if f.rule == "ENTRY-07"], ["warn"])
        write(self.root, "AGENTS.md", GOOD_AGENTS.replace("| `.ai/` |", "| `pipeline/` | stages, each with its `CONTEXT.md` |\n| `.ai/` |"))
        rep = run_check(self.root)
        self.assertEqual([f for f in rep.findings if f.rule == "ENTRY-07"], [])
        self.assertNotIn("ENTRY-07", rules(rep, "error"))

    def test_icm_root_contract(self) -> None:
        self.conforming()
        write(self.root, "CONTEXT.md", "# Workspace\n")
        self.assertEqual(run_check(self.root).icm_dir, ".")

    def test_every_md_under_ai_is_tracked(self) -> None:
        self.conforming()
        write(self.root, ".ai/prompts/0002-new.md", "raw request\n")
        rep = run_check(self.root)
        self.assertIn("AI-07", rules(rep, "error"))
        self.assertNotIn("AI-05", rules(rep))

    def test_ignored_md_under_ai_is_an_error(self) -> None:
        self.conforming()
        write(self.root, ".gitignore", ".ai/explain/\n")
        write(self.root, ".ai/explain/topic/narration.md", "x\n")
        rep = run_check(self.root)
        self.assertEqual([f.path for f in rep.findings if f.rule == "AI-07"], [".gitignore"])

    def test_ignoring_non_md_under_ai_is_fine(self) -> None:
        self.conforming()
        write(self.root, ".gitignore", ".ai/explain/**\n!.ai/explain/**/\n!.ai/explain/**/*.md\n")
        write(self.root, ".ai/explain/topic/index.html", "<p>x</p>\n")
        subprocess.run(["git", "-C", str(self.root), "add", "-A"], check=True)
        rep = run_check(self.root)
        self.assertNotIn("AI-07", rules(rep))

    def test_legacy_layout(self) -> None:
        write(self.root, "AGENT.md", "# AGENT\n\nsee .ai/\n")
        write(self.root, "CLAUDE.md", "@AGENT.md\n")
        write(self.root, ".ai/adr/0001-x.md", "# 0001 — X\n\n- Status: Accepted\n- Date: 2026-01-01\n")
        write(self.root, ".ai/works/a.md", "x\n")
        write(self.root, ".ai/handoff.md", "x\n")
        git_init(self.root)
        rep = run_check(self.root)
        self.assertIn("AI-04", rules(rep, "error"))
        self.assertTrue({"ENTRY-01", "ENTRY-02", "AI-01", "AI-02", "AI-03", "ADR-02", "ADR-04"} <= rules(rep, "warn"))
        self.assertIn("STATE-01", rules(rep, "error"))
        self.assertEqual(rep.adr_dir, ".ai/adr")

    def test_french_adr_header_is_accepted(self) -> None:
        self.conforming()
        write(self.root, "docs/adr/0001-use-docs-adr.md",
              "# ADR 0001 — Titre\n\n- **Statut** : accepté le 2026-11-13\n- **Date** : 2026-11-13\n\n## Tâches\n\n- [x] a\n")
        rep = run_check(self.root)
        self.assertNotIn("ADR-03", rules(rep))
        self.assertTrue(rep.adrs[0].accepted)
        self.assertEqual(rep.adrs[0].tasks_total, 1)

    def test_numbering_gap_and_title_mismatch(self) -> None:
        self.conforming()
        write(self.root, "docs/adr/0003-later.md", GOOD_ADR.replace("0001", "0002"))
        rep = run_check(self.root)
        msgs = [f.message for f in rep.findings]
        self.assertTrue(any("gaps" in m and "0002" in m for m in msgs), msgs)
        self.assertTrue(any("does not match" in m for m in msgs), msgs)

    def test_table_row_prefers_own_cell(self) -> None:
        self.conforming()
        write(self.root, "AGENTS.md", GOOD_AGENTS.replace(
            "| Layout | 0001 | Partly: 1/2 |",
            "| Other | 0000 | see ADR 0001 |\n| Layout | 0001 | Partly: 1/2 |"))
        rep = run_check(self.root)
        self.assertIn("Layout", rep.adrs[0].table_row)

    def test_secret_value_is_not_echoed(self) -> None:
        self.conforming()
        write(self.root, ".ai/prompts/leak.md", "token = abcdefghijklmnopqrstuvwx\n")
        rep = run_check(self.root)
        hits = [f for f in rep.findings if f.rule == "AI-06"]
        self.assertEqual(len(hits), 1)
        self.assertNotIn("abcdefgh", hits[0].message + hits[0].fix)

    def test_prompt_names(self) -> None:
        self.conforming()
        write(self.root, ".ai/prompts/0001-x.prompt.md", "paired\n")
        write(self.root, ".ai/prompts/00XX-draft.md", "x\n")
        write(self.root, ".ai/prompts/0001-other.md", "x\n")
        write(self.root, ".ai/prompts/README.md", "index\n")
        git_init(self.root)
        hits = sorted(f.path for f in run_check(self.root).findings if f.rule == "AI-08")
        self.assertEqual(hits, [".ai/prompts/0001-*", ".ai/prompts/00XX-draft.md"])

    def records(self, *files: tuple[str, str], agents: str = WITH_DOCS) -> list[tuple[str, str, str]]:
        """The PRD-, IDEA- and ENTRY-04 findings of a conforming repository plus these files."""
        self.conforming()
        write(self.root, "AGENTS.md", agents)
        for rel, text in files:
            write(self.root, rel, text)
        self.rep = run_check(self.root)
        return [(f.rule, f.severity, f.path) for f in self.rep.findings
                if f.rule.startswith(("PRD-", "IDEA-", "ENTRY-04"))]

    def test_prd_and_ideas_are_optional(self) -> None:
        self.assertEqual(self.records(agents=GOOD_AGENTS), [])

    def test_good_prd_and_idea(self) -> None:
        self.assertEqual(self.records(("docs/prd/0001-invoice-export.md", GOOD_PRD), ("docs/ideas/0001-phone.md", GOOD_IDEA),
                                      ("docs/ideas/README.md", "# Ideas\n")), [])
        self.assertEqual([(r.kind, r.number) for r in self.rep.records], [("PRD", "0001"), ("IDEA", "0001")])

    def test_folders_not_named_in_agents(self) -> None:
        hits = self.records(("docs/prd/0001-invoice-export.md", GOOD_PRD), ("docs/ideas/0001-phone.md", GOOD_IDEA), agents=GOOD_AGENTS)
        self.assertEqual(hits, [("ENTRY-04", "warn", "AGENTS.md")] * 2)

    def test_unnumbered_idea_and_wrong_title(self) -> None:
        hits = self.records(("docs/ideas/phone.md", GOOD_IDEA), ("docs/ideas/0001-other.md", GOOD_IDEA.replace("IDEA 0001", "IDEA 0002")))
        self.assertEqual(hits, [("IDEA-02", "warn", "docs/ideas/0001-other.md"), ("IDEA-01", "warn", "docs/ideas/phone.md")])

    def test_duplicate_and_gap(self) -> None:
        self.records(("docs/ideas/0002-a.md", GOOD_IDEA.replace("0001", "0002")), ("docs/ideas/0002-b.md", GOOD_IDEA.replace("0001", "0002")))
        msgs = [f.message for f in self.rep.findings if f.rule == "IDEA-04"]
        self.assertEqual(msgs, ["duplicate numbers: 0002", "gaps in numbering: 0001"])

    def test_idea_header(self) -> None:
        hits = self.records(("docs/ideas/0001-a.md", "# IDEA 0001 — A\n\n- **Status:** Accepted\n"))
        self.assertEqual([h[0] for h in hits], ["IDEA-03", "IDEA-03"])

    def test_idea_needs_revisit_or_outcome(self) -> None:
        raw = GOOD_IDEA.replace("2027-02-01", "—")
        promoted = GOOD_IDEA.replace("0001", "0002").replace("Raw", "Promoted")
        done = GOOD_IDEA.replace("0001", "0003").replace("Raw", "Promoted").replace("Became:** —", "Became:** PRD 0001")
        dropped = "# IDEA 0004 — D\n\n- **Status:** Dropped, too costly\n- **Date:** 2026-12-28\n"
        hits = self.records(("docs/ideas/0001-a.md", raw), ("docs/ideas/0002-b.md", promoted),
                            ("docs/ideas/0003-c.md", done), ("docs/ideas/0004-d.md", dropped))
        self.assertEqual(hits, [("IDEA-05", "warn", "docs/ideas/0001-a.md"), ("IDEA-05", "warn", "docs/ideas/0002-b.md")])

    def test_due_idea_is_a_reminder(self) -> None:
        event = GOOD_IDEA.replace("0001", "0002").replace("2027-02-01", "after the trial")
        hits = self.records(("docs/ideas/0001-a.md", GOOD_IDEA.replace("2027-02-01", "2027-01-01")), ("docs/ideas/0002-b.md", event))
        self.assertEqual(hits, [("IDEA-06", "info", "docs/ideas/0001-a.md")])
        self.assertIn("(due)", check_layout.render_text(self.rep))

    def test_french_idea(self) -> None:
        self.assertEqual(self.records(("docs/ideas/0001-a.md",
            "# IDEA 0001 — Sur le téléphone\n\n- **Statut** : Mûrissante\n- **Date** : 2026-12-28\n- **Relire** : après l'essai\n")), [])

    def test_ideas_under_ai_are_misplaced(self) -> None:
        self.conforming()
        write(self.root, ".ai/ideas/0001-a.md", GOOD_IDEA)
        hits = [f for f in run_check(self.root).findings if f.rule == "AI-01"]
        self.assertEqual([(f.severity, f.path) for f in hits], [("warn", ".ai/ideas")])
        self.assertIn("docs/ideas", hits[0].fix)


def commit(root: Path, when: str, *paths: str) -> None:
    env = {**os.environ, "GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when}
    subprocess.run(["git", "-C", str(root), "add", *paths], check=True)
    subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"],
                   check=True, env=env)


class MigrateTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_own_reference(self) -> None:
        self.assertTrue(migrate.own_reference("see `.ai/adr/x`", 5))
        self.assertTrue(migrate.own_reference("[a](../AGENT.md)", 7))
        self.assertTrue(migrate.own_reference(".ai/adr/x", 0))
        self.assertFalse(migrate.own_reference("on-call-team/.ai/adr/x", 13))

    def test_refs_apply_and_exclude(self) -> None:
        write(self.root, "README.md", "ADRs in `.ai/adr/` and on-call-team/.ai/adr/en/.\n")
        write(self.root, "atlas/other.md", "Its ADRs: `.ai/adr/`\n")
        write(self.root, "course.md", "Ours: `.ai/adr/`\nCreate `.ai/adr/0001-tetris.md` in your repo.\n")
        git_init(self.root)
        with contextlib.redirect_stdout(io.StringIO()):
            migrate.cmd_refs(self.root, ".ai/adr/", "docs/adr/", apply=True,
                             exclude=["atlas/*"], keep=["course.md:2"])
        self.assertEqual((self.root / "README.md").read_text(),
                         "ADRs in `docs/adr/` and on-call-team/.ai/adr/en/.\n")
        self.assertEqual((self.root / "atlas/other.md").read_text(), "Its ADRs: `.ai/adr/`\n")
        self.assertEqual((self.root / "course.md").read_text(),
                         "Ours: `docs/adr/`\nCreate `.ai/adr/0001-tetris.md` in your repo.\n")

    def test_prompts_numbered_by_date(self) -> None:
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        write(self.root, ".ai/prompts/zeta.md", "oldest\n")
        write(self.root, ".ai/prompts/zeta.prompt.md", "paired\n")
        commit(self.root, "2026-01-01T10:00:00", ".")
        write(self.root, ".ai/prompts/00XX-alpha.md", "newer\n")
        write(self.root, "docs/a.md", "See `.ai/prompts/zeta.md` and zeta.md.\n")
        commit(self.root, "2026-02-01T10:00:00", ".")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(migrate.cmd_prompts(self.root, apply=False), 0)
        self.assertTrue((self.root / ".ai/prompts/zeta.md").exists())
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            migrate.cmd_prompts(self.root, apply=True)
        names = sorted(p.name for p in (self.root / ".ai/prompts").iterdir())
        self.assertEqual(names, ["0001-zeta.md", "0001-zeta.prompt.md", "0002-alpha.md"])
        self.assertEqual((self.root / "docs/a.md").read_text(),
                         "See `.ai/prompts/0001-zeta.md` and zeta.md.\n")
        self.assertIn("check       docs/a.md:1  bare name zeta.md", out.getvalue())
        with contextlib.redirect_stdout(io.StringIO()):
            migrate.cmd_prompts(self.root, apply=True)
        self.assertEqual(sorted(p.name for p in (self.root / ".ai/prompts").iterdir()), names)

    def test_links(self) -> None:
        write(self.root, "a.md", "[ok](b.md) [bad](missing.md#x) [web](https://x) ```\n")
        write(self.root, "b.md", "```\n[in fence](nope.md)\n```\n")
        git_init(self.root)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = migrate.cmd_links(self.root, as_json=False)
        self.assertEqual(code, 1)
        self.assertIn("missing.md#x", out.getvalue())
        self.assertNotIn("nope.md", out.getvalue())


if __name__ == "__main__":
    unittest.main()
