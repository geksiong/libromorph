"""
libromorph.slides: Turns deck files written in Slidev Markdown into Slidev projects.

A deck never goes through Pandoc as a whole: Pandoc reads a slide's `---` frontmatter
as metadata and does not understand Slidev's code fences. This module walks the lines
the way Slidev's parser does, and replaces only LibroMorph's own syntax: score and
diagram blocks, `:::` blocks, ruby, tate-chu-yoko and index marks. Those pieces go
through the same renderers and Lua filter as the EPUB edition; every other line is
passed on unchanged.
"""

import glob
import json
import os
import re
import shutil
import subprocess
from typing import Dict, List, Optional, Tuple
from urllib.parse import quote, unquote

import yaml

from .narration import ADDON_DIR, add_narration
from .render_utils import RenderError

PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__))
LUA_FILTER = os.path.join(PACKAGE_DIR, "filters", "libro_filter.lua")
BASE_CSS = os.path.join(PACKAGE_DIR, "templates", "html", "book_assets", "css", "base.css")
SLIDES_CSS = os.path.join(PACKAGE_DIR, "templates", "slides", "slides.css")

SLIDEV_VERSION = "^54.0.0"
VUE_VERSION = "^3.5.0"
OFFICIAL_THEMES = ("default", "seriph", "apple-basic", "shibainu", "bricks")

# Slidev ships these features as separate packages, needed by decks whose text matches
OPTIONAL_ADDONS = {
    "katex": re.compile(r"\$.*?\$|^[ \t]*(?:`{3,}|~{3,})katex\b", re.M),
    "mermaid": re.compile(r"^[ \t]*(?:`{3,}|~{3,})mermaid\b|<Mermaid\b", re.M),
    "monaco": re.compile(r"\{monaco.*\}|<Monaco\b"),
    "typst": re.compile(r"^[ \t]*(?:`{3,}|~{3,})typst\b", re.M),
    "twoslash": re.compile(r"^[ \t]*(?:`{3}|~{3}|<<<)[^\n]*\btwoslash\b", re.M),
    "vueuse-motion": re.compile(r"\bv-motion\b"),
    "anime": re.compile(r"\bv-anime\b"),
}
OFFICIAL_ADDONS = (*OPTIONAL_ADDONS, "comark", "vue-jsx")

# Fenced blocks drawn by the Lua filter alone, besides the ones rendered to SVG
FILTER_BLOCKS = ("chord", "chords", "rhythm-grid")

# Slidev's own files and folders, copied from the deck's folder when present
PROJECT_DIRS = ("public", "components", "layouts", "layoutTemplates", "styles", "setup", "snippets")
PROJECT_FILES = ("global-top.vue", "global-bottom.vue", "slide-top.vue", "slide-bottom.vue",
                 "custom-nav-controls.vue", "vite.config.ts", "uno.config.ts", "index.html")

# Generated folders inside the project, emptied on each build
GENERATED = ("pages", "files", os.path.join("public", "libromorph"), os.path.join("public", "files"),
             ADDON_DIR)

ROUTE_ALIAS = re.compile(r"""^routeAlias[ \t]*:[ \t]*(["']?)([^"'\s#]+)\1""", re.M)
FENCE = re.compile(r"^([ \t]*)(`{3,}|~{3,})(.*)$")
DIV_OPEN = re.compile(r"^([ \t]*):{3,}[ \t]*([^\s:].*?)[ \t]*:*[ \t]*$")
DIV_CLOSE = re.compile(r"^[ \t]*:{3,}[ \t]*$")
YAML_SCALAR = re.compile(r"""^(\s*)([\w-]+)(\s*:\s*)(["']?)([^"'#\s][^"']*?)\4(\s*)$""")
SNIPPET = re.compile(r"^(\s*<<<\s+)([^\s#{]+)(.*)$")
RAW_ELEMENT = re.compile(r"^\s*<(script|style)\b", re.I)

# Parts of a line whose text is not prose: code, math, Vue interpolations, comments
PROTECTED = re.compile(r"(?<!`)(`+)(?!`).+?(?<!`)\1(?!`)|\$\$.+?\$\$|(?<!\\)\$(?=\S)(?:[^$\\]|\\.)*?(?<=\S)\$(?!\d)"
                       r"|\{\{.*?\}\}|<!--.*?-->")
HTML_TAG = re.compile(r"""</?[A-Za-z](?:[^<>"']|"[^"]*"|'[^']*')*>""")
MD_IMAGE = re.compile(r"(!\[[^\]]*\]\()(<[^>]+>|[^)\s]+)")
SRC_ATTR = re.compile(r"""(?<![:\w-])(src=)(["'])(.*?)\2""")

RUBY = re.compile(r"\{([^{}|]+)\|([^{}|]+)\}")
TCY = re.compile(r"\{tcy:\s*([^{}]+)\}")
INDEX_MARK = re.compile(r"\{index:[^{}]*\}")
SPAN = re.compile(r"\[([^\[\]]+)\]\{([^{}]*)\}")
RUBY_ATTR = re.compile(r"""(?:^|\s)(?:ruby|rt)=(?:"([^"]*)"|'([^']*)'|(\S+))""")

WRAPPED = "LIBROMORPHCONTENT"


def block_classes(attrs: str) -> List[str]:
    """Classes of `abc`, `{#id .abc title="..."}` or `abc {.listen}`."""
    attrs = re.sub(r'"[^"]*"|\'[^\']*\'', "", attrs.strip())
    word = re.match(r"[\w-]+", attrs)
    return ([word.group()] if word else []) + re.findall(r"(?<=[\s{])\.([\w-]+)", attrs)


def _ruby(base: str, text: str) -> str:
    return f"<ruby>{base}<rp>(</rp><rt>{text}</rt><rp>)</rp></ruby>"


def _span(m) -> str:
    text, attrs = m.groups()
    classes = block_classes("{" + attrs + "}")
    ruby = RUBY_ATTR.search(attrs)
    if ruby:
        return _ruby(text, next(g for g in ruby.groups() if g is not None))
    if "tcy" in classes:
        return f'<span class="tcy">{text}</span>'
    if "index" in classes:
        return text  # decks have no index
    return m.group(0)


def convert_inlines(text: str) -> str:
    text = SPAN.sub(_span, text)
    text = RUBY.sub(lambda m: _ruby(*m.groups()), text)
    text = TCY.sub(r'<span class="tcy">\1</span>', text)
    return INDEX_MARK.sub("", text)


def _outside(pattern, text: str, fn) -> str:
    """Applies `fn` to the stretches of `text` that `pattern` does not match."""
    out, pos = [], 0
    for m in pattern.finditer(text):
        out += [fn(text[pos:m.start()]), m.group(0)]
        pos = m.end()
    return "".join(out + [fn(text[pos:])])


def _in_comment(line: str, inside: bool) -> bool:
    """Whether an HTML comment is still open after `line`."""
    pos = 0
    while True:
        found = line.find("-->" if inside else "<!--", pos)
        if found < 0:
            return inside
        pos = found + (3 if inside else 4)
        inside = not inside


def _font_styles(m) -> str:
    """Font attributes of an inline SVG element as a style: Slidev's UnoCSS takes
    attributes like font-size="16" for utility classes and enlarges the text."""
    fonts = re.findall(r'\s(font-[\w-]+)="([^"]*)"', m.group(0))
    if not fonts:
        return m.group(0)
    style = ";".join(f"{k}:{v}px" if k == "font-size" else f"{k}:{v}" for k, v in fonts)
    tag = re.sub(r'\sfont-[\w-]+="[^"]*"', "", m.group(0))
    return re.sub(r"^<\w+", lambda t: f'{t.group(0)} style="{style}"', tag)


def one_line(html: str) -> str:
    """HTML on one line, so that Markdown keeps it as one block, and without
    `{{`, which Vue would evaluate."""
    parts = re.split(r"(<pre\b.*?</pre>)", html.strip(), flags=re.S)
    html = "".join(p.replace("\n", "&#10;") if i % 2 else re.sub(r"\s*\n\s*", " ", p)
                   for i, p in enumerate(parts))
    html = re.sub(r"<(?:svg|g|text|tspan)\b[^>]*>", _font_styles, html)
    return html.replace("{{", "&#123;&#123;")


def npm_name(name: str, kind: str = "theme") -> str:
    """npm package of a theme or addon, by Slidev's naming rules."""
    if kind == "theme" and name in OFFICIAL_THEMES:
        return f"@slidev/theme-{name}"
    if kind == "addon" and name in OFFICIAL_ADDONS:
        return f"@slidev/addon-{name}"
    if name.startswith("@") or name.startswith(f"slidev-{kind}-"):
        return name
    return f"slidev-{kind}-{name}"


class Deck:
    """One deck file, compiled into a Slidev project folder."""

    def __init__(self, source: str, book_dir: str, out_dir: str, svg_block_types: List[tuple], config):
        self.source = os.path.normpath(source)
        self.root = os.path.dirname(self.source)
        self.book_dir = book_dir
        self.out_dir = out_dir
        # Mermaid is left to Slidev
        self.svg_types = [t for t in svg_block_types if t[0] != "mermaid"]
        self.config = config
        self.block_names = {t[0] for t in self.svg_types} | set(FILTER_BLOCKS)
        self.pieces: List[str] = []         # Markdown to send through the Lua filter
        self.outputs: Dict[str, str] = {}   # source file -> path in the project
        self.texts: Dict[str, str] = {}     # path in the project -> converted text
        self.assets: Dict[str, str] = {}    # path in the project -> source file
        self.headmatter: dict = {}

    # -- Converting -------------------------------------------------------

    def _where(self, path: str, line: int) -> str:
        return f"{os.path.relpath(path, self.book_dir)}:{line + 1}"

    def _warn(self, message: str):
        print(f"[LibroMorph] Warning: {message}")

    def _project_path(self, path: str) -> str:
        """Place of a source file inside the project: its path in the book."""
        rel = os.path.relpath(path, self.book_dir).replace(os.sep, "/")
        return "/".join("_up" if p == ".." else p for p in rel.split("/"))

    def _piece(self, markdown: str, part: str = "b") -> str:
        self.pieces.append(markdown)
        return f"\0{len(self.pieces) - 1}{part}\0"

    def _local(self, ref: str, base: str) -> Optional[str]:
        """The file a relative reference names, or None for URLs, absolute paths and Vue's `@/`."""
        if re.match(r"[a-z][a-z0-9+.-]*:|[/#@]", ref, re.I) or not ref:
            return None
        return os.path.normpath(os.path.join(base, unquote(re.split(r"[?#]", ref)[0])))

    def _asset(self, ref: str, path: str, line: int) -> str:
        """Copies a file referenced from `path` into public/ and returns its URL."""
        found = self._local(ref, os.path.dirname(path))
        if found is None:
            return ref
        if not os.path.isfile(found):
            self._warn(f"{self._where(path, line)}: file '{ref}' not found")
            return ref
        target = "files/" + self._project_path(found)
        self.assets["public/" + target] = found
        return "/" + quote(target)

    def _import(self, ref: str, path: str, line: int) -> str:
        """Converts the slides a `src:` line imports; returns the new reference."""
        name, hash_, slides = ref.partition("#")
        pattern = os.path.join(self.root, name[1:]) if name.startswith("/") else os.path.join(
            os.path.dirname(path), name)
        pattern = os.path.normpath(pattern)
        is_glob = re.search(r"[*?\[{]", name)
        found = sorted(glob.glob(pattern, recursive=True)) if is_glob else [pattern]
        found = [f for f in found if os.path.isfile(f) and f != path]
        if not found:
            raise RenderError(f"{self._where(path, line)}: slides file '{name}' not found")
        for f in found:
            if f not in self.outputs:
                self.outputs[f] = "pages/" + self._project_path(f)
                self._convert_file(f)
        return "/pages/" + self._project_path(pattern) + hash_ + slides

    def _frontmatter_line(self, line: str, path: str, n: int, head: bool) -> str:
        m = YAML_SCALAR.match(line)
        if not m:
            return line
        indent, key, colon, q, value, tail = m.groups()
        if key == "src" and not indent:
            value = self._import(value, path, n)
        elif key == "theme" and head and value.startswith("."):
            value = os.path.relpath(os.path.join(self.root, value), self.out_dir).replace(os.sep, "/")
        else:
            found = self._local(value, os.path.dirname(path))
            if not found or not os.path.splitext(found)[1] or not os.path.isfile(found):
                return line
            value = self._asset(value, path, n)
        return f"{indent}{key}{colon}{q}{value}{q}{tail}"

    def _text_line(self, line: str, path: str, n: int) -> str:
        def image(m):
            ref = m.group(2)
            bare = ref[1:-1] if ref.startswith("<") else ref
            new = self._asset(bare, path, n)
            return m.group(1) + (ref if new == bare else new)

        def prose(text):
            text = MD_IMAGE.sub(image, text)
            text = SRC_ATTR.sub(lambda m: m.group(1) + m.group(2) + self._asset(m.group(3), path, n) + m.group(2),
                                text)
            return _outside(HTML_TAG, text, convert_inlines)

        return _outside(PROTECTED, line, prose)

    @staticmethod
    def _fence_end(lines: List[str], start: int) -> Optional[int]:
        """Line of the closing fence of the code block opened at `start`, if any."""
        m = FENCE.match(lines[start])
        if not m or (m.group(2)[0] == "`" and "`" in m.group(3)):
            return None
        fence = m.group(2)
        closing = re.compile(rf"^[ \t]*{re.escape(fence[0])}{{{len(fence)},}}[ \t]*$")
        return next((j for j in range(start + 1, len(lines)) if closing.match(lines[j])), None)

    def _div_end(self, lines: List[str], start: int, path: str) -> int:
        depth, i = 1, start + 1
        while i < len(lines) and not lines[i].startswith("---"):
            end = self._fence_end(lines, i)
            if end is not None:
                i = end
            elif DIV_CLOSE.match(lines[i]):
                depth -= 1
                if depth == 0:
                    return i
            elif DIV_OPEN.match(lines[i]):
                depth += 1
            i += 1
        raise RenderError(f"{self._where(path, start)}: ':::' block is not closed on its slide")

    @staticmethod
    def _dedent(lines: List[str], indent: str) -> str:
        return "\n".join(l[len(indent):] if l.startswith(indent) else l.lstrip(" \t") for l in lines)

    def _code_block(self, lines: List[str]) -> List[str]:
        indent, fence, info = FENCE.match(lines[0]).groups()
        classes = block_classes(info)
        if self.block_names & set(classes):
            return ["", indent + self._piece(self._dedent(lines, indent)), ""]
        if "mermaid" in classes and info.strip().startswith("{"):
            # The book's {.mermaid alt="..."} form: Slidev only knows ```mermaid
            return [f"{indent}{fence}mermaid", *lines[1:]]
        return lines

    def _convert(self, text: str, path: str) -> str:
        lines = text.lstrip("\ufeff").replace("\r\n", "\n").split("\n")
        out: List[str] = []
        divs: List[Tuple[int, int]] = []  # (line, piece) of the open ::: blocks
        comment = math = False
        raw_element = None
        i = 0

        def end_slide():
            if divs:
                raise RenderError(f"{self._where(path, divs[-1][0])}: ':::' block is not closed on its slide")

        while i < len(lines):
            line = lines[i]
            if comment:
                comment = _in_comment(line, True)
                out.append(line)
            elif line.startswith("---"):
                end_slide()
                math, raw_element = False, None
                out.append(line)
                # A slide's frontmatter follows its separator without a blank line
                if line[3:4] != "-" and i + 1 < len(lines) and lines[i + 1].strip():
                    start = i
                    i += 1
                    while i < len(lines) and lines[i].rstrip() != "---":
                        out.append(self._frontmatter_line(lines[i], path, i, start == 0 and path == self.source))
                        i += 1
                    if start == 0 and path == self.source:
                        self._read_headmatter("\n".join(lines[1:i]))
                    if i < len(lines):
                        out.append(lines[i])
            elif self._fence_end(lines, i) is not None:
                end = self._fence_end(lines, i)
                out += self._code_block(lines[i:end + 1])
                i = end
            elif raw_element or RAW_ELEMENT.match(line):
                raw_element = raw_element or RAW_ELEMENT.match(line).group(1)
                if re.search(rf"</{raw_element}\s*>", line, re.I):
                    raw_element = None
                out.append(line)
            elif math or (line.strip().startswith("$$") and line.count("$$") == 1):
                math = line.count("$$") % 2 == 0 if math else True
                out.append(line)
            elif DIV_CLOSE.match(line) and divs:
                _, piece = divs.pop()
                indent = re.match(r"[ \t]*", line).group()
                out += ["", f"{indent}\0{piece}c\0", ""]
            elif DIV_OPEN.match(line):
                indent, attrs = DIV_OPEN.match(line).groups()
                if "quiz" in block_classes(attrs):
                    # The filter restructures a quiz, so it needs the whole block
                    end = self._div_end(lines, i, path)
                    out += ["", indent + self._piece(self._dedent(lines[i:end + 1], indent)), ""]
                    i = end
                else:
                    token = self._piece(f"::: {attrs}\n{WRAPPED}\n:::", "o")
                    divs.append((i, len(self.pieces) - 1))
                    out += ["", indent + token, ""]
            elif SNIPPET.match(line):
                start, ref, rest = SNIPPET.match(line).groups()
                found = self._local(ref, os.path.dirname(path))
                if found and os.path.isfile(found):
                    target = "files/" + self._project_path(found)
                    self.assets[target] = found
                    line = f"{start}@/{target}{rest}"
                out.append(line)
            else:
                comment = _in_comment(PROTECTED.sub("", line), False)
                out.append(line if comment else self._text_line(line, path, i))
            i += 1
        end_slide()
        return "\n".join(out)

    def _read_headmatter(self, text: str):
        try:
            data = yaml.safe_load(text)
        except yaml.YAMLError as e:
            raise RenderError(f"{self._where(self.source, 0)}: invalid YAML in the deck's frontmatter: {e}")
        self.headmatter = data if isinstance(data, dict) else {}

    def _convert_file(self, path: str):
        with open(path, "r", encoding="utf-8") as f:
            self.texts[self.outputs[path]] = self._convert(f.read(), path)

    # -- Rendering --------------------------------------------------------

    def _render_pieces(self) -> List[str]:
        """HTML of each piece, from the renderers and Lua filter the EPUB uses."""
        if not self.pieces:
            return []
        markdown = "\n\n".join(self.pieces)
        public = os.path.join(self.out_dir, "public")
        env = {**os.environ, "LIBROMORPH_SLIDES": "1"}
        for name, extract, resolve, render, config_attr, env_var in self.svg_types:
            texts = extract(markdown)
            renderer = resolve(getattr(self.config, config_attr)) if texts else None
            if renderer:
                render(renderer, texts, os.path.join(public, "libromorph", name))
                env[env_var] = f"libromorph/{name}"  # relative to public/, where Pandoc runs

        marked = "".join(f"<!--libromorph:{n}-->\n\n{p}\n\n" for n, p in enumerate(self.pieces))
        res = subprocess.run(["pandoc", "-f", "markdown", "-t", "html", "--wrap=none", "--mathml",
                              f"--lua-filter={LUA_FILTER}"],
                             input=marked, capture_output=True, text=True, cwd=public, env=env)
        if res.returncode != 0:
            raise RenderError(f"Pandoc failed on the blocks of {os.path.basename(self.source)}:\n{res.stderr}")
        if res.stderr.strip():
            print(res.stderr.strip())
        html = re.split(r"<!--libromorph:\d+-->", res.stdout)[1:]
        for piece, result in zip(self.pieces, html):
            if result.lstrip().startswith("<p>"):
                first = piece.split("\n", 1)[0]
                raise RenderError(f"{os.path.basename(self.source)}: could not read the attributes of '{first}'")
        return [one_line(h).replace('src="libromorph/', 'src="/libromorph/') for h in html]

    def _fill(self, text: str, html: List[str]) -> str:
        def piece(m):
            result = html[int(m.group(1))]
            if m.group(2) == "b":
                return result
            before, _, after = result.partition(f"<p>{WRAPPED}</p>")
            return (before if m.group(2) == "o" else after).strip()
        return re.sub(r"\0(\d+)([boc])\0", piece, text)

    # -- Writing ----------------------------------------------------------

    def _write(self, rel: str, text: str):
        path = os.path.join(self.out_dir, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)

    def _package_json(self) -> str:
        package = {}
        own = os.path.join(self.root, "package.json")
        if os.path.isfile(own):
            with open(own, "r", encoding="utf-8") as f:
                try:
                    package = json.load(f)
                except ValueError as e:
                    raise RenderError(f"{own}: {e}")
        name = re.sub(r"[^a-z0-9-]+", "-", os.path.basename(self.out_dir).lower()).strip("-") or "slides"
        package = {"name": name, "private": True, "type": "module", **package}
        package["scripts"] = {"dev": "slidev", "build": "slidev build", "export": "slidev export",
                              **package.get("scripts", {})}
        wanted = {"@slidev/cli": SLIDEV_VERSION, "vue": VUE_VERSION}
        for addon, pattern in OPTIONAL_ADDONS.items():
            if any(pattern.search(text) for text in self.texts.values()):
                wanted[npm_name(addon, "addon")] = SLIDEV_VERSION
        if self.headmatter.get("mdc") or self.headmatter.get("comark"):
            wanted[npm_name("comark", "addon")] = SLIDEV_VERSION
        theme = self.headmatter.get("theme", "default")
        addons = self.headmatter.get("addons") or []
        for kind, names in (("theme", [theme]), ("addon", addons if isinstance(addons, list) else [addons])):
            for n in names:
                if not n or n == "none":
                    continue
                if str(n).startswith((".", "/")):
                    if kind == "addon" and str(n).startswith("."):
                        self._warn(f"local addon '{n}' is not copied into the Slidev project")
                    continue
                wanted.setdefault(npm_name(str(n), kind), "latest")
        package["dependencies"] = {**wanted, **package.get("dependencies", {})}
        if self.source in self.config.narration_scripts:
            slidev = package.get("slidev") or {}
            package["slidev"] = {**slidev, "addons": [*(slidev.get("addons") or []), f"@/{ADDON_DIR}"]}
        return json.dumps(package, indent=2, ensure_ascii=False) + "\n"

    def build(self) -> str:
        self.outputs[self.source] = "slides.md"
        self._convert_file(self.source)

        # Keep node_modules and the lock file of an earlier build
        for rel in GENERATED:
            shutil.rmtree(os.path.join(self.out_dir, rel), ignore_errors=True)
        os.makedirs(os.path.join(self.out_dir, "public"), exist_ok=True)
        for name in PROJECT_DIRS:
            if os.path.isdir(os.path.join(self.root, name)):
                shutil.copytree(os.path.join(self.root, name), os.path.join(self.out_dir, name), dirs_exist_ok=True)
        for name in PROJECT_FILES:
            if os.path.isfile(os.path.join(self.root, name)):
                shutil.copy2(os.path.join(self.root, name), os.path.join(self.out_dir, name))

        html = self._render_pieces()
        for rel, text in self.texts.items():
            self._write(rel, self._fill(text, html))
        for rel, source in self.assets.items():
            os.makedirs(os.path.dirname(os.path.join(self.out_dir, rel)), exist_ok=True)
            shutil.copy2(source, os.path.join(self.out_dir, rel))

        css = ""
        for path in (BASE_CSS, SLIDES_CSS):
            with open(path, "r", encoding="utf-8") as f:
                css += f.read() + "\n"
        self._write("libromorph.css", css)
        style = '@import "./libromorph.css";\n'
        own_style = os.path.join(self.root, "style.css")
        if os.path.isfile(own_style):
            with open(own_style, "r", encoding="utf-8") as f:
                style += f.read()
        self._write("style.css", style)
        self._write("package.json", self._package_json())
        script = self.config.narration_scripts.get(self.source)
        if script:
            aliases = [m.group(2) for text in self.texts.values() for m in ROUTE_ALIAS.finditer(text)]
            add_narration(script, self.out_dir, self.book_dir, self.config.narration, aliases)
        return self.out_dir


def build_decks(config, output_dir: str, svg_block_types: List[tuple]) -> List[str]:
    """Builds every deck listed under `slides:`; returns the project folders."""
    projects = []
    for source in config.slides:
        name = os.path.splitext(os.path.basename(source))[0]
        print(f"[LibroMorph] Preparing Slidev deck: {name}...")
        projects.append(Deck(source, config.book_dir, os.path.join(output_dir, "slides", name),
                             svg_block_types, config).build())
    return projects
