# Page rules for a decision record

## The seven sections

Always in this order, so the reader knows where to look from one ADR to the next. Each section
opens with the question it answers, as its heading.

| # | Section | Question it answers | Source in the ADR | Interaction |
| --- | --- | --- | --- | --- |
| 1 | Header | What was decided, and is it in force? | title, status, date, depends on | none |
| 2 | Steps | In what order do things happen? | context → decision → consequences | step-through |
| 3 | System | What does the system look like before, and after? | context, decision | before/after switch; clickable parts |
| 4 | Elements | What does each named thing do? | every file, tool, setting, component named | card opened from the SVG or from the list |
| 5 | Options | What else was possible, and why not? | decision, options not taken | one option at a time |
| 6 | Stakes | What problem, what gain, what cost, what risk? | context, consequences | none |
| 7 | Tasks | What is built, what is left? | task checklist | filter |

**A part the ADR does not have is left out.** No task checklist: no section 7, and no "Tasks"
field on the cards. No option listed: no section 5. The header is never left out: a missing
status shows as a "status not stated" badge, since the header must answer "is it in force?".
After the last section, a short "Not in this ADR" note names what was left out, so the reader
knows it is the record that is silent, not the page that is incomplete. The sources list comes
after that note and ends the page.

**Source tags** use the ADR's own headings, as written (`§ What we do`, not `§ Decision`). A
number after the heading is the numbered sub-heading of that name, or else the rank of the item
in its list (`§ Consequences 3`, the third consequence). Say so once, near the header.

### 1. Header

Number, title, a status badge (the ADR's own word: Proposed, Accepted, Superseded…, or "status
not stated"), the ADR's date, what it depends on; a field the ADR does not give is left out of
this line. Then the decision in one sentence of your own, at most 30 words, that a reader new
to the project can follow. Below it, in small text: the path of the ADR, the short commit
(`git rev-parse --short HEAD`) and the date the page was built.

### 2. Steps

Three to six steps: the situation before, the problem that made it untenable, the decision,
what changes, what it costs or leaves open. One step visible at a time, with "Previous" and
"Next" and a "step 2 of 5" counter. Each step is two sentences and names the ADR section it
comes from. A step that involves a part of the system names it in its text; do not try to
highlight it in the SVG, which is usually off screen.

### 3. System

One inline SVG, two states.

- **Boxes are elements, arrows are "calls", "reads", "writes" or "produces".** Label each
  arrow with its verb. At most twelve boxes; group the rest. An element with no file (a queue,
  a table, a service) is a box like the others. A link only the ADR states, not seen in the
  code, is a dashed arrow labelled with its verb and "(ADR)". When the ADR removes a use of a
  part rather than the part (it stops polling a table), the arrow is removed, not the box.
- **Same position in both states** for a part that exists in both. The eye then sees only what
  moves: a part that is removed fades out, a part that is added fades in. A part that stays and
  gains something keeps its box and gets a second line marked `+` (`+ --update-tools`), shown in
  the "After" state only; so does a part that already exists and that the ADR gives a new role
  (a setting the new code reads). The "Before" state may have empty space where parts will
  appear: keep it, it is what shows the change.
- **A part hidden in the current state** has `opacity: 0` *and* `visibility: hidden`, with a
  transition on both. Never `pointer-events: none` alone: the part would still count as a
  visible control and its label as overlapping the one drawn at the same place.
- **Three visual states**, each with a colour *and* a marker, since colour alone fails for some
  readers: unchanged (neutral), added (`+`), removed (`−`, dashed outline). Give the legend.
- **The switch** is one button that toggles "Before" / "After". The page opens on "Before".
- **Animation** only for the change of state: opacity and colour, 300 to 500 ms, by CSS
  transition. No loop, no autoplay. Under `prefers-reduced-motion: reduce`, the change is
  instant.
- **Each box is clickable** and opens its card (section 4). Make the box a real control: an
  SVG `<g role="button" tabindex="0" aria-label="…">` with `click` and `keydown` (Enter, Space)
  handlers. The box whose card is open has a thicker outline in the accent colour.
- Text in the SVG: at least 13 px at phone width, never outside its box, never over another
  label. The headless check flags both. A long file name goes on two lines or is shortened in
  the box and given in full in the card.
- **Draw top to bottom in a narrow `viewBox`, about 340 units wide**, at most two boxes side
  by side, text at 14 units. Keep the panel around the SVG at 12 px of padding or less on a
  phone, or 14 units fall under 13 px. The same SVG is then read at full size on a phone, and on a desktop it takes one
  column with the cards beside it. A wide graph shrunk to a phone is unreadable. If the graph
  does not fit this way, cut it into two SVGs (for example "what produces" and "what
  consumes").

When the decision changes no structure (a naming rule, a policy), draw the flow it governs
instead, with the point where the rule applies marked, and say so in one line.

### 4. Elements

One card per element, one visible at a time, under or beside the SVG.

| Field | Content | Source tag |
| --- | --- | --- |
| Role | what it does, in one sentence | ADR section, or `file:line` |
| Called by | what runs or reads it | `file:line` |
| Takes in | arguments, files, settings | `file:line` |
| Produces | files, output, exit codes, side effects | `file:line` |
| State | exists today / not in the repository today / removed by this ADR | the search you made |
| Tasks | the tasks of section 7 that touch it; no field when the ADR has no task list | task text |

A field you could not establish says "not established", never a guess. A field that has no
meaning for the element (what a data file "produces") says "not applicable".

Also give the list of every element as buttons, between the SVG and the card: it is the way in
on a phone and for a keyboard, and the only way to the card of an element that has no box (one
of a group, or a part hidden in the state on screen). The button of the open card is marked
(`aria-pressed="true"`). Each button opens its own card; there is no need to close one.

**ADR and repository.** Under the cards, a short block lists every disagreement found (see
the workflow): what the ADR says, with its section, and what the repository shows, with
`file:line` or "file not found". It is shown in every case, and says "none found" when there
is none. A disagreement on a task is also marked on the task in section 7.
### 5. Options

The option chosen first, then each one not taken, in the ADR's order, chosen with one
`<select>` (buttons would leave one that changes nothing). For each: its name, what it would
have been in one sentence, and the ADR's reason, quoted or closely paraphrased. When the ADR
gives no reason for the chosen option beyond its context, say "see the problem above", do not
write one. If the
ADR compares the options on named criteria, add a small table with those criteria. Do not
create criteria the ADR does not use, and do not score.

### 6. Stakes

- **The problem**, with the ADR's own figures. A measurement table in the context becomes a
  small bar chart or a row of numbers; give the date the ADR gives.
- **Consequences in three columns**: gains, costs, risks. Sort each consequence the ADR lists
  into one column, keeping its wording close. A column with nothing in it says "none stated".

### 7. Tasks

A progress bar ("9 of 12"), then the tasks in the ADR's order, each with its state. A filter
(all, done, remaining) as a `<select>`. A dated note inside a task ("2026-03-04: identical on
the clean tree") is kept, smaller. Where the repository disagrees with a tick, mark the task
"to check" and say what you saw, with `file:line` or "file not found".

## Accuracy

- Every statement carries its source: a small tag naming the ADR section (`§ Decision 3`) or a
  `file:line`. A sources list closes the page, with the path of the ADR first.
- Quote the ADR for anything contentious (a reason for rejecting an option, a risk). Paraphrase
  the rest.
- A simplification made to fit the page is said where it is made.

## Technical contract

- **One `index.html`**, no build step, opens from `file://`. CSS, JavaScript and SVG inline.
  No CDN, no library, no external font, no image file, no network call.
- **Light and dark** themes from `prefers-color-scheme`, colours as CSS custom properties on
  `:root`, used by the SVG too (`fill: var(--card)`). Check contrast in both: the text of a
  filled button has its own variable (`--on-accent`), white in light and dark in dark.
- **Desktop and phone.** Fluid layout, no horizontal scroll at 390 px wide, controls at least
  40 px tall, body text at least 16 px.
- **Accessible controls:** real `<button>` and `<select>`, each with a visible label or
  `aria-label`; `aria-pressed` on the switch; keyboard works everywhere a click works.
- **Every control changes the screen when driven once.** The check finds the controls visible
  when the page opens, then clicks each in document order, without reloading, and compares
  screenshots. So: a toggle rather than two buttons of which one
  is already active; no card open at load; "Previous" disabled on the first step; a `<select>`
  whose last option differs from the default. A box the switch hid before its turn is skipped,
  not failed; a box hidden at load (an added part) is not found at all. The list of elements is
  what reaches every card: keep one button per element.
- **At most 40 controls** in total; the check stops there.
- **No console error**, no failed request, no `alert()` / `confirm()`.

## Skeleton

The parts that are easy to get wrong: theme variables shared with the SVG, the three visual
states, the switch, the clickable box.

```html
<!doctype html>
<html lang="LANG">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ADR NNNN: TITLE</title>
<style>
  :root { color-scheme: light dark; --bg:#ffffff; --fg:#1d2330; --muted:#5b6475; --card:#f4f6fa;
          --line:#c3cad6; --accent:#2f6fde; --on-accent:#ffffff; --add:#1a7f4b; --del:#b3382c; }
  @media (prefers-color-scheme: dark) { :root { --bg:#12151c; --fg:#e6e9ef; --muted:#9aa3b2;
          --card:#1b202a; --line:#3a4252; --accent:#6ea0ff; --on-accent:#0b1220; --add:#5fd08f;
          --del:#ff8a7a; } }
  * { box-sizing: border-box; }
  body { margin:0; background:var(--bg); color:var(--fg); font:17px/1.55 system-ui, sans-serif; }
  main { max-width:920px; margin:0 auto; padding:24px 16px 64px; }
  section { margin:44px 0; }
  .panel { background:var(--card); border-radius:12px; padding:16px; }
  .src { font:13px ui-monospace, monospace; color:var(--muted); }
  button, select { min-height:40px; padding:0 16px; border-radius:8px; font:inherit; }
  button { border:0; background:var(--accent); color:var(--on-accent); }
  button:disabled { opacity:.45; }
  svg { width:100%; max-width:430px; height:auto; }
  .node rect { fill:var(--bg); stroke:var(--line); stroke-width:1.5; }
  .node text { fill:var(--fg); font:14px system-ui, sans-serif; }
  .node, .edge { transition: opacity .3s, visibility .3s; cursor:pointer; }
  .node:focus-visible rect, .node.sel rect { stroke:var(--accent); stroke-width:3; }
  .added rect { stroke:var(--add); }
  .removed rect { stroke:var(--del); stroke-dasharray:6 4; }
  svg[data-state=before] .added, svg[data-state=after] .removed { opacity:0; visibility:hidden; }
  @media (prefers-reduced-motion: reduce) { .node, .edge { transition:none; } }
</style>
</head>
<body>
<main>
  <h1>ADR NNNN: TITLE</h1>
  <p><strong>STATUS</strong> · DATE · <span class="src">PATH/TO/ADR.md @ COMMIT</span></p>
  <p>THE DECISION IN ONE SENTENCE.</p>

  <section>
    <h2>WHAT DOES THE SYSTEM LOOK LIKE BEFORE, AND AFTER?</h2>
    <button id="switch" aria-pressed="false">SHOW AFTER</button>
    <div class="panel">
      <svg id="system" data-state="before" viewBox="0 0 340 200" role="group" aria-label="SYSTEM">
        <g class="node removed" role="button" tabindex="0" data-el="old" aria-label="OLD PART, removed">
          <rect x="10" y="10" width="250" height="56" rx="8"/><text x="24" y="44">− OLD PART</text>
        </g>
        <g class="node added" role="button" tabindex="0" data-el="new" aria-label="NEW PART, added">
          <rect x="10" y="10" width="250" height="56" rx="8"/><text x="24" y="44">+ NEW PART</text>
        </g>
        <g class="node" role="button" tabindex="0" data-el="kept" aria-label="KEPT PART">
          <rect x="10" y="130" width="250" height="56" rx="8"/><text x="24" y="164">KEPT PART</text>
        </g>
      </svg>
      <p class="src">+ added · − removed (dashed) · plain: unchanged</p>
    </div>
    <div id="card" class="panel" hidden></div>
  </section>

  <footer class="src">Sources: <code>PATH/TO/ADR.md</code>, <code>path/file.py:42</code></footer>
</main>
<script>
  const CARDS = { old: "ROLE… <span class='src'>§ Context</span>", new: "ROLE…", kept: "ROLE…" };
  const svg = document.getElementById("system"), sw = document.getElementById("switch"),
        card = document.getElementById("card");
  sw.addEventListener("click", () => {
    const after = svg.dataset.state === "before";
    svg.dataset.state = after ? "after" : "before";
    sw.setAttribute("aria-pressed", after); sw.textContent = after ? "SHOW BEFORE" : "SHOW AFTER";
  });
  const open = el => {
    card.hidden = false; card.innerHTML = CARDS[el.dataset.el];
    for (const n of svg.querySelectorAll(".node")) n.classList.toggle("sel", n === el);
  };
  for (const el of svg.querySelectorAll(".node")) {
    el.addEventListener("click", () => open(el));
    el.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(el); } });
  }
</script>
</body>
</html>
```
