# Writing Chapters

[← README](../README.md)

Chapters are written in [Pandoc Markdown](https://pandoc.org/MANUAL.html#pandocs-markdown), with the additions below. Music, chord and fretboard blocks are described in [Music and Diagrams for Musicians](music.md).

## Japanese Furigana (Ruby Text)
```markdown
{吾輩|わがはい}は{猫|ねこ}である。名前は[未だ]{ruby="まだ"}無い。
```

## Tate-chū-yoko (Upright numbers in vertical text)
```markdown
Published in the {tcy:38}th year of Meiji ([1905]{.tcy}).
```

## Interactive Self-Testing Quizzes
```markdown
::: quiz
**Question:** What is the fundamental unit of information in quantum computing?

- [ ] Classical bit
- [x] Qubit
- [ ] Byte
- [ ] Qutrit

*Explanation:* A qubit represents a two-state quantum-mechanical system.
:::
```

## Back-of-the-Book Indexing
```markdown
# Visible term indexed under its own name
[Quantum Entanglement]{.index}

# Visible text indexed under custom term
[Albert Einstein]{.index entry="Einstein, Albert"}

# Hierarchical entry (Category > Subcategory)
[Entangled states]{.index entry="Quantum Mechanics!Entanglement"}

# Invisible index anchor
{index: "Special Relativity"}
```

## Admonitions & Callouts
```markdown
::: note
This is an informational note.
:::

::: theorem
**Pythagorean Theorem**: $a^2 + b^2 = c^2$.
:::

::: tip
Helpful advice for the reader.
:::
```

### Collapsible hints and solutions

`::: hint` and `::: solution` render as collapsed reveals (`<details>`/`<summary>`) in web readers and EPUBs alike. Everything inside is ordinary Markdown, including code blocks and math. Use `title` to change the label, and `open` to start expanded.

```markdown
1. Reverse a linked list in place.

   ::: hint
   Save `next` before redirecting the link.
   :::

   ::: {.solution title="Solution and analysis"}
   Walk the list once with three references. $O(n)$ time, $O(1)$ space.
   :::
```

Inside a list item, indent the fences to the item's content column: three spaces after `1. `, four after `10. `.

## Math Formulas
```markdown
Inline: $E = mc^2$ and block equations:

$$\int_{-\infty}^{+\infty} e^{-x^2} \, dx = \sqrt{\pi}$$
```

## Mermaid Diagrams
~~~markdown
```{.mermaid alt="Order flow: cart to checkout to confirmation"}
flowchart LR
    cart[Cart] --> checkout[Checkout] --> done[Confirmation]
```
~~~
Plain ` ```mermaid ` works too; the optional `alt` attribute provides the accessible description (default: "Diagram"). Web readers load Mermaid 12.3.0 as an ES module only on pages that contain diagrams; Mermaid 12 targets modern browsers (Safari 17.4 or later). For EPUB, diagrams are rendered to SVG images at build time with the engine chosen by `mermaid_renderer` in `book.yaml` or `--mermaid-renderer`:

| Renderer     | Requirements                                                              |
|--------------|---------------------------------------------------------------------------|
| `mermaid-js` | `pip install 'libromorph[diagrams]'` plus Chrome/Chromium (or `playwright install chromium`); network access to load mermaid.js. Matches the web reader. |
| `mmdc`       | `npm install -g @mermaid-js/mermaid-cli` (uses your system Chrome when available) |
| `auto`       | *(default)* first available of the above; falls back to text with a warning |
| `none`       | show the Mermaid source as text in EPUB                                  |

EPUB diagrams use plain SVG text labels (no HTML `foreignObject`) so they display in e-readers.
Mermaid's built-in theme and look defaults are used in light mode and EPUB; the web reader uses `redux-dark-color` in dark mode. Add Mermaid frontmatter to a block to select a specific theme or look, as shown in the demo book's Mermaid chapter.
