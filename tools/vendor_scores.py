"""Rebuilds the bundled copies of musojianpu and abctabjs from their source checkouts.

    uv run --no-project --with fonttools --with brotli python tools/vendor_scores.py \
        ../musojianpu ../abctabjs

Both checkouts need `npm install` first (their Vite brings the Rolldown bundler used
here). Nothing is written to them. This script writes:

  js/vendor/musojianpu.js, js/vendor/abctabjs.js
      Classic scripts (globals MusoJianpu and AbcTab), as ES modules don't load
      from file:// and books must open without a web server.
  js/vendor/jianzipu-font.js
      The JianZiPu font for guqin 减字, as base64 for the same reason.
  js/vendor/*.LICENSES.txt
  libromorph/assets/abctab-outlines.json.gz
      Glyph outlines for the EPUB builder: abctabjs draws music signs as text in
      fonts that an SVG used as an image cannot load.
"""

import base64
import gzip
import io
import json
import os
import re
import subprocess
import sys
import tempfile

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont

PACKAGE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "libromorph")
VENDOR = os.path.join(PACKAGE, "templates", "html", "book_assets", "js", "vendor")
OUTLINES = os.path.join(PACKAGE, "assets", "abctab-outlines.json.gz")

BUNDLE_JS = """
import { createRequire } from 'node:module';
import { pathToFileURL } from 'node:url';
const [, , repo, input, name, file] = process.argv;
const require = createRequire(repo + '/package.json');
const { rolldown } = await import(pathToFileURL(require.resolve('rolldown')));
const bundle = await rolldown({ input, cwd: repo });
await bundle.write({ file, format: 'iife', name, minify: true });
"""


def read(*path):
    with open(os.path.join(*path), encoding="utf-8") as f:
        return f.read()


def write(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    print(f"{os.path.relpath(path)}: {os.path.getsize(path) // 1024} KB")


def bundle(repo, name, exports):
    package = json.loads(read(repo, "package.json"))
    commit = subprocess.run(["git", "-C", repo, "rev-parse", "--short", "HEAD"],
                            check=True, capture_output=True, text=True).stdout.strip()
    with tempfile.TemporaryDirectory() as tmp:
        script, entry, out = (os.path.join(tmp, n) for n in ("bundle.mjs", "entry.ts", "out.js"))
        with open(script, "w", encoding="utf-8") as f:
            f.write(BUNDLE_JS)
        with open(entry, "w", encoding="utf-8") as f:
            f.writelines(f"export {what} from {json.dumps(os.path.join(repo, 'src', src))};\n"
                         for what, src in exports)
        subprocess.run(["node", script, repo, entry, name, out], check=True)
        code = read(out)
    file = package["name"]
    write(os.path.join(VENDOR, f"{file}.js"),
          f"/*! {file} {package['version']} ({commit}), MIT. See {file}.LICENSES.txt */\n{code}")
    return code


def licenses(file, texts):
    write(os.path.join(VENDOR, file),
          "\n\n".join(f"{title}\n{'=' * len(title)}\n\n{text.strip()}\n" for title, text in texts))


def outlines(font, keep=lambda char: True):
    """SVG path data of each character, in font units with y upwards."""
    glyphs, out = font.getGlyphSet(), {}
    for code, glyph in sorted(font.getBestCmap().items()):
        if keep(chr(code)):
            pen = SVGPathPen(glyphs, ntos=lambda v: str(round(v)))
            glyphs[glyph].draw(pen)
            out[chr(code)] = pen.getCommands()
    assert font["head"].unitsPerEm == 1000
    return out


def main(jianpu, abctab):
    jianpu, abctab = os.path.abspath(jianpu), os.path.abspath(abctab)
    vexflow = os.path.join(abctab, "node_modules", "vexflow")

    bundle(jianpu, "MusoJianpu", [("*", "index.ts"), ("{ Player }", "player.ts")])
    with open(os.path.join(jianpu, "fonts", "JianZiPu.ttf"), "rb") as f:
        font = base64.b64encode(f.read()).decode("ascii")
    write(os.path.join(VENDOR, "jianzipu-font.js"),
          "/*! JianZiPu font, SIL Open Font License 1.1. See musojianpu.LICENSES.txt */\n"
          f'window.LibroMorphJianZiPu = "{font}";\n')
    licenses("musojianpu.LICENSES.txt", [
        ("musojianpu", read(jianpu, "LICENSE")),
        ("JianZiPu font", read(jianpu, "fonts", "JianZiPu-OFL.txt")),
    ])

    code = bundle(abctab, "AbcTab", [("*", "index.ts")])
    notices = os.path.join(vexflow, "licenses")
    licenses("abctabjs.LICENSES.txt", [
        ("abctabjs", read(abctab, "LICENSE")),
        ("VexFlow", read(vexflow, "LICENSE")),
        *((name, read(notices, name)) for name in sorted(os.listdir(notices))),
    ])

    def vexflow_font(name):
        data = re.search(r"base64,([A-Za-z0-9+/=]+)",
                         read(vexflow, "build", "esm", "src", "fonts", f"{name}.js")).group(1)
        return TTFont(io.BytesIO(base64.b64decode(data)))

    # Of the music font, only signs that the bundle names (it has many alternates)
    named = set(re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), code))
    table = {
        "music": outlines(vexflow_font("bravura"), lambda char: char in named),
        "text": outlines(vexflow_font("academico")),
        "bold": outlines(vexflow_font("academicobold")),
    }
    data = json.dumps(table, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    with open(OUTLINES, "wb") as f:
        f.write(gzip.compress(data, 9, mtime=0))
    print(f"{os.path.relpath(OUTLINES)}: {os.path.getsize(OUTLINES) // 1024} KB")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
