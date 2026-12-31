"""
libromorph.narration: Voice narration for Slidev decks.

A narration script is a Markdown file next to the deck, with one heading per slide:

    ## intro            <- the slide's `routeAlias`, or its number
    Welcome.
    [click] Said after the slide's first click.
    [pause: 5] [reveal] Said five seconds later, with the slide's first hidden answer open.

Each stretch of text becomes an MP3 clip, kept in the book's `.cache/narration` folder and
synthesized again only when its text or voice changes. A small Slidev addon plays the clips
and advances the slides. The Kokoro engine is a large, optional download: see `install()`.
"""

import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from typing import Dict, List, Optional

from .render_utils import RenderError, content_hash

PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__))
WORKER = os.path.join(PACKAGE_DIR, "narrate.mjs")
PLAYER = os.path.join(PACKAGE_DIR, "templates", "slides", "narration-player.vue")

ENGINES = ("kokoro", "command")
DEFAULT_VOICE = "af_heart"
KOKORO_VOICES = (
    "af_alloy", "af_aoede", "af_bella", "af_heart", "af_jessica", "af_kore", "af_nicole", "af_nova", "af_river",
    "af_sarah", "af_sky", "am_adam", "am_echo", "am_eric", "am_fenrir", "am_liam", "am_michael", "am_onyx",
    "am_puck", "am_santa", "bf_alice", "bf_emma", "bf_isabella", "bf_lily", "bm_daniel", "bm_fable",
    "bm_george", "bm_lewis")

KOKORO_PACKAGE = "kokoro-js@1.2.1"
FFMPEG_PACKAGE = "ffmpeg-static@5.3.0"
INSTALL_COMMAND = "libromorph narration install"

# Kokoro cuts off text beyond about 500 phonemes and rushes long passages
MAX_CHUNK = 300
# ... and its authors report weak results for very short ones
MIN_SPOKEN = 12

ADDON_DIR = "libromorph-narration"             # in the Slidev project
CLIPS_DIR = os.path.join("libromorph", "narration")  # in the project's public/

HEADING = re.compile(r"^#{1,6}[ \t]+(.+?)[ \t]*#*[ \t]*$")
DIRECTIVE = re.compile(r"\[(click|voice|audio|pause|reveal)\b([^\]]*)\]")
RUBY = re.compile(r"\{([^{}|]+)\|([^{}|]+)\}")
MARKUP = re.compile(r"\*\*|__|`|(?<!\w)[*_](?=\S)|(?<=\S)[*_](?!\w)")


class NarrationError(RenderError):
    pass


@dataclass
class NarrationSettings:
    engine: str = "kokoro"
    voice: str = DEFAULT_VOICE
    speed: float = 1.0
    command: Optional[str] = None

    @classmethod
    def load(cls, data) -> "NarrationSettings":
        """The `narration:` mapping of book.yaml."""
        data = data or {}
        if not isinstance(data, dict):
            raise ValueError("narration must be a mapping with engine, voice, speed or command")
        unknown = set(data) - {"engine", "voice", "speed", "command"}
        if unknown:
            raise ValueError(f"narration: unknown setting '{sorted(map(str, unknown))[0]}'")
        command = data.get("command") or None
        engine = str(data.get("engine") or ("command" if command else "kokoro")).lower()
        if engine not in ENGINES:
            raise ValueError(f"narration.engine must be one of {', '.join(ENGINES)}, not '{engine}'")
        if engine == "command" and not (command and "{output}" in command and "{input}" in command):
            raise ValueError("narration.command must be a command line with {input} and {output}")
        speed = data.get("speed", 1.0)
        if isinstance(speed, bool) or not isinstance(speed, (int, float)) or not 0.5 <= speed <= 2:
            raise ValueError(f"narration.speed must be a number from 0.5 to 2, not {speed!r}")
        return cls(engine, str(data.get("voice") or DEFAULT_VOICE), float(speed), command)


@dataclass
class Segment:
    """Text spoken, a recording played, a pause or a reveal, at one click of a slide."""
    click: int
    where: str
    voice: str = ""
    speech: str = ""   # what the voice reads; paragraphs separated by blank lines
    caption: str = ""
    recording: Optional[str] = None
    pause: float = 0       # seconds
    reveal: bool = False   # opens the slide's next quiz answer, hint or solution


# ---------------------------------------------------------------------------
# Script
# ---------------------------------------------------------------------------

def _tidy(text: str) -> str:
    paragraphs = re.split(r"\n[ \t]*\n", MARKUP.sub("", text))
    return "\n\n".join(p for p in (" ".join(p.split()) for p in paragraphs) if p)


def parse_script(text: str, name: str, folder: str, voice: str) -> Dict[str, List[Segment]]:
    """Segments of each slide, by the slide's heading in the script."""
    text = text.lstrip("\ufeff").replace("\r\n", "\n")
    # Comments are left out, keeping the line numbers
    text = re.sub(r"<!--.*?-->", lambda m: "\n" * m.group().count("\n"), text, flags=re.S)
    slides: Dict[str, List[Segment]] = {}
    bodies: List[tuple] = []  # (heading, first line, lines)
    for n, line in enumerate(text.split("\n"), 1):
        heading = HEADING.match(line)
        if heading:
            key = heading.group(1)
            if any(key == k for k, _, _ in bodies):
                raise NarrationError(f"{name}:{n}: slide '{key}' is narrated twice")
            bodies.append((key, n + 1, []))
        elif bodies:
            bodies[-1][2].append(line)
        elif line.strip():
            raise NarrationError(f"{name}:{n}: text before the first slide heading, such as '## 1'")
    for key, first, lines in bodies:
        slides[key] = _segments("\n".join(lines), first, name, folder, voice)
    return slides


def _segments(body: str, first: int, name: str, folder: str, voice: str) -> List[Segment]:
    segments: List[Segment] = []
    click, pos = 0, 0

    def where(offset: int) -> str:
        return f"{name}:{first + body.count(chr(10), 0, offset)}"

    def speak(start: int, end: int):
        raw = body[start:end]
        speech = _tidy(RUBY.sub(r"\2", raw))
        if re.search(r"\w", speech):
            start += len(raw) - len(raw.lstrip())
            segments.append(Segment(click, where(start), voice, speech, _tidy(RUBY.sub(r"\1", raw))))

    for m in DIRECTIVE.finditer(body):
        speak(pos, m.start())
        pos = m.end()
        kind, value = m.group(1), m.group(2).strip()
        if kind == "click":
            if value and not value.isdigit():
                raise NarrationError(f"{where(m.start())}: write [click] or [click 3], not '{m.group()}'")
            target = int(value) if value else click + 1
            if target <= click:
                raise NarrationError(f"{where(m.start())}: '{m.group()}' comes after click {click}")
            click = target
            continue
        if kind == "reveal":
            if value:
                raise NarrationError(f"{where(m.start())}: write [reveal], not '{m.group()}'")
            segments.append(Segment(click, where(m.start()), reveal=True))
            continue
        if kind == "pause":
            seconds = value.lstrip(": ")
            if not re.fullmatch(r"\d+(\.\d+)?", seconds) or not 0 < float(seconds) <= 600:
                raise NarrationError(f"{where(m.start())}: write [pause: 5], in seconds up to 600, not '{m.group()}'")
            segments.append(Segment(click, where(m.start()), pause=float(seconds)))
            continue
        value = value[1:].strip() if value.startswith(":") else ""
        if not value:
            raise NarrationError(f"{where(m.start())}: write [{kind}: name], not '{m.group()}'")
        if kind == "voice":
            voice = value
        else:
            path = os.path.normpath(os.path.join(folder, value))
            if not os.path.isfile(path):
                raise NarrationError(f"{where(m.start())}: recording '{value}' not found")
            segments.append(Segment(click, where(m.start()), recording=path))
    speak(pos, len(body))
    return segments


def split_text(text: str, limit: int = MAX_CHUNK) -> List[str]:
    """Splits a paragraph into pieces of up to `limit` characters, at sentence ends if possible."""
    if len(text) <= limit:
        return [text]
    for pattern in (r"(?<=[.!?…])\s+|(?<=[。！？])", r"(?<=[,;:—])\s+|(?<=[、，；])", r"\s+"):
        parts = [p for p in re.split(pattern, text) if p]
        if len(parts) > 1:
            break
    else:
        return [text[i:i + limit] for i in range(0, len(text), limit)]
    chunks: List[str] = []
    for part in parts:
        if chunks and len(chunks[-1]) + 1 + len(part) <= limit:
            chunks[-1] += " " + part
        else:
            chunks.append(part)
    return [piece for chunk in chunks for piece in split_text(chunk, limit)]


# ---------------------------------------------------------------------------
# Optional Kokoro install
# ---------------------------------------------------------------------------

def install_dir() -> str:
    base = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return os.path.join(base, "libromorph", "narration")


def _marker() -> str:
    return os.path.join(install_dir(), "installed.json")


def find_ffmpeg() -> Optional[str]:
    """ffmpeg from the PATH, or the one installed with Kokoro."""
    name = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    bundled = os.path.join(install_dir(), "node_modules", "ffmpeg-static", name)
    return shutil.which("ffmpeg") or (bundled if os.path.isfile(bundled) else None)


def check_kokoro() -> Optional[str]:
    """Why Kokoro cannot run, or None if it can."""
    if not shutil.which("node"):
        return "Node.js not found on PATH"
    if not os.path.isfile(_marker()):
        return "the Kokoro voice engine is not installed"
    if not find_ffmpeg():
        return "ffmpeg not found"
    return None


def folder_size(path: str) -> int:
    return sum(os.lstat(os.path.join(d, f)).st_size for d, _, files in os.walk(path) for f in files)


def _prune(modules: str):
    """Removes what Kokoro never loads: the browser runtime, and other systems' binaries."""
    shutil.rmtree(os.path.join(modules, "onnxruntime-web"), ignore_errors=True)
    res = subprocess.run(["node", "-p", "process.platform + ' ' + process.arch"], capture_output=True, text=True)
    current = res.stdout.split()
    binaries = os.path.join(modules, "onnxruntime-node", "bin")
    for api in os.listdir(binaries) if os.path.isdir(binaries) and len(current) == 2 else []:
        if not os.path.isdir(os.path.join(binaries, api, *current)):
            continue
        for system in os.listdir(os.path.join(binaries, api)):
            for arch in os.listdir(os.path.join(binaries, api, system)):
                if [system, arch] != current:
                    shutil.rmtree(os.path.join(binaries, api, system, arch), ignore_errors=True)


def install() -> str:
    """Downloads Kokoro, and ffmpeg if there is none, into the user's cache folder."""
    npm = shutil.which("npm")
    if not npm or not shutil.which("node"):
        raise NarrationError("Kokoro needs Node.js and npm: see https://nodejs.org")
    home = install_dir()
    os.makedirs(home, exist_ok=True)
    if os.path.isfile(_marker()):
        os.remove(_marker())
    with open(os.path.join(home, "package.json"), "w", encoding="utf-8") as f:
        json.dump({"name": "libromorph-narration", "private": True}, f)
    packages = [KOKORO_PACKAGE] + ([] if shutil.which("ffmpeg") else [FFMPEG_PACKAGE])
    print(f"[LibroMorph] Installing {' and '.join(packages)} into {home}...", flush=True)
    # Without this, onnxruntime-node also downloads several hundred MB of CUDA libraries
    env = {**os.environ, "ONNXRUNTIME_NODE_INSTALL_CUDA": "skip"}
    res = subprocess.run([npm, "install", "--no-audit", "--no-fund", "--loglevel=error", *packages], cwd=home, env=env)
    if res.returncode != 0:
        raise NarrationError("npm could not install the Kokoro packages (see its output above)")
    if not find_ffmpeg():
        raise NarrationError("npm did not download ffmpeg, perhaps because install scripts are disabled. "
                             "Install ffmpeg yourself, then run the command again.")
    _prune(os.path.join(home, "node_modules"))
    print("[LibroMorph] Downloading the Kokoro voice model...", flush=True)
    if subprocess.run(["node", WORKER, home, "--download"]).returncode != 0:
        raise NarrationError("could not download the Kokoro model (see the output above)")
    with open(_marker(), "w", encoding="utf-8") as f:
        json.dump({"packages": packages}, f)
    return home


def uninstall() -> Optional[str]:
    """Removes what `install()` downloaded; returns the folder, or None if there is none."""
    home = install_dir()
    if not os.path.isdir(home):
        return None
    for name in ("node_modules", "models"):
        shutil.rmtree(os.path.join(home, name), ignore_errors=True)
    for name in ("package.json", "package-lock.json", "installed.json"):
        if os.path.isfile(os.path.join(home, name)):
            os.remove(os.path.join(home, name))
    if not os.listdir(home):
        os.rmdir(home)
    return home


# ---------------------------------------------------------------------------
# Synthesis
# ---------------------------------------------------------------------------

def _clip_name(segment: Segment, settings: NarrationSettings) -> str:
    engine = KOKORO_PACKAGE if settings.engine == "kokoro" else settings.command
    return content_hash(json.dumps([engine, segment.voice, settings.speed, segment.speech]))[:20] + ".mp3"


def _run_kokoro(missing: Dict[str, Segment], settings: NarrationSettings):
    clips = [{"paragraphs": [split_text(p) for p in s.speech.split("\n\n")],
              "voice": s.voice, "speed": settings.speed, "out": path} for path, s in missing.items()]
    res = subprocess.run(["node", WORKER, install_dir()], input=json.dumps({"ffmpeg": find_ffmpeg(), "clips": clips}),
                         text=True, encoding="utf-8", stderr=subprocess.PIPE)
    if res.returncode != 0:
        raise NarrationError(f"Kokoro failed:\n{res.stderr.strip()}\n  To repair the install: {INSTALL_COMMAND}")


def _run_command(missing: Dict[str, Segment], settings: NarrationSettings):
    with tempfile.TemporaryDirectory() as tmp:
        source, out = os.path.join(tmp, "text.txt"), os.path.join(tmp, "clip.mp3")
        for path, s in missing.items():
            with open(source, "w", encoding="utf-8") as f:
                f.write(s.speech)
            try:
                cmd = [a.format(input=source, output=out, voice=s.voice, speed=settings.speed)
                       for a in shlex.split(settings.command)]
                res = subprocess.run(cmd, capture_output=True, text=True)
            except (OSError, KeyError, ValueError, IndexError) as e:
                raise NarrationError(f"narration.command could not run: {e!r}")
            if res.returncode != 0 or not os.path.isfile(out) or not os.path.getsize(out):
                raise NarrationError(f"{s.where}: narration.command made no audio:\n{res.stderr.strip()}")
            shutil.move(out, path)


def synthesize(segments: List[Segment], settings: NarrationSettings, cache_dir: str) -> Dict[str, str]:
    """Makes the clips that are not cached yet; returns the clips there are, by name."""
    spoken = {_clip_name(s, settings): s for s in segments if s.speech}
    paths = {name: os.path.join(cache_dir, name) for name in spoken}
    if settings.engine == "kokoro":
        for s in spoken.values():
            if s.voice not in KOKORO_VOICES:
                raise NarrationError(f"{s.where}: Kokoro has no voice '{s.voice}' here. It speaks English only, with: "
                                     f"{', '.join(KOKORO_VOICES)}.\n  For other languages, set narration.command "
                                     "or use recordings: [audio: file.mp3]")
    missing = {paths[name]: s for name, s in spoken.items() if not os.path.isfile(paths[name])}
    if missing:
        reason = check_kokoro() if settings.engine == "kokoro" else None
        if reason:
            print(f"[LibroMorph] Warning: {len(missing)} narration clips will be silent captions: {reason}.\n"
                  f"  To install it (about 330 MB): {INSTALL_COMMAND}")
        else:
            short = [s.where for s in missing.values() if len(s.speech) < MIN_SPOKEN]
            if short and settings.engine == "kokoro":
                print("[LibroMorph] Warning: Kokoro may sound poor on very short texts: " + ", ".join(short))
            print(f"[LibroMorph] Speaking {len(missing)} narration clips...", flush=True)
            os.makedirs(cache_dir, exist_ok=True)
            (_run_kokoro if settings.engine == "kokoro" else _run_command)(missing, settings)
    return {name: path for name, path in paths.items() if os.path.isfile(path)}


# ---------------------------------------------------------------------------
# Slidev project
# ---------------------------------------------------------------------------

def add_narration(script: str, project: str, book_dir: str, settings: NarrationSettings, aliases: List[str]):
    """Writes the clips of `script` and the addon that plays them into a Slidev project."""
    name = os.path.relpath(script, book_dir)
    with open(script, "r", encoding="utf-8") as f:
        slides = parse_script(f.read(), name, os.path.dirname(script), settings.voice)
    for key in slides:
        if not key.isdigit() and key not in aliases:
            known = f" (the deck has: {', '.join(aliases)})" if aliases else ""
            raise NarrationError(f"{name}: no slide has 'routeAlias: {key}'{known}")

    clips = synthesize([s for segments in slides.values() for s in segments], settings,
                       os.path.join(book_dir, ".cache", "narration"))
    public = os.path.join(project, "public", CLIPS_DIR)
    os.makedirs(public, exist_ok=True)
    data: Dict[str, List[dict]] = {}
    for key, segments in slides.items():
        data[key] = []
        for s in segments:
            if s.pause or s.reveal:
                data[key].append({"click": s.click, "text": "", "src": None,
                                  **({"reveal": True} if s.reveal else {"pause": s.pause})})
                continue
            if s.recording:
                source = s.recording
                clip = content_hash(source)[:20] + os.path.splitext(source)[1].lower()
            else:
                clip = _clip_name(s, settings)
                source = clips.get(clip)
            if source:
                shutil.copy2(source, os.path.join(public, clip))
            data[key].append({"click": s.click, "text": s.caption.replace("\n\n", " "),
                              "src": f"{CLIPS_DIR}/{clip}".replace(os.sep, "/") if source else None})

    addon = os.path.join(project, ADDON_DIR)
    os.makedirs(addon, exist_ok=True)
    shutil.copy2(PLAYER, os.path.join(addon, "global-top.vue"))
    for file, content in (("narration.json", data),
                          ("package.json", {"name": f"slidev-addon-{ADDON_DIR}", "private": True, "type": "module"})):
        with open(os.path.join(addon, file), "w", encoding="utf-8") as f:
            json.dump(content, f, ensure_ascii=False, indent=2)
