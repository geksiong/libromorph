"""
libromorph.score_pdf: a printable score book with guitar tablature.

Collects the book's ABC scores in chapter order and prints them, each with a
tablature staff, to one PDF. Play-along tracks and listening items (whose
notation would give away the answer) are left out.

abcjs draws reliable tablature only for a score's first voice, so a score with
several voices is merged into one: every moment at which any voice starts a
note becomes one chord, lasting until the next such moment. That is how guitar
tablature normally shows a melody over a bass; the book itself keeps the
separate voices.

The tablature uses abcjs's lowest-fret choices. The build reports any note it
could not place and any above the 12th fret, as a rough playability check.
"""

import html
import json
import os
import re
from fractions import Fraction as Fr
from typing import Dict, List, Optional, Tuple

from .abc_render import ABCJS_CDN_URL
from .config import BookConfig
from .render_utils import RenderError, find_browser

FENCE = re.compile(r"^```(abc|\{\.abc[^}\n]*\})\n(.*?)^```", re.S | re.M)
NOTE = re.compile(r"(\^\^|\^|__|_|=)?([A-Ga-g])([,']*)")
LETTERS = "CDEFGAB"
NATURAL = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
ALTER = {"^^": 2, "^": 1, "__": -2, "_": -1, "=": 0}
TUNING = ["E,,", "A,,", "D,", "G,", "B,", "E"]       # sounding pitch; scores use clef=treble-8
STANDARD = [1, 2, 3, 4, 6, 8, 12, 16, 24, 32]           # note lengths in the output unit


class MergeError(Exception):
    pass


# ---------------------------------------------------------------------------
# Reading the book
# ---------------------------------------------------------------------------

def book_scores(config: BookConfig) -> List[Tuple[str, str]]:
    """(chapter title, ABC) for every printable score, in book order."""
    out = []
    for chapter in config.chapters:
        with open(chapter.file_path, encoding="utf-8") as f:
            text = f.read()
        for m in FENCE.finditer(text):
            if "listen" in m.group(1):
                continue
            abc = m.group(2)
            title = _field(abc, "T")
            if title.lower().startswith("play-along"):
                continue
            out.append((chapter.title, abc))
    return out


def _field(abc: str, name: str, default: str = "") -> str:
    m = re.search(rf"^{name}:\s*(.*)$", abc, re.M)
    return m.group(1).strip() if m else default


# ---------------------------------------------------------------------------
# Merging voices into one tablature line
# ---------------------------------------------------------------------------

def _voices(abc: str) -> Dict[str, List[str]]:
    """Body lines per voice, in order of appearance."""
    voices: Dict[str, List[str]] = {}
    current = "_"
    in_body = False
    for line in abc.split("\n"):
        if line.startswith("K:"):
            in_body = True
            continue
        m = re.match(r"^V:\s*(\S+)", line)
        if m:
            current = m.group(1)
            continue
        if not in_body or line.startswith("%") or re.match(r"^[A-Za-z]:", line):
            continue
        m = re.match(r"^\[V:\s*(\S+)\]\s*(.*)$", line)
        if m:
            current, line = m.group(1), m.group(2)
        voices.setdefault(current, []).append(line)
    return voices


def _length(token: str) -> Fr:
    if not token:
        return Fr(1)
    if set(token) == {"/"}:
        return Fr(1, 2 ** len(token))
    if "/" in token:
        top, bottom = token.split("/", 1)
        return Fr(int(top or 1), int(bottom or 2))
    return Fr(int(token))


def _parse_voice(lines: List[str], unit: Fr):
    """Notes as (start, end, (letter, octave, alter)) and chord symbols as (time, text)."""
    text = " ".join(lines)
    notes, symbols, t = [], [], Fr(0)
    acc: Dict[Tuple[str, int], int] = {}
    tied: Dict[Tuple[str, int, int], int] = {}        # pitch -> index of the note it continues
    i = 0
    token = re.compile(r'"([^"]*)"|!([^!]*)!|(\|\]|\|\||\||::|:\||\|:)|(\[[^\]]*\]|[zxZ]|(?:\^\^|\^|__|_|=)?[A-Ga-g][,\']*)(\d*/*\d*)(-?)|(\S)')
    for m in token.finditer(text):
        sym, deco, bar, item, length, tie, other = m.groups()
        if sym is not None:
            if not sym.startswith(("^", "_", "<", ">", "@")):
                symbols.append((t, sym))
            continue
        if deco is not None:
            continue
        if bar:
            acc = {}
            continue
        if other is not None:
            if other in "()":
                continue
            raise MergeError(f"cannot merge {other!r}")
        dur = _length(length) * unit
        if item[0] in "zxZ":
            t += dur
            continue
        chord = NOTE.findall(item[1:-1] if item.startswith("[") else item)
        for a, letter, marks in chord:
            octave = (5 if letter.islower() else 4) + marks.count("'") - marks.count(",")
            key = (letter.upper(), octave)
            if a:
                acc[key] = ALTER[a]
            pitch = (letter.upper(), octave, acc.get(key, 0))
            prev = tied.pop(pitch, None)
            if prev is not None and notes[prev][1] == t:
                notes[prev] = (notes[prev][0], t + dur, pitch)
                index = prev
            else:
                notes.append((t, t + dur, pitch))
                index = len(notes) - 1
            if tie:
                tied[pitch] = index
        t += dur
    return notes, symbols, t


def _midi(p) -> int:
    letter, octave, alter = p
    return 12 * (octave + 1) + NATURAL[letter] + alter


def _abc_name(p, state: Dict) -> str:
    letter, octave, alter = p
    key = (letter, octave)
    mark = ""
    if state.get(key, 0) != alter:
        mark = {2: "^^", 1: "^", 0: "=", -1: "_", -2: "__"}[alter]
        state[key] = alter
    name = letter.lower() + "'" * (octave - 5) if octave >= 5 else letter + "," * (4 - octave)
    return mark + name


def merge_voices(abc: str) -> str:
    """One-voice version of a multi-voice score: a chord at every onset."""
    voices = _voices(abc)
    if len(voices) < 2:
        return abc
    unit = Fr(_field(abc, "L", "1/8"))
    meter = _field(abc, "M", "4/4")
    bar_len = Fr(1) if meter in ("C", "C|") else Fr(meter)
    notes, symbols, end = [], [], Fr(0)
    for n, lines in enumerate(voices.values()):
        v_notes, v_symbols, v_end = _parse_voice(lines, unit)
        notes += v_notes
        if n == 0:
            symbols = v_symbols
        end = max(end, v_end)

    onsets = sorted({s for s, _, _ in notes} | {t for t, _ in symbols} | {Fr(0)})
    grid = Fr(1, 16)
    for value in [s for s, _, _ in notes] + [e for _, e, _ in notes] + [end]:
        while value / grid != int(value / grid):
            grid /= 2
            if grid < Fr(1, 128):
                raise MergeError("rhythm too fine to merge")

    events = []                       # (start, end, pitches or None for a rest)
    for n, t in enumerate(onsets):
        nxt = onsets[n + 1] if n + 1 < len(onsets) else end
        if nxt <= t:
            continue
        ends: Dict = {}
        for s, e, p in notes:
            if s == t:
                ends[p] = max(ends.get(p, t), e)
        starting = sorted(ends.items(), key=lambda pe: _midi(pe[0]))   # (pitch, end)
        sounding_until = max([e for s, e, _ in notes if s <= t < e], default=t)
        if starting:
            stop = min(nxt, max(e for _, e in starting))
            stop = max(stop, min(nxt, sounding_until))
            events.append((t, stop, starting))
            if stop < nxt:
                events.append((stop, nxt, None))
        elif sounding_until > t and events and events[-1][2] is not None and events[-1][1] == t:
            # nothing new starts (a chord symbol changes): the held chord continues
            hold = min(nxt, sounding_until)
            events[-1] = (events[-1][0], hold, events[-1][2])
            if hold < nxt:
                events.append((hold, nxt, None))
        else:
            events.append((t, nxt, None))

    sym_at = {t: s for t, s in symbols}
    bars, current, state, pos = [], [], {}, Fr(0)

    def emit(start, stop, pitches, first):
        nonlocal pos
        length = int((stop - start) / grid)
        parts = []
        while length:
            piece = max(x for x in STANDARD if x <= length)
            parts.append(piece)
            length -= piece
        for k, piece in enumerate(parts):
            prefix = f'"{sym_at[start]}"' if first and k == 0 and start in sym_at else ""
            if pitches is None:
                body = "z"
            else:
                names = "".join(_abc_name(p, state) for p in pitches)
                body = names if len(pitches) == 1 else f"[{names}]"
            dur = "" if piece == 1 else str(piece)
            tie = "-" if pitches is not None and (k < len(parts) - 1) else ""
            current.append(prefix + body + dur + tie)

    for start, stop, chord in events:
        first = True
        while start < stop:
            bar_end = (start // bar_len + 1) * bar_len
            piece_end = min(stop, bar_end)
            # after a bar line, only the notes still sounding carry on
            pitches = [p for p, e in chord if e > start] if chord else None
            emit(start, piece_end, pitches or None, first)
            if piece_end < stop and pitches and any(e > piece_end for _, e in chord):
                current[-1] = current[-1].rstrip("-") + "-"
            first = False
            start = piece_end
            if start == bar_end:
                bars.append(" ".join(current))
                current, state = [], {}
    if current:
        bars.append(" ".join(current))

    head = [l for l in abc.split("\n") if re.match(r"^[A-Za-z]:", l) and not l.startswith(("L:", "K:", "V:"))]
    head = [l for l in head if not l.startswith("%")]
    return "\n".join(head + [f"L:{grid}", "K:C clef=treble-8"] + _rows(bars, meter))


def _per_line(meter: str) -> int:
    """Bars per printed line: four in 2/4 and 3/4, two in longer bars."""
    try:
        value = Fr(1) if meter in ("C", "C|") else Fr(meter)
    except (ValueError, ZeroDivisionError):
        return 4
    return 4 if value <= Fr(3, 4) else 2


def _rows(bars: List[str], meter: str) -> List[str]:
    per = _per_line(meter)
    rows = [" | ".join(bars[i:i + per]) + " |" for i in range(0, len(bars), per)]
    if rows:
        rows[-1] = rows[-1][:-1] + "|]"
    return rows


def reflow(abc: str) -> str:
    """Lay a one-voice score out a fixed number of bars per line (abcjs's own
    line wrapping drops the tablature)."""
    if _voices(abc).keys() - {"_"}:
        return abc
    lines = abc.split("\n")
    head = [l for l in lines if re.match(r"^[A-Za-z]:", l)]
    k = next((i for i, l in enumerate(lines) if l.startswith("K:")), len(lines))
    body = " ".join(l for l in lines[k + 1:] if l and not l.startswith("%"))
    bars = [b.strip() for b in re.split(r"\|\]|\|\||\|", body) if b.strip()]
    return "\n".join(head + _rows(bars, _field(abc, "M", "4/4"))) if bars else abc


def prepare(abc: str) -> str:
    """The score as printed: MIDI and layout directives dropped, voices merged."""
    abc = "\n".join(l for l in abc.split("\n") if not l.startswith("%%"))
    try:
        merged = merge_voices(abc)
    except MergeError:
        merged = abc
    merged = reflow(merged)
    return re.sub(r"^T:.*\n?", "", merged, flags=re.M)


# ---------------------------------------------------------------------------
# Printing
# ---------------------------------------------------------------------------

PAGE = """<!doctype html><meta charset="utf-8"><title>{title}</title>
<style>
@page {{ size: A4; margin: 15mm 13mm; }}
body {{ font: 11pt Georgia, serif; color: #111; margin: 0; }}
h1 {{ font-size: 22pt; margin: 0 0 6mm; }}
h2 {{ font-size: 13pt; margin: 8mm 0 2mm; border-bottom: 1px solid #888; padding-bottom: 1mm; break-after: avoid; }}
h3 {{ font-size: 12pt; font-weight: normal; text-align: center; margin: 4mm 0 0; break-after: avoid; }}
p {{ line-height: 1.4; margin: 0 0 3mm; }}
.cover {{ break-after: page; }}
.tune svg {{ display: block; break-inside: avoid; }}
.tune {{ margin-bottom: 5mm; }}
</style>
<div class="cover"><h1>{title}</h1>
<p>Notation and tablature for the book's scores, in chapter order. Play-along tracks and listening items are left out.</p>
<p>Notation is written for guitar, sounding an octave lower. Tablature shows the lowest-fret string and fret for each note, with the top line as string 1; the lessons give the fingerings and positions to use where they differ.</p>
<p>Scores with a melody over a bass, or several parts, are printed as one line of chords: each chord is everything that starts together, lasting until the next. The book shows the separate voices.</p></div>
{body}
"""

RENDER_JS = """tunes => tunes.map((abc, i) => {
  const r = ABCJS.renderAbc("t" + i, abc, {
    oneSvgPerLine: true, add_classes: true, staffwidth: 640, paddingleft: 0, paddingright: 0, paddingbottom: 24,
    tablature: [{ instrument: "guitar", label: "", tuning: TUNING }],
  });
  const numbers = [...document.querySelectorAll("#t" + i + " text.abcjs-tab-number")].map(t => t.textContent.trim());
  return { warnings: (r[0] && r[0].warnings) || [], numbers };
})"""


def build_score_pdf(book_dir: str, output: Optional[str] = None) -> Tuple[str, List[str]]:
    """Writes the score PDF; returns its path and any playability warnings."""
    from playwright.sync_api import sync_playwright

    config = BookConfig.load(book_dir)
    scores = book_scores(config)
    if not scores:
        raise RenderError("the book has no printable ABC scores")
    titles = [_field(abc, "T") for _, abc in scores]
    prepared = [prepare(abc) for _, abc in scores]

    parts, chapter = [], None
    for i, ((ch, _), title) in enumerate(zip(scores, titles)):
        if ch != chapter:
            chapter = ch
            parts.append(f"<h2>{html.escape(ch)}</h2>")
        parts.append(f'<h3>{html.escape(title)}</h3><div class="tune" id="t{i}"></div>')
    page_html = PAGE.format(title=html.escape(config.title), body="\n".join(parts))

    if output is None:
        slug = re.sub(r"[^a-z0-9]+", "-", config.title.lower()).strip("-") or "book"
        output = os.path.join(book_dir, "dist", f"{slug}-scores.pdf")
    os.makedirs(os.path.dirname(os.path.abspath(output)), exist_ok=True)

    warnings: List[str] = []
    with sync_playwright() as p:
        launch = find_browser(p)
        if launch is None:
            raise RenderError("no Chromium/Chrome browser found for Playwright")
        browser = p.chromium.launch(**launch)
        try:
            page = browser.new_page()
            page.set_content(page_html)
            page.add_script_tag(url=ABCJS_CDN_URL)
            results = page.evaluate(RENDER_JS.replace("TUNING", json.dumps(TUNING)), prepared)
            for title, result in zip(titles, results):
                for w in result["warnings"]:
                    warnings.append(f"{title}: {re.sub('<[^>]+>', '', str(w))}")
                unplayable = [n for n in result["numbers"] if not n.isdigit()]
                high = [n for n in result["numbers"] if n.isdigit() and int(n) > 12]
                if not result["numbers"]:
                    warnings.append(f"{title}: no tablature was drawn")
                if unplayable:
                    warnings.append(f"{title}: {len(unplayable)} note(s) the tablature could not place")
                if high:
                    warnings.append(f"{title}: note(s) above the 12th fret ({', '.join(sorted(set(high)))})")
            page.pdf(path=output, format="A4", print_background=True,
                     margin={"top": "15mm", "bottom": "15mm", "left": "13mm", "right": "13mm"})
        finally:
            browser.close()
    return output, warnings
