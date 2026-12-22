# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright==1.62.0"]
# ///
"""Headless check of a self-contained HTML file: screenshots, console errors, interactions.

Shared by explain-diagram, explain-webpage and adr-explain. Opens FILE in headless Chromium
for each view, scrolls it one viewport at a time and saves a screenshot per slice, collects
console errors, page errors and failed requests, flags Mermaid syntax errors, horizontal
overflow and overlapping SVG labels (a label under `visibility: hidden` is not counted). With
--exercise, it also drives every control visible when the page opens, once (click, range
min/max, select last option), and checks the screen changed; a control that an earlier one hid
is skipped.

    uv run render.py FILE.html --out-dir DIR [--views desktop-light,mobile-dark] [--exercise]

Writes DIR/<view>-NN.png, DIR/interact-NN.png and DIR/report.json, prints a summary.
Exit codes: 0 clean, 1 problems found, 2 bad input, 4 no browser available.

Playwright is pinned so the browser revision it expects stays stable; when that browser
is not downloaded, the installed Google Chrome or Edge is used instead. Nothing is ever
downloaded by this script.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import sys

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

VIEWS = {
    "desktop": {"viewport": {"width": 1440, "height": 900}},
    "mobile": {"viewport": {"width": 390, "height": 844}, "is_mobile": True, "has_touch": True},
}
MAX_SLICES = 12
MAX_CONTROLS = 40

# Runs in the page once rendering settled. Returns layout findings, never page content.
LAYOUT_PROBE = """() => {
  const out = {overflow: 0, mermaidErrors: 0, overlaps: [], textOutside: []};
  out.overflow = document.documentElement.scrollWidth - window.innerWidth;
  for (const svg of document.querySelectorAll('svg')) {
    if ((svg.textContent || '').includes('Syntax error in text')) out.mermaidErrors++;
    const box = svg.getBoundingClientRect();
    const labels = [...svg.querySelectorAll('text, foreignObject')]
      .map(el => ({el, r: el.getBoundingClientRect(), t: (el.textContent || '').trim()}))
      .filter(x => x.t && x.r.width > 0 && x.r.height > 0 &&
                   getComputedStyle(x.el).visibility !== 'hidden');
    for (const x of labels) {
      if (x.r.left < box.left - 2 || x.r.right > box.right + 2 ||
          x.r.top < box.top - 2 || x.r.bottom > box.bottom + 2) out.textOutside.push(x.t.slice(0, 40));
    }
    for (let i = 0; i < labels.length; i++) for (let j = i + 1; j < labels.length; j++) {
      const a = labels[i], b = labels[j];
      if (a.el.contains(b.el) || b.el.contains(a.el)) continue;
      const w = Math.min(a.r.right, b.r.right) - Math.max(a.r.left, b.r.left);
      const h = Math.min(a.r.bottom, b.r.bottom) - Math.max(a.r.top, b.r.top);
      if (w <= 0 || h <= 0) continue;
      const smaller = Math.min(a.r.width * a.r.height, b.r.width * b.r.height);
      if (w * h > 0.3 * smaller) out.overlaps.push(`${a.t.slice(0, 30)} / ${b.t.slice(0, 30)}`);
    }
  }
  return out;
}"""

# Waits for Mermaid blocks to be replaced by SVG (or for the timeout) and for web fonts.
SETTLE = """async (timeoutMs) => {
  const start = Date.now();
  const pending = () => [...document.querySelectorAll('.mermaid, pre.mermaid')]
    .filter(el => !el.querySelector('svg')).length;
  while (pending() && Date.now() - start < timeoutMs) await new Promise(r => setTimeout(r, 100));
  if (document.fonts) await document.fonts.ready;
  return pending();
}"""

CONTROLS = ("button, [role=button], input:not([type=hidden]), select, summary, "
            "[onclick], [data-action]")


def launch(pw):
    """Bundled Chromium first, then a locally installed browser. Never downloads."""
    attempts = [("bundled chromium", {}), ("Google Chrome", {"channel": "chrome"}),
                ("Microsoft Edge", {"channel": "msedge"})]
    for label, kwargs in attempts:
        try:
            return pw.chromium.launch(**kwargs), label
        except PlaywrightError as exc:
            if "Executable doesn't exist" not in str(exc) and "is not found" not in str(exc):
                raise
    return None, None


def describe(handle) -> str:
    return handle.evaluate("""el => {
      const name = el.getAttribute('aria-label') || el.id || el.name ||
                   (el.textContent || '').trim().slice(0, 30) || el.type || '';
      return `${el.tagName.toLowerCase()}${el.type ? '[' + el.type + ']' : ''} "${name}"`;
    }""")


def actions_for(handle) -> list[tuple[str, str]]:
    """The interaction(s) to try on one control: (label, kind)."""
    tag, kind = handle.evaluate("el => [el.tagName.toLowerCase(), (el.type || '').toLowerCase()]")
    if tag == "input" and kind == "range":
        return [("range → min", "min"), ("range → max", "max")]
    if tag == "input" and kind == "number":
        return [("number → max", "max")]
    if tag == "input" and kind in ("checkbox", "radio", "button", "submit", "reset"):
        return [("click", "click")]
    if tag in ("input", "textarea"):
        return []  # free text: no meaningful generic value to type
    if tag == "select":
        return [("select last option", "last")]
    return [("click", "click")]


def act(page, handle, kind: str) -> None:
    if kind == "click":
        handle.click(timeout=3000)
    elif kind in ("min", "max"):
        handle.evaluate("""(el, which) => {
          const v = el.getAttribute(which);
          el.value = v !== null ? v : (which === 'min' ? (el.type === 'range' ? 0 : el.value) : 100);
          el.dispatchEvent(new Event('input', {bubbles: true}));
          el.dispatchEvent(new Event('change', {bubbles: true}));
        }""", kind)
    elif kind == "last":
        handle.evaluate("""el => {
          el.selectedIndex = el.options.length - 1;
          el.dispatchEvent(new Event('input', {bubbles: true}));
          el.dispatchEvent(new Event('change', {bubbles: true}));
        }""")
    page.wait_for_timeout(400)


def shoot(page, path: pathlib.Path) -> str:
    data = page.screenshot(path=str(path))
    return hashlib.sha256(data).hexdigest()


def exercise(page, out_dir: pathlib.Path, errors: list[str]) -> list[dict]:
    results = []
    handles = [h for h in page.query_selector_all(CONTROLS) if h.is_visible() and h.is_enabled()]
    if len(handles) > MAX_CONTROLS:
        errors.append(f"WARN {len(handles)} controls found, only the first {MAX_CONTROLS} exercised")
    n = 0
    for handle in handles[:MAX_CONTROLS]:
        name = describe(handle)
        steps = actions_for(handle)
        if not steps:
            results.append({"control": name, "action": "skipped (free-text input)", "changed": None})
            continue
        if not handle.is_visible():
            # an earlier control hid it (a before/after switch, a closed panel): not a failure
            results.append({"control": name, "action": "skipped (hidden by an earlier control)",
                            "changed": None})
            continue
        for label, kind in steps:
            n += 1
            shot = out_dir / f"interact-{n:02d}.png"
            try:
                handle.scroll_into_view_if_needed(timeout=3000)
                page.wait_for_timeout(150)
                before = hashlib.sha256(page.screenshot()).hexdigest()
                seen = len(errors)
                act(page, handle, kind)
                after = shoot(page, shot)
            except PlaywrightError as exc:
                errors.append(f"ERROR interaction {label} on {name} failed: {str(exc).splitlines()[0]}")
                continue
            new_errors = errors[seen:]
            results.append({"control": name, "action": label, "screenshot": shot.name,
                            "changed": before != after, "errors": new_errors})
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("file", type=pathlib.Path, help="self-contained HTML file")
    parser.add_argument("--out-dir", type=pathlib.Path, required=True, help="where screenshots and report.json go")
    parser.add_argument("--views", default="desktop-light",
                        help="comma list of <desktop|mobile>-<light|dark> (default: desktop-light)")
    parser.add_argument("--exercise", action="store_true", help="drive every visible control once (first view)")
    parser.add_argument("--settle-ms", type=int, default=8000, help="max wait for Mermaid/CDN rendering")
    args = parser.parse_args()

    if not args.file.is_file():
        print(f"no such file: {args.file}", file=sys.stderr)
        return 2
    views = []
    for raw in args.views.split(","):
        size, _, scheme = raw.strip().partition("-")
        if size not in VIEWS or scheme not in ("light", "dark"):
            print(f"bad view {raw!r}: expected desktop|mobile - light|dark", file=sys.stderr)
            return 2
        views.append((raw.strip(), size, scheme))
    args.out_dir.mkdir(parents=True, exist_ok=True)
    for old in list(args.out_dir.glob("*.png")):
        old.unlink()

    report: dict = {"file": str(args.file.resolve()), "views": {}, "interactions": []}
    problems: list[str] = []
    with sync_playwright() as pw:
        browser, label = launch(pw)
        if browser is None:
            print("No Chromium available: neither the Playwright browser nor Google Chrome / Edge.\n"
                  "Ask the user before downloading one (~150 MB):\n"
                  "  uv run --with playwright==1.62.0 playwright install chromium", file=sys.stderr)
            return 4
        report["browser"] = label
        for index, (name, size, scheme) in enumerate(views):
            context = browser.new_context(color_scheme=scheme, **VIEWS[size])
            page = context.new_page()
            errors: list[str] = []
            page.on("console", lambda m, e=errors: e.append(f"ERROR console: {m.text}") if m.type == "error" else None)
            page.on("pageerror", lambda exc, e=errors: e.append(f"ERROR page: {exc}"))
            page.on("requestfailed", lambda r, e=errors: e.append(f"ERROR request failed: {r.url} ({r.failure})"))
            try:
                page.goto(args.file.resolve().as_uri(), wait_until="networkidle", timeout=30000)
            except PlaywrightError as exc:
                errors.append(f"ERROR load: {str(exc).splitlines()[0]}")
            pending = page.evaluate(SETTLE, args.settle_ms)
            if pending:
                errors.append(f"ERROR {pending} Mermaid block(s) never rendered")
            page.wait_for_timeout(300)
            layout = page.evaluate(LAYOUT_PROBE)
            if layout["mermaidErrors"]:
                errors.append(f"ERROR {layout['mermaidErrors']} Mermaid syntax error(s) rendered")
            if layout["overflow"] > 1:
                errors.append(f"WARN horizontal overflow of {layout['overflow']} px (page scrolls sideways)")
            for text in layout["textOutside"][:10]:
                errors.append(f"WARN label outside its SVG: {text!r}")
            for pair in layout["overlaps"][:10]:
                errors.append(f"WARN overlapping labels: {pair}")

            height = page.evaluate("document.documentElement.scrollHeight")
            step = VIEWS[size]["viewport"]["height"]
            slices = []
            for i, top in enumerate(range(0, max(height, 1), step)):
                if i >= MAX_SLICES:
                    errors.append(f"WARN page is {height} px tall; only the first {MAX_SLICES} screens captured")
                    break
                page.evaluate("y => window.scrollTo(0, y)", top)
                page.wait_for_timeout(150)
                path = args.out_dir / f"{name}-{i + 1:02d}.png"
                page.screenshot(path=str(path))
                slices.append(path.name)
            page.evaluate("window.scrollTo(0, 0)")

            if args.exercise and index == 0:
                report["interactions"] = exercise(page, args.out_dir, errors)
                for item in report["interactions"]:
                    if item.get("changed") is False:
                        errors.append(f"WARN no visible change after {item['action']} on {item['control']}")
            report["views"][name] = {"screenshots": slices, "page_height": height, "findings": errors}
            problems.extend(f"[{name}] {e}" for e in errors)
            context.close()
        browser.close()

    (args.out_dir / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print(f"browser: {report['browser']}")
    for name, view in report["views"].items():
        print(f"{name}: {len(view['screenshots'])} screenshot(s), page height {view['page_height']} px")
    if report["interactions"]:
        exercised = [i for i in report["interactions"] if i.get("changed") is not None]
        print(f"interactions: {len(exercised)} exercised, "
              f"{sum(1 for i in exercised if i['changed'])} changed the screen")
    for line in problems:
        print(line)
    failed = any(p.split("] ", 1)[1].startswith("ERROR") for p in problems)
    print(f"screenshots in {args.out_dir.resolve()}")
    print("RESULT: " + ("problems found" if failed else ("warnings" if problems else "clean")))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
