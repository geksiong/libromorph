# Slides, Narration and Videos

[← README](../README.md)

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


## Voice Narration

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

## Videos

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

## Editing a Deck

> [!NOTE]
> The project folders are build output. Edit the deck file, not `slides.md` in `dist/`, and build again: `npx slidev` picks up the change, and `node_modules` is kept.
