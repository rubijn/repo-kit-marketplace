# Give the page its style

A theme is one stylesheet of the project, `journal/style/theme.css`, loaded after the neutral look in
`assets/base.css`. It holds CSS only: the structure is shared, so a fix of the page reaches every project
and no theme has to be written again. Fonts and textures sit beside it, in `journal/style/`.

## Find it

1. **Start from what the project already is.** Its characters, logo, product, brand colours, design
   files, the objects of its world. Read two or three entries too: a journal of a comic series, of an
   engine and of a trip do not look alike. Say what you found before drawing.
2. **Take one idea from it, not a mood.** "The quotes are speech bubbles, because it is a comic" is an
   idea. "Modern and clean" is not. Put the boldness in one place and keep the rest quiet.
3. **Show two or three directions on the same real day**, the fullest one, never on invented text:

   ```bash
   J page --theme style/draft-a.css --out index-a.html
   ```

   Each direction must differ by its idea, not only by its colours. Open them, or show captures, and let
   the user choose. With no entry yet, write the first one before the style.
4. **Refine the chosen one** with the user, then save it as `style/theme.css`, with its idea in a comment
   at the top. Keep the drafts unless the user wants them gone.

Never take the theme of another project of the user without saying so.

## Two levels

**Variables first.** Most of a style is there; the full list, with its neutral values, opens
`assets/base.css`.

| Group | Variables |
| --- | --- |
| Surfaces and text | `--paper`, `--paper-2`, `--ink`, `--ink-2` |
| Accents | `--link`, `--link-hover`, `--mark` (dots, ready stories), `--number` (dates, times), `--alert` (failures), `--focus` |
| Days, on the side | `--side-bg`, `--side-ink`, `--side-number`, `--side-hover`, `--side-active-bg`, `--side-active-ink`, `--side-active-number` |
| Coloured blocks | `--gallery-bg`, `--quotes-bg`, `--quotes-ink`, `--quotes-note`, `--figures-bg`, `--figures-ink`, `--figures-number`, `--figures-rule`, `--todo-bg` |
| Lines and images | `--rule`, `--rule-soft`, `--frame`, `--radius`, `--image-bg` |
| Type | `--title`, `--text`, `--size`, `--leading`, `--weight`, `--gutter`, `--side` |

**Then rules on the classes**, for the one idea that variables cannot carry: `.side`, `.home`, `.hero`,
`.card`, `.strip`, `.stories`, `.day`, `.number`, `.lead`, `.timeline`, `.step`, `.gallery`, `.notes`,
`.quotes`, `.pair`, and `.s-<kind>` for a whole section.

```css
/* A workshop notebook: squared paper, pencil, one red pen for what failed. */
:root {
  color-scheme: light;
  --paper: #fdfdfb; --ink: #23262b; --alert: #c4241c; --rule: 1.5px solid var(--ink);
}
.day { background: linear-gradient(#e3e9f0 1px, transparent 1px) 0 0 / 100% 28px; }
```

## Check

- The neutral look follows the light or dark mode of the system. A theme made for one of them says so
  with `color-scheme: light` (or `dark`) and sets **every** colour group; otherwise use `light-dark()`.
- Text contrast of 4.5 to 1 or more, in each coloured block too, and visible focus.
- Home page and the fullest day, at 1400 and at 400 pixels wide: nothing cut, no sideways scroll.
- No remote font or image: the page opens from disk, offline.

## The voice

The same split holds for the writing. If the user wants a tone of their own (dry, playful, for children, for
engineers), write it in `journal/style/voice.md`: who reads, the tone, two sentences that sound right and one
that does not. It never overrides the rules of the skill: exact quotes, nothing invented.
