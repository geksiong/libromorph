---
theme: default
title: LibroMorph on Slides
layout: cover
routeAlias: welcome
---

# LibroMorph on Slides

Slidev Markdown, with the book's {音楽|おんがく} and diagram blocks

![A sound wave](images/wave.svg)

---
routeAlias: features
---

# Slidev features work as usual

<v-clicks>

- Inline math: $E = mc^2$
- Ruby text: {吾輩|わがはい}は{猫|ねこ}である
- Code highlighting that follows your clicks

</v-clicks>

```python {1|2-3|all}
def fibonacci(n):
    a, b = 0, 1
    for _ in range(n): a, b = b, a + b
    return a
```

<!--
Presenter notes stay in the presenter view.
-->

---
layout: two-cols
routeAlias: scores
layoutClass: gap-6
---

# Scores

```abc
X:1
T:Ode to Joy
M:4/4
L:1/4
K:D
F F G A | A G F E | D D E F | F3/2 E/ E2 |
```

::right::

```jianpu
T:Jianpu
K:G
M:4/4
| 3 3/5/ (6/1'/) 5 | 5 - - - |]
```

---
routeAlias: chords
---

# Chords and rhythm

```chord
C    x32010  fingers=x32010
G    320003  fingers=210003
F    133211  fingers=134211
```

```rhythm-grid
Count:   12  1  2 | 3  4  5 | 6  7 | 8  9 |10 11
Clap:     X  .  . | X  .  . | X  . | X  . | X  .
```

---
routeAlias: callouts
---

# Callouts and diagrams

::: tip
Callouts hold ordinary Slidev content, such as $a^2 + b^2 = c^2$.
:::

```mermaid {scale: 0.7}
flowchart LR
    source[Deck file] --> prepare[LibroMorph] --> slidev[Slidev]
```

---
routeAlias: quiz
---

# Knowledge check

::: quiz
**Question:** Which command prepares this deck?

- [ ] `libromorph build -f epub`
- [x] `libromorph build -f slides`

*Explanation:* Decks are only built when you ask for them.
:::
