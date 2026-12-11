# Interactive page rules

## Content

- **A story, read top to bottom.** First the overview — what it is and what it is for — then
  one section per step, in the order things happen.
- **Short text.** Two or three sentences per section. The interaction carries the rest.
- **Every interaction answers one precise question**, written above it as the section's
  lead: "What happens to the output if the context gets longer?" No decorative animation,
  no control that only looks nice.
- **Three to five interactions in total**: buttons, sliders, clickable parts of a figure,
  a step-through. More than five dilutes the story; fewer than three is a diagram.
- Show the effect of a control **next to the control**, and update it on `input`, not only
  on `change`, so dragging a slider gives live feedback.

## Accuracy

- Use the real names and default values from the code, each with its source: a small
  `file:line` tag beside the value, and a sources list at the bottom.
- When a value, a formula or a behaviour is simplified to fit the page, say so on the page,
  in the section where it appears.
- A simulation must compute what the code computes. If it cannot, label it "illustration".

## Technical contract

- **One `index.html`**, no build step, opens from `file://`. Inline CSS and JS. A library,
  only if it saves real work, from a version-pinned CDN URL (`cdn.jsdelivr.net/npm/<pkg>@<x.y.z>`).
- **Light and dark** themes from `prefers-color-scheme`, with colours as CSS custom
  properties on `:root`. Check contrast in both.
- **Desktop and phone.** Fluid layout, no horizontal scroll at 390 px wide, controls at least
  40 px tall for touch, body text at least 16 px.
- **Accessible controls:** real `<button>`, `<input type="range">`, `<select>`; each with a
  visible label or `aria-label`. Keyboard works.
- **No console error**, no failed request, no `alert()` / `confirm()`.
- No external fonts, no analytics, no tracking, no network call besides the CDN library.

## Skeleton

```html
<!doctype html>
<html lang="LANG">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>TITLE</title>
<style>
  :root { color-scheme: light dark; --bg:#ffffff; --fg:#1d2330; --muted:#5b6475; --card:#f4f6fa; --accent:#2f6fde; }
  @media (prefers-color-scheme: dark) { :root { --bg:#12151c; --fg:#e6e9ef; --muted:#9aa3b2; --card:#1b202a; --accent:#6ea0ff; } }
  * { box-sizing: border-box; }
  body { margin:0; background:var(--bg); color:var(--fg); font:17px/1.55 system-ui, sans-serif; }
  main { max-width:880px; margin:0 auto; padding:24px 16px 64px; }
  section { margin:40px 0; }
  .demo { background:var(--card); border-radius:12px; padding:16px; }
  .src { font:13px ui-monospace, monospace; color:var(--muted); }
  input[type=range] { width:100%; min-height:40px; accent-color:var(--accent); }
  button { min-height:40px; padding:0 16px; border-radius:8px; border:0; background:var(--accent); color:#fff; font:inherit; }
</style>
</head>
<body>
<main>
  <h1>TITLE</h1>
  <p>OVERVIEW IN TWO SENTENCES.</p>
  <section>
    <h2>QUESTION THIS SECTION ANSWERS?</h2>
    <p>TWO OR THREE SENTENCES.</p>
    <div class="demo">
      <label for="k">PARAMETER <span class="src">file.py:42</span></label>
      <input id="k" type="range" min="1" max="10" value="4">
      <output id="k-out" for="k"></output>
    </div>
  </section>
  <footer class="src">Sources — <code>path/file.py:42</code></footer>
</main>
<script>
  const k = document.getElementById("k"), out = document.getElementById("k-out");
  const render = () => { out.textContent = `RESULT FOR ${k.value}`; };
  k.addEventListener("input", render); render();
</script>
</body>
</html>
```
