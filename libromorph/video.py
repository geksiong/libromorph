"""
libromorph.video: Turns Slidev decks and their narration into video files.

The deck is built as a website and photographed once per slide and click. The pictures are
not repeated at a steady frame rate: each is encoded once and then held, with nearly empty
frames where a player needs one. All times are whole ticks of 1/25 second, so that picture,
sound and subtitles cannot drift apart.

With `motion`, the deck is played a second time with its clock stopped, and moved on by one
tick per picture. Pictures that stay the same are still held.
"""

import hashlib
import http.server
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import unicodedata
from contextlib import contextmanager
from dataclasses import dataclass, field
from functools import partial
from typing import Dict, List, Optional, Tuple

from .narration import ADDON_DIR, INSTALL_COMMAND, find_ffmpeg
from .render_utils import RenderError, check_playwright, find_browser

FORMATS = ("mkv", "mp4")
SUBTITLES = ("ass", "srt", "none")

TICKS = 25            # per second
SAMPLE_RATE = 48000
TICK_BYTES = SAMPLE_RATE // TICKS * 4  # 16-bit stereo

# Seconds; the first three are the same in narration-player.vue
SILENT_CLICK = 1
SILENT_SLIDE = 3
CAPTION_RATE = 14     # characters per second, for text without audio
SLIDE_PAUSE = 0.5     # before a slide's narration
END_PAUSE = 1

# Some players draw subtitles only on new frames, and seek only to frames or keyframes
MAX_HOLD = 1
MAX_KEYFRAME_GAP = 30

LINE_WIDTH = 42       # characters of a subtitle line; CJK characters count as two
SETTLE_TIMEOUT = 10

LANGUAGES = {"en": "eng", "ja": "jpn", "zh": "chi", "ko": "kor", "fr": "fre", "de": "ger", "es": "spa", "it": "ita",
             "pt": "por", "nl": "dut", "ru": "rus", "ms": "may", "id": "ind", "ta": "tam", "th": "tha", "vi": "vie"}


class VideoError(RenderError):
    pass


@dataclass
class VideoSettings:
    format: str = "mkv"
    subtitles: str = "ass"
    embed_subtitles: bool = True
    height: int = 1080
    motion: bool = False

    @classmethod
    def load(cls, data) -> "VideoSettings":
        """The `video:` mapping of book.yaml."""
        data = data or {}
        if not isinstance(data, dict):
            raise ValueError("video must be a mapping with format, subtitles, embed_subtitles, height or motion")
        unknown = set(data) - {"format", "subtitles", "embed_subtitles", "height", "motion"}
        if unknown:
            raise ValueError(f"video: unknown setting '{sorted(map(str, unknown))[0]}'")
        fmt = str(data.get("format") or "mkv").lower()
        if fmt not in FORMATS:
            raise ValueError(f"video.format must be one of {', '.join(FORMATS)}, not '{fmt}'")
        subtitles = data.get("subtitles", "ass")
        subtitles = str(subtitles).lower() if subtitles else "none"
        if subtitles not in SUBTITLES:
            raise ValueError(f"video.subtitles must be one of {', '.join(SUBTITLES)}, not '{subtitles}'")
        embed = data.get("embed_subtitles")
        if embed is None:
            embed = fmt == "mkv"
        if not isinstance(embed, bool):
            raise ValueError(f"video.embed_subtitles must be true or false, not {embed!r}")
        if embed and fmt == "mp4" and subtitles == "ass":
            raise ValueError("MP4 files cannot contain ASS subtitles: use MKV or SRT, or set "
                             "video.embed_subtitles to false for a separate file")
        height = data.get("height", 1080)
        if isinstance(height, bool) or not isinstance(height, int) or not 240 <= height <= 4320 or height % 2:
            raise ValueError(f"video.height must be an even number from 240 to 4320, not {height!r}")
        motion = data.get("motion", False)
        if not isinstance(motion, bool):
            raise ValueError(f"video.motion must be true or false, not {motion!r}")
        return cls(fmt, subtitles, embed, height, motion)


@dataclass
class Shot:
    """A picture of the deck at one click of one slide."""
    no: int
    alias: Optional[str]
    click: int
    image: str
    revealed: List[str] = field(default_factory=list)  # pictures after each [reveal] of the script


@dataclass
class Part:
    """A stretch of narration, or silence if there is no `src`."""
    text: str = ""
    src: Optional[str] = None
    seconds: float = 0


@dataclass
class Step:
    """One picture, or one stretch of motion, and what is heard during it."""
    no: int
    click: int
    image: str
    parts: List[Part] = field(default_factory=list)
    revealed: int = 0   # hidden answers opened on the slide


@dataclass
class Timeline:
    ticks: int = 0
    images: List[Tuple[int, str]] = field(default_factory=list)      # (start, image), where it changes
    cues: List[Tuple[int, int, str]] = field(default_factory=list)   # (start, end, text)
    starts: List[int] = field(default_factory=list)                  # of each step


def check_tools() -> Optional[str]:
    """Why no video can be made, or None."""
    if not shutil.which("npm") or not shutil.which("npx"):
        return "Node.js and npm not found: see https://nodejs.org"
    if not find_ffmpeg():
        return f"ffmpeg not found: install it, or run '{INSTALL_COMMAND}', which includes it"
    reason = check_playwright()
    return f"{reason} (pip install playwright, then playwright install chromium)" if reason else None


# ---------------------------------------------------------------------------
# Pictures
# ---------------------------------------------------------------------------

def _run(cmd: List[str], what: str, cwd: str):
    res = subprocess.run(cmd, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True, encoding="utf-8", errors="replace")
    if res.returncode != 0:
        raise VideoError(f"{what} failed:\n" + "\n".join(res.stdout.strip().split("\n")[-30:]))


def _installed(project: str) -> bool:
    """Whether node_modules has the packages that package.json now asks for."""
    try:
        with open(os.path.join(project, "package.json"), encoding="utf-8") as f:
            wanted = json.load(f)["dependencies"]
        with open(os.path.join(project, "package-lock.json"), encoding="utf-8") as f:
            locked = json.load(f)["packages"][""].get("dependencies")
    except (OSError, ValueError, KeyError):
        return False
    return wanted == locked and all(os.path.isdir(os.path.join(project, "node_modules", n)) for n in wanted)


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


NAV = "document.querySelector('#app').__vue_app__._context.provides['$$slidev-context']"

# Whether the current slide has loaded everything it shows
READY_JS = f"""([no, click]) => {{
  const nav = {NAV}.nav, page = document.querySelector('.slidev-page-active');
  return nav.currentSlideNo === no && nav.clicks === click && page && document.fonts.status === 'loaded'
    && !page.querySelector('.slidev-slide-loading')
    && [...page.querySelectorAll('img')].every(i => i.complete)
    && [...page.querySelectorAll('.mermaid')].every(m => !m.shadowRoot || m.shadowRoot.querySelector('svg'));
}}"""

# The narration player and Slidev's own controls
HIDE_CSS = ".libromorph-narration, #slide-container > .absolute.bottom-0.left-0 { display: none !important; }"


# Opens the first `count` quiz answers, hints and solutions of the slide; returns how many it has
REVEAL_JS = """count => {
  const all = document.querySelectorAll('.slidev-page-active details');
  all.forEach((d, i) => { d.open = i < count });
  return all.length;
}"""

# Takes over the clocks that a page's scripts cannot see: CSS animations, SVG animations and GIFs.
# `step(ms)` moves them on and returns whether anything may still move.
MOTION_JS = """() => {
  const animations = new WeakMap(), images = new WeakMap(), svgs = new WeakMap();
  const visible = e => e.checkVisibility();

  async function decode(img) {
    const state = { time: 0, frames: [], length: 0 };
    try {
      const response = await fetch(img.currentSrc);
      const type = (response.headers.get('content-type') || '').split(';')[0];
      if (!/gif|webp|png/.test(type)) return state;
      const decoder = new ImageDecoder({ data: await response.arrayBuffer(), type });
      await decoder.tracks.ready;
      const track = decoder.tracks.selectedTrack;
      if (track.frameCount < 2) return state;
      for (let i = 0; i < track.frameCount; i++) {
        const { image } = await decoder.decode({ frameIndex: i });
        const canvas = new OffscreenCanvas(image.displayWidth, image.displayHeight);
        canvas.getContext('2d').drawImage(image, 0, 0);
        state.length += Math.max(image.duration / 1000, 10);
        state.frames.push({ end: state.length, url: URL.createObjectURL(await canvas.convertToBlob()) });
        image.close();
      }
      state.plays = track.repetitionCount + 1;
    } catch (e) {
      console.warn('[video]', img.currentSrc, e);
    }
    return state;
  }

  async function stepImage(img, ms) {
    if (!visible(img)) return images.has(img) && (images.get(img).time = -1), false;
    if (!images.has(img)) images.set(img, { ...await decode(img), time: -1 });
    const state = images.get(img);
    if (!state.frames.length) return false;
    state.time = state.time < 0 ? 0 : state.time + ms;
    const over = state.time >= state.length * state.plays;
    const at = over ? state.length - 1 : state.time % state.length;
    const { url } = state.frames.find(f => at < f.end) ?? state.frames.at(-1);
    if (img.src !== url) {
      img.removeAttribute('srcset');
      img.src = url;
      await img.decode();
    }
    return !over;
  }

  function stepAnimation(a, ms) {
    if (!animations.has(a)) {
      animations.set(a, { time: -ms, still: a.playState === 'paused' });
      a.pause();
    }
    const state = animations.get(a);
    if (state.still) return false;
    state.time += ms;
    // Finishing, rather than stopping at the end, tells the page that it is over
    if (state.time >= a.effect.getComputedTiming().endTime) return a.finish(), false;
    a.currentTime = state.time;
    return true;
  }

  function stepSvg(svg, ms) {
    if (!visible(svg) || !svg.querySelector('animate, animateTransform, animateMotion, set')) return false;
    svg.pauseAnimations();
    svgs.set(svg, svgs.has(svg) ? svgs.get(svg) + ms : 0);
    svg.setCurrentTime(svgs.get(svg) / 1000);
    return true;
  }

  window.__libromorphMotion = {
    async step(ms) {
      document.querySelectorAll('video').forEach(v => v.pause());
      const moving = document.getAnimations().filter(a => a.playState !== 'finished').map(a => stepAnimation(a, ms));
      moving.push(...[...document.querySelectorAll('#slideshow svg')].map(s => stepSvg(s, ms)));
      moving.push(...await Promise.all([...document.querySelectorAll('#slideshow img')].map(i => stepImage(i, ms))));
      return moving.some(Boolean);
    },
    // Starts the CSS animations of the current slide again
    restart() {
      const page = document.querySelector('.slidev-page-active'), { display } = page.style;
      page.style.display = 'none';
      page.offsetWidth;
      page.style.display = display;
    },
    // Shows the first frame of GIFs, for still pictures
    freeze: () => Promise.all([...document.querySelectorAll('.slidev-page-active img')].map(i => stepImage(i, 0))),
  };
}"""


def _picture(page, no: int, click: int, clip: dict, settle: bool) -> bytes:
    """A picture of a slide, taken once it has stopped changing if `settle` is set."""
    from playwright.sync_api import TimeoutError as PlaywrightTimeout
    try:
        page.wait_for_function(READY_JS, arg=[no, click], timeout=SETTLE_TIMEOUT * 1000)
    except PlaywrightTimeout:
        print(f"[LibroMorph] Warning: slide {no} did not finish loading; its picture may be incomplete")
    page.evaluate("() => __libromorphMotion.freeze()")
    deadline = time.monotonic() + SETTLE_TIMEOUT
    previous, same = None, 0
    while True:
        # Finishes CSS transitions, and stops endless animations at their start
        shot = page.screenshot(animations="disabled", clip=clip)
        same = same + 1 if shot == previous else 0
        if same == 2 or not settle:
            return shot
        if time.monotonic() > deadline:
            print(f"[LibroMorph] Warning: slide {no} keeps moving; the video shows a still of it")
            return shot
        previous = shot
        page.wait_for_timeout(100)


def _save(folder: str, data: bytes) -> str:
    """Stores a picture under a name that depends on its contents only."""
    name = hashlib.sha1(data).hexdigest()[:20] + ".png"
    path = os.path.join(folder, name)
    if not os.path.isfile(path):
        with open(path, "wb") as f:
            f.write(data)
    return name


def _go(page, no: int, click: int):
    page.evaluate(f"([no, click]) => {NAV}.nav.go(no, click)", [no, click])


def _segments(narration: Dict[str, List[dict]], alias: Optional[str], no: int) -> List[dict]:
    return narration.get(alias, narration.get(str(no), []))


@contextmanager
def open_deck(site: str, height: int, motion: bool = False):
    """Serves a built deck and opens it in a browser: yields (page, info, clip)."""
    from playwright.sync_api import Error as PlaywrightError, sync_playwright

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), partial(_QuietHandler, directory=site))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(**(find_browser(p) or {}))
            try:
                page = browser.new_page(viewport={"width": 1920, "height": height},
                                        reduced_motion="no-preference" if motion else "reduce")
                if motion:
                    # Stopped from the start; `record` moves it on
                    page.clock.install(time=0)
                    page.clock.pause_at(1000)
                page.goto(f"http://127.0.0.1:{server.server_address[1]}/#/1")
                page.wait_for_function(f"() => {NAV}?.nav.slides.length")
                page.add_style_tag(content=HIDE_CSS)
                page.evaluate(MOTION_JS)
                info = page.evaluate(f"""() => {{ const c = {NAV}; return {{
                  title: c.configs.title, aspect: c.configs.aspectRatio,
                  slides: c.nav.slides.map(s => s.meta.slide.frontmatter.routeAlias ?? null) }} }}""")
                width = round(height * info["aspect"] / 2) * 2
                # Slidev rounds the slide's size, which can leave black lines at its edges: crop them
                edge = math.ceil(height / 270)
                page.set_viewport_size({"width": width + 2 * edge, "height": height + 2 * edge})
                clip = {"x": edge, "y": edge, "width": width, "height": height}
                yield page, {**info, "width": width}, clip
            finally:
                browser.close()
    except PlaywrightError as e:
        raise VideoError(f"Could not photograph the slides: {e}")
    finally:
        server.shutdown()
        server.server_close()


def photograph(site: str, folder: str, height: int, narration: Dict[str, List[dict]],
               settle: bool = True) -> Tuple[List[Shot], dict]:
    """Pictures of every slide, click and reveal of a built deck, and its title and picture width."""
    shots: List[Shot] = []
    with open_deck(site, height) as (page, info, clip):
        for no, alias in enumerate(info["slides"], 1):
            alias = None if alias is None else str(alias)
            segments = _segments(narration, alias, no)
            reveals = [s["click"] for s in segments if s.get("reveal")]
            _go(page, no, 0)
            page.wait_for_function(f"no => {NAV}.nav.currentSlideNo === no", arg=no)
            # The slide counts its clicks as its contents load
            click = page.evaluate(f"() => {NAV}.nav.clicksStart")
            while True:
                opened = sum(c < click for c in reveals)
                if reveals and page.evaluate(REVEAL_JS, opened) < len(reveals) and not opened:
                    print(f"[LibroMorph] Warning: slide {no} has fewer hidden answers than its script has [reveal]")
                shot = Shot(no, alias, click, _save(folder, _picture(page, no, click, clip, settle)))
                shots.append(shot)
                last = click >= page.evaluate(f"() => {NAV}.nav.clicksTotal")
                for _ in [c for c in reveals if c == click or last and c > click]:
                    opened += 1
                    page.evaluate(REVEAL_JS, opened)
                    shot.revealed.append(_save(folder, _picture(page, no, click, clip, settle)))
                if last:
                    break
                click += 1
                _go(page, no, click)
    return shots, info


def _wait_ready(page, no: int, click: int):
    """Waits until a slide has loaded, while the page's clock is stopped."""
    for n in range(SETTLE_TIMEOUT * 20):
        if page.evaluate(READY_JS, [no, click]):
            return
        page.wait_for_timeout(50)
        if n > 20:
            page.clock.run_for(10)  # it may be waiting for a timer
    print(f"[LibroMorph] Warning: slide {no} did not finish loading; its start may be incomplete")


def record(site: str, folder: str, height: int, steps: List[Step], line: Timeline) -> List[Tuple[int, str]]:
    """Plays the steps tick by tick; returns every change of the picture, as in `Timeline.images`."""
    images: List[Tuple[int, str]] = []
    with open_deck(site, height, motion=True) as (page, info, clip):
        page.evaluate(f"() => Promise.all({NAV}.nav.slides.map(s => s.load()))")
        step_motion = "ms => __libromorphMotion.step(ms)"
        for n, (step, start, end) in enumerate(zip(steps, line.starts, line.starts[1:] + [line.ticks])):
            previous = steps[n - 1] if n else None
            if not previous or (previous.no, previous.click) != (step.no, step.click):
                _go(page, step.no, step.click)
            if any(s.revealed for s in steps if s.no == step.no):
                page.evaluate(REVEAL_JS, step.revealed)
            if not previous or previous.no != step.no:
                page.evaluate(step_motion, 0)  # hold the animations while the slide loads
                _wait_ready(page, step.no, step.click)
                # Vue starts a transition, or removes the old slide if there is none, two
                # browser frames later: until then both slides show
                page.clock.run_for(40)
            if not previous:
                page.evaluate("() => __libromorphMotion.restart()")
            tick, same, moving = start, 0, page.evaluate(step_motion, 0)
            while tick < end:
                image = _save(folder, page.screenshot(clip=clip))
                same = same + 1 if images and images[-1][1] == image else 0
                if not same:
                    images.append((tick, image))
                # Once all is quiet, only look now and then: a script may have a timer running
                ticks = TICKS if not moving and same >= TICKS else 1
                tick += ticks
                page.clock.run_for(ticks * 1000 // TICKS)
                moving = page.evaluate(step_motion, ticks * 1000 // TICKS)
    return images


# ---------------------------------------------------------------------------
# Timing
# ---------------------------------------------------------------------------

def plan(shots: List[Shot], narration: Dict[str, List[dict]]) -> List[Step]:
    """What is said during each picture, in the order of narration-player.vue."""
    steps: List[Step] = []
    for i, shot in enumerate(shots):
        segments = _segments(narration, shot.alias, shot.no)
        first = i == 0 or shots[i - 1].no != shot.no
        last = i + 1 == len(shots) or shots[i + 1].no != shot.no
        here = [s for s in segments if s["click"] == shot.click]
        opened = sum(bool(s.get("reveal")) for s in segments if s["click"] < shot.click)
        step = Step(shot.no, shot.click, shot.image, revealed=opened)
        steps.append(step)
        if not here:
            step.parts.append(Part(seconds=SILENT_CLICK if segments else SILENT_SLIDE))
        elif first:
            step.parts.append(Part(seconds=SLIDE_PAUSE))
        # The script may have more clicks than the slide
        here += [s for s in segments if last and s["click"] > shot.click]
        pictures = iter(shot.revealed)
        for n, s in enumerate(here):
            if s.get("reveal"):
                step = Step(shot.no, shot.click, next(pictures), revealed=step.revealed + 1)
                steps.append(step)
                if n + 1 == len(here) or here[n + 1].get("reveal"):
                    step.parts.append(Part(seconds=SILENT_CLICK))
            elif s.get("pause"):
                step.parts.append(Part(seconds=s["pause"]))
            else:
                step.parts.append(Part(s["text"], s["src"], 0 if s["src"] else max(1.5, len(s["text"]) / CAPTION_RATE)))
    if steps:
        steps[-1].parts.append(Part(seconds=END_PAUSE))
    return steps


def _decode(path: str) -> bytes:
    res = subprocess.run([find_ffmpeg(), "-v", "error", "-i", path, "-map", "0:a:0", "-f", "s16le", "-ac", "2",
                          "-ar", str(SAMPLE_RATE), "pipe:1"], stdin=subprocess.DEVNULL, capture_output=True)
    if res.returncode != 0 or not res.stdout:
        raise VideoError(f"Could not read the audio of {path}:\n{res.stderr.decode(errors='replace').strip()}")
    return res.stdout


def lay_out(steps: List[Step], public: str, sound) -> Tuple[Timeline, int]:
    """Places the steps in time and writes their sound (16-bit stereo) to the file `sound`.
    Returns the timeline and the number of channels needed: 0 without any clip."""
    line, channels = Timeline(), 0
    for step in steps:
        line.starts.append(line.ticks)
        if line.images and line.images[-1][0] == line.ticks:
            line.images.pop()  # nothing was said during that picture
        if not line.images or line.images[-1][1] != step.image:
            line.images.append((line.ticks, step.image))
        for part in step.parts:
            pcm = b""
            if part.src:
                pcm = _decode(os.path.join(public, *part.src.split("/")))
                mono = pcm[0::4] == pcm[2::4] and pcm[1::4] == pcm[3::4]
                channels = max(channels, 1 if mono else 2)
            ticks = max(1, math.ceil(len(pcm) / TICK_BYTES) if part.src else round(part.seconds * TICKS))
            sound.write(pcm.ljust(ticks * TICK_BYTES, b"\0"))
            line.cues += _cues(part.text, line.ticks, ticks)
            line.ticks += ticks
    return line, channels


def frame_times(line: Timeline) -> Tuple[List[Tuple[int, str]], List[int]]:
    """The frames to encode as (tick, image), and the ticks of the keyframes."""
    changes = dict(line.images)
    ends = sorted({*changes, *(t for start, end, _ in line.cues for t in (start, end)), line.ticks - 1, line.ticks})
    frames: List[Tuple[int, str]] = []
    keys: List[int] = []
    image, changed = "", -MAX_HOLD * TICKS
    for start, end in zip(ends, ends[1:]):
        # Changes in quick succession are motion, and need no keyframe each
        scene = start in changes and start - changed >= MAX_HOLD * TICKS
        if start in changes:
            image, changed = changes[start], start
        for tick in range(start, end, MAX_HOLD * TICKS):
            frames.append((tick, image))
            if (scene and tick == start) or tick - keys[-1] >= MAX_KEYFRAME_GAP * TICKS:
                keys.append(tick)
    return frames, keys


# ---------------------------------------------------------------------------
# Subtitles
# ---------------------------------------------------------------------------

def _is_wide(c: str) -> bool:
    return unicodedata.east_asian_width(c) in "WF"


def _width(text: str) -> int:
    return sum(2 if _is_wide(c) else 1 for c in text)


def _break_near(text: str, target: float, limit: int) -> int:
    """The best place to divide `text` around the width `target`, leaving at most `limit` before it."""
    best, best_cost, width, fits = 0, math.inf, 0, 1
    for i, c in enumerate(text[:-1], 1):
        width += 2 if _is_wide(c) else 1
        if width - c.isspace() > limit:
            break
        fits = i
        following = text[i]
        punctuated = text[:i].rstrip()[-1:] in tuple(",;:—.!?、，；。！？")
        if c.isspace() or (_is_wide(c) and following not in "、，；：。！？」』）】》ーっゃゅょッャュョ"
                           and c not in "「『（【《"):
            cost = abs(width - target) - (limit / 6 if punctuated else 0)
            if cost < best_cost:
                best, best_cost = i, cost
    return best or fits


def split_caption(text: str) -> List[str]:
    """Divides a passage into subtitles of up to two lines, at sentence ends where possible."""
    limit = 2 * LINE_WIDTH
    pieces: List[str] = []
    for sentence in re.split(r"(?<=[.!?…])(?=\s)|(?<=[。！？])(?![。！？」』）])", " ".join(text.split())):
        if pieces and _width(pieces[-1] + sentence) <= limit:
            pieces[-1] += sentence
            continue
        sentence = sentence.strip()
        while _width(sentence) > limit:
            at = _break_near(sentence, _width(sentence) / math.ceil(_width(sentence) / limit), limit)
            pieces.append(sentence[:at].strip())
            sentence = sentence[at:].strip()
        if sentence:
            pieces.append(sentence)
    return pieces


def _cues(text: str, start: int, ticks: int) -> List[Tuple[int, int, str]]:
    """Subtitles of a passage, sharing its time by their length."""
    pieces = split_caption(text)[:ticks]
    total, done, begin, cues = sum(map(_width, pieces)), 0, 0, []
    for left, piece in zip(range(len(pieces) - 1, -1, -1), pieces):
        done += _width(piece)
        end = min(max(round(ticks * done / total), begin + 1), ticks - left)
        cues.append((start + begin, start + end, piece))
        begin = end
    return cues


def _lines(text: str) -> List[str]:
    if _width(text) <= LINE_WIDTH:
        return [text]
    at = _break_near(text, _width(text) / 2, 2 * LINE_WIDTH)
    return [text[:at].strip(), text[at:].strip()]


def _clock(tick: int, separator: str, digits: int) -> str:
    # SRT writes 00:00:01,000 and ASS 0:00:01.00
    seconds, rest = divmod(tick, TICKS)
    return (f"{seconds // 3600:0{digits - 1}d}:{seconds // 60 % 60:02d}:{seconds % 60:02d}"
            f"{separator}{rest * 10 ** digits // TICKS:0{digits}d}")


def srt_text(cues: List[Tuple[int, int, str]]) -> str:
    return "\n".join(f"{n}\n{_clock(start, ',', 3)} --> {_clock(end, ',', 3)}\n" + "\n".join(_lines(text)) + "\n"
                     for n, (start, end, text) in enumerate(cues, 1))


def _ass_escape(text: str) -> str:
    # ASS has no escape that all players know: braces become look-alikes, and an
    # invisible word joiner keeps a backslash from starting a code such as \N
    return text.replace("\\", "\\\u2060").replace("{", "｛").replace("}", "｝")


def ass_text(cues: List[Tuple[int, int, str]], width: int, height: int) -> str:
    size, outline, side, bottom = (round(height * part) for part in (0.05, 0.004, 0.06, 0.03))
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 0
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, \
StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial,{size},&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,{outline},0,2,\
{side},{side},{bottom},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    return head + "".join(
        f"Dialogue: 0,{_clock(start, '.', 2)},{_clock(end, '.', 2)},Default,,0,0,0,,"
        + r"\N".join(_ass_escape(l) for l in _lines(text)) + "\n" for start, end, text in cues)


# ---------------------------------------------------------------------------
# Encoding
# ---------------------------------------------------------------------------

def encode(folder: str, line: Timeline, channels: int, subtitles: Optional[str], settings: VideoSettings,
           title: str, language: str) -> str:
    """Encodes the pictures, sound.pcm and embedded subtitles found in `folder`; returns the video."""
    frames, keys = frame_times(line)
    ends = [tick for tick, _ in frames[1:]] + [line.ticks]
    with open(os.path.join(folder, "frames.txt"), "w", encoding="utf-8") as f:
        f.write("ffconcat version 1.0\n")
        for (tick, image), end in zip(frames, ends):
            f.write(f"file {image}\nduration {(end - tick) / TICKS:.2f}\n")

    out = f"video.{settings.format}"
    ffmpeg = find_ffmpeg()
    # MP4 would otherwise get a steady 25 frames per second. ffmpeg before 5.1 has the older name.
    options = subprocess.run([ffmpeg, "-hide_banner", "-h", "long"], stdin=subprocess.DEVNULL, capture_output=True,
                             text=True, encoding="utf-8", errors="replace").stdout
    cmd = [ffmpeg, "-y", "-v", "error", "-f", "concat", "-i", "frames.txt"]
    maps = ["-map", "0:v"]
    if channels:
        cmd += ["-f", "s16le", "-ar", str(SAMPLE_RATE), "-ac", "2", "-i", "sound.pcm"]
        maps += ["-map", "1:a", "-c:a", "aac", "-ac", str(channels), "-b:a", f"{64 * channels}k"]
    if subtitles:
        cmd += ["-i", subtitles]
        maps += ["-map", f"{2 if channels else 1}:s", "-c:s", "mov_text" if settings.format == "mp4" else "copy",
                 "-disposition:s:0", "default"]
    code = LANGUAGES.get(re.split(r"[-_]", language.lower())[0])
    if code:
        maps += [a for kind in (["a"] if channels else []) + (["s"] if subtitles else [])
                 for a in (f"-metadata:s:{kind}:0", f"language={code}")]
    cmd += maps + [
        "-fps_mode" if "-fps_mode" in options else "-vsync", "vfr",
        "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
        # Without B-frames: reordering frames that last a second would delay the start
        "-c:v", "libx264", "-preset", "slow", "-tune", "stillimage", "-crf", "20", "-bf", "0",
        "-g", "100000", "-sc_threshold", "0", "-force_key_frames", ",".join(f"{k / TICKS:.2f}" for k in keys),
        # x264 looks ahead by dozens of frames, here a minute or more. The muxer must wait
        # for them, or it would write all the sound first and the picture at the end
        "-max_interleave_delta", "0",
        "-metadata", f"title={title}"]
    if settings.format == "mp4":
        cmd += ["-movflags", "+faststart"]
    _run(cmd + [out], "ffmpeg", folder)
    return os.path.join(folder, out)


def make_video(project: str, out_dir: str, settings: VideoSettings, language: str = "en") -> List[str]:
    """Makes the video of a Slidev project; returns its path, and that of a separate subtitle file."""
    name = os.path.basename(project)
    if not _installed(project):
        print(f"[LibroMorph] Installing the Slidev packages of {name}...", flush=True)
        _run([shutil.which("npm"), "install", "--no-audit", "--no-fund", "--loglevel=error"], "npm install", project)
    narration: Dict[str, List[dict]] = {}
    script = os.path.join(project, ADDON_DIR, "narration.json")
    if os.path.isfile(script):
        with open(script, encoding="utf-8") as f:
            narration = json.load(f)

    os.makedirs(out_dir, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".video-", dir=out_dir) as tmp:
        print(f"[LibroMorph] Photographing the slides of {name}...", flush=True)
        site = os.path.join(tmp, "site")
        _run([shutil.which("npx"), "--no-install", "slidev", "build", "slides.md", "--out", site,
              "--base", "/", "--router-mode", "hash"], "slidev build", project)
        shots, info = photograph(site, tmp, settings.height, narration, settle=not settings.motion)
        steps = plan(shots, narration)

        with open(os.path.join(tmp, "sound.pcm"), "wb") as sound:
            line, channels = lay_out(steps, os.path.join(project, "public"), sound)
        if settings.motion:
            print(f"[LibroMorph] Recording the motion of {name}, {line.ticks // TICKS} seconds...", flush=True)
            line.images = record(site, tmp, settings.height, steps, line)

        print(f"[LibroMorph] Encoding {name}.{settings.format}...", flush=True)
        subtitles = None
        if line.cues and settings.subtitles != "none":
            subtitles = f"subtitles.{settings.subtitles}"
            text = (ass_text(line.cues, info["width"], settings.height) if settings.subtitles == "ass"
                    else srt_text(line.cues))
            with open(os.path.join(tmp, subtitles), "w", encoding="utf-8") as f:
                f.write(text)
        video = encode(tmp, line, channels, subtitles if settings.embed_subtitles else None, settings,
                       str(info["title"] or name), language)

        # Players load subtitles named like the video, so those of an earlier build must go
        for ext in SUBTITLES[:2]:
            old = os.path.join(out_dir, f"{name}.{ext}")
            if os.path.isfile(old):
                os.remove(old)
        results = [os.path.join(out_dir, f"{name}.{settings.format}")]
        os.replace(video, results[0])
        if subtitles and not settings.embed_subtitles:
            results.append(os.path.join(out_dir, f"{name}.{settings.subtitles}"))
            os.replace(os.path.join(tmp, subtitles), results[1])
    return results
