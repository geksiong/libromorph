# Configuration

[← README](../README.md)

A book is a folder with Markdown chapters and a `book.yaml`. Every setting is optional. Where a setting also has a command-line option, the option wins.

## Sample `book.yaml`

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

## All Settings

File paths are relative to the book folder.

| Setting | Meaning |
|---------|---------|
| `title`, `subtitle`, `author`, `date`, `publisher`, `rights`, `description` | Shown on title pages and stored in the EPUB. `title` defaults to the folder's name; `author` may be a list. |
| `language` | Language code such as `en`, `ja` or `zh` (default `en`) |
| `cover` | Cover image. By default `cover.png`, `.jpg`, `.jpeg` or `.webp` in the book folder, or else a generated cover |
| `theme` | `classic-novel` (default), `technical`, `cjk-vertical`, `modern-minimal` or `fantasy-vintage` |
| `custom_css` | Your own stylesheet, used **in place of** the theme's. Start from a copy of a theme in `libromorph/themes/` |
| `vertical_layout` | Vertical columns, read right to left (default: only with `cjk-vertical`) |
| `toc` | `enabled` and `depth` (default 3), or just `toc: false` |
| `index` | `enabled`, `title` and `chapter_labels`, or just `index: false`. See [indexing](writing.md#back-of-the-book-indexing) |
| `chapters`, `front_matter`, `appendices`, `part_label`, `appendix_label` | [Order and grouping of chapters](#chapters-parts-front-matter-and-appendices) |
| `chapter_start`, `part_start` | [Numbering across volumes](#continuing-numbering-across-volumes) |
| `copy_files` | Files and folders to put next to the EPUB and into the website, for [links to your own recordings](music.md#listening-to-scores) and the like |
| `abc_renderer`, `abc_audio`, `abc_player`, `abc_swing` | [Scores and their audio](music.md#abc-music-notation) |
| `jianpu_renderer`, `abctab_renderer` | [Jianpu and tablature](music.md#output-of-jianpu-and-tablature) |
| `fretboard_renderer`, `fretdrom_renderer` | [Fretboard diagrams](music.md#fretboard-diagrams) |
| `mermaid_renderer` | [Mermaid diagrams](writing.md#mermaid-diagrams) |
| `slides`, `narration`, `video` | [Slides, narration and videos](slides.md) |

## Chapters, Parts, Front Matter and Appendices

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
- Each part gets an opening page: `part-01.html` in the web reader, and a page in the EPUB, headed "Part I: Sound and Signals" and followed by the intro file's text. The intro file has no title of its own; it can use any of the [chapter syntax](writing.md), and links to it (`[Part I](parts/part-1.md)`) go to the opening page.
- The web reader's sidebar and contents page group chapters under their parts, and previous/next links pass through the part pages.
- In the EPUB, parts are the top level of the table of contents. Each chapter in a part moves down one heading level (its `#` title becomes `<h2 class="chapter-title">`, which the themes style like a chapter title), so `toc.depth` still counts levels within a chapter.
- An EPUB with parts is split into files at second-level headings, so pages outside parts (front matter, appendices) also start a new page at each `##` section.
- Parts cannot be nested.

### Continuing numbering across volumes

A book that is one volume of a series can carry on the series' numbering. `chapter_start` sets the number shown for the first chapter and `part_start` the number of the first part (both default to 1):

```yaml
# Volume 2 starts at Chapter 18, in Part IV
chapter_start: 18
part_start: 4
```

The numbers change everywhere readers see them: the contents page, sidebar, chapter headings, part opening pages, EPUB table of contents and index references ("Ch. 18"). Front matter and appendices are unaffected, and page names (`chapter-01-…`, `part-01.html`) still count from 1. Volumes can share Markdown sources by listing paths outside the book folder (`../shared/chapters/18-identity.md`), but links between files only resolve when both files are in the same book.

## Command Line

### `libromorph build [book_dir]`

Builds the book in `book_dir` (default: the current folder).

| Option | Meaning |
|--------|---------|
| `-f`, `--format` | `all` (EPUB and HTML, the default), `epub`, `html`, `slides` or `video` |
| `-o`, `--output-dir` | Output folder (default: `dist` in the book folder) |
| `-t`, `--theme` | Theme |
| `--vertical`, `--horizontal` | Writing direction |
| `--title`, `--author`, `--lang`, `--cover` | Replace the book's title, author, language or cover |
| `--no-toc`, `--no-index` | Leave out the table of contents or the index |
| `--abc-renderer`, `--abc-audio`, `--abc-synth`, `--no-abc-player` | [Scores and their audio](music.md#abc-music-notation) |
| `--jianpu-renderer`, `--abctab-renderer` | [Jianpu and tablature](music.md#output-of-jianpu-and-tablature) |
| `--fretboard-renderer`, `--fretdrom-renderer` | [Fretboard diagrams](music.md#fretboard-diagrams) |
| `--mermaid-renderer` | [Mermaid diagrams](writing.md#mermaid-diagrams) |
| `--no-narration` | Slides without their [narration](slides.md#voice-narration) |
| `--video-format`, `--subtitles`, `--embed-subtitles`, `--video-height`, `--motion` | [Videos](slides.md#videos) |

### Other Commands

| Command | Meaning |
|---------|---------|
| `libromorph serve [path]` | Opens the built website in your browser. `path` is the book folder or the HTML folder (default: `dist/html`). `-p`, `--port` sets the port (default 8000); `--no-browser` only starts the server |
| `libromorph init [folder]` | Copies the demo book into a new folder (default: `my-book`) |
| `libromorph list-themes` | Lists the themes |
| `libromorph score-pdf [book_dir]` | [Prints the ABC scores](music.md#abc-music-notation) to a PDF; `-o`, `--output` sets its path |
| `libromorph narration install`, `remove` | Downloads or deletes the [voice for narrated slides](slides.md#voice-narration) |
