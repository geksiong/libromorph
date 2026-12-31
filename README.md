# LibroMorph (リブロモルフ)

> A modern, Pandoc-powered publishing command-line toolkit that compiles folders of Markdown files into publication-grade **EPUB 3** ebooks and responsive **HTML websites**.

---

## Features

- 📖 **Dual-Target Compilation**: Converts a single source folder of Markdown chapters into both standalone **EPUB 3** files and interactive static **HTML book websites**.
- 🖥 **Slidev Slides**: Turns deck files written in [Slidev](https://sli.dev) Markdown into ready-to-run Slidev projects, with LibroMorph's scores, diagrams, callouts and furigana drawn into the slides, and optional voice narration.
- 🎬 **Slide Videos**: Turns narrated decks into small MKV or MP4 videos with ASS or SRT subtitles.
- 🎨 **Five Genre-Specific Themes**:
  - `classic-novel`: Elegant literary serif, first-line indents, chapter header flourishes, dropcaps, fleurons (`❦`).
  - `technical`: Clean sans-serif, syntax-highlighted code blocks, admonitions (`note`, `tip`, `warning`, `theorem`), structured formula display.
  - `cjk-vertical`: Traditional East Asian layout (`writing-mode: vertical-rl`), right-to-left EPUB page turning (`page-progression-direction="rtl"`), Mincho typography.
  - `modern-minimal`: Clean Scandinavian / Swiss aesthetic, generous line-height, card-based components.
  - `fantasy-vintage`: Antique parchment tones, illuminated dropcaps, decorative borders, ornamental dividers (`❧ ❧ ❧`).
- 🖼 **Automated & Custom Ebook Covers**: Supports custom cover images (`cover.png`/`cover.jpg`) or automatically generates high-resolution typography covers matching your chosen genre theme.
- 📑 **Automatic Table of Contents (TOC)**: Deep hierarchical navigation for EPUB (`nav.xhtml` & `toc.ncx`) and responsive slide-out drawer with real-time search filtering for web readers.
- 🏷 **Back-of-the-Book Index Creation**: Discovers terms tagged in paragraphs (`[term]{.index}`, `[term]{.index entry="Parent!Child"}`), organizes them alphabetically with jump pills, and cross-references them with clickable links back to exact sections.
- 🎌 **Japanese Furigana (Ruby Text)**: Intuitive shorthand `{漢字|かんじ}` and Pandoc spans `[漢字]{.ruby ruby="かんじ"}` compiled to semantic `<ruby>` and `<rp>` fallbacks.
- ⇅ **Vertical Writing & Tate-chū-yoko**: Full support for vertical columns and upright numbers in vertical text via `{tcy:42}` and `[2026]{.tcy}`.
- 📝 **Interactive Self-Check Quizzes**: Write quizzes using simple markdown lists (`::: quiz` and `- [x]`). Generates animated interactive quiz widgets for HTML and `<details>` answer reveals for EPUB readers.
- 🙈 **Collapsible Hints and Solutions**: `::: hint` and `::: solution` blocks render as collapsed `<details>` reveals in both HTML and EPUB, so readers can attempt an exercise before looking. They work inside list items, and accept a custom `title` and an `open` attribute.
- 📐 **Mathematical Formulas**: LaTeX formulas (`$E = mc^2$` and `$$\dots$$`) rendered to standards-compliant **MathML** for EPUB 3, and interactive **MathJax 3** for web readers.
- 🎵 **ABC Music Notation**: Fenced ` ```abc ` code blocks are rendered as sheet music with [abcjs](https://www.abcjs.net) in web readers (with a "View ABC Source" toggle), and pre-rendered to SVG images for EPUB with your choice of abcjs, abcm2ps or abc2svg. Web readers get a player bar below each score; EPUBs can link MIDI, MP3 or AAC files rendered with abc2midi and MuseScore, TiMidity++, FluidSynth or your own command.
- 🔢 **Jianpu (Numbered Notation)**: Fenced ` ```jianpu ` blocks are drawn with [musojianpu](https://github.com/geksiong/musojianpu), including guqin 减字 and shakuhachi kana, with a player in the web reader and SVG images in EPUB.
- 🪕 **Lute Tablature**: Fenced ` ```abctab ` blocks are drawn with [abctabjs](https://github.com/geksiong/abctabjs): French, Italian, Spanish and German tablature, alone or with music staves, with a player in the web reader and SVG images in EPUB.
- 🔀 **Mermaid Diagrams**: Fenced ` ```mermaid ` code blocks are drawn with [Mermaid](https://mermaid.js.org) in web readers (following the light/dark color mode), and pre-rendered to SVG images for EPUB with mermaid.js or mermaid-cli.
- 🎸 **Chord Diagrams**: Fenced ` ```chord ` code blocks draw fretboard chord diagrams (guitar, ukulele or any fretted instrument) as SVG, with fingerings and barres, with no extra dependencies.
- 🥁 **Rhythm Grids**: Fenced ` ```rhythm-grid ` blocks turn column-aligned count/accent grids into box-notation tables (or a circular cycle with `.circle`), with group boundaries, a legend, and an automatic spoken description.
- 🎸 **Fretboard Diagrams**: Fenced `fretboard` blocks use fretboard.js for scales or marked positions; `fretdrom` blocks use Fretdrom for scale boxes and tabs. Both render as SVG in HTML and EPUB.

---

## Installation

Ensure you have [Pandoc](https://pandoc.org) (v2.14+ or v3.0+) and Python 3.8+ installed:

```bash
# Clone the repository
git clone https://github.com/your-username/libro-morph.git
cd libro-morph

# Install in editable mode
pip install -e . --break-system-packages
```

---

## CLI Usage

### 1. Build a Book
To compile a folder of Markdown files into both EPUB and an HTML website:

```bash
# Build default outputs (EPUB + HTML) into <book-dir>/dist
libromorph build demo-book

# Choose a specific genre theme
libromorph build demo-book --theme classic-novel

# Force vertical writing mode (vertical-rl) for Japanese/Chinese text
libromorph build demo-book --theme cjk-vertical --vertical

# Output only EPUB or only HTML
libromorph build demo-book -f epub
libromorph build demo-book -f html -o ./public

# Prepare the Slidev slide decks listed in book.yaml (not part of the default build)
libromorph build demo-book -f slides

# Make videos of the slide decks, with their narration and subtitles
libromorph build demo-book -f video

# Optional: install the voice for narrated decks (about 330 MB)
libromorph narration install
```

### 2. Preview the HTML Website
Start a local live preview server:

```bash
libromorph serve demo-book/dist/html
# or simply:
libromorph serve demo-book
```

### 3. List Available Themes
```bash
libromorph list-themes
```

### 4. Initialize a New Book Project
```bash
libromorph init my-new-book --demo
```

---

## Book Project Structure

A LibroMorph book project is simply a folder containing a `book.yaml` metadata file and Markdown chapters:

```text
my-book/
├── book.yaml          # Book metadata, theme, and settings
├── cover.png          # Optional cover image (auto-generated if omitted)
├── 01-intro.md        # Chapter 1
├── 02-mechanics.md    # Chapter 2
├── 03-poetry.md       # Chapter 3
└── images/            # Optional illustrations or media
```

### Sample `book.yaml`
```yaml
title: "The Polyglot Codex"
subtitle: "A Journey Through Mathematics and Literature"
author: "Antigravity Research Group"
language: "en"
date: "2026-10-27"
publisher: "LibroMorph Editions"
rights: "CC BY 4.0"
description: "A showcase volume demonstrating digital publishing features."
theme: "technical"     # classic-novel | technical | cjk-vertical | modern-minimal | fantasy-vintage
vertical_layout: false # set to true for traditional vertical-rl reading

toc:
  enabled: true
  depth: 3

index:
  enabled: true
  title: "Index of Subjects and Names"
  chapter_labels: number # number: "Ch. 3" by build position | title: the number a chapter title starts with ("03 — …" → "Ch. 03"), else the title

abc_renderer: auto     # EPUB music scores: auto | abcjs | abcm2ps | abc2svg | none
abc_audio:             # EPUB: MIDI/MP3/AAC files next to the EPUB, linked below each score (default: off)
  formats: [midi, mp3] # any of midi, mp3, aac
  midi_renderer: auto  # auto | abc2midi | abcjs
  synth: auto          # MP3/AAC from MIDI: auto | musescore | timidity | fluidsynth | command
abc_player: true       # HTML website: playback controls below each score (also jianpu and abctab)
mermaid_renderer: auto # EPUB diagrams: auto | mermaid-js | mmdc | none
fretboard_renderer: auto # EPUB fretboard.js: auto | fretboard-js | none
fretdrom_renderer: auto  # EPUB Fretdrom: auto | fretdrom | none
jianpu_renderer: auto    # EPUB jianpu: auto | musojianpu | none
abctab_renderer: auto    # EPUB lute tablature: auto | abctabjs | none
```

### Chapters, Parts, Front Matter and Appendices

Without a `chapters:` list, every `.md` file in the book folder is a chapter, in file-name order. List them in `book.yaml` to choose the order or use subfolders, and group them into **parts** by giving an entry a `part:` title and its own `chapters:` list. Pages that shouldn't be numbered as chapters go in `front_matter:` (unnumbered, before the chapters) and `appendices:` (lettered A, B, C…, after them):

```yaml
front_matter:
  - 00-preface.md
chapters:
  - part: "Sound and Signals"
    intro: parts/part-1.md   # optional: text shown on the part's opening page
    chapters:
      - 01-what-is-sound.md
      - 02-how-we-hear.md
  - part: "Building Blocks"
    chapters:
      - 03-filters.md
  - 10-next-steps.md        # chapters outside parts are fine before, between or after them
appendices:
  - 90-maths-refresher.md
  - 91-glossary.md
part_label: "Part"          # optional: the word before the number ("Part II")
appendix_label: "Appendix"  # optional: the word before the letter ("Appendix A")
```

- Only chapters are numbered (1, 2, 3…), and they keep counting across parts. Front matter shows no number; appendices show "Appendix A", "Appendix B"…, also in index references ("Ch. 3", "Appendix A", "Preface").
- Without a `chapters:` list, files named in `front_matter:` or `appendices:` are left out of the discovered chapters.
- Web reader page names still follow each file's position in the book (`chapter-01-00-preface.html`), so they stay unique.
- Parts are numbered with Roman numerals.
- Each part gets an opening page: `part-01.html` in the web reader, and a page in the EPUB, headed "Part I: Sound and Signals" and followed by the intro file's text. The intro file has no title of its own; it can use any of the syntax below, and links to it (`[Part I](parts/part-1.md)`) go to the opening page.
- The web reader's sidebar and contents page group chapters under their parts, and previous/next links pass through the part pages.
- In the EPUB, parts are the top level of the table of contents. Each chapter in a part moves down one heading level (its `#` title becomes `<h2 class="chapter-title">`, which the themes style like a chapter title), so `toc.depth` still counts levels within a chapter.
- An EPUB with parts is split into files at second-level headings, so pages outside parts (front matter, appendices) also start a new page at each `##` section.
- Parts cannot be nested.

#### Continuing numbering across volumes

A book that is one volume of a series can carry on the series' numbering. `chapter_start` sets the number shown for the first chapter and `part_start` the number of the first part (both default to 1):

```yaml
# Volume 2 starts at Chapter 18, in Part IV
chapter_start: 18
part_start: 4
```

The numbers change everywhere readers see them: the contents page, sidebar, chapter headings, part opening pages, EPUB table of contents and index references ("Ch. 18"). Front matter and appendices are unaffected, and page names (`chapter-01-…`, `part-01.html`) still count from 1. Volumes can share Markdown sources by listing paths outside the book folder (`../shared/chapters/18-identity.md`), but links between files only resolve when both files are in the same book.

---

## Slidev Slides

Decks are separate files in [Slidev's Markdown](https://sli.dev/guide/syntax), listed under `slides:` in `book.yaml`. They are never treated as chapters:

```yaml
slides:
  - slides/01-intro.md
  - slides/02-harmony.md
```

`libromorph build my-book -f slides` writes one Slidev project per deck. The default build leaves decks out. LibroMorph itself needs no Node.js for this, but running a deck does (Node.js 22.22 or later):

```bash
cd my-book/dist/slides/01-intro
npm install
npx slidev                  # present, with live reload
npx slidev build            # static website in dist/
npx slidev export           # PDF (Slidev asks for the packages it needs)
```

Everything Slidev understands is passed on unchanged: layouts, clicks, notes, components, code blocks, math and ` ```mermaid `. On top of that, a deck can use:

- **Scores and diagrams**: `abc`, `jianpu`, `abctab`, `fretboard`, `fretdrom`, `chord` and `rhythm-grid` blocks. They are drawn as for EPUB, with the same `*_renderer` settings and requirements, so scores are images without a player.
- **`:::` blocks**: callouts, `hint`, `solution`, `quiz` (with a click-to-reveal answer) and `vertical`. Each must be closed on the slide it starts on. The contents of a quiz go through Pandoc, so Slidev components and clicks don't work inside it.
- **Furigana and tate-chū-yoko**: `{漢字|かんじ}`, `{tcy:42}` and their span forms. Index marks are removed, since a deck has no index.

Images with relative paths (`![](images/a.png)`, `src="images/a.png"`, or `image: images/a.png` in a slide's frontmatter) are found from the file that names them and copied into the project. Other Markdown files can be imported with Slidev's `src:`, and may use the same syntax.

Slidev's own files next to a deck (`public/`, `components/`, `layouts/`, `styles/`, `setup/`, `snippets/`, `style.css`, `global-top.vue`, `vite.config.ts`, …) are copied into the project and shared by all decks in that folder. The generated `package.json` lists the packages of the deck's theme, addons and features; a `package.json` next to the deck is merged in and wins. LibroMorph's book themes don't apply to slides: choose a [Slidev theme](https://sli.dev/resources/theme-gallery) with `theme:` in the deck.

### Voice Narration

A deck can narrate itself from a separate script, advancing its slides as it speaks:

```yaml
slides:
  - slides/01-intro.md                  # not narrated
  - file: slides/02-harmony.md
    narration: slides/02-harmony.narration.md

narration:            # optional; these are the defaults
  voice: af_heart
  speed: 1.0          # 0.5 to 2
```

The script has one heading per slide: the slide's `routeAlias` (recommended, since numbers shift when slides are added) or its number.

```markdown
## intro
Welcome. This is said when the slide appears.
[click] This is said after the slide's first click.
[click 3] And this at its third.

## 2
[voice: bf_emma] Another voice, until the next heading.
[audio: recordings/outro.mp3]

## quiz
Which chord is this? Take a moment.
[pause: 5]
[reveal] It is C major.
```

`[pause: 5]` waits that many seconds. `[reveal]` opens the slide's next closed quiz answer, hint or solution, from top to bottom. Both work in the deck's player and in videos.

`{吾輩|wagahai}` is spoken as "wagahai" and shown as 吾輩 in the captions. The deck gets a **Narrate** button and captions; nothing plays until the button is clicked, as browsers require. Moving to another slide or click continues the narration from there. The player is hidden in presenter view and in exports.

The voice is [Kokoro](https://www.npmjs.com/package/kokoro-js), which runs on your computer. It is a separate, optional download of about 330 MB (packages 150 MB, voice model 90 MB, and ffmpeg 80 MB unless you already have it), needing Node.js and npm:

```bash
libromorph narration install     # into ~/.cache/libromorph/narration
libromorph narration remove
```

Without it, decks still build, with captions but no voice. `--no-narration` leaves narration out altogether. Finished decks contain only the MP3 clips, so viewers need none of this. Clips are kept in the book's `.cache/narration` folder and made again only when their text, voice or speed changes.

Kokoro speaks **English only** here, in [28 American and British voices](https://huggingface.co/hexgrad/Kokoro-82M/blob/main/VOICES.md) (names starting with `a` or `b`). For other languages, use `[audio: …]` recordings or your own text-to-speech command, which reads a text file and writes an MP3:

```yaml
narration:
  command: my-tts --voice {voice} --speed {speed} --text-file {input} --out {output}
  voice: any-name-your-tool-knows
```

### Videos

`libromorph build my-book -f video` turns each deck into a video in `dist/videos/`, with its narration and subtitles. The default is MKV with ASS subtitles inside. Settings go in `book.yaml`, or on the command line:

```yaml
video:                    # optional; these are the defaults
  format: mkv             # or mp4                 --video-format mp4
  subtitles: ass          # or srt, none           --subtitles srt
  embed_subtitles: true   # false: separate file   --embed-subtitles no
  height: 1080            # width follows the deck's aspectRatio   --video-height 720
  motion: false           # true: record movement          --motion
```

| | ASS | SRT |
| --- | --- | --- |
| **MKV** | inside the video (default), or a separate file | inside the video, or a separate file |
| **MP4** | separate file only | separate file, or inside the video with `embed_subtitles: true` (converted to MP4's own text format) |

A separate subtitle file has the video's name, so players find it by themselves; keep the two together.

Each slide is encoded once and then held, so files are small: the one-minute demo deck takes about 1 MB at 1080p, half of it sound. The video has a variable frame rate of about one frame per second. Some video editors expect a steady rate and may need it converted first.

Timing follows the **Narrate** button, plus a short pause before each slide's narration. Slides without narration are shown for 3 seconds per click. Text without a voice still appears as a subtitle, for as long as it takes to read, and `[audio: …]` recordings have no subtitles.

Videos need Node.js and npm, Playwright with Chrome or Chromium (`pip install "libromorph[video]"`), and ffmpeg (the one from `libromorph narration install` will do). The first build downloads the deck's Slidev packages.

> [!NOTE]
> A quiz keeps its answer hidden unless the narration script has a `[reveal]` for it.

By default a video shows a still of each click. With `motion: true` it also records slide transitions, CSS and JavaScript animations, animated SVGs, and GIFs (also animated WebP and PNG) placed as images. Recording takes about as long as the video lasts, and files grow with the amount of movement; pictures that stand still are held as before. GIFs in CSS backgrounds are not kept in time, and embedded `<video>` elements stay still.

### Editing a Deck

> [!NOTE]
> The project folders are build output. Edit the deck file, not `slides.md` in `dist/`, and build again: `npx slidev` picks up the change, and `node_modules` is kept.

---

## Markdown Authoring Syntax

### 1. Japanese Furigana (Ruby Text)
```markdown
{吾輩|わがはい}は{猫|ねこ}である。名前は[未だ]{ruby="まだ"}無い。
```

### 2. Tate-chū-yoko (Upright numbers in vertical text)
```markdown
Published in the {tcy:38}th year of Meiji ([1905]{.tcy}).
```

### 3. Interactive Self-Testing Quizzes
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

### 4. Back-of-the-Book Indexing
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

### 5. Admonitions & Callouts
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

#### Collapsible hints and solutions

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

### 6. Math Formulas
```markdown
Inline: $E = mc^2$ and block equations:

$$\int_{-\infty}^{+\infty} e^{-x^2} \, dx = \sqrt{\pi}$$
```

### 7. ABC Music Notation
~~~markdown
```abc
X:1
T:Ode to Joy
M:4/4
L:1/4
K:D
F F G A | A G F E | D D E F | F3/2 E/ E2 |
```
~~~
The `T:` field is used as the score's title. Add `{#my-id .abc}` attributes instead of `abc` to set a custom anchor id.

To swing the audio of every score, set `abc_swing` in `book.yaml` to a percentage: `66` gives 2:1 swing, `60` a lighter 3:2, and `50` or less none. Offbeat eighths move later in both the web player and the MIDI/MP3 files, wherever the beat holds just two eighths; sixteenths, triplets and the click stay put. Only X/4 meters swing. A score can set its own value with `%%MIDI swing N`, for example `%%MIDI swing 50` for an example that must stay straight.

`libromorph score-pdf <book_dir>` prints the book's ABC scores, in chapter order, with a guitar tablature staff under each, to `dist/<title>-scores.pdf` (`-o` sets another path). Play-along tracks (titles starting "Play-along") and listening items are left out. Scores with several voices are printed as one line of chords, one at each moment any voice starts a note, because abcjs tabulates only a score's first voice reliably. The tablature uses the lowest-fret positions; the command warns about notes it cannot place, notes above the 12th fret, and abcjs's own notation warnings. Scores should use guitar notation (`clef=treble-8`).

For a listening item, such as an ear-training question whose notation would give the answer away, mark the block `{.abc .listen}`. It keeps its title, its player in the web reader and its audio links in the EPUB, but shows no notation and no ABC source.

Web readers render scores in the browser with abcjs. For EPUB, scores are rendered to SVG images at build time with the engine chosen by `abc_renderer` in `book.yaml` or `--abc-renderer` on the command line:

| Renderer  | Requirements                                                                 |
|-----------|------------------------------------------------------------------------------|
| `abcjs`   | `pip install 'libromorph[music]'` plus Chrome/Chromium (or `playwright install chromium`); network access to load abcjs. Matches the web reader. |
| `abcm2ps` | `abcm2ps` on `PATH`                                                          |
| `abc2svg` | `npm install -g abc2svg` and a JS interpreter (`node`, `qjs`, ...)          |
| `auto`    | *(default)* first available of the above; falls back to text with a warning |
| `none`    | show the ABC source as text in EPUB                                         |

Dependencies are checked before rendering; an explicitly chosen renderer that is unavailable fails the build with an install hint.

#### Listening to scores

In the HTML website every score gets a player bar below it (play/pause, restart, loop, progress and tempo), using abcjs's built-in synthesizer; notes are highlighted as they play. Set `abc_player: false` or pass `--no-abc-player` to leave it out.

For EPUB, scores (`abc`, `jianpu` and `abctab`) can be rendered to MIDI and then to MP3 or AAC with an external tool. The files are written to subfolders next to the EPUB and linked below each score:

```text
dist/
├── my-book.epub
└── audio/
    ├── midi/ode-to-joy.mid
    ├── mp3/ode-to-joy.mp3
    └── aac/ode-to-joy.m4a      # AAC in an MP4 container
```

Files are named after the tune's `T:` title; a block with several `X:` tunes gets one file per tune (`name-1`, `name-2`, ...) and one row of links per tune. Each build replaces the files in the format folders it writes.

```yaml
abc_audio:
  formats: [midi, mp3, aac]  # or the shorthand  abc_audio: midi,mp3
  midi_renderer: auto        # auto | abc2midi | abcjs
  synth: auto                # auto | musescore | timidity | fluidsynth | command
  command: "mscore -o {output} {input}"  # with synth: command ({format} is mp3 or aac)
  soundfont: /path/to/GeneralUser.sf2    # for fluidsynth (default: common system paths)
  base_url: https://example.com/my-book/ # make links absolute
  numbering: true            # name files by chapter and track: 05-02-first-tangos-melody.mp3
  folder: score-audio         # folder for the audio next to the EPUB (default: audio)
```

On the command line: `--abc-audio midi,mp3` (or `none`) and `--abc-synth musescore`.

| Tool | Used for | Requirements |
|------|----------|--------------|
| `abc2midi`   | ABC → MIDI | `abc2midi` from abcMIDI on `PATH` (`apt install abcmidi`) |
| `abcjs`      | ABC → MIDI | Playwright and Chrome/Chromium, as for the `abcjs` score renderer |
| `musescore`  | MIDI → MP3/AAC | MuseScore's `mscore` / `musescore4` / ... on `PATH`; `ffmpeg` for AAC |
| `timidity`   | MIDI → MP3/AAC | `timidity` and `ffmpeg` |
| `fluidsynth` | MIDI → MP3/AAC | `fluidsynth`, `ffmpeg` and a General MIDI SoundFont |
| `command`    | MIDI → MP3/AAC | any program; `{input}` is the MIDI file and `{output}` the file to write |

To ship files the book links to itself, such as recordings in an `audio/` folder, list them under `copy_files` in `book.yaml`. They are copied next to the EPUB and into the HTML edition at the same relative paths, so links like `audio/demo.wav` resolve. Use `abc_audio.folder` to keep the generated score audio apart from them:

```yaml
copy_files: [audio]
abc_audio:
  formats: [midi, mp3]
  folder: score-audio
```

With `auto`, a missing MIDI renderer leaves out the links, and a missing synthesizer keeps only the MIDI files, each with a warning. Explicitly chosen tools that are missing fail the build.

> [!NOTE]
> Links are relative to the EPUB file by default (`audio/mp3/ode-to-joy.mp3`). Reading systems resolve links inside the EPUB package, so most won't open these files when the EPUB is read on its own. Set `base_url` to where you publish the `audio/` folder so the links work in any reader.

Instruments, clicks and count-ins come from `%%MIDI` directives in each tune's header (before `K:`):

```abc
%%MIDI program 24                          % nylon-string guitar (General MIDI, 0-based)
%%MIDI chordvol 0                          % silence the backing abcjs generates from "chord" symbols
%%MIDI bassvol 0
%%MIDI drum dddd 76 77 77 77 90 60 60 60   % one bar of clicks: pattern, drum notes, velocities
%%MIDI drumon                              % clicks under the music
%%MIDI drumintro 1                         % bars of the drum pattern before the tune (count-in)
```

With the `abcjs` MIDI renderer, the count-in uses the drum pattern in effect when the music starts, so it has the same notes and volume as the clicks under the music.

### 8. Mermaid Diagrams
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

### 9. Chord Diagrams
~~~markdown
```chord
C    x32010  fingers=x32010
G    320003  fingers=210003
F    133211  fingers=134211
A    x,12,14,14,14,12  fingers=x,1,3,3,3,1
```
~~~
Each line defines one chord, `NAME FRETS [options]`, drawn side by side:

- **FRETS** has one entry per string, lowest string first: `x` = muted, `0` = open, a number = fret. Separate entries with commas when any fret is 10 or higher. The number of entries sets the number of strings, so `2000` draws a four-string ukulele chord.
- `fingers=` uses the same layout (`0`, `x` or `-` = no finger, `T` = thumb). Strings held by the same finger on the same fret are drawn as a barre.
- `base=N` sets the fret shown at the top of the diagram. By default it is the nut, or the lowest fretted note (labelled e.g. `5fr`) when the chord doesn't fit in the first four frets.
- `barre=N` draws a barre on fret N without needing `fingers=`.

` ```chords ` works as well. Diagrams are drawn as SVG by the Lua filter itself: inline in web readers, where they follow the light/dark color mode, and as SVG images in EPUB. A block with a syntax error is shown as source text with the error message, and the build prints a warning.

### 10. Rhythm Grids

Write counts and patterns the way you would in a monospaced text block. The first line is the header; every other row is matched to its columns by character position:

~~~markdown
```rhythm-grid
Count:   12  1  2 | 3  4  5 | 6  7 | 8  9 |10 11
Map A:    X  .  . | X  .  . | X  . | X  . | X  .
Guitar:   .  F  . | E  -  - | .  . | .  . | .  .
```
~~~

- Every line is `Label: cells`. `|` in the header marks a group boundary, drawn as a heavy rule.
- Cells: `X` strong, `x` light, `o` muted, `.` empty, `-` held from the previous cell. Anything else (`F`, `Bb`, `arrive`) is shown as text; words separated by single spaces (`next cycle`) span the columns they sit over.
- Text past the last column (`(3 + 3)`) becomes a note at the end of its row.
- Add `.circle` to draw a cycle as a clock face, one ring per row, with the first count at the top: ` ```{.rhythm-grid .circle title="Soleá landmarks"} `. `title` adds a heading to either form.

Grids are HTML tables in both web readers and EPUB, so they reflow and work on e-ink; circles are SVG. Each grid gets a generated description ("Map A: strong on 12, 3, 6, 8, 10") for screen readers. A block that cannot be parsed is shown as source text with the error message, and the build prints a warning.

#### Rhythm grid audio

When `abc_audio` is on, a grid with a `tempo` attribute also gets MIDI/audio files, linked below it in the EPUB like a score's:

~~~markdown
```{.rhythm-grid tempo=100 play="Map A; Map B" repeat=4}
Count:   12  1  2 | 3  4  5 | 6  7 | 8  9 |10 11
Map A:    X  .  . | X  .  . | X  . | X  . | X  .
Map B:    X  .  . | X  .  . | .  X | X  . | X  .
```
~~~

- `tempo` (required for audio): numbered counts per minute. Unnumbered header columns (`&`, `e`, `a`) split their count evenly.
- `play` (optional): the rows to sound. Commas sound together (`play="Person A, Person B"`); semicolons play groups one after another (`"Map A; Map B"`). By default every row with `X`, `x` or `o` sounds; text-only rows never do.
- `repeat` (optional, default 4): cycles of each group.
- `sound` (optional, default `clap`): General MIDI percussion, either one name for every row (`sound=claves`) or per row (`sound="Clave=claves, Bass=low-tom"`). Names: clap, claves, cowbell, woodblock, low-woodblock, maracas, cabasa, tambourine, side-stick, bass-drum, low-tom, high-tom, conga, low-conga, muted-conga, bongo, low-bongo, timbale, low-timbale, agogo, low-agogo, triangle, guiro, short-guiro, hi-hat, pedal-hi-hat, ride.
- `count-in` (optional): counts of woodblock before the claps. By default the second half of the cycle (the whole cycle when it has four counts or fewer), so a twelve-count grid shown from 1 counts in on 7–12 and one shown from 12 counts in on 6–11, entering on the cycle's first count.
- The woodblock keeps going under the claps as a practice click: high on every count named like the first header count, low on the others.
- `X`, `x` and `o` play the row's sound at `!fff!`, `!p!` and `!pp!`. The levels are far apart on purpose: synthesizers such as MuseScore change a clap's level by only a few decibels between neighbouring dynamics.

### 11. Fretboard Diagrams

Use `fretboard` with JSON to let [fretboard.js](https://moonwave99.github.io/fretboard.js/) calculate a scale across the neck:

~~~markdown
```{.fretboard alt="A minor pentatonic notes on guitar"}
{"title":"A minor pentatonic","fretCount":12,
 "scale":{"root":"A","type":"minor pentatonic"}}
```
~~~

For a chosen exercise or riff, supply explicit positions instead. String `1` is the high string; tuning is listed low to high. `label` is displayed on the dot, so it can indicate playing order or fingering.

~~~markdown
```fretboard
{"title":"Ascending exercise","fretCount":8,
 "dots":[{"string":6,"fret":5,"label":"1"},
         {"string":6,"fret":8,"label":"2"},
         {"string":5,"fret":5,"label":"3"}]}
```
~~~

Use `fretdrom` with [Fretdrom's JSON5 notation](https://github.com/morganp/fretdrom#scale-diagrams) for compact scale boxes, chord rows, or tablature:

~~~markdown
```{.fretdrom alt="A minor pentatonic box"}
{scale:{name:"A minor pentatonic",start_fret:5,num_frets:4,
 grid:[["R",".",".","x"],["x",".","x","."],
       ["x",".","x","."],["x",".","x","."],
       ["x",".",".","x"],["R",".",".","x"]]}}
```
~~~

The web reader bundles both JavaScript libraries, so its diagrams work offline. EPUB diagrams are SVG images: `fretboard` needs `playwright` plus Chrome/Chromium (`pip install 'libromorph[diagrams]'`), and `fretdrom` needs its CLI (`npm install -g fretdrom`). If a renderer is unavailable in `auto` mode, EPUB shows the block source. Set `fretboard_renderer` or `fretdrom_renderer` to an explicit engine to make a missing dependency a build error.

### 12. Jianpu (Numbered Notation)

A `jianpu` block holds a score in the [musojianpu syntax](https://github.com/geksiong/musojianpu/blob/main/docs/syntax.md):

~~~markdown
```jianpu
T:Example
K:G
M:4/4
| 3 3/5/ (6/1'/) 5 | 5 - - - |]
```
~~~

Attributes on the block choose how it is drawn, for example ` ```{.jianpu view=jianzi-vertical} `:

| Attribute | Values |
|-----------|--------|
| `view` | `jianpu` (default), `jianzi` (guqin 减字 alone, in rows), `jianzi-vertical` (in columns), `shakuhachi` (kana in columns) |
| `school` | `kinko` or `tozan`: the signs used by the `shakuhachi` view |
| `fingering` | `chinese` (default, 一二三) or `arabic` (123) |
| `alt` | Accessible description (default: the score's title) |

### 13. Lute Tablature

An `abctab` block holds music in the abctab2ps format, as [abctabjs reads it](https://github.com/geksiong/abctabjs/blob/main/docs/notation.md). Use it for lute, baroque guitar and similar tablature, alone or below music staves. Ordinary `abc` blocks still go to abcjs.

~~~markdown
```abctab
X:1
T:Four bars for the lute
M:4/4
L:1/4
Q:1/4=80
K:frenchtab
[a,bc,a1] ,c d a | [,da,c2] a2 | c/ d/ c1 a ,d | [,aa,c4] |]
```
~~~

A block may hold several tunes. Add `line-breaks=source` (` ```{.abctab line-breaks=source} `) to keep the line breaks of the source, and `alt` for an accessible description.

#### Output of jianpu and tablature

The web reader draws both kinds in the browser, with play and restart buttons (unless `abc_player` is off) and a "View Source" toggle. Clicking a note moves playback there. The libraries are bundled, so this works offline; they are copied only into books that use them.

For EPUB, scores become SVG images at build time. This needs `pip install 'libromorph[music]'` plus Chrome/Chromium, but no network. Without them, `auto` shows the source as text with a warning; set `jianpu_renderer: musojianpu` or `abctab_renderer: abctabjs` (or pass `--jianpu-renderer` / `--abctab-renderer`) to make that a build error. Problems that the libraries find in a score are printed as warnings during the EPUB build. With [`abc_audio`](#listening-to-scores) set, the EPUB links MIDI, MP3 or AAC files below these scores too. Their MIDI comes from the libraries themselves, so `midi_renderer` and `abc_swing` don't apply, and a score shown in several views shares one set of files.

---

## Updating the Bundled Score Libraries

To pick up changes in musojianpu or abctabjs, run `npm install` in their checkouts and rebuild the bundled copies from source:

```bash
uv run --no-project --with fonttools --with brotli python tools/vendor_scores.py ../musojianpu ../abctabjs
```

---

## Running Tests

pytest is a development dependency. With [uv](https://docs.astral.sh/uv/), `uv run` installs it into the project environment and runs the suite:

```bash
uv run pytest -v tests/test_libromorph.py
```

Without uv, install it yourself (`pip install pytest`) and run `pytest -v tests/test_libromorph.py`.
