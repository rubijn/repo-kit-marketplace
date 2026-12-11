# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Check explanation.md against the measurable writing limits of references/style.md.

Counts words per sentence (a numbered list item is a step, everything else a description),
sentences per paragraph, and sentences in the first section ("in short", two at most).
Code blocks are skipped; `inline code` counts as one word. It cannot judge voice, meaning
or vocabulary — those stay a human (or model) read.

    uv run check_text.py explanation.md [--strict]

Exit codes: 0 within limits, 1 limits exceeded, 2 bad input.
"""

from __future__ import annotations

import argparse
import pathlib
import re
import sys

LIMITS = {
    False: {"step": 25, "description": 30, "paragraph": 4},
    True: {"step": 20, "description": 25, "paragraph": 3},
}
IN_SHORT_MAX = 2

STEP = re.compile(r"^\s*\d+[.)]\s+")
BULLET = re.compile(r"^\s*[-*+]\s+")
SENTENCE_END = re.compile(r"(?<=[.!?…])\s+")


def plain(text: str) -> str:
    """Markdown inline syntax out, so only words remain; code spans become one word."""
    text = re.sub(r"`[^`]*`", "CODE", text)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"[*_]{1,3}", "", text)
    return text.strip()


def sentences(text: str) -> list[str]:
    return [s for s in SENTENCE_END.split(plain(text)) if s.strip()]


def blocks(lines: list[str]):
    """Yield (line_no, kind, text, section_index); kind is step, description or paragraph."""
    section = -1
    in_code = False
    paragraph: list[str] = []
    start = 0

    def flush():
        nonlocal paragraph
        if paragraph:
            yield start, "paragraph", " ".join(paragraph), section
        paragraph = []

    for no, raw in enumerate(lines, 1):
        line = raw.rstrip()
        if line.lstrip().startswith("```"):
            yield from flush()
            in_code = not in_code
            continue
        if in_code:
            continue
        if line.startswith("#"):
            yield from flush()
            if line.startswith("## "):
                section += 1
            continue
        body = line.lstrip("> ").rstrip() if line.startswith(">") else line
        if not body.strip():
            yield from flush()
        elif body.lstrip().startswith("|"):
            yield from flush()
            cells = [c.strip() for c in body.strip().strip("|").split("|")]
            if all(re.fullmatch(r":?-{3,}:?", c) for c in cells if c):
                continue
            for cell in cells:
                if cell:
                    yield no, "description", cell, section
        elif STEP.match(body):
            yield from flush()
            yield no, "step", STEP.sub("", body), section
        elif BULLET.match(body):
            yield from flush()
            yield no, "description", BULLET.sub("", body), section
        else:
            if not paragraph:
                start = no
            paragraph.append(body.strip())
    yield from flush()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("file", type=pathlib.Path)
    parser.add_argument("--strict", action="store_true", help="apply the full limits")
    args = parser.parse_args()
    if not args.file.is_file():
        print(f"no such file: {args.file}", file=sys.stderr)
        return 2

    limits = LIMITS[args.strict]
    problems: list[str] = []
    in_short = 0
    total = 0
    for no, kind, text, section in blocks(args.file.read_text(encoding="utf-8").splitlines()):
        found = sentences(text)
        total += len(found)
        if section == 0:
            in_short += len(found)
        if kind == "paragraph" and len(found) > limits["paragraph"]:
            problems.append(f"{args.file.name}:{no}: paragraph of {len(found)} sentences "
                            f"(max {limits['paragraph']})")
        limit = limits["step" if kind == "step" else "description"]
        for sentence in found:
            words = len(sentence.split())
            if words > limit:
                label = "step" if kind == "step" else "description"
                problems.append(f"{args.file.name}:{no}: {words} words (max {limit}, {label}): "
                                f"\"{sentence[:70]}{'…' if len(sentence) > 70 else ''}\"")
    if in_short > IN_SHORT_MAX:
        problems.append(f"first section has {in_short} sentences (max {IN_SHORT_MAX})")

    mode = "strict" if args.strict else "default"
    for problem in problems:
        print(problem)
    print(f"{total} sentences checked, mode {mode}: "
          + (f"{len(problems)} over the limits" if problems else "all within the limits"))
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
