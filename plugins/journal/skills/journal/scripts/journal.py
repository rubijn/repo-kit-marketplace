#!/usr/bin/env python3
"""Material, checks, reminder and page of a project's logbook (`journal/`).

  journal.py init --language en --title "How X was made" [--intro TEXT]   create journal/
  journal.py missing                      days worked that have no entry, or a late one
  journal.py material YYYY-MM-DD          gather the raw material of a day, outside git
  journal.py verify [YYYY-MM-DD ...]      exact quotes, existing links, forbidden words
  journal.py page [--theme FILE] [--out NAME.html]     build the page to read
  journal.py remind                       one line for a SessionStart hook, or nothing

The material comes from the Claude Code transcripts of the project, from git and from the image
folders of the project file. It holds raw conversations: it never goes into the repository.
Exit codes: 0 done, 1 problems found, 2 cannot run.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import defaultdict
from datetime import datetime, timedelta
from fnmatch import fnmatch
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # python3 -I drops the script dir
from journal_project import FOLDER, LABELS, PROJECT_FILE, JournalError, Project, git  # noqa: E402

# The session that writes an entry goes on a little after it: not late yet.
MARGIN = timedelta(minutes=10)
MEDIA_FILES = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".mp4", ".mov"}
QUOTE = re.compile(r"^> (?:«\s*(.+?)\s*»|“(.+?)”|\"(.+?)\")", re.M)


# --- Transcripts of Claude Code ---

def transcripts(project: Project) -> list[Path]:
    """Every session started in the main clone, in a folder of it, or in one of its worktrees."""
    base = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"
    roots = [project.main] + [Path(line[9:]) for line in git(project.main, "worktree", "list", "--porcelain").splitlines()
                              if line.startswith("worktree ")]
    found = set()
    for root in roots:
        for folder in base.glob(re.sub(r"[^A-Za-z0-9]", "-", str(root)) + "*"):
            for path in folder.glob("*.jsonl"):
                # The folder name is ambiguous (`app` and `app-docs` share a prefix): the session's cwd is not.
                cwd = first_cwd(path)
                if cwd and any(cwd == r or cwd.is_relative_to(r) for r in roots):
                    found.add(path)
    return sorted(found)


def first_cwd(path: Path) -> Path | None:
    with path.open(encoding="utf-8", errors="replace") as lines:
        for line in lines:
            if '"cwd"' in line:
                try:
                    cwd = json.loads(line).get("cwd")
                except json.JSONDecodeError:
                    continue
                if cwd:
                    return Path(cwd)
    return None


def local_time(iso: str) -> datetime:
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone()


def plain(content) -> str:
    if isinstance(content, str):
        return content.strip()
    parts = []
    for block in content or []:
        if block.get("type") == "text":
            parts.append(block["text"])
        elif block.get("type") == "image":
            parts.append("[pasted image]")
    return "\n".join(parts).strip()


def events(project: Project):
    """(time, kind, text), kind being user, choice or agent."""
    for path in transcripts(project):
        seen = set()
        for line in path.read_text(encoding="utf-8", errors="replace").split("\n"):
            try:
                d = json.loads(line)
            except json.JSONDecodeError:  # last line of a session still being written
                continue
            if d.get("isSidechain") or "timestamp" not in d:
                continue
            when, kind, text = local_time(d["timestamp"]), d.get("type"), ""
            if kind == "user":
                result = d.get("toolUseResult")
                if isinstance(result, dict) and result.get("answers"):
                    # Picking an option the agent wrote is not a sentence of the user.
                    options = {o["label"] for q in result.get("questions", []) for o in q.get("options", [])}
                    for question, answer in result["answers"].items():
                        yield when, "choice", f"Question: {question}\nAnswer: {answer}"
                        if isinstance(answer, str) and answer not in options:
                            yield when, "user", answer
                    continue
                if (d.get("origin") or {}).get("kind") != "human" or d.get("isMeta"):
                    continue
                text = plain(d["message"]["content"])
            elif kind == "attachment" and d["attachment"].get("type") == "queued_command":
                if (d["attachment"].get("origin") or {}).get("kind", "human") != "human":
                    continue
                kind, text = "user", plain(d["attachment"].get("prompt", ""))
                if text.startswith("<task-notification>"):
                    continue
            elif kind == "assistant":
                kind, text = "agent", plain(d["message"]["content"])
            if not text:
                continue
            if kind == "user":
                if text in seen and len(text) > 20:  # a queued message is written twice
                    continue
                seen.add(text)
            yield when, kind, text


# --- Commands ---

def day_of(path: Path) -> str:
    return datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d")


def material(project: Project, day: str) -> int:
    lines = [f"# Raw material of {day}", "", "Private: never copy it into the repository. Local times.", "", "## Commits", ""]
    log = git(project.root, "log", "--all", "--no-merges", "--reverse", "--date=format-local:%Y-%m-%d %H:%M", "--format=%ad|%h|%s")
    lines += [f"- {c}" for c in log.splitlines() if c.startswith(day)]

    lines += ["", "## Images and clips of the day", ""]
    by_folder = defaultdict(list)
    for name in project.media:
        for f in (project.main / name).rglob("*"):
            where = f.relative_to(project.main).as_posix()
            if f.suffix.lower() in MEDIA_FILES and not any(fnmatch(where, x) for x in project.exclude) and day_of(f) == day:
                by_folder[f.parent.relative_to(project.main).as_posix()].append(f.name)
    for folder, names in sorted(by_folder.items()):
        more = f" … ({len(names)} files)" if len(names) > 12 else ""
        lines.append(f"- `{folder}/`: {', '.join(sorted(names)[:12])}{more}")

    lines += ["", "## Conversations", ""]
    titles = {"user": "USER", "choice": "CHOICE OFFERED BY THE AGENT", "agent": "agent"}
    for when, kind, text in sorted((e for e in events(project) if e[0].strftime("%Y-%m-%d") == day), key=lambda e: e[0]):
        lines += [f"### {when:%H:%M} {titles[kind]}", "", text, ""]
    out = project.material / f"{day}.md"
    out.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    out.write_text("\n".join(lines), encoding="utf-8")
    out.chmod(0o600)
    print(f"{out} ({out.stat().st_size / 1000:.0f} kB)")
    return 0


def covered(project: Project, day: str) -> datetime | None:
    entry = project.journal / f"{day}.md"
    if not entry.exists():
        return None
    m = re.search(r"^(?:until|jusqu_a): *(\S+)", entry.read_text(encoding="utf-8"), re.M)
    return datetime.fromisoformat(m.group(1)).astimezone() if m else None


def missing(project: Project) -> list[str]:
    since = project.data.get("since", "")
    last: dict[str, datetime] = {}
    for when, kind, text in events(project):
        # A command alone (/clear, /model) is not a day of work.
        if kind in ("user", "choice") and not text.startswith("<"):
            day = when.strftime("%Y-%m-%d")
            if day >= since:
                last[day] = max(when, last.get(day, when))
    out = []
    for day, end in sorted(last.items()):
        done = covered(project, day)
        if done is None:
            out.append(f"{day}: {project.labels['no_entry']}")
        elif end > done + MARGIN:
            out.append(f"{day}: " + project.labels["partial"].format(done=f"{done:%H:%M}", last=f"{end:%H:%M}"))
    return out


def normal(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("’", "'").replace("\u00a0", " ").replace("\u202f", " ")).strip().lower()


def verify(project: Project, days: list[str]) -> int:
    said = normal("\n".join(t for _, kind, t in events(project) if kind == "user"))
    words, errors = project.forbidden()
    entries = [project.journal / f"{d}.md" for d in days] or sorted(project.journal.glob("[0-9]*.md"))
    for entry in [*entries, project.journal / "README.md"]:
        if not entry.is_file():
            errors.append(f"{entry.name}: no such file")
            continue
        body = entry.read_text(encoding="utf-8")
        for groups in QUOTE.findall(body):
            for piece in re.split(r"\[(?:…|\.\.\.)\]", "".join(groups)):
                if normal(piece) not in said:
                    errors.append(f"{entry.name}: quote not found in the conversations: {piece.strip()}")
        for link in re.findall(r"\]\((?!https?:|#)([^)#]+)", body):
            if not (entry.parent / link).exists():
                errors.append(f"{entry.name}: broken link: {link}")
        for name in project.media:
            for path in re.findall(rf"`({re.escape(name)}/[^`*{{…]+)`", body):
                if not (project.main / path).exists():
                    errors.append(f"{entry.name}: no such file: {path}")
        if re.search(r"[\w.+-]+@[\w-]+\.\w+", body):
            errors.append(f"{entry.name}: e-mail address")
        for word, where in words:  # the word itself is not printed
            if re.search(rf"(?<!\w){re.escape(word)}(?!\w)", body, re.I):
                errors.append(f"{entry.name}: forbidden word ({where})")
    if not words and not errors:
        print("note: no list of forbidden words, so names are not checked")
    print("\n".join(errors) or f"{len(entries)} entries checked")
    return 1 if errors else 0


def remind() -> int:
    """SessionStart hook: never an error, and nothing to say in a project without a journal."""
    try:
        project = Project.find(Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path.cwd()))
        if project.data.get("reminder") is False:
            return 0
        today = datetime.now().strftime("%Y-%m-%d")
        late = [d for d in missing(project) if not d.startswith(today)]
        if late:
            message = project.labels["late"].format(days="; ".join(late))
            print(json.dumps({"systemMessage": message, "hookSpecificOutput": {
                "hookEventName": "SessionStart",
                "additionalContext": f"{message} {project.labels['late_agent']}"}}, ensure_ascii=False))
    except Exception:  # noqa: BLE001 - a reminder must never disturb the start of a session
        pass
    return 0


def init(args) -> int:
    root = Path(git(Path.cwd(), "rev-parse", "--show-toplevel").strip())
    folder = root / FOLDER
    if (folder / PROJECT_FILE).exists():
        raise JournalError(f"{FOLDER}/{PROJECT_FILE} already exists")
    labels = LABELS[args.language]
    folder.mkdir(exist_ok=True)
    data = {"language": args.language, "title": args.title, "intro": args.intro, "theme": "style/theme.css",
            "hero": [], "media": [], "since": datetime.now().strftime("%Y-%m-%d"), "sections": labels["sections"]}
    (folder / PROJECT_FILE).write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    readme = folder / "README.md"
    if not readme.exists():
        head = {"en": ("Day", "What happened", "Story", "What carries it", "Days", "Ready?"),
                "fr": ("Jour", "Ce qui s'est passé", "Histoire", "Ce qui la porte", "Jours", "Prête ?")}[args.language]
        readme.write_text(f"# {args.title}\n\n{args.intro}\n\n## {labels['days']}\n\n| {head[0]} | {head[1]} |\n| --- | --- |\n\n"
                          f"## {labels['stories']}\n\n| {' | '.join(head[2:])} |\n| --- | --- | --- | --- |\n", encoding="utf-8")
    ignore, line = root / ".gitignore", f"{FOLDER}/index*.html"
    known = ignore.read_text(encoding="utf-8") if ignore.exists() else ""
    if line not in known.splitlines():
        ignore.write_text(known + ("" if not known or known.endswith("\n") else "\n") + line + "\n", encoding="utf-8")
    print(f"{folder}: {PROJECT_FILE} and README.md written, {line} ignored by git")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("init")
    p.add_argument("--language", choices=sorted(LABELS), required=True)
    p.add_argument("--title", required=True)
    p.add_argument("--intro", default="")
    sub.add_parser("missing")
    sub.add_parser("material").add_argument("days", nargs="+", metavar="YYYY-MM-DD")
    sub.add_parser("verify").add_argument("days", nargs="*", metavar="YYYY-MM-DD")
    p = sub.add_parser("page")
    p.add_argument("--theme", help="a theme to try, relative to journal/")
    p.add_argument("--out", default="index.html", help="file name, written in journal/")
    sub.add_parser("remind")
    args = parser.parse_args(argv)
    if args.command == "remind":
        return remind()
    try:
        if args.command == "init":
            return init(args)
        for day in getattr(args, "days", []):
            datetime.strptime(day, "%Y-%m-%d")
        project = Project.find()
        if args.command == "missing":
            print("\n".join(missing(project)) or project.labels["up_to_date"])
            return 0
        if args.command == "material":
            return max(material(project, d) for d in args.days)
        if args.command == "verify":
            return verify(project, args.days)
        import journal_page  # only here: the reminder does not need it

        return journal_page.write(project, args.theme, args.out)
    except (JournalError, ValueError) as error:
        print(error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
