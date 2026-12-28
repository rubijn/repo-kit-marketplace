"""The page to read, built from journal/*.md. The Markdown stays the only source.

The page is rebuilt each time and is not tracked. It reads images and clips where they are in the
repository, so it opens from disk, without a server. Its structure is assets/page.html and its
neutral look assets/base.css; the project's own look is the theme file, loaded after them.
"""
from __future__ import annotations

import html
import re
from pathlib import Path

from journal_project import JournalError, Project

ASSETS = Path(__file__).resolve().parent.parent / "assets"
IMAGES, CLIPS = (".jpg", ".jpeg", ".png", ".gif", ".webp"), (".mp4", ".mov")
CLOCK = r"\d{1,2}(?: h |:)\d\d"
TIME = re.compile(rf"^({CLOCK}(?:(?: (?:à|to) |–|-){CLOCK})?)(?:, (.*))?$", re.S)
TITLE = re.compile(r"^# (\w+) (\d+)(?:er|st|nd|rd|th)? (\w+) \d{4} ?: (.+)$", re.M)


def attr(text: str) -> str:
    return html.escape(text, quote=True)


def blocks(text: str) -> list[tuple]:
    """(h3, t), (p, t), (img, alt, src), (cite, t), (table, rows), (ul, [(t, sub-list)])."""
    out: list[tuple] = []
    for raw in re.split(r"\n\s*\n", text.strip()):
        lines = raw.split("\n")
        head = lines[0]
        image = re.fullmatch(r"!\[([^\]]*)\]\(([^)]+)\)", raw.strip())
        if head.startswith("### "):
            out.append(("h3", head[4:]))
            if lines[1:]:
                out += blocks("\n".join(lines[1:]))
        elif image:
            out.append(("img", image[1], image[2]))
        elif head.startswith(">"):
            out.append(("cite", " ".join(x.lstrip("> ") for x in lines)))
        elif head.startswith("|"):
            cells = [[c.strip() for c in x.strip().strip("|").split("|")] for x in lines]
            if len(lines) < 2 or not re.fullmatch(r"[|\s:-]+", lines[1]):
                raise JournalError(f"table cut by an empty line, or without a header: {head[:80]}")
            out.append(("table", [cells[0], *cells[2:]]))
        elif re.match(r"(- |\d+\. )", head):
            items: list[tuple[str, list[str]]] = []
            for x in lines:
                if re.match(r"(- |\d+\. )", x):
                    items.append((re.sub(r"^(- |\d+\. )", "", x), []))
                elif re.match(r"\s+- ", x):
                    items[-1][1].append(x.strip()[2:])
                elif items[-1][1]:
                    items[-1][1][-1] += " " + x.strip()
                else:
                    items[-1] = (items[-1][0] + " " + x.strip(), items[-1][1])
            out.append(("ul", items))
        elif raw.strip():
            out.append(("p", " ".join(x.strip() for x in lines)))
    return out


def split_sections(text: str) -> dict[str, str]:
    parts = re.split(r"^## (.+)$", text, flags=re.M)
    return {t.strip(): body for t, body in zip(parts[1::2], parts[2::2])}


def bold_head(text: str) -> tuple[str, str]:
    m = re.match(r"\*\*(.+?)\*\*\s*:?\s*(.*)", text, re.S)
    if not m or m[2].startswith(","):  # the bold is part of the sentence
        return "", text
    return m[1].rstrip("."), m[2][:1].upper() + m[2][1:]


def batches(items: list[tuple]) -> dict[int, tuple[str, list[str]]]:
    """Batch number -> (image, table row)."""
    found = {}
    for b in items:
        if b[0] == "table":
            for row in b[1][1:]:
                m = re.match(r"\[(\d+)\]\(([^)]+)\)", row[0])
                if m:
                    found[int(m[1])] = (m[2], row + [""] * (4 - len(row)))
    return found


class Page:
    def __init__(self, project: Project):
        self.project, self.labels = project, project.labels
        self.absent = 0

    # --- Inline text ---

    def line(self, text: str) -> str:
        """Code, links, bold. A linked image opens in the viewer."""
        codes: list[str] = []

        def keep(m):
            codes.append(m[1])
            return f"\0{len(codes) - 1}\0"

        text = re.sub(r"`([^`]+)`", keep, text)
        if self.project.language == "fr":
            # No guillemet or « ; » alone at the start of a line, no « 1 h » cut from « 20 ».
            text = re.sub(r" (?=[»;:?!])|(?<=«) |(?<=\d) (?=h\b)|(?<=\d h) (?=\d)", "\u00a0", text)
        text = attr(text)

        def target(m):
            href = re.sub(r"^(\d{4}-\d\d-\d\d)\.md$", r"#\1", m[2])
            if href.startswith("#"):
                return f'<a href="{href}">{m[1]}</a>'
            if re.match(r"(?!https?:)[a-z][a-z0-9+.-]*:", href, re.I):  # javascript:, data:
                return m[1]
            view = " data-view" if href.lower().endswith(IMAGES) else ""
            return f'<a href="{href}"{view} target="_blank" rel="noopener">{m[1]}</a>'

        text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", target, text)
        text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
        return re.sub(r"\0(\d+)\0", lambda m: f"<code>{html.escape(codes[int(m[1])])}</code>", text)

    def exists(self, src: str) -> bool:
        return (self.project.journal / src).exists()

    def media(self, src: str, alt: str) -> str:
        alt = attr(re.sub(r"[`*]", "", alt))
        if not self.exists(src):
            self.absent += 1
            return f'<p class="absent">{self.labels["missing_file"]} <code>{html.escape(src)}</code></p>'
        src_ = attr(src)
        if src.lower().endswith(CLIPS):
            return f'<video src="{src_}" controls muted loop playsinline preload="metadata" aria-label="{alt}"></video>'
        return (f'<a class="view" href="{src_}" data-view data-caption="{alt}">'
                f'<img src="{src_}" alt="{alt}" loading="lazy" decoding="async"></a>')

    # --- One renderer per section kind ---

    def simple(self, b: tuple) -> str:
        kind = b[0]
        if kind == "h3":
            return f"<h3>{self.line(b[1])}</h3>"
        if kind == "p":
            return f"<p>{self.line(b[1])}</p>"
        if kind == "img":
            return f"<figure>{self.media(b[2], b[1])}<figcaption>{self.line(b[1])}</figcaption></figure>"
        if kind == "cite":
            return f"<blockquote>{self.line(b[1])}</blockquote>"
        if kind == "table":
            head = "".join(f"<th>{self.line(c)}</th>" for c in b[1][0])
            body = "".join("<tr>" + "".join(f"<td>{self.line(c)}</td>" for c in r) + "</tr>" for r in b[1][1:])
            return f'<div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'
        return "<ul>" + "".join(f"<li>{self.line(t)}{self.sub(s)}</li>" for t, s in b[1]) + "</ul>"

    def sub(self, items: list[str]) -> str:
        return "<ul>" + "".join(f"<li>{self.line(x)}</li>" for x in items) + "</ul>" if items else ""

    def text(self, items: list[tuple], _=None) -> str:
        return "".join(self.simple(b) for b in items)

    def batches_named(self, text: str) -> list[int]:
        w = self.labels
        numbers: list[int] = []
        for m in re.finditer(rf"\b{w['batch_words']} (\d+)(?: ({w['range']}|{w['and']}) (\d+))?", text, re.I):
            a, z = int(m[1]), int(m[3] or m[1])
            numbers += range(a, z + 1) if m[2] == w["range"] else sorted({a, z})
        return list(dict.fromkeys(numbers))

    def timeline(self, items: list[tuple], known: dict) -> str:
        shown = {b[2] for b in items if b[0] == "img"}
        out = []
        for b in items:
            if b[0] != "ul":
                out.append(self.simple(b))
                continue
            out.append('<ol class="timeline">')
            for text, subs in b[1]:
                title, rest = bold_head(text)
                m = TIME.match(title)
                when, title = (m[1], m[2] or "") if m else ("", title)
                views = ""
                for n in self.batches_named(title or rest):
                    src = known.get(n, ("",))[0]
                    if src and src not in shown:
                        shown.add(src)
                        name = f"{self.labels['batch']} {n:02d}"
                        views += f'<div class="thumb">{self.media(src, name)}<span>{name}</span></div>'
                when = when.replace(" h ", "\u00a0h\u00a0")  # never « 10 » cut from « h 19 »
                head = f"<h4>{self.line(title[0].upper() + title[1:])}</h4>" if title else ""
                views = f'<div class="thumbs">{views}</div>' if views else ""
                out.append(f'<li><time>{when}</time><div class="step">{head}<p>{self.line(rest)}</p>{self.sub(subs)}{views}</div></li>')
            out.append("</ol>")
        return "".join(out)

    def gallery(self, items: list[tuple], _=None) -> str:
        out = []
        for b in items:
            found = batches([b])
            if not found:
                out.append(self.simple(b))
                continue
            out.append('<div class="gallery">')
            for n, (src, r) in found.items():
                name = f"{self.labels['batch']} {n:02d}"
                count = f"{r[1]} {self.labels['images']}" if r[1].isdigit() else r[1]
                out.append(f'<article>{self.media(src, f"{name}: {r[2]}")}<h3>{name}<small>{self.line(count)}</small></h3>'
                           f'<p>{self.line(r[2])}</p><p class="verdict">{self.line(r[3])}</p></article>')
            out.append("</div>")
        return "".join(out)

    def quotes(self, items: list[tuple], _=None) -> str:
        out, i = ['<div class="quotes">'], 0
        while i < len(items):
            if items[i][0] != "cite":
                out.append(self.simple(items[i]))
                i += 1
                continue
            context = ""
            if i + 1 < len(items) and items[i + 1][0] == "p":
                context = f"<figcaption>{self.line(items[i + 1][1])}</figcaption>"
            out.append(f"<figure><blockquote>{self.line(items[i][1])}</blockquote>{context}</figure>")
            i += 2 if context else 1
        return "".join(out) + "</div>"

    def compare(self, items: list[tuple], _=None) -> str:
        roots = "|".join(re.escape(m) for m in self.project.media) or r"(?!)"
        out = []
        for b in items:
            if b[0] != "table":
                out.append(self.simple(b))
                continue
            for row in b[1][1:]:
                out.append('<div class="pair">')
                for role, cell in zip(b[1][0], row):
                    m = re.search(rf"\]\(([^)]+)\)|`((?:{roots})/[^`]+)`", cell)
                    src = (m[1] or f"../{m[2]}") if m else ""
                    caption = re.sub(r"\s*:\s*(\[[^\]]*\]\([^)]*\)|`[^`]*`)\s*$", "", cell)
                    view = self.media(src, caption) if src.lower().endswith(IMAGES + CLIPS) else ""
                    out.append(f"<figure><b>{self.line(role)}</b>{view}<figcaption>{self.line(caption)}</figcaption></figure>")
                out.append("</div>")
        return "".join(out)

    def cards(self, items: list[tuple], _=None) -> str:
        out = []
        for b in items:
            if b[0] != "ul":
                out.append(self.simple(b))
                continue
            out.append('<ul class="notes">')
            for text, subs in b[1]:
                title, rest = bold_head(text)
                head = f"<h3>{self.line(title)}</h3>" if title else ""
                out.append(f"<li>{head}<p>{self.line(rest)}</p>{self.sub(subs)}</li>")
            out.append("</ul>")
        return "".join(out)

    def figures(self, items: list[tuple], _=None) -> str:
        number = r"(?<![\w&#/.-])(\d{1,3}(?:[ \u00a0\u202f]\d{3})+|\d+(?:[.,]\d+)*)(?![\w;/.-]*[\"<=])"
        # Only in the text, never inside a tag.
        return re.sub(r">([^<]+)", lambda m: ">" + re.sub(number, r"<b>\1</b>", m[1]), self.text(items))

    # --- The page ---

    def day(self, path: Path) -> dict:
        text = re.sub(r"\A---.*?---\n", "", path.read_text(encoding="utf-8"), flags=re.S)
        m = TITLE.search(text)
        if not m:
            raise JournalError(f"{path.name}: title expected as « # Tuesday 22 December 2026: … »")
        sections = {title: blocks(body) for title, body in split_sections(text[m.end():]).items()}
        kinds = {title: self.project.sections.get(title, "text") for title in sections}
        of = lambda kind: [b for title, k in kinds.items() if k == kind for b in sections[title]]  # noqa: E731
        known = batches(of("gallery"))
        draw = {"timeline": self.timeline, "gallery": self.gallery, "quotes": self.quotes, "compare": self.compare,
                "failures": self.cards, "ideas": self.cards, "figures": self.figures}
        body = "".join(
            f'<section class="s-{kinds[title]}"><h2>{self.line(title)}</h2>{draw.get(kinds[title], self.text)(items, known)}</section>'
            for title, items in sections.items() if kinds[title] != "summary")
        images = [b[2] for b in of("timeline") if b[0] == "img"] + [src for src, _ in known.values()]
        return {"id": path.stem, "weekday": m[1], "number": m[2], "month": m[3], "title": m[4][0].upper() + m[4][1:],
                "batches": known, "lead": self.text(of("summary")), "body": body,
                "cover": next((i for i in images if self.exists(i)), "")}

    def counts(self, header: list[str], row: list[str]) -> str:
        """Columns after the second one are counts: « 78 images · 1 panel »."""
        out = []
        for name, value in zip(header[2:], row[2:]):
            if value not in ("", "0", "—"):
                name = name.lower()
                out.append(f"{value} {name[:-1] if value == '1' and name.endswith('s') else name}")
        return f"<small>{' · '.join(self.line(x) for x in out)}</small>" if out else ""

    def build(self, theme: str | None) -> str:
        project, labels, data = self.project, self.labels, self.project.data
        days = [self.day(f) for f in sorted(project.journal.glob("[0-9]*.md"))]
        readme = project.journal / "README.md"
        index = split_sections(readme.read_text(encoding="utf-8")) if readme.exists() else {}
        rows, header = {}, []
        for b in blocks(index.get(labels["days"], "")):
            if b[0] == "table":
                header = b[1][0]
                for r in b[1][1:]:
                    m = re.search(r"\((\d{4}-\d\d-\d\d)\.md\)", r[0])
                    if m:
                        rows[m[1]] = r

        menu, cards, pages, strip = [], [], [], []
        for i, d in enumerate(days):
            row = rows.get(d["id"], ["", d["title"]])
            menu.append(f'<a href="#{d["id"]}"><b>{d["number"]}</b><span>{self.line(d["title"])}</span></a>')
            cover = f'<img src="{attr(d["cover"])}" alt="" loading="lazy">' if d["cover"] else ""
            cards.append(f'<a class="card{"" if cover else " bare"}" href="#{d["id"]}"><div class="date"><b>{d["number"]}</b>'
                         f'{d["weekday"]}</div>{cover}<h3>{self.line(row[1])}</h3>{self.counts(header, row)}</a>')

            def near(j: int, rel: str, text: str) -> str:
                if not 0 <= j < len(days):
                    return "<span></span>"
                return f'<a href="#{days[j]["id"]}" rel="{rel}">{text.format(days[j]["number"] + " " + days[j]["month"])}</a>'

            pages.append(f'<article class="day" id="{d["id"]}"><header><div class="number">{d["number"]}</div><div>'
                         f'<p class="when">{d["weekday"]} {d["number"]} {d["month"]}</p><h1>{self.line(d["title"])}</h1>'
                         f'<div class="lead">{d["lead"]}</div></div></header>{d["body"]}'
                         f'<nav class="next" aria-label="{attr(labels["other_days"])}">{near(i - 1, "prev", "← {}")}'
                         f'{near(i + 1, "next", "{} →")}</nav></article>')
            for n, (src, r) in d["batches"].items():
                caption = f"{labels['batch']} {n:02d}: {r[2]}"
                strip.append(f'<figure>{self.media(src, caption)}'
                             f'<figcaption><b>{n:02d}</b> {self.line(r[2])}</figcaption></figure>')

        stories = []
        for b in blocks(index.get(labels["stories"], "")):
            if b[0] == "table":
                for r in (r + [""] * (4 - len(r)) for r in b[1][1:]):
                    ready = r[3].lower()
                    state = ("ready" if re.match(labels["ready_yes"], ready) else
                             "waiting" if re.match(labels["ready_no"], ready) else "started")
                    when = f"{labels['day']} {self.line(r[2])}" if r[2] not in ("", "—") else ""
                    stories.append(f'<li class="{state}"><h3>{self.line(r[0])}</h3><p>{self.line(r[1])}</p><p class="state">'
                                   f'{labels["ready"] if state == "ready" else self.line(r[3])}<span>{when}</span></p></li>')

        hero = "".join(f'<img src="{attr(h["src"])}" alt="{attr(h.get("alt", ""))}">' for h in data.get("hero", []))
        theme = theme or data.get("theme", "")
        if theme and not (project.journal / theme).is_file():
            if theme != "style/theme.css":
                raise JournalError(f"theme not found: {project.journal / theme}")
            theme = ""  # the default place, not written yet: the neutral look
        section = lambda cls, title, body: f'<section class="{cls}"><h2>{title}</h2>{body}</section>' if body else ""  # noqa: E731
        strip_html = (f'<div class="strip" tabindex="0" role="region" aria-label="{attr(labels["strip_label"])}">{"".join(strip)}</div>'
                      if strip else "")
        values = {
            "LANG": attr(project.language), "TITLE": attr(data.get("title", labels["brand"])),
            "HEADING": self.line(data.get("heading") or data.get("title", labels["brand"])), "INTRO": self.line(data.get("intro", "")),
            "BRAND": self.line(labels["brand"]), "BASE": (ASSETS / "base.css").read_text(encoding="utf-8"),
            # Linked, not inlined: url() stays relative to the theme, and a reload shows an edit.
            "THEME": f'<link rel="stylesheet" href="{attr(theme)}">' if theme else "",
            "HERO": f'<div class="hero">{hero}</div>' if hero else "", "MENU": "".join(menu),
            "DAYS_LABEL": attr(labels["days"]),
            "CARDS": section("days", labels["days"], f'<div class="cards">{"".join(cards)}</div>' if cards else ""),
            "STRIP": section("progress", labels["strip"].format(n=len(strip)), strip_html),
            "STORIES": section("told", labels["stories"], f'<ul class="stories">{"".join(stories)}</ul>' if stories else ""),
            "DAYS": "".join(pages), "VIEWER": attr(labels["viewer"]), "PREVIOUS": labels["previous"],
            "NEXT": labels["next"], "CLOSE": labels["close"],
        }
        # One pass, so that a {{NAME}} written in an entry is never replaced.
        return re.sub(r"\{\{([A-Z_]+)\}\}", lambda m: values[m[1]], (ASSETS / "page.html").read_text(encoding="utf-8"))


def write(project: Project, theme: str | None = None, out: str = "index.html") -> int:
    if not re.fullmatch(r"index[\w.-]*\.html", out):
        raise JournalError("--out is a file name written in journal/, such as index-draft.html")
    page = Page(project)
    text = page.build(theme)
    path = project.journal / out
    path.write_text(text, encoding="utf-8")
    days = text.count('<article class="day"')
    print(f"{path} ({days} days, {page.absent} missing files)")
    return 0
