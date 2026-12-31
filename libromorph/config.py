"""
libromorph.config: Book project configuration and metadata loader.
Reads book.yaml / book.json and scans markdown chapter files.
"""

import os
import glob
import yaml
from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any

from .abc_audio import parse_formats
from .narration import NarrationSettings
from .video import VideoSettings


@dataclass
class ChapterInfo:
    file_path: str
    filename: str
    stem: str
    number: int
    title: str
    html_filename: str
    part: Optional[int] = None  # number of the part the chapter belongs to
    # What readers see as the chapter's number: "3" for chapters (counting only
    # chapters), "A" for appendices, None for unnumbered front matter. `number`
    # stays the position in the book, used for file names and anchors.
    ordinal: Optional[str] = None
    # "Chapter 3", "Appendix A", or "" for front matter
    label: str = ""

    kind = "chapter"

    @property
    def nav_title(self) -> str:
        return self.title


def letter_ordinal(n: int) -> str:
    """1 -> "A", 26 -> "Z", 27 -> "AA"."""
    out = ""
    while n > 0:
        n, rem = divmod(n - 1, 26)
        out = chr(ord("A") + rem) + out
    return out


def roman_numeral(n: int) -> str:
    """1 -> "I", 4 -> "IV", 14 -> "XIV"."""
    out = ""
    for value, sym in [(1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"),
                       (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")]:
        while n >= value:
            out += sym
            n -= value
    return out


@dataclass
class PartInfo:
    """A group of chapters, declared in book.yaml as
    `- part: "Title"` with its own `chapters:` list and an optional `intro:` file."""
    number: int
    title: str
    label: str          # "Part II"
    html_filename: str  # the part's opener page in the web reader
    intro_path: Optional[str] = None
    chapters: List[ChapterInfo] = field(default_factory=list)

    kind = "part"

    @property
    def nav_title(self) -> str:
        return f"{self.label}: {self.title}" if self.title else self.label


@dataclass
class BookConfig:
    book_dir: str
    title: str = "Untitled Book"
    subtitle: str = ""
    author: str = "Unknown Author"
    language: str = "en"
    date: str = ""
    description: str = ""
    rights: str = "All rights reserved"
    publisher: str = "LibroMorph"
    cover: Optional[str] = None
    theme: str = "classic-novel"
    vertical_layout: bool = False
    toc_enabled: bool = True
    toc_depth: int = 3
    index_enabled: bool = True
    index_title: str = "Index"
    index_chapter_labels: str = "number"
    custom_css: Optional[str] = None
    abc_renderer: str = "auto"
    mermaid_renderer: str = "auto"
    fretboard_renderer: str = "auto"
    fretdrom_renderer: str = "auto"
    jianpu_renderer: str = "auto"
    abctab_renderer: str = "auto"
    abc_audio_formats: List[str] = field(default_factory=list)
    abc_midi_renderer: str = "auto"
    abc_synth: str = "auto"
    abc_synth_command: Optional[str] = None
    abc_soundfont: Optional[str] = None
    abc_audio_base_url: str = ""
    abc_audio_numbering: bool = False
    abc_audio_folder: str = "audio"
    copy_files: List[str] = field(default_factory=list)
    abc_player: bool = True
    abc_swing: int = 0
    part_label: str = "Part"
    # Numbers shown for the first chapter and first part (default 1), so a
    # volume of a series can continue the series' numbering. Display only:
    # file names and anchors keep counting from 1.
    chapter_start: int = 1
    part_start: int = 1
    appendix_label: str = "Appendix"
    chapters: List[ChapterInfo] = field(default_factory=list)
    parts: List[PartInfo] = field(default_factory=list)

    # Parts and chapters in reading order: a part's opener page comes right
    # before its first chapter
    pages: List[Any] = field(default_factory=list)

    # Slidev decks (absolute paths), built with `-f slides`
    slides: List[str] = field(default_factory=list)
    # Narration script of each narrated deck, by the deck's path
    narration_scripts: Dict[str, str] = field(default_factory=dict)
    narration: NarrationSettings = field(default_factory=NarrationSettings)
    # Videos of the decks, made with `-f video`
    video: VideoSettings = field(default_factory=VideoSettings)

    @property
    def has_parts(self) -> bool:
        return bool(self.parts)

    @classmethod
    def load(cls, book_dir: str, overrides: Optional[Dict[str, Any]] = None) -> "BookConfig":
        book_dir = os.path.abspath(book_dir)
        yaml_candidates = [
            os.path.join(book_dir, "book.yaml"),
            os.path.join(book_dir, "book.yml"),
            os.path.join(book_dir, "_book.yaml"),
            os.path.join(book_dir, "metadata.yaml"),
        ]
        data: Dict[str, Any] = {}
        for path in yaml_candidates:
            if os.path.exists(path):
                with open(path, "r", encoding="utf-8") as f:
                    loaded = yaml.safe_load(f)
                    if isinstance(loaded, dict):
                        data = loaded
                        break

        # Apply overrides from CLI
        if overrides:
            for k, v in overrides.items():
                if v is not None:
                    data[k] = v

        title = data.get("title") or os.path.basename(book_dir).replace("-", " ").title()
        subtitle = data.get("subtitle", "")
        author = data.get("author", "Unknown Author")
        if isinstance(author, list):
            author = ", ".join(str(a) for a in author)
        language = data.get("language") or data.get("lang") or "en"
        date = str(data.get("date", ""))
        description = data.get("description", "")
        rights = data.get("rights", "All rights reserved")
        publisher = data.get("publisher", "LibroMorph")
        theme = data.get("theme", "classic-novel")
        vertical_layout = bool(data.get("vertical_layout", theme == "cjk-vertical"))

        toc_conf = data.get("toc", {})
        if isinstance(toc_conf, bool):
            toc_enabled = toc_conf
            toc_depth = 3
        else:
            toc_enabled = bool(toc_conf.get("enabled", True))
            toc_depth = int(toc_conf.get("depth", 3))

        index_conf = data.get("index", {})
        index_chapter_labels = "number"
        if isinstance(index_conf, bool):
            index_enabled = index_conf
            index_title = "Index"
        else:
            index_enabled = bool(index_conf.get("enabled", True))
            index_title = str(index_conf.get("title", "Index"))
            index_chapter_labels = str(index_conf.get("chapter_labels", "number")).lower()
            if index_chapter_labels not in ("number", "title"):
                raise ValueError(
                    f"index.chapter_labels must be 'number' or 'title', not '{index_chapter_labels}'")

        # Discover or load cover image
        cover = data.get("cover")
        if cover:
            cover_path = os.path.join(book_dir, cover) if not os.path.isabs(cover) else cover
            cover = cover_path if os.path.exists(cover_path) else None
        if not cover:
            # Check standard cover image filenames in book directory
            for ext in [".png", ".jpg", ".jpeg", ".webp"]:
                for name in ["cover", "Cover", "cover-image"]:
                    candidate = os.path.join(book_dir, f"{name}{ext}")
                    if os.path.exists(candidate):
                        cover = candidate
                        break
                if cover:
                    break

        custom_css = data.get("custom_css") or None
        if custom_css:
            custom_css = os.path.join(book_dir, str(custom_css))
            if not os.path.isfile(custom_css):
                raise ValueError(f"custom_css: stylesheet '{data['custom_css']}' not found")
        abc_renderer = str(data.get("abc_renderer", "auto")).lower()
        mermaid_renderer = str(data.get("mermaid_renderer", "auto")).lower()
        fretboard_renderer = str(data.get("fretboard_renderer", "auto")).lower()
        fretdrom_renderer = str(data.get("fretdrom_renderer", "auto")).lower()
        jianpu_renderer = str(data.get("jianpu_renderer", "auto")).lower()
        abctab_renderer = str(data.get("abctab_renderer", "auto")).lower()

        # ABC audio: `abc_audio: [midi, mp3]` or a mapping with formats and tool settings
        audio_conf = data.get("abc_audio", {})
        if not isinstance(audio_conf, dict):
            audio_conf = {"formats": audio_conf}
        abc_audio_formats = parse_formats(data.get("abc_audio_formats", audio_conf.get("formats")))
        abc_midi_renderer = str(audio_conf.get("midi_renderer", "auto")).lower()
        abc_synth = str(data.get("abc_synth") or audio_conf.get("synth", "auto")).lower()
        abc_synth_command = audio_conf.get("command") or None
        abc_soundfont = audio_conf.get("soundfont") or None
        if abc_soundfont and not os.path.isabs(abc_soundfont):
            abc_soundfont = os.path.join(book_dir, abc_soundfont)
        abc_audio_base_url = str(audio_conf.get("base_url") or "")
        # numbering: prefix audio file names with chapter and track ("05-02-title.mp3")
        abc_audio_numbering = bool(audio_conf.get("numbering", False))
        # folder: where score audio goes next to the EPUB (default "audio")
        abc_audio_folder = str(audio_conf.get("folder") or "audio").strip("/") or "audio"
        # copy_files: book folders/files copied next to the EPUB and into the HTML
        # edition, so relative links to them (e.g. audio/demo.wav) resolve
        copy_files = data.get("copy_files") or []
        if isinstance(copy_files, str):
            copy_files = [copy_files]
        abc_player = bool(data.get("abc_player", True))
        # abc_swing: swing percentage for score audio and the web player (66 = 2:1;
        # 50 or 0 = straight). A score can override it with `%%MIDI swing N`.
        abc_swing = int(data.get("abc_swing", 0) or 0)

        # Discover chapters
        # front_matter: unnumbered pages before the chapters (preface, foreword)
        # appendices: lettered pages after them (Appendix A, B, ...)
        explicit_chapters = data.get("chapters")
        part_label = str(data.get("part_label", "Part"))
        appendix_label = str(data.get("appendix_label", "Appendix"))

        def start_number(key: str) -> int:
            value = data.get(key, 1)
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{key} must be a whole number of 1 or more, not {value!r}")
            return value

        chapter_start = start_number("chapter_start")
        part_start = start_number("part_start")
        # (file path or PartInfo, part number or None, section) in reading order,
        # section being "front", "main" or "appendix"
        discovered_files: List[tuple] = []
        parts: List[PartInfo] = []
        section = "main"

        def resolve(rel: str) -> str:
            return os.path.join(book_dir, rel) if not os.path.isabs(rel) else rel

        def matter_files(key: str) -> List[str]:
            entries = data.get(key) or []
            if isinstance(entries, str):
                entries = [entries]
            if not isinstance(entries, list) or any(isinstance(e, (dict, list)) for e in entries):
                raise ValueError(f"{key} must be a list of file names")
            return [resolve(str(e)) for e in entries]

        front_files = matter_files("front_matter")
        appendix_files = matter_files("appendices")
        # A deck is a file name, or a mapping with its file and narration script
        slides: List[str] = []
        narration_scripts: Dict[str, str] = {}
        deck_entries = data.get("slides") or []
        for entry in deck_entries if isinstance(deck_entries, list) else [deck_entries]:
            deck = entry if isinstance(entry, dict) else {"file": entry}
            if (not isinstance(deck.get("file"), (str, int, float)) or set(deck) - {"file", "narration"}
                    or not isinstance(deck.get("narration", ""), str)):
                raise ValueError("slides must be a list of file names, or of mappings with 'file' and 'narration'")
            slides.append(os.path.normpath(resolve(str(deck["file"]))))
            if deck.get("narration"):
                script = os.path.normpath(resolve(deck["narration"]))
                if not os.path.isfile(script):
                    raise ValueError(f"Narration script '{deck['narration']}' not found")
                narration_scripts[slides[-1]] = script
        narration = NarrationSettings.load(data.get("narration"))
        # video_options: the settings given on the command line
        video_conf = data.get("video") or {}
        if isinstance(video_conf, dict):
            video_conf = {**video_conf, **data.get("video_options", {})}
        video = VideoSettings.load(video_conf)
        deck_names = [os.path.splitext(os.path.basename(p))[0] for p in slides]
        for p, name in zip(slides, deck_names):
            if not os.path.isfile(p):
                raise ValueError(f"Slides file '{os.path.relpath(p, book_dir)}' not found")
            if deck_names.count(name) > 1:
                raise ValueError(f"slides: two decks are named '{name}'; deck file names must differ")

        def add_files(entries, part_number):
            for ch in entries:
                if isinstance(ch, dict):
                    if part_number is not None:
                        raise ValueError(f"Parts cannot be nested: part {part_number} contains {ch!r}")
                    add_part(ch)
                    continue
                p = resolve(str(ch))
                if os.path.exists(p):
                    discovered_files.append((p, part_number, section))

        def add_part(entry):
            if "part" not in entry:
                raise ValueError(
                    f"chapters entry {entry!r} must be a file name or a part: "
                    "{part: \"Title\", chapters: [...]}")
            number = len(parts) + 1
            intro = entry.get("intro")
            intro_path = None
            if intro:
                intro_path = resolve(str(intro))
                if not os.path.exists(intro_path):
                    raise ValueError(f"Intro file '{intro}' of part {number} not found")
            sub = entry.get("chapters") or []
            if not isinstance(sub, list):
                raise ValueError(f"The chapters of part {number} must be a list")
            parts.append(PartInfo(
                number=number,
                title=str(entry.get("part") or ""),
                label=f"{part_label} {roman_numeral(number + part_start - 1)}",
                html_filename=f"part-{number:02d}.html",
                intro_path=intro_path,
            ))
            # A part's place in the reading order is kept even if it has no chapters
            discovered_files.append((parts[-1], None, section))
            add_files(sub, number)

        section = "front"
        add_files(front_files, None)
        section = "main"
        if explicit_chapters and isinstance(explicit_chapters, list):
            add_files(explicit_chapters, None)
        else:
            all_md = sorted(glob.glob(os.path.join(book_dir, "*.md")))
            listed = {os.path.normpath(p) for p in front_files + appendix_files + slides}
            listed.update(narration_scripts.values())
            # Exclude readme or generated index, front matter, appendices, slides and narration
            for p in all_md:
                base = os.path.basename(p).lower()
                if base in ["readme.md", "summary.md", "_index.md"] or os.path.normpath(p) in listed:
                    continue
                discovered_files.append((p, None, section))
        section = "appendix"
        add_files(appendix_files, None)

        chapters: List[ChapterInfo] = []
        pages: List[Any] = []
        counts = {"main": 0, "appendix": 0}
        for entry, part_number, page_section in discovered_files:
            if isinstance(entry, PartInfo):
                pages.append(entry)
                continue
            file_path = entry
            idx = len(chapters) + 1
            ordinal, label = None, ""
            if page_section == "main":
                counts["main"] += 1
                ordinal = str(counts["main"] + chapter_start - 1)
                label = f"Chapter {ordinal}"
            elif page_section == "appendix":
                counts["appendix"] += 1
                ordinal = letter_ordinal(counts["appendix"])
                label = f"{appendix_label} {ordinal}"
            fname = os.path.basename(file_path)
            stem = os.path.splitext(fname)[0]
            # Extract title from first H1 in file, or fallback to clean stem
            ch_title = ""
            try:
                with open(file_path, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if line.startswith("# ") and not line.startswith("##"):
                            ch_title = line[2:].strip()
                            break
            except Exception:
                pass
            if not ch_title:
                ch_title = stem.replace("-", " ").replace("_", " ").title()

            html_filename = f"chapter-{idx:02d}-{stem}.html"
            chapter = ChapterInfo(
                file_path=file_path,
                filename=fname,
                stem=stem,
                number=idx,
                title=ch_title,
                html_filename=html_filename,
                part=part_number,
                ordinal=ordinal,
                label=label,
            )
            chapters.append(chapter)
            pages.append(chapter)
            if part_number is not None:
                parts[part_number - 1].chapters.append(chapter)

        return cls(
            book_dir=book_dir,
            title=title,
            subtitle=subtitle,
            author=author,
            language=language,
            date=date,
            description=description,
            rights=rights,
            publisher=publisher,
            cover=cover,
            theme=theme,
            vertical_layout=vertical_layout,
            toc_enabled=toc_enabled,
            toc_depth=toc_depth,
            index_enabled=index_enabled,
            index_title=index_title,
            index_chapter_labels=index_chapter_labels,
            custom_css=custom_css,
            abc_renderer=abc_renderer,
            mermaid_renderer=mermaid_renderer,
            fretboard_renderer=fretboard_renderer,
            fretdrom_renderer=fretdrom_renderer,
            jianpu_renderer=jianpu_renderer,
            abctab_renderer=abctab_renderer,
            abc_audio_formats=abc_audio_formats,
            abc_midi_renderer=abc_midi_renderer,
            abc_synth=abc_synth,
            abc_synth_command=abc_synth_command,
            abc_soundfont=abc_soundfont,
            abc_audio_base_url=abc_audio_base_url,
            abc_audio_numbering=abc_audio_numbering,
            abc_audio_folder=abc_audio_folder,
            copy_files=[str(p) for p in copy_files],
            abc_player=abc_player,
            abc_swing=abc_swing,
            part_label=part_label,
            chapter_start=chapter_start,
            part_start=part_start,
            appendix_label=appendix_label,
            chapters=chapters,
            parts=parts,
            pages=pages,
            slides=slides,
            narration_scripts=narration_scripts if data.get("narrate", True) else {},
            narration=narration,
            video=video,
        )
