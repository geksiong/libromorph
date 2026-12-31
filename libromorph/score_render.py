"""
libromorph.score_render: Build-time rendering of `jianpu` (musojianpu) and
`abctab` (abctabjs) fenced blocks to SVG for EPUB.

Both libraries are bundled and run in headless Chrome/Chromium via Playwright,
with the same script (js/scores.js) as the web reader.
"""

import base64
import gzip
import json
import os
from typing import Any, List, Optional, Tuple

from .render_utils import RenderError, check_playwright, extract_blocks_in_order, render_in_browser, write_svgs


PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__))
JS_DIR = os.path.join(PACKAGE_DIR, "templates", "html", "book_assets", "js")
OUTLINES_PATH = os.path.join(PACKAGE_DIR, "assets", "abctab-outlines.json.gz")

# Block class -> its library, the files in js/vendor it needs, and the fence
# attributes that change the drawing (same names and order as in the Lua filter)
ENGINES = {
    "jianpu": {
        "renderer": "musojianpu",
        "vendor": ["musojianpu.js", "jianzipu-font.js"],
        "licenses": "musojianpu.LICENSES.txt",
        "options": ["view", "school", "fingering"],
    },
    "abctab": {
        "renderer": "abctabjs",
        "vendor": ["abctabjs.js"],
        "licenses": "abctabjs.LICENSES.txt",
        "options": ["line-breaks"],
    },
}

JIANPU_RENDERER_CHOICES = ["auto", "musojianpu", "none"]
ABCTAB_RENDERER_CHOICES = ["auto", "abctabjs", "none"]

INSTALL_HINT = ("pip install 'libromorph[music]' (Playwright), plus Google Chrome/Chromium "
                "or `playwright install chromium`")


def _extract(engine: str, markdown: str) -> List[str]:
    """The block texts. A block with drawing options has them in an extra first
    line, so the same music with other options is a drawing of its own."""
    found = []
    for _, text, attrs in extract_blocks_in_order(markdown, [engine]):
        options = [f"{name}={attrs[name]}" for name in ENGINES[engine]["options"] if name in attrs]
        found.append(f"%%libromorph {' '.join(options)}\n{text}" if options else text)
    return found


def extract_jianpu_blocks(markdown: str) -> List[str]:
    return _extract("jianpu", markdown)


def extract_abctab_blocks(markdown: str) -> List[str]:
    return _extract("abctab", markdown)


def _resolve(engine: str, choice: str) -> Optional[str]:
    renderer = ENGINES[engine]["renderer"]
    if choice == "none":
        return None
    if choice not in ("auto", renderer):
        raise RenderError(f"Unknown {engine}_renderer '{choice}'. Choose from: auto, {renderer}, none")
    reason = check_playwright()
    if reason is None:
        return renderer
    if choice == "auto":
        print(f"[LibroMorph] Warning: no {engine} renderer available; EPUB scores will be shown as text.\n"
              f"  - {renderer}: {reason}")
        return None
    raise RenderError(f"{engine} renderer '{choice}' is unavailable: {reason}.\n  To fix: {INSTALL_HINT}")


def resolve_jianpu_renderer(choice: str) -> Optional[str]:
    return _resolve("jianpu", choice)


def resolve_abctab_renderer(choice: str) -> Optional[str]:
    return _resolve("abctab", choice)


def audio_key(engine: str, text: str) -> str:
    """What the audio of a block goes by, here and in the Lua filter. It leaves out the
    drawing options, so that the same music in several views shares its files."""
    return f"%%libromorph {engine}\n{text}"


_MIDI_JS = "([engine, sources]) => window.LibroMorphScores.renderMidi(engine, sources)"
_RENDER_JS = "([engine, sources, outlines]) => window.LibroMorphScores.renderImages(engine, sources, outlines)"


def _run(engine: str, js: str, arg: Any):
    scripts = [os.path.join(JS_DIR, "vendor", name) for name in ENGINES[engine]["vendor"]]
    scripts.append(os.path.join(JS_DIR, "scores.js"))
    try:
        return render_in_browser(scripts, js, arg)
    except RenderError as e:
        raise RenderError(f"{ENGINES[engine]['renderer']} failed: {e}")


def render_score_midi(engine: str, texts: List[str]) -> List[List[Tuple[str, bytes]]]:
    """(title, MIDI file) of each tune in each block."""
    return [[(tune["title"], base64.b64decode(tune["midi"])) for tune in tunes]
            for tunes in _run(engine, _MIDI_JS, [engine, texts])]


def _render(engine: str, texts: List[str], out_dir: str) -> int:
    unique = list(dict.fromkeys(texts))
    if not unique:
        return 0
    renderer = ENGINES[engine]["renderer"]
    print(f"[LibroMorph] Rendering {len(unique)} {engine} score(s) to SVG with {renderer}...")
    outlines = None
    if engine == "abctab":
        with gzip.open(OUTLINES_PATH, "rt", encoding="utf-8") as f:
            outlines = json.load(f)
    results = _run(engine, _RENDER_JS, [engine, unique, outlines])
    for result in results:
        for problem in result["problems"]:
            print(f"[LibroMorph] Warning: {engine} score '{result['title']}', {problem}")
    write_svgs(out_dir, unique, [result["svgs"] for result in results], renderer)
    return len(unique)


def render_jianpu_blocks(renderer: str, texts: List[str], out_dir: str) -> int:
    return _render("jianpu", texts, out_dir)


def render_abctab_blocks(renderer: str, texts: List[str], out_dir: str) -> int:
    return _render("abctab", texts, out_dir)
