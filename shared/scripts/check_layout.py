#!/usr/bin/env python3
"""Check a repository against the repository layout rules of references/rules.md.

The rules are in ../references/rules.md; this script checks the ones marked (script).
Stdlib only. Read-only: it never writes to the repository.

Usage:
    check_layout.py [ROOT] [--json]

Exit codes: 0 no error, 1 at least one error, 2 could not run.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import unicodedata
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path

KNOWN_AI_DIRS = {
    "prompts", "handoff", "work", "migrations", "proposals", "resources", "explain",
}
AI_DIR_VARIANTS = {
    "works": "work", "task": "work", "tasks": "work", "todo": "work",
    "proposal": "proposals", "resource": "resources", "migration": "migrations",
    "prompt": "prompts", "handoffs": "handoff",
}
LEGACY_ADR_DIRS = ("adr", "adrs", "decisions")
MISPLACED_AI_DIRS = {"prd": "docs/prd", "prds": "docs/prd", "idea": "docs/ideas", "ideas": "docs/ideas"}
ADR_FILE = re.compile(r"^(\d{4})-([a-z0-9]+(?:-[a-z0-9]+)*)\.md$")
ADR_FILE_LOOSE = re.compile(r"^(\d{4})[-_].+\.md$")
LANG_DIR = re.compile(r"^[a-z]{2}$")
TITLE_GOOD = re.compile(r"^# ADR (\d{4}) — \S")
TITLE_LOOSE = re.compile(r"^#\s+(?:ADR\s+)?(\d{4})\s*[—–:-]\s*\S")
STATUS_LINE = re.compile(r"^\s*[-*]\s*(?:Status|Statut)\s*:\s*(.+)$", re.IGNORECASE)
DATE_LINE = re.compile(r"^\s*[-*]\s*Date\s*:\s*(.+)$", re.IGNORECASE)
ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
TASKS_HEADING = re.compile(r"^##\s+(?:Tasks|Tâches|Taches)\b", re.IGNORECASE)
CHECKBOX = re.compile(r"^\s*[-*]\s+\[([ xX])\]")
STATE_HEADING = re.compile(
    r"^(#{1,6})\s+(?:Decided and built|Décidé et construit|Decide et construit|État d'avancement|Etat d'avancement)\b",
    re.IGNORECASE,
)
STATUS_WORDS = {
    "proposed", "accepted", "superseded", "deprecated", "rejected",
    "propose", "accepte", "remplace", "obsolete", "rejete",
}
ACCEPTED_WORDS = {"accepted", "accepte"}
PROMPT_FILE = re.compile(r"^(\d{4})-(.+?)(?:\.prompt)?\.md$")
HOME_PATH = re.compile(r"(?:/Users/[A-Za-z0-9._-]+/|/home/[a-z0-9._-]+/|[A-Za-z]:\\Users\\)")
SECRET_PATTERNS = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"(?i)\b(?:password|passwd|secret|api[_-]?key|token)\s*[=:]\s*['\"]?[A-Za-z0-9/+_\-]{16,}"),
]
MAX_SCAN_BYTES = 1_000_000
OKF_DEFAULT = "docs/okf"
OKF_VERSION_LINE = re.compile(r"""^okf_version:\s*["']?0\.2["']?\s*$""")
OKF_SEARCH_DEPTH = 3
OKF_SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "vendor", "dist", "build", "target", "__pycache__"}
ICM_CONTRACT = "CONTEXT.md"
ICM_SEARCH_DEPTH = 3
FIELD_LINE = re.compile(r"^\s*[-*]\s*([^\W\d_]+)\s*:\s*(.*)$")
FIELD_NAMES = {"statut": "status", "relire": "revisit", "devenu": "became", "devenue": "became"}
OPEN_IDEA_WORDS = {"raw", "ripening", "brute", "murissante"}
PROMOTED_WORDS = {"promoted", "promue"}


@dataclass(frozen=True)
class RecordKind:
    name: str  # PRD | IDEA: the rule prefix and the word of the title
    folder: str
    statuses: frozenset[str]
    words: str


RECORD_KINDS = (
    RecordKind("PRD", "docs/prd",
               frozenset({"draft", "brouillon"} | STATUS_WORDS),
               "Draft, Proposed, Accepted, Superseded, Deprecated or Rejected"),
    RecordKind("IDEA", "docs/ideas",
               frozenset(OPEN_IDEA_WORDS | PROMOTED_WORDS | {"dropped", "abandonnee"}),
               "Raw, Ripening, Promoted or Dropped"),
)


@dataclass
class Finding:
    rule: str
    severity: str  # error | warn | info
    path: str
    message: str
    fix: str = ""


@dataclass
class Adr:
    number: str
    path: str
    title: str = ""
    status: str = ""
    accepted: bool = False
    tasks_done: int = 0
    tasks_total: int = 0
    has_tasks: bool = False
    table_row: str = ""


@dataclass
class Record:
    kind: str
    number: str
    path: str
    title: str = ""
    status: str = ""
    revisit: str = ""
    due: bool = False


@dataclass
class Report:
    root: str
    entry_file: str = ""
    adr_dir: str = ""
    okf_dir: str = ""
    icm_dir: str = ""
    ai_dirs: list[str] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    adrs: list[Adr] = field(default_factory=list)
    records: list[Record] = field(default_factory=list)

    def add(self, rule: str, severity: str, path: str, message: str, fix: str = "") -> None:
        self.findings.append(Finding(rule, severity, path, message, fix))


def fold(text: str) -> str:
    """Lowercase and strip accents, so 'Accepté' and 'accepte' compare equal."""
    norm = unicodedata.normalize("NFKD", text)
    return "".join(c for c in norm if not unicodedata.combining(c)).lower()


def git(root: Path, *args: str) -> tuple[int, str]:
    try:
        proc = subprocess.run(
            ["git", "-C", str(root), *args], capture_output=True, text=True, check=False
        )
    except FileNotFoundError:
        return 127, ""
    return proc.returncode, proc.stdout


def read_text(path: Path) -> str | None:
    try:
        if path.stat().st_size > MAX_SCAN_BYTES:
            return None
        data = path.read_bytes()
    except OSError:
        return None
    if b"\0" in data[:4096]:
        return None
    return data.decode("utf-8", errors="replace")


def mentions(text: str, name: str) -> bool:
    return re.search(rf"(?<![\w.-]){re.escape(name)}(?![\w-])", text) is not None


# ---------------------------------------------------------------- ENTRY


def check_entry(root: Path, rep: Report) -> str:
    agents = root / "AGENTS.md"
    agent = root / "AGENT.md"
    entry_text = ""
    if agents.is_file():
        rep.entry_file = "AGENTS.md"
        entry_text = agents.read_text(encoding="utf-8", errors="replace")
        if agent.is_file():
            rep.add("ENTRY-01", "warn", "AGENT.md",
                    "both AGENT.md and AGENTS.md exist", "merge AGENT.md into AGENTS.md and delete it")
    elif agent.is_file():
        rep.entry_file = "AGENT.md"
        entry_text = agent.read_text(encoding="utf-8", errors="replace")
        rep.add("ENTRY-01", "warn", "AGENT.md",
                "entry point is AGENT.md; Codex and other tools read AGENTS.md",
                "git mv AGENT.md AGENTS.md, then rewrite references (migrate.py refs AGENT.md AGENTS.md)")
    else:
        rep.add("ENTRY-01", "error", "AGENTS.md", "no AGENTS.md at the repository root",
                "create it from references/templates/AGENTS.template.md")

    claude = root / "CLAUDE.md"
    if not claude.is_file():
        rep.add("ENTRY-02", "error", "CLAUDE.md", "no CLAUDE.md",
                "create it from references/templates/CLAUDE.template.md (it imports @AGENTS.md)")
    else:
        lines = claude.read_text(encoding="utf-8", errors="replace").splitlines()
        stripped = [ln.strip() for ln in lines]
        if "@AGENTS.md" in stripped:
            pass
        elif "@AGENT.md" in stripped:
            rep.add("ENTRY-02", "warn", "CLAUDE.md", "imports @AGENT.md",
                    "change the line to @AGENTS.md when AGENT.md is renamed")
        else:
            rep.add("ENTRY-02", "error", "CLAUDE.md", "does not import the entry point (no `@AGENTS.md` line)",
                    "move shared rules to AGENTS.md and add an `@AGENTS.md` line near the top of CLAUDE.md")
        body = [s for s in stripped if s and not s.startswith("@")]
        if len(body) > 80:
            rep.add("ENTRY-03", "info", "CLAUDE.md",
                    f"{len(body)} non-empty lines besides imports; check that it holds only Claude Code specifics")

    if entry_text:
        if (root / "docs" / "adr").is_dir() and "docs/adr" not in entry_text:
            rep.add("ENTRY-04", "error", rep.entry_file, "does not mention docs/adr/",
                    "add docs/adr/ to its 'where things are' section")
        if (root / ".ai").is_dir() and ".ai/" not in entry_text:
            rep.add("ENTRY-04", "error", rep.entry_file, "does not mention .ai/",
                    "add .ai/ to its 'where things are' section; tools that skip dot-folders will not find it otherwise")
    return entry_text


# ---------------------------------------------------------------- OKF bundle (optional)


def is_okf_index(path: Path) -> bool:
    """True when the file opens with a YAML frontmatter declaring okf_version 0.2."""
    text = read_text(path)
    if not text or not text.startswith("---"):
        return False
    for line in text.splitlines()[1:40]:
        if line.strip() == "---":
            return False
        if OKF_VERSION_LINE.match(line.strip()):
            return True
    return False


def find_okf_bundle(root: Path) -> str:
    """Repository-relative folder of the OKF bundle: docs/okf/ first, else the shallowest
    index.md declaring okf_version 0.2 within OKF_SEARCH_DEPTH levels, else ''."""
    if is_okf_index(root / OKF_DEFAULT / "index.md"):
        return OKF_DEFAULT
    frontier = [root]
    for _ in range(OKF_SEARCH_DEPTH):
        nxt = []
        for folder in frontier:
            try:
                children = sorted(folder.iterdir(), key=lambda p: p.name)
            except OSError:
                continue
            for child in children:
                if child.is_dir() and child.name not in OKF_SKIP_DIRS and not child.name.startswith("."):
                    if is_okf_index(child / "index.md"):
                        return child.relative_to(root).as_posix()
                    nxt.append(child)
        frontier = nxt
    return ""


def check_okf(root: Path, entry_text: str, rep: Report) -> None:
    """ENTRY-06: the OKF documentation bundle is optional, so this rule never reports an error."""
    rep.okf_dir = find_okf_bundle(root)
    if not rep.okf_dir:
        rep.add("ENTRY-06", "info", OKF_DEFAULT,
                "no OKF documentation bundle (optional)",
                "an OKF documentation skill can write one: English files for agents and RAG on contents, stack, build, deploy")
        return
    if entry_text and rep.okf_dir not in entry_text:
        rep.add("ENTRY-06", "warn", rep.entry_file,
                f"does not mention the OKF bundle {rep.okf_dir}/",
                f"add {rep.okf_dir}/ to its 'where things are' section")


# ---------------------------------------------------------------- ICM workspace (optional)


def find_icm_contract(root: Path) -> str:
    """Repository-relative folder of the shallowest ICM contract (a CONTEXT.md), '.' for the
    root, '' when there is none within ICM_SEARCH_DEPTH levels."""
    if (root / ICM_CONTRACT).is_file():
        return "."
    frontier = [root]
    for _ in range(ICM_SEARCH_DEPTH):
        nxt = []
        for folder in frontier:
            try:
                children = sorted(folder.iterdir(), key=lambda p: p.name)
            except OSError:
                continue
            for child in children:
                if child.is_dir() and child.name not in OKF_SKIP_DIRS and not child.name.startswith("."):
                    if (child / ICM_CONTRACT).is_file():
                        return child.relative_to(root).as_posix()
                    nxt.append(child)
        frontier = nxt
    return ""


def check_icm(root: Path, entry_text: str, rep: Report) -> None:
    """ENTRY-07: an ICM workspace is optional, so this rule never reports an error."""
    rep.icm_dir = find_icm_contract(root)
    if not rep.icm_dir:
        rep.add("ENTRY-07", "info", ICM_CONTRACT,
                "no ICM workspace (optional)",
                "the icm-architect skill can design one: folder contracts (CONTEXT.md) that route an agent through the work")
        return
    if entry_text and ICM_CONTRACT not in entry_text:
        where = ICM_CONTRACT if rep.icm_dir == "." else f"{rep.icm_dir}/{ICM_CONTRACT}"
        rep.add("ENTRY-07", "warn", rep.entry_file,
                f"does not route to the ICM contracts ({where})",
                "name the folders that carry a CONTEXT.md in its 'where things are' section")


# ---------------------------------------------------------------- AI


def check_ai(root: Path, rep: Report) -> None:
    ai = root / ".ai"
    if not ai.is_dir():
        rep.add("AI-03", "info", ".ai", "no .ai/ folder", "create .ai/README.md when agents start producing material")
        return

    readme = ai / "README.md"
    readme_text = readme.read_text(encoding="utf-8", errors="replace") if readme.is_file() else ""
    if not readme_text:
        rep.add("AI-03", "warn", ".ai/README.md", "missing",
                "create it from references/templates/ai-README.template.md, one line per subfolder")

    for entry in sorted(ai.iterdir(), key=lambda p: p.name):
        name = entry.name
        if name == ".DS_Store":
            continue
        rel = f".ai/{name}"
        if entry.is_dir():
            rep.ai_dirs.append(name)
            if name in LEGACY_ADR_DIRS:
                rep.add("AI-04", "error", rel, "ADRs are under .ai/",
                        f"git mv {rel} docs/adr, then rewrite references (migrate.py refs {rel}/ docs/adr/)")
                continue
            if name in MISPLACED_AI_DIRS:
                target = MISPLACED_AI_DIRS[name]
                rep.add("AI-01", "warn", rel, f"belongs in {target}/",
                        f"git mv {rel} {target}, then rewrite references (migrate.py refs {rel}/ {target}/)")
                continue
            if name in AI_DIR_VARIANTS:
                canon = AI_DIR_VARIANTS[name]
                rep.add("AI-01", "warn", rel, f"variant of the known folder {canon}/",
                        f"git mv {rel} .ai/{canon} (merge if .ai/{canon} exists)")
            elif name not in KNOWN_AI_DIRS:
                if readme_text and mentions(readme_text, name):
                    rep.add("AI-01", "info", rel, "project-specific folder, described in .ai/README.md")
                else:
                    rep.add("AI-01", "warn", rel, "unknown folder name",
                            "move its content to a known folder, or describe it in .ai/README.md")
            if readme_text and not mentions(readme_text, name):
                rep.add("AI-03", "warn", ".ai/README.md", f"does not describe {name}/",
                        f"add one line for {name}/")
        elif name != "README.md":
            fix = "move it to .ai/handoff/ with a YYYY-MM-DD-HHMM- name" if "handoff" in name.lower() \
                else "move it into the subfolder it belongs to"
            rep.add("AI-02", "warn", rel, "loose file at the root of .ai/", fix)

    check_prompt_names(root, rep)

    # AI-05: versioned
    code, _ = git(root, "rev-parse", "--is-inside-work-tree")
    if code == 0:
        ign, _ = git(root, "check-ignore", "-q", ".ai/__layout_probe__.md")
        if ign == 0:
            rep.add("AI-05", "error", ".gitignore", ".ai/ is git-ignored",
                    "remove the ignore rule; .ai/ must be versioned for the next agent")
        _, untracked = git(root, "ls-files", "--others", "--exclude-standard", "--", ".ai")
        files = [f for f in untracked.splitlines()
                 if f and not f.endswith(".DS_Store") and not f.endswith(".md")]
        if files:
            rep.add("AI-05", "warn", ".ai", f"{len(files)} untracked file(s) under .ai/ (e.g. {files[0]})",
                    "commit them, or ignore them explicitly if they are scratch (never a .md, AI-07)")
        # AI-07: every .md under .ai/ is tracked; none untracked, none ignored
        md_untracked = [f for f in untracked.splitlines() if f.endswith(".md")]
        _, ignored_files = git(root, "ls-files", "--others", "--ignored", "--exclude-standard", "--", ".ai")
        md_ignored = [f for f in ignored_files.splitlines() if f.endswith(".md")]
        if md_untracked:
            rep.add("AI-07", "error", ".ai",
                    f"{len(md_untracked)} untracked .md file(s) under .ai/ (e.g. {md_untracked[0]})",
                    "commit them: every .md under .ai/ is the trail of the work")
        if md_ignored:
            rep.add("AI-07", "error", ".gitignore",
                    f"{len(md_ignored)} git-ignored .md file(s) under .ai/ (e.g. {md_ignored[0]})",
                    "ignore files, not the folder: replace `<dir>/` with `<dir>/**`, `!<dir>/**/`, "
                    "`!<dir>/**/*.md`, then commit them")
        _, ignored = git(root, "ls-files", "--others", "--ignored", "--exclude-standard", "--directory", "--", ".ai")
        ign_list = [f for f in ignored.splitlines() if f and not f.endswith(".DS_Store")]
        if ign_list and ign != 0:
            rep.add("AI-05", "info", ".ai", f"ignored under .ai/: {', '.join(ign_list[:5])}")
    else:
        rep.add("AI-05", "info", ".", "not a git work tree; versioning not checked")

    # AI-06: home paths and secrets. Never echo the matched value.
    for path in sorted(ai.rglob("*")):
        if not path.is_file():
            continue
        text = read_text(path)
        if text is None:
            continue
        rel = path.relative_to(root).as_posix()
        for lineno, line in enumerate(text.splitlines(), 1):
            if HOME_PATH.search(line):
                rep.add("AI-06", "warn", f"{rel}:{lineno}", "local home path",
                        "replace with a repo-relative path or ${VAR}")
            if any(p.search(line) for p in SECRET_PATTERNS):
                rep.add("AI-06", "warn", f"{rel}:{lineno}", "looks like a secret value (not shown)",
                        "remove the value, name the secret instead; rotate it if it was real")


def check_prompt_names(root: Path, rep: Report) -> None:
    """AI-08: `.ai/prompts/NNNN-<slug>.md`, numbered by date, a prompt and its `.prompt.md` paired."""
    prompts = root / ".ai" / "prompts"
    if not prompts.is_dir():
        return
    fix = "python3 -I $S/migrate.py prompts --root . (dry run), then --apply"
    numbers: dict[str, set[str]] = {}
    slugs: dict[str, set[str]] = {}
    for path in sorted(prompts.glob("*.md")):
        if path.name == "README.md" or not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        m = PROMPT_FILE.match(path.name)
        if not m or m.group(1) == "0000":
            rep.add("AI-08", "warn", rel, "prompt not numbered NNNN-<slug>.md by date", fix)
            continue
        numbers.setdefault(m.group(1), set()).add(m.group(2))
        slugs.setdefault(m.group(2), set()).add(m.group(1))
    for number, names in sorted(numbers.items()):
        if len(names) > 1:
            rep.add("AI-08", "warn", f".ai/prompts/{number}-*", f"number {number} used by {', '.join(sorted(names))}",
                    "give each prompt its own number; keep the older one, renumber the newer")
    for slug, nums in sorted(slugs.items()):
        if len(nums) > 1:
            rep.add("AI-08", "warn", f".ai/prompts/*-{slug}", f"{slug} has numbers {', '.join(sorted(nums))}",
                    "a prompt and its .prompt.md share one number")


# ---------------------------------------------------------------- ADR


def parse_adr(path: Path, number: str, root: Path, rep: Report) -> Adr:
    rel = path.relative_to(root).as_posix()
    adr = Adr(number=number, path=rel)
    text = path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    first = next((ln for ln in lines if ln.strip()), "")
    adr.title = first.lstrip("# ").strip()

    m = TITLE_GOOD.match(first)
    if m:
        if m.group(1) != number:
            rep.add("ADR-02", "error", rel, f"title number {m.group(1)} does not match file number {number}",
                    "fix the title or the file name")
    else:
        m = TITLE_LOOSE.match(first)
        if m:
            sev = "error" if m.group(1) != number else "warn"
            msg = "title is not `# ADR NNNN — <title>`" if sev == "warn" else \
                f"title number {m.group(1)} does not match file number {number}"
            rep.add("ADR-02", sev, rel, msg, f"use `# ADR {number} — <title>`")
        else:
            rep.add("ADR-02", "error", rel, "first line is not an ADR title", f"use `# ADR {number} — <title>`")

    status = date = None
    for ln in lines[1:]:
        if ln.startswith("## "):
            break
        clean = ln.replace("**", "")
        sm = STATUS_LINE.match(clean)
        if sm and status is None:
            status = sm.group(1).strip()
        dm = DATE_LINE.match(clean)
        if dm and date is None:
            date = dm.group(1).strip()
    if status is None:
        rep.add("ADR-03", "error", rel, "no status line before the first section", "add `- **Status:** Proposed|Accepted|…`")
    else:
        adr.status = status
        word = fold(re.split(r"[\s,;(.]", status.strip(), maxsplit=1)[0])
        if word not in STATUS_WORDS:
            rep.add("ADR-03", "warn", rel, f"status {status[:40]!r} is not in the vocabulary",
                    "start it with Proposed, Accepted, Superseded, Deprecated or Rejected")
        adr.accepted = word in ACCEPTED_WORDS
    if date is None:
        rep.add("ADR-03", "error", rel, "no date line before the first section", "add `- **Date:** YYYY-MM-DD`")
    elif not ISO_DATE.search(date):
        rep.add("ADR-03", "warn", rel, f"date {date[:30]!r} is not YYYY-MM-DD")

    in_tasks = False
    for ln in lines:
        if ln.startswith("## "):
            in_tasks = bool(TASKS_HEADING.match(ln))
            adr.has_tasks = adr.has_tasks or in_tasks
            continue
        if in_tasks:
            cm = CHECKBOX.match(ln)
            if cm:
                adr.tasks_total += 1
                adr.tasks_done += cm.group(1) in "xX"
    if adr.accepted and (not adr.has_tasks or adr.tasks_total == 0):
        rep.add("ADR-04", "warn", rel, "accepted ADR without a `## Tasks` checklist",
                "add the checklist; tick only what is built (ADR-06)")
    return adr


def check_adr_dir(adr_dir: Path, root: Path, rep: Report, legacy: bool) -> list[Adr]:
    adrs: list[Adr] = []
    stems = {p.stem for p in adr_dir.glob("*.md")}
    for entry in sorted(adr_dir.iterdir(), key=lambda p: p.name):
        name = entry.name
        rel = entry.relative_to(root).as_posix()
        if name == ".DS_Store":
            continue
        if entry.is_dir():
            if LANG_DIR.match(name):
                adrs.extend(check_adr_dir(entry, root, rep, legacy))
            elif name not in stems:
                rep.add("ADR-01", "warn", rel, "folder that is neither a language folder nor an ADR's assets")
            continue
        if name == "README.md":
            continue
        if name == "0000-index.md":
            rep.add("ADR-01", "warn", rel, "index as an ADR number", f"git mv {rel} {adr_dir.relative_to(root).as_posix()}/README.md")
            continue
        m = ADR_FILE.match(name)
        if not m:
            loose = ADR_FILE_LOOSE.match(name)
            if loose:
                rep.add("ADR-01", "warn", rel, "file name is not NNNN-kebab-slug.md", "rename to lowercase kebab-case")
                adrs.append(parse_adr(entry, loose.group(1), root, rep))
            else:
                rep.add("ADR-01", "warn", rel, "not an ADR file", "move it out of the ADR folder, or rename it NNNN-slug.md")
            continue
        adrs.append(parse_adr(entry, m.group(1), root, rep))

    numbers = [a.number for a in adrs if Path(a.path).parent == adr_dir.relative_to(root)]
    dup = sorted({n for n in numbers if numbers.count(n) > 1})
    if dup:
        rep.add("ADR-05", "warn", adr_dir.relative_to(root).as_posix(), f"duplicate numbers: {', '.join(dup)}")
    if numbers:
        ints = sorted({int(n) for n in numbers})
        missing = [f"{i:04d}" for i in range(1, ints[-1] + 1) if i not in ints]
        if missing:
            rep.add("ADR-05", "warn", adr_dir.relative_to(root).as_posix(),
                    f"gaps in numbering: {', '.join(missing[:10])}")
    return adrs


def check_adrs(root: Path, rep: Report) -> None:
    current = root / "docs" / "adr"
    legacy = next(((root / ".ai" / d) for d in LEGACY_ADR_DIRS if (root / ".ai" / d).is_dir()), None)
    if current.is_dir():
        rep.adr_dir = "docs/adr"
        rep.adrs = check_adr_dir(current, root, rep, legacy=False)
        if legacy is not None:
            rep.add("ADR-01", "error", legacy.relative_to(root).as_posix(),
                    "ADRs in two places", "merge the legacy folder into docs/adr/ (renumber on conflict)")
    elif legacy is not None:
        rep.adr_dir = legacy.relative_to(root).as_posix()
        rep.adrs = check_adr_dir(legacy, root, rep, legacy=True)


# ---------------------------------------------------------------- PRD and IDEA (optional)


def is_due(revisit: str, today: date) -> bool:
    """True when the first ISO date of a Revisit line is today or earlier. An event has none."""
    m = ISO_DATE.search(revisit)
    if not m:
        return False
    try:
        return date.fromisoformat(m.group(0)) <= today
    except ValueError:
        return False


def parse_record(path: Path, number: str, kind: RecordKind, root: Path, rep: Report, today: date) -> Record:
    rel = path.relative_to(root).as_posix()
    rec = Record(kind=kind.name, number=number, path=rel)
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    first = next((ln for ln in lines if ln.strip()), "")
    rec.title = first.lstrip("# ").strip()
    m = re.match(rf"^# {kind.name} (\d{{4}}) — \S", first)
    if not m or m.group(1) != number:
        rep.add(f"{kind.name}-02", "warn", rel, f"first line is not `# {kind.name} {number} — <title>`",
                "fix the title, or the file name when the number is wrong")

    fields: dict[str, str] = {}
    for ln in lines[1:]:
        if ln.startswith("## "):
            break
        fm = FIELD_LINE.match(ln.replace("**", ""))
        if fm:
            fields.setdefault(FIELD_NAMES.get(fold(fm.group(1)), fold(fm.group(1))), fm.group(2).strip(" —–-"))
    rec.status = fields.get("status", "")
    rec.revisit = fields.get("revisit", "")
    word = fold(re.split(r"[\s,;(.]", rec.status, maxsplit=1)[0])
    rule = f"{kind.name}-03"
    if not rec.status:
        rep.add(rule, "warn", rel, "no status line before the first section", f"add `- **Status:** {kind.words}`")
    elif word not in kind.statuses:
        rep.add(rule, "warn", rel, f"status {rec.status[:40]!r} is not in the vocabulary", f"start it with {kind.words}")
    if not ISO_DATE.search(fields.get("date", "")):
        rep.add(rule, "warn", rel, "no `Date: YYYY-MM-DD` line before the first section", "add `- **Date:** YYYY-MM-DD`")

    if kind.name == "IDEA":
        if word in PROMOTED_WORDS and not fields.get("became"):
            rep.add("IDEA-05", "warn", rel, "promoted idea that does not say what it became",
                    "add `- **Became:** PRD NNNN` (or the ADR, or the change)")
        elif word in OPEN_IDEA_WORDS and not rec.revisit:
            rep.add("IDEA-05", "warn", rel, "open idea without a revisit line",
                    "add `- **Revisit:** YYYY-MM-DD`, or the event that brings it back")
        elif word in OPEN_IDEA_WORDS and is_due(rec.revisit, today):
            rec.due = True
            rep.add("IDEA-06", "info", rel, f"to read again since {ISO_DATE.search(rec.revisit).group(0)}",
                    "promote it, drop it with the reason, or give it a new date")
    return rec


def check_record_dir(folder: Path, kind: RecordKind, root: Path, rep: Report, today: date) -> list[Record]:
    records: list[Record] = []
    where = folder.relative_to(root).as_posix()
    stems = {p.stem for p in folder.glob("*.md")}
    for entry in sorted(folder.iterdir(), key=lambda p: p.name):
        name = entry.name
        rel = f"{where}/{name}"
        if name in (".DS_Store", "README.md"):
            continue
        if entry.is_dir():
            if LANG_DIR.match(name):
                records.extend(check_record_dir(entry, kind, root, rep, today))
            elif name not in stems:
                rep.add(f"{kind.name}-01", "warn", rel, "folder that is neither a language folder nor a record's assets")
            continue
        m = ADR_FILE.match(name)
        if not m or m.group(1) == "0000":
            rep.add(f"{kind.name}-01", "warn", rel, "file name is not NNNN-kebab-slug.md",
                    "give it the next free number, or move it out of the folder")
            continue
        records.append(parse_record(entry, m.group(1), kind, root, rep, today))

    numbers = [r.number for r in records if Path(r.path).parent == folder.relative_to(root)]
    dup = sorted({n for n in numbers if numbers.count(n) > 1})
    if dup:
        rep.add(f"{kind.name}-04", "warn", where, f"duplicate numbers: {', '.join(dup)}",
                "keep the older one, give the newer the next free number")
    present = {int(n) for n in numbers}
    missing = [f"{i:04d}" for i in range(1, max(present, default=0) + 1) if i not in present]
    if missing:
        rep.add(f"{kind.name}-04", "warn", where, f"gaps in numbering: {', '.join(missing[:10])}",
                "a dropped record keeps its file, with the reason")
    return records


def check_records(root: Path, entry_text: str, rep: Report, today: date | None = None) -> None:
    """PRD- and IDEA- rules. Both folders are optional: nothing is reported when they are absent,
    and never an error when they are present."""
    for kind in RECORD_KINDS:
        folder = root / kind.folder
        if not folder.is_dir():
            continue
        if entry_text and kind.folder not in entry_text:
            rep.add("ENTRY-04", "warn", rep.entry_file, f"does not mention {kind.folder}/",
                    f"add {kind.folder}/ to its 'where things are' section")
        rep.records.extend(check_record_dir(folder, kind, root, rep, today or date.today()))


# ---------------------------------------------------------------- STATE


def check_state(entry_text: str, rep: Report) -> None:
    if not rep.adrs:
        return
    if not entry_text:
        rep.add("STATE-01", "error", "AGENTS.md", "no entry file to hold the 'Decided and built' table")
        return
    lines = entry_text.splitlines()
    start = level = None
    for i, ln in enumerate(lines):
        m = STATE_HEADING.match(ln)
        if m:
            start, level = i, len(m.group(1))
            break
    if start is None:
        rep.add("STATE-01", "error", rep.entry_file, "no 'Decided and built' section",
                "add the section from references/templates/AGENTS.template.md, one row per ADR")
        return
    section: list[str] = []
    for ln in lines[start + 1:]:
        hm = re.match(r"^(#{1,6})\s", ln)
        if hm and len(hm.group(1)) <= level:
            break
        section.append(ln)
    rows = [ln for ln in section if ln.lstrip().startswith("|")]
    if not rows:
        rep.add("STATE-01", "error", rep.entry_file, "'Decided and built' section has no table")
        return
    missing = []
    for adr in rep.adrs:
        # Prefer the row that has a cell holding the number (`0005`, `ADR 0005`, `[0005](…)`);
        # fall back to any row that mentions it, since prose cells cite other ADRs too.
        own = re.compile(rf"^\s*(?:ADR\s*)?\[?{adr.number}\b")
        row = next((r for r in rows if any(own.match(c) for c in r.strip().strip("|").split("|"))), "") \
            or next((r for r in rows if re.search(rf"(?<!\d){adr.number}(?!\d)", r)), "")
        adr.table_row = row.strip()
        if not row:
            missing.append(adr.number)
    if missing:
        rep.add("STATE-02", "warn", rep.entry_file, f"ADRs missing from the table: {', '.join(missing)}",
                "add one row per ADR")


# ---------------------------------------------------------------- output


def render_text(rep: Report) -> str:
    out = [f"repo-layout check — {rep.root}",
           f"entry: {rep.entry_file or '(none)'} | ADR folder: {rep.adr_dir or '(none)'} ({len(rep.adrs)} ADRs)"
           f" | .ai/: {', '.join(rep.ai_dirs) or '(none)'}"
           f" | OKF bundle: {rep.okf_dir + '/' if rep.okf_dir else '(none)'}"
           f" | ICM: {rep.icm_dir + '/' + ICM_CONTRACT if rep.icm_dir else '(none)'}", ""]
    order = {"error": 0, "warn": 1, "info": 2}
    # Collapse repeated findings (same rule, severity and message) into one line with a count.
    groups: dict[tuple[str, str, str], list[Finding]] = {}
    for f in rep.findings:
        key = (f.severity, f.rule, re.sub(r"\b\d{4}\b", "NNNN", f.message))
        groups.setdefault(key, []).append(f)
    for (sev, rule, msg), items in sorted(groups.items(), key=lambda kv: (order[kv[0][0]], kv[0][1], kv[1][0].path)):
        if len(items) > 3:
            nfiles = len({i.path.split(":")[0] for i in items})
            paths = ", ".join(Path(i.path).name for i in items[:3]) + f", … ({len(items)} in {nfiles} file(s))"
            fix = re.sub(r"\b\d{4}\b", "NNNN", items[0].fix)
            line = f"{sev.upper():5}  {rule:9}  {paths}  {msg}"
            if fix:
                line += f"  -> {fix}"
            out.append(line)
            continue
        for f in items:
            line = f"{f.severity.upper():5}  {f.rule:9}  {f.path}  {f.message}"
            if f.fix:
                line += f"  -> {f.fix}"
            out.append(line)
    if rep.adrs:
        out += ["", "ADRs (number, status, tasks ticked/total, row in the state table):"]
        for a in rep.adrs:
            tasks = f"{a.tasks_done}/{a.tasks_total}" if a.has_tasks else "-"
            row = a.table_row if len(a.table_row) <= 140 else a.table_row[:137] + "..."
            out.append(f"  {a.number}  {a.status[:30]:30}  tasks {tasks:6}  {row or '(not in table)'}")
    if rep.records:
        out += ["", "PRDs and ideas (number, status, revisit, title):"]
        for r in rep.records:
            revisit = f"  revisit {r.revisit[:40]}{' (due)' if r.due else ''}" if r.revisit else ""
            out.append(f"  {r.kind:4} {r.number}  {r.status[:30]:30}{revisit}  {r.title}")
    counts = {s: sum(f.severity == s for f in rep.findings) for s in order}
    out += ["", f"Summary: {counts['error']} error(s), {counts['warn']} warning(s), {counts['info']} info"
            " (a line ending in '(N in M file(s))' groups N findings)"]
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("root", nargs="?", default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    root = Path(args.root) if args.root else Path.cwd()
    if not root.is_dir():
        print(f"not a directory: {root}", file=sys.stderr)
        return 2
    code, top = git(root, "rev-parse", "--show-toplevel")
    if args.root is None and code == 0 and top.strip():
        root = Path(top.strip())
    root = root.resolve()

    rep = Report(root=str(root))
    entry_text = check_entry(root, rep)
    check_okf(root, entry_text, rep)
    check_icm(root, entry_text, rep)
    check_ai(root, rep)
    check_adrs(root, rep)
    check_records(root, entry_text, rep)
    check_state(entry_text, rep)

    if args.json:
        print(json.dumps(asdict(rep), indent=2, ensure_ascii=False))
    else:
        print(render_text(rep))
    return 1 if any(f.severity == "error" for f in rep.findings) else 0


if __name__ == "__main__":
    sys.exit(main())
