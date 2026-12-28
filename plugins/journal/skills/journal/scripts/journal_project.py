"""The journal of one project: its project file, its labels and its paths.

Everything that differs from one project to the next is in `journal/journal.json` (language, titles,
sections, theme, folders to look at). The skill itself knows no project.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

FOLDER, PROJECT_FILE = "journal", "journal.json"
# The names of the marketplace this skill comes from: they stay the same when it is vendored.
NAMES = Path("repo-kit") / "journal" / "journal"

# How a section is drawn. The kind is also the class of the section in the page: `.s-timeline`.
KINDS = ("summary", "timeline", "gallery", "text", "failures", "quotes", "compare", "figures", "ideas", "todo")

LABELS = {
    "en": {
        "sections": {
            "The day in three sentences": "summary", "The thread": "timeline", "Image batches": "gallery",
            "What failed": "failures", "Quotes": "quotes", "Worth showing": "compare", "Figures": "figures",
            "Ideas": "ideas", "To complete": "todo",
        },
        "days": "The days", "stories": "Stories to tell", "brand": "Logbook", "batch": "Batch",
        "batch_words": r"batch(?:es)?", "range": "to", "and": "and", "images": "images",
        "strip": "The progress, in {n} batches", "strip_label": "Every batch, in order",
        "ready": "Ready to tell", "ready_yes": "yes", "ready_no": "no|not", "day": "Day",
        "missing_file": "File not on this machine:", "other_days": "Other days", "viewer": "Image, full size",
        "previous": "Previous", "next": "Next", "close": "Close",
        "late": "Logbook behind ({days}). Run the journal skill to complete it.",
        "late_agent": "Offer it to the user; do not do it on your own.",
        "no_entry": "no entry", "partial": "written up to {done}, work up to {last}", "up_to_date": "Logbook up to date",
    },
    "fr": {
        "sections": {
            "Le jour en trois phrases": "summary", "Le fil": "timeline", "Les planches": "gallery",
            "Les ratés": "failures", "Les phrases": "quotes", "À montrer": "compare", "Les chiffres": "figures",
            "Idées": "ideas", "À compléter": "todo",
        },
        "days": "Les jours", "stories": "Les histoires à raconter", "brand": "Journal de bord", "batch": "Lot",
        "batch_words": r"lots?", "range": "à", "and": "et", "images": "images",
        "strip": "La progression, en {n} lots", "strip_label": "Toutes les planches, dans l'ordre",
        "ready": "Prête à raconter", "ready_yes": "oui", "ready_no": "non|pas", "day": "Jour",
        "missing_file": "Fichier absent de cette machine :", "other_days": "Autres jours", "viewer": "Image en grand",
        "previous": "Précédente", "next": "Suivante", "close": "Fermer",
        "late": "Journal de bord en retard ({days}). Lancer le skill journal pour le compléter.",
        "late_agent": "Le proposer à l'utilisateur, sans le faire de soi-même.",
        "no_entry": "pas d'entrée", "partial": "écrit jusqu'à {done}, travail jusqu'à {last}", "up_to_date": "Journal à jour",
    },
}


class JournalError(Exception):
    """A problem to show to the user as it is, without a traceback."""


def git(root: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
    if done.returncode:
        raise JournalError(f"git {args[0]}: {done.stderr.strip()}")
    return done.stdout


class Project:
    def __init__(self, root: Path):
        self.root = root
        self.journal = root / FOLDER
        self.file = self.journal / PROJECT_FILE
        if not self.file.is_file():
            raise JournalError(f"no {FOLDER}/{PROJECT_FILE} in {root}: run `init` first")
        try:
            data = json.loads(self.file.read_text(encoding="utf-8"))
        except json.JSONDecodeError as error:
            raise JournalError(f"{self.file}: {error}") from error
        self.data = data
        self.language = data.get("language", "en")
        base = LABELS.get(self.language, LABELS["en"])
        self.labels = {**base, **data.get("labels", {})}
        self.sections = data.get("sections") or base["sections"]
        unknown = sorted(set(self.sections.values()) - set(KINDS))
        if unknown:
            raise JournalError(f"{self.file}: unknown section kind {', '.join(unknown)} (known: {', '.join(KINDS)})")
        self.media = [m.strip("/") for m in data.get("media", [])]
        self.exclude = data.get("exclude", [])
        # The main clone, even from a worktree: untracked images and raw material live there.
        common = git(root, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
        self.main = Path(common).parent

    @classmethod
    def find(cls, start: Path | None = None) -> "Project":
        start = start or Path.cwd()
        return cls(Path(git(start, "rev-parse", "--show-toplevel").strip()))

    def private(self, key: str, default: Path) -> Path:
        """A path for private material: outside the repository, or ignored by git. Never tracked."""
        value = self.data.get(key)
        if not value:
            return default
        path = (self.main / Path(value).expanduser()).resolve()
        if path.is_relative_to(self.main.resolve()):
            ignored = subprocess.run(["git", "check-ignore", "-q", str(path)], cwd=self.main).returncode == 0
            if not ignored:
                raise JournalError(f"{key}: {value} is not ignored by git. It holds private text: add it to .gitignore first")
        return path

    @property
    def material(self) -> Path:
        slug = re.sub(r"[^A-Za-z0-9]+", "-", self.main.name).strip("-").lower()
        digest = hashlib.sha256(str(self.main).encode()).hexdigest()[:8]
        return self.private("material", Path.home() / ".local/state/ai" / NAMES / f"{slug}-{digest}")

    def forbidden(self) -> tuple[list[tuple[str, str]], list[str]]:
        """([(word, where)], problems). The user's own list applies to every project; a project may add one."""
        home = Path(os.environ.get("AI_CONFIG_HOME") or Path.home() / ".config/ai").expanduser()
        own = home / NAMES / "forbidden-words.txt"
        files, problems = [own], []
        if self.data.get("forbidden_words"):
            listed = self.private("forbidden_words", own)
            files.append(listed)
            if not listed.is_file() or not listed.read_text(encoding="utf-8").strip():
                problems.append(f"{listed} is empty or missing: the names never to write are not checked")
        words = []
        for path in files:
            if path.is_file():
                for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                    if line.strip() and not line.startswith("#"):
                        words.append((line.strip(), f"{path.name}, line {number}"))
        return words, problems
