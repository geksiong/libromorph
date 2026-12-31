# Music and Diagrams for Musicians

[← README](../README.md)

Scores, chords, rhythms and tablature are written as fenced code blocks. Web readers draw them in the browser; for EPUB they become SVG images at build time.

## ABC Music Notation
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

### Listening to scores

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

## Chord Diagrams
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

## Rhythm Grids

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

### Rhythm grid audio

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

## Fretboard Diagrams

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

## Jianpu (Numbered Notation)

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

## Lute Tablature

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

### Output of jianpu and tablature

The web reader draws both kinds in the browser, with play and restart buttons (unless `abc_player` is off) and a "View Source" toggle. Clicking a note moves playback there. The libraries are bundled, so this works offline; they are copied only into books that use them.

For EPUB, scores become SVG images at build time. This needs `pip install 'libromorph[music]'` plus Chrome/Chromium, but no network. Without them, `auto` shows the source as text with a warning; set `jianpu_renderer: musojianpu` or `abctab_renderer: abctabjs` (or pass `--jianpu-renderer` / `--abctab-renderer`) to make that a build error. Problems that the libraries find in a score are printed as warnings during the EPUB build. With [`abc_audio`](#listening-to-scores) set, the EPUB links MIDI, MP3 or AAC files below these scores too. Their MIDI comes from the libraries themselves, so `midi_renderer` and `abc_swing` don't apply, and a score shown in several views shares one set of files.
