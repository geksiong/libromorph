"""
libromorph.abc_audio: Build-time rendering of ABC scores to MIDI and audio for EPUB.

Each ```abc block is converted to one MIDI file per tune, and optionally
synthesized to MP3 and/or AAC with an external tool. The files are written to
`<epub folder>/audio/<format>/` and the Lua filter adds download links below
the score in the EPUB. `jianpu` and `abctab` blocks get files too, with MIDI made
by their own libraries (see score_render).

MIDI renderers for ABC (`abc_audio.midi_renderer` in book.yaml):
  - abc2midi : the abc2midi command-line tool from the abcMIDI package
  - abcjs    : abcjs in headless Chrome/Chromium via Playwright
  - auto     : first available of the above

Synthesizers for MP3/AAC (`abc_audio.synth`):
  - musescore  : MuseScore's command line (mscore / musescore4 / ...)
  - timidity   : TiMidity++ to WAV, then ffmpeg
  - fluidsynth : FluidSynth with a SoundFont to WAV, then ffmpeg
  - command    : a custom command line with {input}, {output} and {format}
  - auto       : first available of musescore, timidity, fluidsynth
"""

import base64
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from .render_utils import RenderError, check_playwright, content_hash, render_in_browser
from .abc_render import ABCJS_CDN_URL
from .indexer import slugify
from .score_render import render_score_midi


# Output format -> (link label, file extension). AAC is written in an MP4
# container (.m4a), which browsers and media players open directly.
AUDIO_FORMATS: Dict[str, Tuple[str, str]] = {
    "midi": ("MIDI", ".mid"),
    "mp3": ("MP3", ".mp3"),
    "aac": ("AAC", ".m4a"),
}

MIDI_RENDERERS = ["abc2midi", "abcjs"]
MIDI_RENDERER_CHOICES = ["auto"] + MIDI_RENDERERS
SYNTHS = ["musescore", "timidity", "fluidsynth"]
SYNTH_CHOICES = ["auto", "command"] + SYNTHS

# Executable names MuseScore installs under, newest first
MUSESCORE_BINARIES = ["mscore4portable", "musescore4", "mscore4", "MuseScore4",
                      "mscore", "musescore", "mscore3", "musescore3", "MuseScore3"]
MUSESCORE_MAC_PATHS = ["/Applications/MuseScore 4.app/Contents/MacOS/mscore",
                       "/Applications/MuseScore 3.app/Contents/MacOS/mscore"]
SOUNDFONT_PATHS = ["/usr/share/sounds/sf2/FluidR3_GM.sf2", "/usr/share/sounds/sf2/default-GM.sf2",
                   "/usr/share/soundfonts/FluidR3_GM.sf2", "/usr/share/soundfonts/default.sf2",
                   "/usr/local/share/soundfonts/default.sf2", "/opt/homebrew/share/soundfonts/default.sf2"]

INSTALL_HINTS = {
    "abc2midi": "install abcMIDI (e.g. `apt install abcmidi` or `brew install abcmidi`)",
    "abcjs": "pip install 'libromorph[music]' (Playwright), plus Google Chrome/Chromium "
             "or `playwright install chromium`",
    "musescore": "install MuseScore (https://musescore.org) and put `mscore` on PATH",
    "timidity": "install TiMidity++ and ffmpeg (e.g. `apt install timidity ffmpeg`)",
    "fluidsynth": "install FluidSynth, ffmpeg and a General MIDI SoundFont "
                  "(e.g. `apt install fluidsynth fluid-soundfont-gm ffmpeg`), or set abc_audio.soundfont",
    "command": "set abc_audio.command, e.g. \"mscore -o {output} {input}\"",
    "ffmpeg": "install ffmpeg (e.g. `apt install ffmpeg` or `brew install ffmpeg`)",
}

MANIFEST_ENV_VAR = "LIBROMORPH_ABC_AUDIO_MANIFEST"


class AbcAudioError(RenderError):
    pass


@dataclass
class AudioPlan:
    """What to render, resolved from the config after checking dependencies."""
    formats: List[str]
    midi_renderer: Optional[str]
    synth: Optional[str] = None
    command: Optional[str] = None
    soundfont: Optional[str] = None
    base_url: str = ""
    scores: bool = False  # jianpu and abctab blocks too


@dataclass
class TuneAudio:
    label: str
    files: List[Tuple[str, str]] = field(default_factory=list)  # (format, path relative to the EPUB folder)


# ---------------------------------------------------------------------------
# Config parsing
# ---------------------------------------------------------------------------

def parse_formats(value) -> List[str]:
    """Accepts a list or a comma separated string; 'none', false or empty disable audio."""
    if value is None or value is False:
        return []
    if value is True:
        return ["midi"]
    items = value if isinstance(value, list) else str(value).split(",")
    formats = []
    for item in items:
        name = str(item).strip().lower()
        if name in ("", "none", "off", "false"):
            continue
        if name == "mid":
            name = "midi"
        if name == "m4a":
            name = "aac"
        if name not in AUDIO_FORMATS:
            raise ValueError(f"Unknown abc_audio format '{item}'. Choose from: {', '.join(AUDIO_FORMATS)}")
        if name not in formats:
            formats.append(name)
    return formats


# ---------------------------------------------------------------------------
# Tool discovery and dependency checks
# ---------------------------------------------------------------------------

def find_musescore() -> Optional[str]:
    for name in MUSESCORE_BINARIES:
        path = shutil.which(name)
        if path:
            return path
    for path in MUSESCORE_MAC_PATHS:
        if os.path.exists(path):
            return path
    return None


def find_soundfont(configured: Optional[str]) -> Optional[str]:
    if configured:
        return configured if os.path.exists(configured) else None
    return next((p for p in SOUNDFONT_PATHS if os.path.exists(p)), None)


def check_midi_renderer(name: str) -> Optional[str]:
    if name == "abc2midi":
        return None if shutil.which("abc2midi") else "'abc2midi' not found on PATH"
    if name == "abcjs":
        return check_playwright()
    return f"unknown MIDI renderer '{name}'"


def check_synth(name: str, formats: List[str], command: Optional[str] = None,
                soundfont: Optional[str] = None) -> Optional[str]:
    """Returns None if `name` can produce every audio format in `formats`, or a reason string."""
    has_ffmpeg = shutil.which("ffmpeg") is not None
    if name == "command":
        if not command:
            return "abc_audio.command is not set"
        try:
            program = shlex.split(command)[0]
        except (ValueError, IndexError):
            return f"cannot parse abc_audio.command '{command}'"
        return None if shutil.which(program) or os.path.exists(program) else f"'{program}' not found on PATH"
    if name == "musescore":
        if not find_musescore():
            return "MuseScore ('mscore', 'musescore4', ...) not found on PATH"
        if "aac" in formats and not has_ffmpeg:
            return "'ffmpeg' not found on PATH (needed to encode AAC)"
        return None
    if name in ("timidity", "fluidsynth"):
        if not shutil.which(name):
            return f"'{name}' not found on PATH"
        if name == "fluidsynth" and not find_soundfont(soundfont):
            return (f"SoundFont '{soundfont}' not found" if soundfont
                    else "no General MIDI SoundFont found (set abc_audio.soundfont)")
        if not has_ffmpeg:
            return "'ffmpeg' not found on PATH (needed to encode MP3/AAC)"
        return None
    return f"unknown synth '{name}'"


def _resolve(kind: str, choice: str, candidates: List[str], check) -> Optional[str]:
    """Picks the configured tool, or the first usable candidate for 'auto' (None with a warning if none is)."""
    if choice != "auto":
        reason = check(choice)
        if reason is not None:
            raise AbcAudioError(
                f"ABC {kind} '{choice}' is unavailable: {reason}.\n  To fix: {INSTALL_HINTS[choice]}")
        return choice
    reasons = []
    for name in candidates:
        reason = check(name)
        if reason is None:
            return name
        reasons.append(f"  - {name}: {reason}")
    print(f"[LibroMorph] Warning: no ABC {kind} available.\n" + "\n".join(reasons))
    return None


def resolve_plan(formats: List[str], midi_renderer: str = "auto", synth: str = "auto",
                 command: Optional[str] = None, soundfont: Optional[str] = None,
                 base_url: str = "", abc: bool = True, scores: bool = False) -> Optional[AudioPlan]:
    """
    Checks dependencies up front and returns what will be rendered, or None if nothing will.
    Explicitly chosen tools that are unavailable are errors; 'auto' degrades with a warning
    (no synth: MIDI only; no MIDI renderer: no audio at all).
    `abc` and `scores` say whether the book has ABC, and jianpu or abctab, to render;
    in the plan, a `midi_renderer` of None or `scores` False leaves those out.
    """
    if not formats:
        return None
    midi_renderer = (midi_renderer or "auto").lower()
    synth = (synth or "auto").lower()
    if midi_renderer not in MIDI_RENDERER_CHOICES:
        raise AbcAudioError(f"Unknown abc_audio.midi_renderer '{midi_renderer}'. "
                            f"Choose from: {', '.join(MIDI_RENDERER_CHOICES)}")
    if synth not in SYNTH_CHOICES:
        raise AbcAudioError(f"Unknown abc_audio.synth '{synth}'. Choose from: {', '.join(SYNTH_CHOICES)}")
    if command and synth == "auto":
        synth = "command"

    renderer = _resolve("MIDI renderer", midi_renderer, MIDI_RENDERERS, check_midi_renderer) if abc else None
    if abc and renderer is None:
        print("[LibroMorph] Warning: EPUB scores will have no MIDI/audio links.")
    if scores:
        reason = check_playwright()
        if reason:
            print(f"[LibroMorph] Warning: jianpu and tablature will have no MIDI/audio links in EPUB: {reason}")
            scores = False
    if renderer is None and not scores:
        return None

    audio_formats = [f for f in formats if f != "midi"]
    chosen_synth = None
    if audio_formats:
        chosen_synth = _resolve("audio synth", synth, SYNTHS,
                                lambda name: check_synth(name, audio_formats, command, soundfont))
        if chosen_synth is None:
            print(f"[LibroMorph] Warning: skipping {', '.join(f.upper() for f in audio_formats)} files.")
            formats = [f for f in formats if f == "midi"]
            if not formats:
                return None
    return AudioPlan(formats=formats, midi_renderer=renderer, synth=chosen_synth,
                     command=command, soundfont=find_soundfont(soundfont) if chosen_synth == "fluidsynth" else soundfont,
                     base_url=base_url or "", scores=scores)


# ---------------------------------------------------------------------------
# ABC parsing helpers
# ---------------------------------------------------------------------------

def tune_titles(abc_text: str) -> List[str]:
    """Title (first T: field) of each tune in a block; tunes start at X: lines."""
    titles: List[Optional[str]] = []
    for line in abc_text.splitlines():
        if re.match(r"X:", line):
            titles.append(None)
        m = re.match(r"T:\s*(.*?)\s*$", line)
        if m and m.group(1):
            if not titles:
                titles.append(None)
            if titles[-1] is None:
                titles[-1] = m.group(1)
    return [t or "" for t in titles] or [""]


def _parse_play_order(order: str) -> List[str]:
    """'AAAA', 'A4', 'A2B', '(AB)2' -> list of part letters ('.' and spaces ignored)."""
    out: List[str] = []
    i, s = 0, re.sub(r"[\s.]", "", order)
    while i < len(s):
        if s[i] == "(":
            j = s.index(")", i)
            group, i = _parse_play_order(s[i + 1:j]), j + 1
        else:
            group, i = [s[i]], i + 1
        m = re.match(r"\d+", s[i:])
        count = int(m.group()) if m else 1
        i += len(m.group()) if m else 0
        out += group * count
    return out


def expand_play_order(abc_text: str) -> str:
    """
    Unrolls the ABC play order for MIDI. A `P:` line in a tune's header gives the
    order (`P:AAAA`, `P:A4`, `P:(AB)2`), and `P:` lines in the body start the
    named sections. abcjs ignores the header play order, so the sections are
    written out in that order before the MIDI is made; the printed score keeps
    the original text. Tunes without a header `P:` are returned unchanged.
    """
    tunes = re.split(r"(?m)^(?=X:)", abc_text)
    out = []
    for tune in tunes:
        lines = tune.split("\n")
        k = next((i for i, line in enumerate(lines) if line.startswith("K:")), None)
        order_line = next((line for line in lines[:k or 0] if line.startswith("P:")), None)
        if k is None or order_line is None:
            out.append(tune)
            continue
        preamble, sections, current = [], {}, None
        for line in lines[k + 1:]:
            m = re.match(r"P:\s*(\S+)", line)
            if m:
                current = m.group(1)
                sections.setdefault(current, [])
            elif current is None:
                preamble.append(line)
            else:
                sections[current].append(line)
        order = [p for p in _parse_play_order(order_line[2:]) if p in sections]
        if not order:
            out.append(tune)
            continue
        body = preamble + [line for part in order for line in sections[part] if line.strip()]
        header = [line for line in lines[:k + 1] if not line.startswith("P:")]
        out.append("\n".join(header + body) + "\n")
    return "".join(out)


# ---------------------------------------------------------------------------
# Rhythm grids to audio
# ---------------------------------------------------------------------------
#
# A ```rhythm-grid block with a `tempo` attribute also gets audio: it is turned
# into a percussion ABC tune and rendered like any score. The grid is read
# exactly as the Lua filter draws it (header counts, rows matched to columns
# by character position); X, x and o cells become handclaps at three levels.
#
#   tempo=80          numbered counts per minute (required for audio)
#   play="Map A"      rows to sound, comma separated (default: every row with X, x or o)
#   repeat=4          cycles of each group (default 4)
#   sound=claves      General MIDI percussion for every row, or per row:
#                     sound="Clave=claves, Surdo=low-tom" (default: clap)
#   count-in=6        counts of woodblock before the claps (default: the second
#                     half of the cycle, or the whole cycle if it has four counts
#                     or fewer), so the entry comes on the cycle's first count
#
# The woodblock keeps going under the claps as a practice click: high on every
# count named like the first header count, low on the other counts.

GRID_CLAP = 39                                   # General MIDI hand clap
# Names accepted by sound=, mapped to General MIDI percussion notes
GRID_SOUNDS = {
    "clap": 39, "claves": 75, "cowbell": 56, "woodblock": 76, "low-woodblock": 77,
    "maracas": 70, "cabasa": 69, "tambourine": 54, "side-stick": 37, "bass-drum": 36,
    "low-tom": 41, "high-tom": 50, "conga": 63, "low-conga": 64, "muted-conga": 62,
    "bongo": 60, "low-bongo": 61, "timbale": 65, "low-timbale": 66, "agogo": 67,
    "low-agogo": 68, "triangle": 81, "guiro": 74, "short-guiro": 73, "hi-hat": 42,
    "pedal-hi-hat": 44, "ride": 51,
}
# X and x sit 13 dB apart: MuseScore's clap only changes about 2 dB between ff and mf
GRID_DYNAMICS = {"X": "!fff!", "x": "!p!", "o": "!pp!"}
GRID_COUNT_IN = (76, 77)                         # hi / low wood block
_UNITS_PER_BEAT = 12                             # L:1/48, so a quarter note is 12 units


def _grid_tokens(line: str, start: int):
    tokens, cur, s = [], None, 0
    for i in range(start, len(line) + 1):
        c = line[i] if i < len(line) else " "
        if c in " \t|":
            if cur is not None:
                tokens.append((cur, s, i - 1))
                cur = None
        else:
            if cur is None:
                cur, s = "", i
            cur += c
    return tokens


def parse_rhythm_grid(text: str):
    """(header columns, rows) as the Lua filter reads them: columns are
    (text, start, end) and each row is (label, {column index: cell text})."""
    header, rows = None, []
    for line in text.splitlines():
        if not line.strip():
            continue
        colon = line.find(":")
        label = line[:colon].strip() if colon > 0 else ""
        if not label or not label[0].isalpha():
            raise ValueError(f"line without a 'Label:' prefix: {line}")
        tokens = _grid_tokens(line, colon + 1)
        if header is None:
            if not tokens:
                raise ValueError("the header row has no counts")
            header = tokens
            continue
        last_end = header[-1][2]
        cells = {}
        for tok, s, e in tokens:
            if s > last_end + 1:
                continue                         # a note past the last column
            ci = next((i for i, (_, cs, ce) in enumerate(header) if s <= ce and e >= cs), None)
            if ci is None:
                ci = min(range(len(header)), key=lambda i: abs((s + e) / 2 - (header[i][1] + header[i][2]) / 2))
            if ci in cells:
                if cells[ci] == ".":
                    cells[ci] = tok
                elif tok != ".":
                    cells[ci] += " " + tok
            else:
                cells[ci] = tok
        rows.append((label, cells))
    if header is None or not rows:
        raise ValueError("empty grid" if header is None else "no rows below the header")
    return header, rows


def _abc_drum(note: int) -> str:
    name = ["C", "^C", "D", "^D", "E", "F", "^F", "G", "^G", "A", "^A", "B"][note % 12]
    octave = note // 12 - 1
    if octave >= 5:
        return name.lower() + "'" * (octave - 5)
    return name + "," * (4 - octave)


def rhythm_grid_to_abc(text: str, attrs: Dict[str, str]) -> Tuple[Optional[str], Optional[str]]:
    """(ABC tune, None), or (None, reason) when the grid asks for audio but
    cannot have it, or (None, None) when it has no `tempo` attribute."""
    if not attrs.get("tempo"):
        return None, None
    try:
        tempo = float(attrs["tempo"])
        repeat = int(attrs.get("repeat", 4))
        header, rows = parse_rhythm_grid(text)
    except ValueError as e:
        return None, str(e)

    # Column lengths: each numbered count is one beat, shared equally with the
    # unnumbered columns after it (1 & 2 &, 1 e & a, ...)
    beats, current = [], None
    for i, (col, _, _) in enumerate(header):
        if col[0].isdigit() or current is None:
            current = [i]
            beats.append(current)
        else:
            current.append(i)
    lengths, beat_starts = {}, set()
    for group in beats:
        if _UNITS_PER_BEAT % len(group):
            return None, f"cannot divide a beat into {len(group)} columns"
        beat_starts.add(group[0])
        for i in group:
            lengths[i] = _UNITS_PER_BEAT // len(group)

    # play= picks rows: commas sound together, semicolons play groups in turn
    by_label = {label.lower(): (label, cells) for label, cells in rows}
    if attrs.get("play"):
        groups = [[w.strip().lower() for w in g.split(",") if w.strip()] for g in attrs["play"].split(";")]
        missing = [w for g in groups for w in g if w not in by_label]
        if missing:
            return None, f"play= names rows not in the grid: {', '.join(missing)}"
        groups = [[by_label[w] for w in g] for g in groups if g]
    else:
        groups = [[(label, cells) for label, cells in rows if any(c in GRID_DYNAMICS for c in cells.values())]]
    if not any(groups):
        return None, "no rows with X, x or o to play"

    # sound= picks the percussion: one name for every row, or Row=name pairs
    sounds, default_sound = {}, GRID_CLAP
    for item in [x.strip() for x in attrs.get("sound", "").split(",") if x.strip()]:
        row, _, name = item.rpartition("=")
        note = GRID_SOUNDS.get(name.strip().lower())
        if note is None:
            return None, f"unknown sound {name.strip()!r}; choose from {', '.join(GRID_SOUNDS)}"
        if row:
            if row.strip().lower() not in by_label:
                return None, f"sound= names a row not in the grid: {row.strip()}"
            sounds[row.strip().lower()] = note
        else:
            default_sound = note

    cycle = sum(lengths.values())
    first = header[beats[0][0]][0]

    def click(i):
        if i not in beat_starts:
            return f"z{lengths[i]}"
        hi = header[i][0] == first                       # every count named like the first
        return f"{'!mf!' if hi else '!mp!'}{_abc_drum(GRID_COUNT_IN[0 if hi else 1])}{lengths[i]}"

    try:
        lead = int(attrs["count-in"]) if attrs.get("count-in") else (len(beats) - len(beats) // 2 if len(beats) > 4 else len(beats))
    except ValueError:
        return None, f"count-in must be a number of counts, not {attrs['count-in']!r}"
    lead = max(0, min(lead, len(beats)))
    lead_cols = [i for group in beats[len(beats) - lead:] for i in group]
    lead_len = sum(lengths[i] for i in lead_cols)

    def pattern(cells, note):
        return " ".join(f"{GRID_DYNAMICS[cells[i]]}{_abc_drum(note)}{lengths[i]}"
                        if cells.get(i) in GRID_DYNAMICS else f"z{lengths[i]}" for i in range(len(header)))

    rest = f"z{cycle}"
    sections = len(groups) * repeat
    clicks = " ".join(click(i) for i in range(len(header)))
    voices = [(g, sounds.get(label.lower(), default_sound), cells)
              for g, group in enumerate(groups) for label, cells in group]
    title = attrs.get("title") or " then ".join(", ".join(label for label, _ in group) for group in groups)
    names = " ".join(f"V{n}" for n in range(len(voices) + 1))
    lead_in = (" ".join(click(i) for i in lead_cols) + " | ") if lead_cols else ""
    lines = ["X:1", f"T:{title}", "M:none", "L:1/48", f"Q:1/4={tempo:g}", f"%%score ({names})", "K:C",
             "V:V0", "%%MIDI channel 10", lead_in + " | ".join([clicks] * sections) + " |]"]
    for n, (g, note, cells) in enumerate(voices, 1):
        bars = [pattern(cells, note) if h == g else rest for h in range(len(groups)) for _ in range(repeat)]
        lines += [f"V:V{n}", "%%MIDI channel 10", (f"z{lead_len} | " if lead_len else "") + " | ".join(bars) + " |]"]
    return "\n".join(lines) + "\n", None


# ---------------------------------------------------------------------------
# MIDI renderers: each takes a list of ABC texts and returns, per text, the MIDI bytes of each tune
# ---------------------------------------------------------------------------

# abcjs only makes a count-in when `drumIntro` is passed as an option, so the
# abc2midi directive `%%MIDI drumintro N` (N bars of the current drum pattern
# before the tune) is read from each tune's own text and passed through.
_ABCJS_MIDI_JS = """(texts) => texts.map((abc) => {
    const sources = abc.split(/^(?=X:)/m).filter((part) => /^X:/.test(part));
    return ABCJS.parseOnly(abc).map((tune, i) => {
        const options = { midiOutputType: "binary" };
        const intro = (sources[i] || abc).match(/^%%MIDI\\s+drumintro\\s+(\\d+)/m);
        if (intro) options.drumIntro = parseInt(intro[1], 10);
        const midi = ABCJS.synth.getMidiFile(tune, options);
        let s = "";
        for (let i = 0; i < midi.length; i++) s += String.fromCharCode(midi[i]);
        return btoa(s);
    });
})"""


def _read_varlen(data: bytes, i: int) -> Tuple[int, int]:
    value = 0
    while True:
        b = data[i]
        i += 1
        value = (value << 7) | (b & 0x7F)
        if not b & 0x80:
            return value, i


def fix_program_channels(midi: bytes) -> bytes:
    """
    abcjs writes every track's program change on channel 0, although each
    track's notes use their own channel, so synthesizers that follow channels
    play every voice but the first with the default instrument (piano), and a
    note-less track's program 0 can reset channel 0. Each program change is
    moved to the channel of its track's notes; program changes in tracks that
    play no notes move to channel 16, which nothing uses.
    """
    data = bytearray(midi)
    if data[:4] != b"MThd":
        return midi
    i = 8 + int.from_bytes(data[4:8], "big")
    while i + 8 <= len(data) and data[i:i + 4] == b"MTrk":
        length = int.from_bytes(data[i + 4:i + 8], "big")
        start, end = i + 8, i + 8 + length
        programs, note_channel, j, status = [], None, start, 0
        while j < end:
            _, j = _read_varlen(data, j)
            b = data[j]
            if b == 0xFF:                                  # meta event
                _, k = _read_varlen(data, j + 2)
                length_meta, _ = _read_varlen(data, j + 2)
                j = k + length_meta
                continue
            if b in (0xF0, 0xF7):                          # sysex
                length_sys, k = _read_varlen(data, j + 1)
                j = k + length_sys
                continue
            explicit = bool(b & 0x80)
            if explicit:
                status = b
                j += 1
            kind = status & 0xF0
            if kind == 0xC0 and explicit:
                programs.append(j - 1)                     # position of the status byte
            if kind == 0x90 and data[j + 1] > 0 and note_channel is None:
                note_channel = status & 0x0F
            j += 1 if kind in (0xC0, 0xD0) else 2
        target = note_channel if note_channel is not None else 15
        for pos in programs:
            data[pos] = 0xC0 | target
        i = end
    return bytes(data)


def _render_midi_abcjs(texts: List[str]) -> List[List[bytes]]:
    try:
        results = render_in_browser(ABCJS_CDN_URL, _ABCJS_MIDI_JS, texts)
    except RenderError as e:
        raise AbcAudioError(f"abcjs MIDI export failed: {e}")
    return [[fix_program_channels(base64.b64decode(m)) for m in tunes] for tunes in results]


def _render_midi_abc2midi(texts: List[str]) -> List[List[bytes]]:
    results = []
    for abc in texts:
        with tempfile.TemporaryDirectory() as tmpdir:
            src = os.path.join(tmpdir, "score.abc")
            with open(src, "w", encoding="utf-8") as f:
                # abc2midi only plays tunes that start with an X: field
                f.write(("" if re.search(r"^X:", abc, re.M) else "X:1\n") + abc + "\n")
            # Without -o, abc2midi writes score<X>.mid for every tune in the file
            res = subprocess.run(["abc2midi", src], capture_output=True, text=True, cwd=tmpdir)
            files = [f for f in os.listdir(tmpdir) if re.fullmatch(r"score\d*\.mid", f)]
            files.sort(key=lambda f: int(re.sub(r"\D", "", f) or 0))
            if not files:
                raise AbcAudioError(f"abc2midi failed:\n{res.stderr or res.stdout}")
            tunes = []
            for name in files:
                with open(os.path.join(tmpdir, name), "rb") as f:
                    tunes.append(f.read())
            results.append(tunes)
    return results


_MIDI_FUNCS = {
    "abc2midi": _render_midi_abc2midi,
    "abcjs": _render_midi_abcjs,
}


# ---------------------------------------------------------------------------
# Synthesis: MIDI -> MP3 / AAC
# ---------------------------------------------------------------------------

def _run(cmd: List[str], what: str, env: Optional[Dict[str, str]] = None):
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, env=env)
    except OSError as e:
        raise AbcAudioError(f"{what} failed to start: {e}")
    if res.returncode != 0:
        raise AbcAudioError(f"{what} failed:\n$ {shlex.join(cmd)}\n{res.stderr or res.stdout}")


def _encode(wav: str, out: str, fmt: str):
    codec = (["-codec:a", "libmp3lame", "-q:a", "2"] if fmt == "mp3"
             else ["-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart"])
    _run(["ffmpeg", "-y", "-loglevel", "error", "-i", wav, *codec, out], "ffmpeg")


def _musescore_env() -> Dict[str, str]:
    env = dict(os.environ)
    # MuseScore is a Qt app: let it run without a display on headless Linux machines
    if sys.platform.startswith("linux") and not (env.get("DISPLAY") or env.get("WAYLAND_DISPLAY")):
        env.setdefault("QT_QPA_PLATFORM", "offscreen")
    return env


def synthesize(plan: AudioPlan, midi_path: str, out_path: str, fmt: str, workdir: str):
    """Renders one MIDI file to `out_path` in `fmt` ('mp3' or 'aac')."""
    if out_path and os.path.exists(out_path):
        os.remove(out_path)
    if plan.synth == "command":
        cmd = [arg.format(input=midi_path, output=out_path, format=fmt) for arg in shlex.split(plan.command)]
        _run(cmd, "abc_audio.command")
    elif plan.synth == "musescore" and fmt == "mp3":
        _run([find_musescore(), "-o", out_path, midi_path], "MuseScore", env=_musescore_env())
    else:
        wav = os.path.join(workdir, "synth.wav")
        if plan.synth == "musescore":
            _run([find_musescore(), "-o", wav, midi_path], "MuseScore", env=_musescore_env())
        elif plan.synth == "timidity":
            _run(["timidity", "-Ow", "-o", wav, midi_path], "TiMidity")
        elif plan.synth == "fluidsynth":
            _run(["fluidsynth", "-ni", "-q", "-F", wav, "-r", "44100", plan.soundfont, midi_path], "FluidSynth")
        _encode(wav, out_path, fmt)
    if not os.path.exists(out_path) or os.path.getsize(out_path) == 0:
        raise AbcAudioError(f"{plan.synth} produced no {fmt.upper()} output at {out_path}")


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------

def _clear_old_outputs(audio_dir: str, formats: List[str]):
    """Removes files from earlier builds so renamed or deleted scores don't linger."""
    for fmt in formats:
        fmt_dir = os.path.join(audio_dir, fmt)
        ext = AUDIO_FORMATS[fmt][1]
        if os.path.isdir(fmt_dir):
            for name in os.listdir(fmt_dir):
                path = os.path.join(fmt_dir, name)
                if name.endswith(ext) and os.path.isfile(path):
                    os.remove(path)


def render_abc_audio(plan: AudioPlan, texts: List[str], epub_dir: str,
                     subdir: str = "audio",
                     prefixes: Optional[Dict[str, str]] = None,
                     swing: int = 0,
                     scores: Optional[Dict[str, Tuple[str, str]]] = None) -> Dict[str, List[TuneAudio]]:
    """
    Renders unique ABC texts to `<epub_dir>/<subdir>/<format>/<name><ext>`.
    `prefixes` maps an ABC text to a file-name prefix such as "05-02" (chapter
    and track), giving names like `05-02-first-tangos-melody.mp3`.
    `scores` holds jianpu and abctab blocks as {audio_key: (engine, text)}; their
    keys take the place of the text. Swing is not applied to them.
    Returns {sha1(text): [TuneAudio per tune]} with paths relative to `epub_dir`.
    """
    unique = list(dict.fromkeys(texts)) if plan.midi_renderer else []
    scores = scores if scores and plan.scores else {}
    if not unique and not scores:
        return {}
    audio_dir = os.path.join(epub_dir, subdir)
    _clear_old_outputs(audio_dir, plan.formats)

    # (text or key, title of each tune, MIDI of each tune, swing)
    jobs: List[Tuple[str, List[str], List[bytes], int]] = []
    if unique:
        print(f"[LibroMorph] Rendering {len(unique)} ABC score(s) to MIDI with {plan.midi_renderer}...")
        try:
            midis = _MIDI_FUNCS[plan.midi_renderer]([expand_play_order(t) for t in unique])
        except AbcAudioError:
            raise
        except RenderError as e:
            raise AbcAudioError(str(e))
        for text, tunes in zip(unique, midis):
            if not tunes:
                raise AbcAudioError(f"{plan.midi_renderer} produced no MIDI for block:\n{text[:200]}")
            jobs.append((text, tune_titles(text), tunes, score_swing(text, swing)))
    for engine in dict.fromkeys(engine for engine, _ in scores.values()):
        keys = [key for key, (e, _) in scores.items() if e == engine]
        print(f"[LibroMorph] Rendering {len(keys)} {engine} score(s) to MIDI...")
        for key, tunes in zip(keys, render_score_midi(engine, [scores[key][1] for key in keys])):
            jobs.append((key, [title for title, _ in tunes], [midi for _, midi in tunes], 0))

    audio_formats = [f for f in plan.formats if f != "midi"]
    if audio_formats:
        print(f"[LibroMorph] Synthesizing {', '.join(f.upper() for f in audio_formats)} with {plan.synth}...")

    used_names = set()
    result: Dict[str, List[TuneAudio]] = {}
    with tempfile.TemporaryDirectory() as workdir:
        for text, titles, tunes, amount in jobs:
            # en and em dashes separate words in titles such as "ii–V–I"
            base = slugify(re.sub(r"[–—]", " ", titles[0])) or "score"
            if prefixes and text in prefixes:
                base = f"{prefixes[text]}-{base}"
            name, n = base, 2
            while name in used_names:
                name, n = f"{base}-{n}", n + 1
            used_names.add(name)

            entries = []
            for i, midi in enumerate(tunes):
                if amount > 50:
                    midi = swing_midi(midi, amount)
                title = titles[i] if i < len(titles) else ""
                stem = name if len(tunes) == 1 else f"{name}-{i + 1}"
                label = "" if len(tunes) == 1 else (title or f"Tune {i + 1}")
                entry = TuneAudio(label=label)

                if "midi" in plan.formats:
                    midi_path = os.path.join(audio_dir, "midi", stem + ".mid")
                    os.makedirs(os.path.dirname(midi_path), exist_ok=True)
                else:
                    midi_path = os.path.join(workdir, stem + ".mid")
                with open(midi_path, "wb") as f:
                    f.write(midi)

                for fmt in plan.formats:
                    ext = AUDIO_FORMATS[fmt][1]
                    rel = f"{subdir}/{fmt}/{stem}{ext}"
                    if fmt != "midi":
                        out_path = os.path.join(epub_dir, *rel.split("/"))
                        os.makedirs(os.path.dirname(out_path), exist_ok=True)
                        synthesize(plan, midi_path, out_path, fmt, workdir)
                    entry.files.append((fmt, rel))
                entries.append(entry)
            result[content_hash(text)] = entries
    return result


_SWING_RE = re.compile(r"^%%MIDI\s+swing\s+(\d+)", re.M)


def score_swing(abc_text: str, default: int = 0) -> int:
    """The swing percentage for a score: its own `%%MIDI swing N`, else the book's
    default; 0 when the meter is not X/4, the only meters swung."""
    m = _SWING_RE.search(abc_text)
    amount = int(m.group(1)) if m else default
    meter = re.search(r"^M:\s*(\S+)", abc_text, re.M)
    value = meter.group(1) if meter else "4/4"
    if value == "C":
        value = "4/4"
    if not re.fullmatch(r"\d+/4", value):
        return 0
    return min(amount, 75)


def _write_varlen(n: int) -> bytes:
    out = [n & 0x7F]
    n >>= 7
    while n:
        out.append(0x80 | (n & 0x7F))
        n >>= 7
    return bytes(reversed(out))


def _track_events(data: bytes, start: int, end: int):
    """[absolute tick, event bytes] for one track, with running status made explicit."""
    events, t, status, j = [], 0, 0, start
    while j < end:
        dt, j = _read_varlen(data, j)
        t += dt
        b = data[j]
        if b == 0xFF:
            length, k = _read_varlen(data, j + 2)
            events.append([t, bytes(data[j:k + length])])
            j = k + length
        elif b in (0xF0, 0xF7):
            length, k = _read_varlen(data, j + 1)
            events.append([t, bytes(data[j:k + length])])
            j = k + length
        else:
            if b & 0x80:
                status = b
                j += 1
            n = 1 if status & 0xF0 in (0xC0, 0xD0) else 2
            events.append([t, bytes([status]) + bytes(data[j:j + n])])
            j += n
    return events


def swing_midi(midi: bytes, swing: int) -> bytes:
    """
    Swing offbeat eighths, as abcjs's own player does: an onset halfway through a
    quarter-note beat moves later when nothing else in its track sounds inside
    that beat (so sixteenths and triplets are left alone). Notes ending at that
    point are lengthened to meet it. 66 gives 2:1 swing; 50 or less, none. The
    drum channel (the click) is untouched.
    """
    data = bytes(midi)
    if data[:4] != b"MThd" or swing <= 50:
        return midi
    division = int.from_bytes(data[12:14], "big")
    if division & 0x8000 or division % 2:
        return midi
    beat, half = division, division // 2
    shift = round(half * (min(swing, 75) / 50 - 1))
    header_end = 8 + int.from_bytes(data[4:8], "big")
    out, i = bytearray(data[:header_end]), header_end
    while i + 8 <= len(data) and data[i:i + 4] == b"MTrk":
        length = int.from_bytes(data[i + 4:i + 8], "big")
        events = _track_events(data, i + 8, i + 8 + length)
        is_note = lambda ev: (ev[0] & 0xF0) in (0x80, 0x90) and (ev[0] & 0x0F) != 9
        onsets = sorted({t for t, ev in events if is_note(ev) and ev[0] & 0xF0 == 0x90 and ev[2] > 0})
        swung = set()
        for n, t in enumerate(onsets):
            if t % beat != half:
                continue
            prev_ok = n == 0 or onsets[n - 1] <= t - half
            next_ok = n == len(onsets) - 1 or onsets[n + 1] >= t + half
            if prev_ok and next_ok:
                swung.add(t)
        for event in events:
            if event[0] in swung and is_note(event[1]):
                event[0] += shift
        events.sort(key=lambda e: e[0])
        body, last = bytearray(), 0
        for t, ev in events:
            body += _write_varlen(t - last) + ev
            last = t
        out += b"MTrk" + len(body).to_bytes(4, "big") + body
        i += 8 + length
    return bytes(out)


def link_href(rel_path: str, base_url: str = "") -> str:
    href = urllib.parse.quote(rel_path)
    if base_url:
        return base_url.rstrip("/") + "/" + href
    return href


def write_manifest(path: str, audio: Dict[str, List[TuneAudio]], base_url: str = ""):
    """
    Writes the table the Lua filter reads, one line per tune:
    <sha1>\\t<label>\\t<LABEL>=<href>\\t<LABEL>=<href>...
    """
    with open(path, "w", encoding="utf-8") as f:
        for digest, tunes in audio.items():
            for tune in tunes:
                label = re.sub(r"[\t\r\n]+", " ", tune.label)
                links = [f"{AUDIO_FORMATS[fmt][0]}={link_href(rel, base_url)}" for fmt, rel in tune.files]
                f.write("\t".join([digest, label, *links]) + "\n")
