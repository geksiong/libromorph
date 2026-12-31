# LibroMorph (リブロモルフ)

> A Pandoc-powered command-line toolkit that turns folders of Markdown files into **EPUB 3** ebooks, responsive **HTML websites**, **slide decks** and narrated **videos**.

## Features

- 📖 **EPUB and website from one source**, with a generated cover, table of contents, search and light/dark modes
- 🎨 **[Five themes](#themes)**, from literary fiction to technical manuals
- 🎌 **[Japanese and Chinese typesetting](docs/writing.md)**: furigana (`{漢字|かんじ}`), vertical text and tate-chū-yoko
- 📝 **[Quizzes, hints and solutions](docs/writing.md#interactive-self-testing-quizzes)** that readers can open
- 🏷 **[Back-of-the-book index](docs/writing.md#back-of-the-book-indexing)** from terms marked in the text
- 📐 **[Math](docs/writing.md#math-formulas)** and **[Mermaid diagrams](docs/writing.md#mermaid-diagrams)**
- 🎵 **[Music](docs/music.md)**: ABC scores with playback, jianpu, lute tablature, chord and fretboard diagrams, and rhythm grids
- 🖥 **[Slidev decks](docs/slides.md)** using the same scores and diagrams, with optional voice narration
- 🎬 **[Videos](docs/slides.md#videos)** of those decks: small MKV or MP4 files with subtitles

## Installation

You need Python 3.8 or later and [Pandoc](https://pandoc.org/installing.html) 2.14 or later.

```bash
git clone https://github.com/geksiong/libromorph.git
cd libromorph
python3 -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e .
```

Activate the environment again in each new terminal before running `libromorph`.

### Optional Extras

Plain books, math, quizzes, chord diagrams and rhythm grids need nothing more. Websites also draw all scores and diagrams without extras. Install these only for what you use:

| To make | Install |
|---------|---------|
| ABC scores in EPUB | `pip install -e ".[music]"` and Chrome or Chromium, or [abcm2ps or abc2svg](docs/music.md#abc-music-notation) |
| Jianpu and lute tablature in EPUB or slides | `pip install -e ".[music]"` and Chrome or Chromium |
| Mermaid diagrams in EPUB | `pip install -e ".[diagrams]"` and Chrome or Chromium, or [mermaid-cli](docs/writing.md#mermaid-diagrams) |
| `fretboard` diagrams in EPUB or slides | `pip install -e ".[diagrams]"` and Chrome or Chromium |
| `fretdrom` diagrams in EPUB or slides | `npm install -g fretdrom` |
| MIDI, MP3 or AAC files of scores | [abc2midi, and MuseScore, TiMidity++ or FluidSynth](docs/music.md#listening-to-scores) |
| Slides | Nothing to prepare them; Node.js 22.22 or later to present them. Scores and diagrams in them need the same tools as EPUB |
| Voice narration | Node.js, then `libromorph narration install` (about 330 MB, includes ffmpeg) |
| Videos | `pip install -e ".[video]"`, Chrome or Chromium, Node.js 22.22 or later, and ffmpeg |

If you have no Chrome or Chromium, run `playwright install chromium` after the `pip` command. When a tool for scores or diagrams is missing, the EPUB shows the block's source text and the build prints a warning.

## Quick Start

1. Make a folder with a chapter in it. Files are chapters in name order, and each one's `#` heading is its title:

   ```bash
   mkdir my-book
   ```

   `my-book/01-beginnings.md`:

   ```markdown
   # Beginnings

   It was a quiet morning in [Kyoto]{.index}. {猫|ねこ} means *cat*.

   ::: tip
   Leave a blank line between paragraphs.
   :::
   ```

2. Add `my-book/book.yaml`:

   ```yaml
   title: My First Book
   author: Your Name
   theme: classic-novel
   ```

3. Build it, and open the website:

   ```bash
   libromorph build my-book
   libromorph serve my-book
   ```

The EPUB is `my-book/dist/my-first-book.epub`, and the website is in `my-book/dist/html`. Add more chapters and build again.

To see every feature in use, look at the [demo book](demo-book), or copy it and change it:

```bash
libromorph init demo-copy
libromorph build demo-copy
```

## Themes

Choose one with `theme:` in `book.yaml` or `--theme` on the command line.

- `classic-novel`: Elegant literary serif, first-line indents, chapter header flourishes, dropcaps, fleurons (`❦`).
- `technical`: Clean sans-serif, syntax-highlighted code blocks, admonitions (`note`, `tip`, `warning`, `theorem`), structured formula display.
- `cjk-vertical`: Traditional East Asian layout (`writing-mode: vertical-rl`), right-to-left EPUB page turning (`page-progression-direction="rtl"`), Mincho typography.
- `modern-minimal`: Clean Scandinavian / Swiss aesthetic, generous line-height, card-based components.
- `fantasy-vintage`: Antique parchment tones, illuminated dropcaps, decorative borders, ornamental dividers (`❧ ❧ ❧`).

## Documentation

- **[Configuration](docs/configuration.md)**: `book.yaml`, chapters and parts, and all commands and options
- **[Writing chapters](docs/writing.md)**: furigana, quizzes, index, callouts, math and Mermaid
- **[Music](docs/music.md)**: scores, audio, chords, rhythm grids, fretboards, jianpu and tablature
- **[Slides, narration and videos](docs/slides.md)**
- **[Development](docs/development.md)**: tests and bundled libraries
