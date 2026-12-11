# Diagram rules

## Pick the type from the question

| The reader wants to know… | Draw | Mermaid |
| --- | --- | --- |
| How the code is organised: classes, fields, what owns what | UML class diagram | `classDiagram` |
| In what order functions or objects call each other | UML sequence diagram | `sequenceDiagram` |
| Where data goes, what a pipeline does | Flow diagram, left to right | `flowchart LR` |
| How components or systems nest, outside the code | Block diagram | `flowchart` with `subgraph`, or `block-beta` |

- At most three diagrams, one idea each. The first one is the overview; the next ones zoom in.
- Fewer is better. One good overview beats three partial views.
- Hand-written SVG is fine when Mermaid cannot express the idea (a tensor shape, a memory
  layout, a timeline). Keep the same limits.

## Readability limits

- **12 boxes maximum** per diagram. Over that, group into a block or split the diagram.
- Short labels. Use the real names from the code — `GPT.forward`, not "the forward pass
  function".
- Put a value on an arrow only when it helps understanding: a tensor shape, a message type,
  a rate. Every such value is cited in the source list.
- **One colour = one category**, and a legend whenever colour carries meaning. Never colour
  for decoration. Pick colours readable on both the light and the dark background.
- Under each diagram, **one sentence**: what the reader should remember.
- No arrow crossing a label, no text cut at a box edge. If Mermaid's layout tangles, reorder
  the nodes or split the diagram — do not shrink the font.

## Accuracy

- Every box matches something that exists: a class, a function, a file, a service.
- Every value comes from the code or the request. Otherwise leave it out, or mark it as an
  example on the page.
- List the sources (`file:line`) in a short section at the bottom of the page.

## HTML skeleton

One file, no build. Mermaid is loaded from a pinned CDN URL; the theme follows the system.

```html
<!doctype html>
<html lang="LANG">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>TITLE</title>
<style>
  :root { color-scheme: light dark; --bg:#ffffff; --fg:#1d2330; --muted:#5b6475; --line:#d9dee7; }
  @media (prefers-color-scheme: dark) { :root { --bg:#12151c; --fg:#e6e9ef; --muted:#9aa3b2; --line:#2a303c; } }
  body { margin:0; background:var(--bg); color:var(--fg); font:16px/1.5 system-ui, sans-serif; }
  main { max-width:1200px; margin:0 auto; padding:24px 16px 48px; }
  figure { margin:32px 0; } figcaption { color:var(--muted); margin-top:8px; }
  .mermaid { display:flex; justify-content:center; }
  .legend { display:flex; gap:16px; flex-wrap:wrap; font-size:14px; color:var(--muted); }
  .legend i { display:inline-block; width:12px; height:12px; border-radius:3px; margin-right:6px; vertical-align:-1px; }
  .sources { font-size:14px; color:var(--muted); border-top:1px solid var(--line); padding-top:12px; }
</style>
</head>
<body>
<main>
  <h1>TITLE</h1>
  <figure>
    <pre class="mermaid">
flowchart LR
  A[Input] --> B[Output]
    </pre>
    <figcaption>ONE SENTENCE TO REMEMBER.</figcaption>
  </figure>
  <section class="sources"><strong>Sources</strong> — <code>path/file.py:42</code></section>
</main>
<script type="module">
  import mermaid from "https://cdn.jsdelivr.net/npm/mermaid@11.17.2/dist/mermaid.esm.min.mjs";
  const dark = matchMedia("(prefers-color-scheme: dark)").matches;
  mermaid.initialize({ startOnLoad: true, theme: dark ? "dark" : "default", securityLevel: "strict",
                       themeVariables: { fontSize: "18px" } });
</script>
</body>
</html>
```

Use `classDef` for categories and repeat the same colours in `.legend`. Keep the Mermaid
version pinned; do not switch to `@latest`.
