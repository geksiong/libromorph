"""
libromorph.builder: Orchestrates Pandoc compilation for EPUB and HTML website targets.
Handles asset bundling, index generation, metadata injection, and theme templating.
"""

import os
import re
import shutil
import subprocess
import tempfile
from typing import Dict, Any, Optional, List
from jinja2 import Environment, FileSystemLoader

from .config import BookConfig, ChapterInfo, PartInfo
from .indexer import BookIndexer
from .cover import generate_cover_image
from . import abc_render, abc_audio, mermaid_render, fretboard_render, score_render
from .slides import build_decks
from .video import check_tools, make_video
from .render_utils import RenderError, content_hash, extract_blocks_in_order


PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__))
FILTERS_DIR = os.path.join(PACKAGE_DIR, "filters")
TEMPLATES_DIR = os.path.join(PACKAGE_DIR, "templates")
THEMES_DIR = os.path.join(PACKAGE_DIR, "themes")


class BuildError(Exception):
    pass


# Fenced block types rendered to SVG at build time for EPUB:
# (name, extract fn, resolve fn, render fn, config attribute, Lua filter env var)
SVG_BLOCK_TYPES = [
    ("abc", abc_render.extract_abc_blocks, abc_render.resolve_renderer,
     abc_render.render_abc_blocks, "abc_renderer", "LIBROMORPH_ABC_SVG_DIR"),
    ("mermaid", mermaid_render.extract_mermaid_blocks, mermaid_render.resolve_renderer,
     mermaid_render.render_mermaid_blocks, "mermaid_renderer", "LIBROMORPH_MERMAID_SVG_DIR"),
    ("fretboard", fretboard_render.extract_fretboard_blocks, fretboard_render.resolve_fretboard_renderer,
     fretboard_render.render_fretboard_blocks, "fretboard_renderer", "LIBROMORPH_FRETBOARD_SVG_DIR"),
    ("fretdrom", fretboard_render.extract_fretdrom_blocks, fretboard_render.resolve_fretdrom_renderer,
     fretboard_render.render_fretdrom_blocks, "fretdrom_renderer", "LIBROMORPH_FRETDROM_SVG_DIR"),
    ("jianpu", score_render.extract_jianpu_blocks, score_render.resolve_jianpu_renderer,
     score_render.render_jianpu_blocks, "jianpu_renderer", "LIBROMORPH_JIANPU_SVG_DIR"),
    ("abctab", score_render.extract_abctab_blocks, score_render.resolve_abctab_renderer,
     score_render.render_abctab_blocks, "abctab_renderer", "LIBROMORPH_ABCTAB_SVG_DIR"),
]


class BookBuilder:
    def __init__(self, config: BookConfig, output_dir: Optional[str] = None):
        self.config = config
        self._part_intros: Dict[int, str] = {}  # part number -> intro markdown, index terms processed
        self.output_dir = os.path.abspath(output_dir or os.path.join(config.book_dir, "dist"))
        self.indexer = BookIndexer()
        self.jinja_env = Environment(
            loader=FileSystemLoader(os.path.join(TEMPLATES_DIR, "html")),
            autoescape=False
        )

    def _resolve_theme_css(self) -> str:
        """Locates the CSS stylesheet for the configured genre theme or custom path."""
        if self.config.custom_css and os.path.exists(self.config.custom_css):
            return os.path.abspath(self.config.custom_css)
        
        theme_path = os.path.join(THEMES_DIR, self.config.theme, "style.css")
        if os.path.exists(theme_path):
            return theme_path

        # Fallback to classic-novel if theme name not recognized
        fallback = os.path.join(THEMES_DIR, "classic-novel", "style.css")
        if os.path.exists(fallback):
            return fallback
        
        raise BuildError(f"Cannot resolve CSS for theme '{self.config.theme}'")

    def _index_chapter_label(self, ch) -> str:
        """Label for index references into a chapter.

        "number" (default): the chapter's number, "Ch. 3" (counting chapters
        only), "Appendix A" for appendices, or the title for front matter.
        "title": the number a chapter title starts with ("03 — Harmony" gives
        "Ch. 03"), or the whole title for chapters without one, so books with
        front matter or their own numbering get labels that match the text.
        """
        if self.config.index_chapter_labels == "title":
            m = re.match(r"^(\d+)\s*[—–:.-]\s", ch.title)
            return f"Ch. {m.group(1)}" if m else ch.title
        # Appendices by their full label ("Appendix A"), front matter by title
        if ch.ordinal is None:
            return ch.title
        return f"Ch. {ch.ordinal}" if ch.ordinal.isdigit() else ch.label

    @staticmethod
    def _chapter_source(ch) -> str:
        """Normalized absolute path of a chapter file, as the Lua filter resolves links."""
        return os.path.normpath(os.path.abspath(ch.file_path)).replace(os.sep, "/")

    @staticmethod
    def _chapter_anchor(ch) -> str:
        """EPUB anchor at the start of a chapter, the target of links to the whole file."""
        return f"libromorph-chapter-{ch.number}"

    def _write_chapter_links(self, path: str) -> str:
        """Writes the chapter manifest the Lua filter uses to rewrite links to .md files."""
        with open(path, "w", encoding="utf-8") as f:
            for ch in self.config.chapters:
                f.write(f"{self._chapter_source(ch)}\t{ch.html_filename}\t{self._chapter_anchor(ch)}\n")
            # Links to a part's intro file go to the part's opener
            for part in self.config.parts:
                if part.intro_path:
                    f.write(f"{self._part_source(part)}\t{part.html_filename}\t{self._part_anchor(part)}\n")
        return path

    @staticmethod
    def _part_source(part: PartInfo) -> str:
        if not part.intro_path:
            return ""
        return os.path.normpath(os.path.abspath(part.intro_path)).replace(os.sep, "/")

    @staticmethod
    def _part_anchor(part: PartInfo) -> str:
        return f"libromorph-part-{part.number}"

    @staticmethod
    def _md_escape(text: str) -> str:
        """Escapes Markdown punctuation so a title from book.yaml is taken literally."""
        return re.sub(r"([\\`*_{}\[\]<>()#+\-.!|~^$])", r"\\\1", text)

    def _part_markdown(self, part: PartInfo) -> str:
        """The part opener: a level-1 heading ("Part II: Title", styled as two
        lines) followed by the part's intro file (as processed by build()), if any."""
        heading = f"[{self._md_escape(part.label)}]{{.part-label}}"
        if part.title:
            # The space stays outside the spans so tables of contents that
            # ignore the CSS still read "Part II: Title"
            heading += f"[:]{{.part-sep}} [{self._md_escape(part.title)}]{{.part-name}}"
        md = f"# {heading} {{#part-{part.number} .part-title}}\n\n"
        return md + self._part_intros.get(part.number, "")

    @staticmethod
    def _audio_prefixes(chapter_blocks: List[tuple]) -> Dict[str, str]:
        """Chapter-and-track prefixes for audio file names, keyed by block text
        (scores and rhythm grids with audio, numbered together in page order).

        The chapter number comes from the chapter's file name when it has one
        (05-TANGOS.md, ADVANCED-03-..., BL-05-...), otherwise from its position in
        the book. Tracks count the chapter's distinct scores in order; a score that
        appears again later keeps the number of its first appearance. Scores in the
        intro of a part are numbered apart from the chapters: "part02-01".
        """
        prefixes: Dict[str, str] = {}
        for ch, texts in chapter_blocks:
            if isinstance(ch, PartInfo):
                chapter = f"part{ch.number:02d}"
            else:
                m = re.search(r"\d+", ch.filename)
                chapter = f"{int(m.group()) if m else ch.number:02d}"
            track = 0
            for text in texts:
                if text not in prefixes:
                    track += 1
                    prefixes[text] = f"{chapter}-{track:02d}"
        return prefixes

    def _copy_files(self, dest_dir: str):
        """Copies the book's `copy_files` (folders or files, relative to the book)
        into dest_dir at the same relative paths, so links to them resolve."""
        audio_folder = os.path.normpath(self.config.abc_audio_folder)
        for rel in self.config.copy_files:
            rel = os.path.normpath(rel)
            if rel.startswith("..") or os.path.isabs(rel):
                raise BuildError(f"copy_files entry '{rel}' must be inside the book folder")
            if rel == audio_folder or rel.startswith(audio_folder + os.sep):
                raise BuildError(f"copy_files entry '{rel}' clashes with abc_audio.folder '{audio_folder}'; "
                                 "set abc_audio.folder to another name")
            src = os.path.join(self.config.book_dir, rel)
            dest = os.path.join(dest_dir, rel)
            if os.path.isdir(src):
                shutil.copytree(src, dest, dirs_exist_ok=True)
            elif os.path.isfile(src):
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                shutil.copy2(src, dest)
            else:
                print(f"[LibroMorph] Warning: copy_files entry '{rel}' not found in the book folder")

    def _ensure_cover(self) -> str:
        """Ensures a valid cover image exists, auto-generating one if missing."""
        if self.config.cover and os.path.exists(self.config.cover):
            return self.config.cover

        # Generated covers are build output: write them next to the other
        # outputs (never into the source folder) and regenerate each build so
        # they follow title and theme changes. A cover.png placed in the book
        # folder is picked up by BookConfig and used instead.
        cover_path = os.path.join(self.output_dir, "generated-cover.png")
        print(f"[LibroMorph] Generating custom typographic cover for '{self.config.title}'...")
        generate_cover_image(
            output_path=cover_path,
            title=self.config.title,
            subtitle=self.config.subtitle,
            author=self.config.author,
            theme=self.config.theme
        )
        self.config.cover = cover_path
        return cover_path

    def build(self, target_format: str = "all") -> Dict[str, Any]:
        """
        Builds the book.
        target_format: 'epub', 'html', 'all' (EPUB and HTML), 'slides' or 'video'.
        Returns a dict of output file/folder paths (lists for 'slides' and 'video').
        """
        os.makedirs(self.output_dir, exist_ok=True)
        results = {}

        # Slides are built from their own files and need no chapters or cover
        if target_format in ("slides", "video"):
            if not self.config.slides:
                raise BuildError("No slide decks: list the deck files under 'slides:' in book.yaml.")
            try:
                reason = check_tools() if target_format == "video" else None
                if reason:
                    raise BuildError(f"Cannot make videos: {reason}")
                projects = build_decks(self.config, self.output_dir, SVG_BLOCK_TYPES)
                if target_format == "video":
                    folder = os.path.join(self.output_dir, "videos")
                    results["video"] = [path for project in projects for path in make_video(
                        project, folder, self.config.video, self.config.language)]
                else:
                    results["slides"] = projects
            except RenderError as e:
                raise BuildError(str(e))
            return results

        if not self.config.chapters:
            raise BuildError(f"No markdown chapters found in '{self.config.book_dir}'.")

        # 1. Ensure cover image
        cover_image = self._ensure_cover()

        # 2. Preprocess chapters & collect index terms
        # (part intros too, in reading order, so their index terms point to the part's page)
        processed_chapters = []
        self._part_intros = {}
        for ch in self.config.pages:
            if isinstance(ch, PartInfo):
                if ch.intro_path:
                    with open(ch.intro_path, "r", encoding="utf-8") as f:
                        self._part_intros[ch.number], _ = self.indexer.process_chapter_markdown(
                            markdown=f.read(),
                            chapter_num=0,
                            chapter_title=ch.nav_title,
                            chapter_href=ch.html_filename,
                            chapter_label=ch.label,
                        )
                continue
            with open(ch.file_path, "r", encoding="utf-8") as f:
                content = f.read()

            transformed_md, _ = self.indexer.process_chapter_markdown(
                markdown=content,
                chapter_num=ch.number,
                chapter_title=ch.title,
                chapter_href=ch.html_filename,
                chapter_label=self._index_chapter_label(ch)
            )
            processed_chapters.append((ch, transformed_md))

        # 3. Build EPUB
        if target_format in ["all", "epub"]:
            # Check each SVG renderer's dependencies up front, before any rendering
            svg_jobs = []
            # Part intros can hold scores and diagrams too
            transformed = {ch.html_filename: md for ch, md in processed_chapters}
            page_texts = [(page, self._part_intros.get(page.number, "") if isinstance(page, PartInfo)
                           else transformed[page.html_filename]) for page in self.config.pages]
            try:
                for name, extract, resolve, render, config_attr, env_var in SVG_BLOCK_TYPES:
                    texts = [t for _, md in page_texts for t in extract(md)]
                    renderer = resolve(getattr(self.config, config_attr)) if texts else None
                    if renderer:
                        svg_jobs.append((name, render, renderer, texts, env_var))
                # Scores, and rhythm grids that ask for audio (tempo=), in page order
                chapter_blocks, grid_abc, scores = [], {}, {}
                for ch, md in page_texts:
                    texts = []
                    for cls, text, attrs in extract_blocks_in_order(md, ["abc", "rhythm-grid", *score_render.ENGINES]):
                        if cls == "abc":
                            texts.append(text)
                            continue
                        if not self.config.abc_audio_formats:
                            continue
                        if cls in score_render.ENGINES:
                            key = score_render.audio_key(cls, text)
                            scores[key] = (cls, text)
                            texts.append(key)
                            continue
                        abc, problem = abc_audio.rhythm_grid_to_abc(text, attrs)
                        if problem:
                            print(f"[LibroMorph] Warning: no audio for rhythm grid in "
                                  f"{ch.label if isinstance(ch, PartInfo) else ch.filename}: {problem}")
                        if abc:
                            grid_abc[text] = abc
                            texts.append(text)
                    chapter_blocks.append((ch, texts))
                abc_texts = [t for _, texts in chapter_blocks for t in texts
                             if t not in grid_abc and t not in scores]
                audio_plan = abc_audio.resolve_plan(
                    self.config.abc_audio_formats,
                    midi_renderer=self.config.abc_midi_renderer,
                    synth=self.config.abc_synth,
                    command=self.config.abc_synth_command,
                    soundfont=self.config.abc_soundfont,
                    base_url=self.config.abc_audio_base_url,
                    abc=bool(abc_texts or grid_abc),
                    scores=bool(scores),
                ) if abc_texts or grid_abc or scores else None
            except RenderError as e:
                raise BuildError(str(e))
            prefixes = self._audio_prefixes(chapter_blocks) if audio_plan and self.config.abc_audio_numbering else None
            if prefixes:
                prefixes.update({abc: prefixes[grid] for grid, abc in grid_abc.items() if grid in prefixes})
            audio_job = (audio_plan, abc_texts + list(grid_abc.values()), prefixes, grid_abc, scores) if audio_plan else None
            epub_path = self._build_epub(processed_chapters, cover_image, svg_jobs, audio_job)
            results["epub"] = epub_path

        # 4. Build HTML Website
        if target_format in ["all", "html"]:
            html_dir = self._build_html_website(processed_chapters, cover_image)
            results["html"] = html_dir

        return results

    def _build_epub(self, processed_chapters: List[tuple], cover_image: str,
                    svg_jobs: List[tuple], audio_job: Optional[tuple] = None) -> str:
        """Compiles standard EPUB 3 document with Pandoc."""
        epub_filename = f"{self.config.title.lower().replace(' ', '-')}.epub"
        # Sanitize filename
        epub_filename = "".join(c for c in epub_filename if c.isalnum() or c in "-._")
        epub_out = os.path.join(self.output_dir, epub_filename)

        with tempfile.TemporaryDirectory() as tmpdir:
            temp_files = []

            # Write preprocessed chapters, each starting with a marker the Lua
            # filter uses to resolve links to other chapter files
            # When the book has parts, a part is a level-1 heading and the
            # Lua filter moves the headings of its chapters down one level
            transformed = {ch.html_filename: md for ch, md in processed_chapters}
            for idx, page in enumerate(self.config.pages):
                if isinstance(page, PartInfo):
                    source, shift, text = self._part_source(page), 0, self._part_markdown(page)
                    name = f"part_{page.number:02d}"
                else:
                    source, text = self._chapter_source(page), transformed[page.html_filename]
                    shift = 1 if page.part is not None else 0
                    name = page.stem
                tmp_ch_path = os.path.join(tmpdir, f"ch_{idx:03d}_{name}.md")
                source_attr = source.replace("\\", "\\\\").replace('"', '\\"')
                marker = (f'::: {{.libromorph-chapter-start source="{source_attr}"'
                          + (f' heading-shift="{shift}"' if shift else '') + '}\n:::\n\n')
                with open(tmp_ch_path, "w", encoding="utf-8") as f:
                    f.write(marker + text)
                temp_files.append(tmp_ch_path)

            # If index is enabled, generate index markdown for EPUB (internal links)
            if self.config.index_enabled and self.indexer.entries:
                index_md = self.indexer.render_markdown_index(for_epub=True)
                if index_md:
                    tmp_idx_path = os.path.join(tmpdir, "ch_999_index.md")
                    with open(tmp_idx_path, "w", encoding="utf-8") as f:
                        f.write(index_md)
                    temp_files.append(tmp_idx_path)

            # Combine base CSS + theme CSS into a single epub stylesheet
            theme_css_path = self._resolve_theme_css()
            base_css_path = os.path.join(TEMPLATES_DIR, "html", "book_assets", "css", "base.css")
            combined_css = os.path.join(tmpdir, "epub_style.css")

            with open(combined_css, "w", encoding="utf-8") as out_css:
                if os.path.exists(base_css_path):
                    with open(base_css_path, "r", encoding="utf-8") as f:
                        out_css.write(f.read() + "\n")
                with open(theme_css_path, "r", encoding="utf-8") as f:
                    out_css.write(f.read() + "\n")

            # Pre-render music scores and diagrams to SVG for the Lua filter to embed
            pandoc_env = dict(os.environ)
            pandoc_env["LIBROMORPH_CHAPTER_LINKS"] = self._write_chapter_links(
                os.path.join(tmpdir, "chapter-links.tsv"))
            for name, render, renderer, texts, env_var in svg_jobs:
                svg_dir = os.path.join(tmpdir, f"{name}-svg")
                try:
                    render(renderer, texts, svg_dir)
                except RenderError as e:
                    raise BuildError(str(e))
                pandoc_env[env_var] = svg_dir

            # Render scores to MIDI/audio files next to the EPUB, linked below each score
            if audio_job:
                plan, abc_texts, prefixes, grid_abc, scores = audio_job
                try:
                    audio = abc_audio.render_abc_audio(plan, abc_texts, os.path.dirname(epub_out),
                                                       subdir=self.config.abc_audio_folder,
                                                       prefixes=prefixes,
                                                       swing=self.config.abc_swing,
                                                       scores=scores)
                except RenderError as e:
                    raise BuildError(str(e))
                # Grid audio is looked up by the grid's own text, not the generated ABC
                for grid, abc in grid_abc.items():
                    if content_hash(abc) in audio:
                        audio[content_hash(grid)] = audio.pop(content_hash(abc))
                manifest = os.path.join(tmpdir, "abc-audio.tsv")
                abc_audio.write_manifest(manifest, audio, plan.base_url)
                pandoc_env[abc_audio.MANIFEST_ENV_VAR] = manifest

            # Prepare pandoc command
            lua_filter = os.path.join(FILTERS_DIR, "libro_filter.lua")
            cmd = [
                "pandoc",
                *temp_files,
                "-o", epub_out,
                "-t", "epub3",
                f"--css={combined_css}",
                f"--lua-filter={lua_filter}",
                f"--epub-cover-image={cover_image}",
                "--mathml",
                f"--metadata=title:{self.config.title}",
                f"--metadata=author:{self.config.author}",
                f"--metadata=lang:{self.config.language}",
            ]

            if self.config.date:
                cmd.append(f"--metadata=date:{self.config.date}")
            if self.config.rights:
                cmd.append(f"--metadata=rights:{self.config.rights}")
            if self.config.description:
                cmd.append(f"--metadata=description:{self.config.description}")

            # Parts add a heading level above the chapters: split the book into
            # files at chapters, not parts, and keep the same depth of chapter
            # headings in the table of contents
            level_offset = 1 if self.config.has_parts else 0
            if level_offset:
                cmd.append("--split-level=2")
            if self.config.toc_enabled:
                cmd.extend(["--toc", f"--toc-depth={self.config.toc_depth + level_offset}"])

            if self.config.vertical_layout:
                cmd.append("-Mpage-progression-direction=rtl")

            print(f"[LibroMorph] Compiling EPUB: {os.path.basename(epub_out)}...")
            res = subprocess.run(cmd, capture_output=True, text=True, env=pandoc_env)
            if res.returncode != 0:
                raise BuildError(f"Pandoc EPUB generation failed:\n{res.stderr}")

        self._copy_files(os.path.dirname(epub_out))
        return epub_out

    def _build_html_website(self, processed_chapters: List[tuple], cover_image: str) -> str:
        """Builds static responsive HTML web reader."""
        html_out_dir = os.path.join(self.output_dir, "html")
        os.makedirs(html_out_dir, exist_ok=True)

        assets_dir = os.path.join(html_out_dir, "assets")
        css_dest = os.path.join(assets_dir, "css")
        js_dest = os.path.join(assets_dir, "js")
        os.makedirs(css_dest, exist_ok=True)
        os.makedirs(js_dest, exist_ok=True)

        # Copy assets
        src_assets = os.path.join(TEMPLATES_DIR, "html", "book_assets")
        shutil.copy2(os.path.join(src_assets, "css", "base.css"), os.path.join(css_dest, "base.css"))
        shutil.copy2(os.path.join(src_assets, "css", "reader.css"), os.path.join(css_dest, "reader.css"))
        shutil.copy2(self._resolve_theme_css(), os.path.join(css_dest, "theme.css"))

        for js_file in ["quiz.js", "reader.js", "search.js", "abc.js", "mermaid-init.js", "fretboard-init.js",
                        "scores.js"]:
            src_js = os.path.join(src_assets, "js", js_file)
            if os.path.exists(src_js):
                shutil.copy2(src_js, os.path.join(js_dest, js_file))
        # The jianpu and tablature libraries are large: copied below if a page uses them
        score_files = {engine: [*spec["vendor"], spec["licenses"]] for engine, spec in score_render.ENGINES.items()}
        shutil.copytree(os.path.join(src_assets, "js", "vendor"), os.path.join(js_dest, "vendor"), dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns(*(name for names in score_files.values() for name in names)))

        # Copy book cover image
        cover_filename = ""
        if cover_image and os.path.exists(cover_image):
            cover_ext = os.path.splitext(cover_image)[1]
            cover_filename = f"cover{cover_ext}"
            shutil.copy2(cover_image, os.path.join(html_out_dir, cover_filename))

        # Copy any images directory from the book project
        book_images_dir = os.path.join(self.config.book_dir, "images")
        if os.path.exists(book_images_dir):
            dest_images = os.path.join(html_out_dir, "images")
            if os.path.exists(dest_images):
                shutil.rmtree(dest_images)
            shutil.copytree(book_images_dir, dest_images)

        lua_filter = os.path.join(FILTERS_DIR, "libro_filter.lua")
        chapter_template = self.jinja_env.get_template("chapter.html.j2")
        index_landing_template = self.jinja_env.get_template("index.html.j2")

        has_index = self.config.index_enabled and bool(self.indexer.entries)
        pandoc_env = dict(os.environ, LIBROMORPH_ABC_PLAYER="1" if self.config.abc_player else "0",
                          LIBROMORPH_ABC_SWING=str(self.config.abc_swing))
        links_tmpdir = tempfile.TemporaryDirectory()
        pandoc_env["LIBROMORPH_CHAPTER_LINKS"] = self._write_chapter_links(
            os.path.join(links_tmpdir.name, "chapter-links.tsv"))

        try:
            # Render each part opener and chapter, in reading order
            pages = self.config.pages
            transformed = {ch.html_filename: md for ch, md in processed_chapters}
            for i, page in enumerate(pages):
                # Run pandoc to convert markdown to HTML fragment
                cmd = [
                    "pandoc",
                    "-f", "markdown",
                    "-t", "html",
                    f"--lua-filter={lua_filter}",
                    "--mathjax",
                ]
                if isinstance(page, PartInfo):
                    page_md, source = self._part_markdown(page), self._part_source(page)
                    label = page.html_filename
                else:
                    page_md, source = transformed[page.html_filename], self._chapter_source(page)
                    label = page.filename
                ch_env = dict(pandoc_env, LIBROMORPH_CHAPTER_SOURCE=source)
                res = subprocess.run(cmd, input=page_md, capture_output=True, text=True, env=ch_env)
                if res.returncode != 0:
                    raise BuildError(f"Pandoc HTML chapter render failed for {label}:\n{res.stderr}")

                body_html = res.stdout
                if isinstance(page, PartInfo):
                    body_html = f'<section class="part-opener">\n{body_html}</section>\n'
                score_engines = [e for e in score_files if f' data-engine="{e}"' in body_html]
                for name in (name for e in score_engines for name in score_files[e]):
                    shutil.copy2(os.path.join(src_assets, "js", "vendor", name), os.path.join(js_dest, "vendor", name))
                prev_ch = pages[i - 1] if i > 0 else None
                next_ch = pages[i + 1] if i < len(pages) - 1 else None

                rendered_page = chapter_template.render(
                    config=self.config,
                    chapters=self.config.chapters,
                    pages=pages,
                    current_chapter=page,
                    prev_chapter=prev_ch,
                    next_chapter=next_ch,
                    content=body_html,
                    score_engines=score_engines,
                    has_index=has_index
                )

                with open(os.path.join(html_out_dir, page.html_filename), "w", encoding="utf-8") as f:
                    f.write(rendered_page)
        finally:
            links_tmpdir.cleanup()

        # Render Alphabetical Index page if index is enabled
        if has_index:
            index_md = self.indexer.render_markdown_index(for_epub=False)
            cmd = [
                "pandoc",
                "-f", "markdown",
                "-t", "html",
                f"--lua-filter={lua_filter}",
                "--mathjax",
            ]
            res = subprocess.run(cmd, input=index_md, capture_output=True, text=True)
            index_html_body = res.stdout if res.returncode == 0 else "<p>Index generation failed.</p>"

            idx_pseudo_ch = ChapterInfo(
                file_path="",
                filename="book-index.html",
                stem="book-index",
                number=len(processed_chapters) + 1,
                title="Alphabetical Index",
                html_filename="book-index.html"
            )
            last_ch = self.config.pages[-1] if self.config.pages else None
            rendered_idx = chapter_template.render(
                config=self.config,
                chapters=self.config.chapters,
                pages=self.config.pages,
                current_chapter=idx_pseudo_ch,
                prev_chapter=last_ch,
                next_chapter=None,
                content=index_html_body,
                has_index=has_index
            )
            with open(os.path.join(html_out_dir, "book-index.html"), "w", encoding="utf-8") as f:
                f.write(rendered_idx)

        # Render landing / book cover overview page
        rendered_index = index_landing_template.render(
            config=self.config,
            chapters=self.config.chapters,
            pages=self.config.pages,
            cover_filename=cover_filename,
            has_index=has_index
        )
        with open(os.path.join(html_out_dir, "index.html"), "w", encoding="utf-8") as f:
            f.write(rendered_index)

        self._copy_files(html_out_dir)
        print(f"[LibroMorph] Generated HTML Website at: {html_out_dir}")
        return html_out_dir
