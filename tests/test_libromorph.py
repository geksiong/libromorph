"""
tests/test_libromorph.py: Test suite covering filters, indexer, cover generator, and full builder.
"""

import json
import os
import re
import shutil
import tempfile
import subprocess
import wave
import zipfile
import pytest
from libromorph.config import BookConfig
from libromorph.builder import BookBuilder, BuildError
from libromorph.indexer import BookIndexer, slugify
from libromorph.cover import generate_cover_image
from libromorph import abc_render, abc_audio, mermaid_render, fretboard_render, narration, score_render, video
from libromorph.render_utils import RenderError, check_playwright, content_hash


ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEMO_DIR = os.path.join(ROOT_DIR, "demo-book")
FILTER_PATH = os.path.join(ROOT_DIR, "libromorph", "filters", "libro_filter.lua")


def test_slugify():
    assert slugify("Quantum Mechanics") == "quantum-mechanics"
    assert slugify("Schrödinger, Erwin") == "schrodinger-erwin"
    assert slugify("夏目漱石") == "夏目漱石"


def test_ruby_filter():
    md_input = "Here is {漢字|かんじ} and [東京]{.ruby ruby=\"とうきょう\"}."
    cmd = ["pandoc", "-f", "markdown", "-t", "html", f"--lua-filter={FILTER_PATH}"]
    res = subprocess.run(cmd, input=md_input, capture_output=True, text=True)
    assert res.returncode == 0
    assert "<ruby>漢字<rp>(</rp><rt>かんじ</rt><rp>)</rp></ruby>" in res.stdout
    assert "<ruby>東京<rp>(</rp><rt>とうきょう</rt><rp>)</rp></ruby>" in res.stdout


def test_tcy_filter():
    md_input = "Number {tcy:42} and [2026]{.tcy}."
    cmd = ["pandoc", "-f", "markdown", "-t", "html", f"--lua-filter={FILTER_PATH}"]
    res = subprocess.run(cmd, input=md_input, capture_output=True, text=True)
    assert res.returncode == 0
    assert '<span class="tcy">42</span>' in res.stdout
    assert '<span class="tcy">2026</span>' in res.stdout


def test_quiz_filter_html():
    md_input = """
::: quiz
**Question:** What is $E$?

- [ ] $mc$
- [x] $mc^2$
- [ ] $mc^3$

*Explanation:* Mass-energy equivalence.
:::
"""
    cmd = ["pandoc", "-f", "markdown", "-t", "html", f"--lua-filter={FILTER_PATH}"]
    res = subprocess.run(cmd, input=md_input, capture_output=True, text=True)
    assert res.returncode == 0
    assert 'class="quiz-card interactive-quiz"' in res.stdout
    assert 'data-correct="false"' in res.stdout
    assert 'data-correct="true"' in res.stdout
    assert "Mass-energy equivalence" in res.stdout


def test_quiz_filter_epub():
    md_input = """
::: quiz
**Question:** What is $E$?

- [ ] $mc$
- [x] $mc^2$

*Explanation:* Einstein's equation.
:::
"""
    with tempfile.NamedTemporaryFile(suffix=".epub", delete=False) as tmp_epub:
        tmp_path = tmp_epub.name

    try:
        cmd = ["pandoc", "-f", "markdown", "-t", "epub3", f"--lua-filter={FILTER_PATH}", "-o", tmp_path]
        res = subprocess.run(cmd, input=md_input, capture_output=True, text=True)
        assert res.returncode == 0
        import zipfile
        with zipfile.ZipFile(tmp_path, "r") as z:
            ch1_content = z.read("EPUB/text/ch001.xhtml").decode("utf-8")
            assert "is-correct-option" in ch1_content
            assert "quiz-reveal" in ch1_content
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


PLAIN_QUIZ_INPUT = """
::: quiz
**Question:** Which is a capital city?

- [ ] Plain words here
- [x] Correct plain *answer*
- [ ] $x$ math first
:::
"""


@pytest.mark.parametrize("fmt", ["html", "epub3"])
def test_quiz_options_keep_leading_plain_text(fmt):
    if fmt == "html":
        res = _run_filter(PLAIN_QUIZ_INPUT)
        assert res.returncode == 0
        content = res.stdout
    else:
        with tempfile.TemporaryDirectory() as tmp:
            epub_path = os.path.join(tmp, "q.epub")
            cmd = ["pandoc", "-f", "markdown", "-t", "epub3", f"--lua-filter={FILTER_PATH}", "-o", epub_path]
            res = subprocess.run(cmd, input=PLAIN_QUIZ_INPUT, capture_output=True, text=True)
            assert res.returncode == 0
            with zipfile.ZipFile(epub_path) as z:
                content = z.read("EPUB/text/ch001.xhtml").decode("utf-8")
    content = re.sub(r"\s+", " ", content)  # Pandoc wraps long lines
    assert "Plain words here" in content
    assert "Correct plain <em>answer</em>" in content
    assert "math first" in content
    for marker in ("☐", "☒", "[ ]", "[x]"):
        assert marker not in content


ABC_INPUT = """
```abc
X:1
T:Twinkle "Little" Star
M:4/4
L:1/4
K:C
C C G G | A A G2 |
```
"""


def test_abc_filter_html():
    cmd = ["pandoc", "-f", "markdown", "-t", "html", f"--lua-filter={FILTER_PATH}"]
    res = subprocess.run(cmd, input=ABC_INPUT, capture_output=True, text=True)
    assert res.returncode == 0
    assert '<div class="abc-score" id="abc-score-1" data-title="Twinkle &quot;Little&quot; Star">' in res.stdout
    assert '<script type="text/vnd.abc">' in res.stdout
    assert "C C G G | A A G2 |" in res.stdout
    assert 'class="abc-source-toggle"' in res.stdout


def test_abc_filter_epub():
    with tempfile.NamedTemporaryFile(suffix=".epub", delete=False) as tmp_epub:
        tmp_path = tmp_epub.name

    try:
        cmd = ["pandoc", "-f", "markdown", "-t", "epub3", f"--lua-filter={FILTER_PATH}", "-o", tmp_path]
        res = subprocess.run(cmd, input=ABC_INPUT, capture_output=True, text=True)
        assert res.returncode == 0
        import zipfile
        with zipfile.ZipFile(tmp_path, "r") as z:
            ch1_content = z.read("EPUB/text/ch001.xhtml").decode("utf-8")
            assert "abc-score-epub" in ch1_content
            assert "<script" not in ch1_content
            assert "C C G G | A A G2 |" in ch1_content
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


def test_abc_filter_epub_uses_rendered_svg():
    abc_text = abc_render.extract_abc_blocks(ABC_INPUT)[0]
    with tempfile.TemporaryDirectory() as tmpdir:
        svg_dir = os.path.join(tmpdir, "abc-svg")
        os.makedirs(svg_dir)
        svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect width="10" height="10"/></svg>'
        with open(os.path.join(svg_dir, f"{abc_render.abc_hash(abc_text)}-1.svg"), "w") as f:
            f.write(svg)

        epub_path = os.path.join(tmpdir, "out.epub")
        cmd = ["pandoc", "-f", "markdown", "-t", "epub3", f"--lua-filter={FILTER_PATH}", "-o", epub_path]
        env = dict(os.environ, LIBROMORPH_ABC_SVG_DIR=svg_dir)
        res = subprocess.run(cmd, input=ABC_INPUT, capture_output=True, text=True, env=env)
        assert res.returncode == 0
        import zipfile
        with zipfile.ZipFile(epub_path, "r") as z:
            ch1_content = z.read("EPUB/text/ch001.xhtml").decode("utf-8")
            assert 'class="abc-svg"' in ch1_content
            assert "abc-source" not in ch1_content
            assert any(name.endswith(".svg") for name in z.namelist())


def test_abc_filter_html_player_placeholder():
    cmd = ["pandoc", "-f", "markdown", "-t", "html", f"--lua-filter={FILTER_PATH}"]
    res = subprocess.run(cmd, input=ABC_INPUT, capture_output=True, text=True)
    assert '<div class="abc-audio"' in res.stdout

    env = dict(os.environ, LIBROMORPH_ABC_PLAYER="0")
    res = subprocess.run(cmd, input=ABC_INPUT, capture_output=True, text=True, env=env)
    assert res.returncode == 0
    assert "abc-audio" not in res.stdout


def test_abc_filter_epub_audio_links():
    abc_text = abc_render.extract_abc_blocks(ABC_INPUT)[0]
    with tempfile.TemporaryDirectory() as tmpdir:
        manifest = os.path.join(tmpdir, "abc-audio.tsv")
        audio = {abc_render.abc_hash(abc_text): [abc_audio.TuneAudio(
            label="", files=[("midi", "audio/midi/twinkle.mid"), ("mp3", "audio/mp3/twinkle.mp3")])]}
        abc_audio.write_manifest(manifest, audio, base_url="https://example.com/book/")

        epub_path = os.path.join(tmpdir, "out.epub")
        cmd = ["pandoc", "-f", "markdown", "-t", "epub3", f"--lua-filter={FILTER_PATH}", "-o", epub_path]
        env = dict(os.environ, LIBROMORPH_ABC_AUDIO_MANIFEST=manifest)
        res = subprocess.run(cmd, input=ABC_INPUT, capture_output=True, text=True, env=env)
        assert res.returncode == 0
        with zipfile.ZipFile(epub_path, "r") as z:
            ch1_content = z.read("EPUB/text/ch001.xhtml").decode("utf-8")
        # Links sit inside the score block, after the notation
        assert ch1_content.index("C C G G") < ch1_content.index('class="abc-audio-links"')
        assert 'href="https://example.com/book/audio/midi/twinkle.mid">MIDI</a>' in ch1_content
        assert 'href="https://example.com/book/audio/mp3/twinkle.mp3">MP3</a>' in ch1_content


LISTEN_INPUT = ABC_INPUT.replace("```abc", "```{.abc .listen}")


def test_abc_listen_html_hides_notation_and_source():
    cmd = ["pandoc", "-f", "markdown", "-t", "html", f"--lua-filter={FILTER_PATH}"]
    res = subprocess.run(cmd, input=LISTEN_INPUT, capture_output=True, text=True)
    assert res.returncode == 0
    assert 'class="abc-score abc-listen"' in res.stdout
    assert '<div class="abc-listen-notation" aria-hidden="true"><div class="abc-render"></div></div>' in res.stdout
    assert '<script type="text/vnd.abc">' in res.stdout          # the player still needs the tune
    assert '<div class="abc-audio"' in res.stdout
    assert "abc-source-toggle" not in res.stdout
    assert '<pre class="abc-source">' not in res.stdout


def test_abc_listen_epub_shows_only_audio_links():
    abc_text = abc_render.extract_abc_blocks(LISTEN_INPUT)[0]
    with tempfile.TemporaryDirectory() as tmpdir:
        svg_dir = os.path.join(tmpdir, "abc-svg")
        os.makedirs(svg_dir)
        with open(os.path.join(svg_dir, f"{abc_render.abc_hash(abc_text)}-1.svg"), "w") as f:
            f.write('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"/>')
        manifest = os.path.join(tmpdir, "abc-audio.tsv")
        abc_audio.write_manifest(manifest, {abc_render.abc_hash(abc_text): [abc_audio.TuneAudio(
            label="", files=[("mp3", "audio/mp3/item.mp3")])]}, base_url="")
        epub_path = os.path.join(tmpdir, "out.epub")
        cmd = ["pandoc", "-f", "markdown", "-t", "epub3", f"--lua-filter={FILTER_PATH}", "-o", epub_path]
        env = dict(os.environ, LIBROMORPH_ABC_SVG_DIR=svg_dir, LIBROMORPH_ABC_AUDIO_MANIFEST=manifest)
        res = subprocess.run(cmd, input=LISTEN_INPUT, capture_output=True, text=True, env=env)
        assert res.returncode == 0
        with zipfile.ZipFile(epub_path) as z:
            ch1 = z.read("EPUB/text/ch001.xhtml").decode("utf-8")
        assert "abc-listen" in ch1
        assert 'href="audio/mp3/item.mp3">MP3</a>' in ch1
        assert "abc-svg" not in ch1 and "C C G G" not in ch1


def _midi(track_events, division=480):
    """A one-track MIDI file from (delta, bytes) pairs."""
    body = b"".join(abc_audio._write_varlen(d) + ev for d, ev in track_events) + b"\x00\xff\x2f\x00"
    head = b"MThd" + (6).to_bytes(4, "big") + (1).to_bytes(2, "big") + (1).to_bytes(2, "big") + division.to_bytes(2, "big")
    return head + b"MTrk" + len(body).to_bytes(4, "big") + body


def _onsets(midi):
    events = abc_audio._track_events(midi, 22, len(midi))
    return [(t, ev[1]) for t, ev in events if ev[0] & 0xF0 == 0x90 and ev[2] > 0]


def test_swing_midi_moves_offbeat_eighths_only():
    on = lambda n, ch=0: bytes([0x90 | ch, n, 80])
    off = lambda n, ch=0: bytes([0x80 | ch, n, 0])
    eighths = _midi([(0, on(60)), (240, off(60)), (0, on(62)), (240, off(62))])
    swung = abc_audio.swing_midi(eighths, 66)
    assert _onsets(swung) == [(0, 60), (240 + round(240 * 0.32), 62)]
    # the first note now lasts until the swung one starts
    offs = [t for t, ev in abc_audio._track_events(swung, 22, len(swung)) if ev[0] & 0xF0 == 0x80]
    assert offs[0] == 240 + round(240 * 0.32)
    # an eighth beside sixteenths, and the drum channel, stay put
    sixteenths = _midi([(0, on(60)), (120, off(60)), (0, on(61)), (120, off(61)), (0, on(62)), (240, off(62))])
    assert _onsets(abc_audio.swing_midi(sixteenths, 66)) == _onsets(sixteenths)
    drums = _midi([(0, on(76, 9)), (240, off(76, 9)), (0, on(77, 9)), (240, off(77, 9))])
    assert abc_audio.swing_midi(drums, 66) == drums
    assert abc_audio.swing_midi(eighths, 50) == eighths


def test_score_swing_override_and_meter():
    assert abc_audio.score_swing("X:1\nM:4/4\nK:C\nC|", 66) == 66
    assert abc_audio.score_swing("X:1\nM:4/4\n%%MIDI swing 50\nK:C\nC|", 66) == 50
    assert abc_audio.score_swing("X:1\nM:6/8\nK:C\nC|", 66) == 0
    assert abc_audio.score_swing("X:1\nM:C\nK:C\nC|", 80) == 75


def test_abc_filter_html_swing_attribute():
    cmd = ["pandoc", "-f", "markdown", "-t", "html", f"--lua-filter={FILTER_PATH}"]
    env = dict(os.environ, LIBROMORPH_ABC_SWING="66")
    res = subprocess.run(cmd, input=ABC_INPUT, capture_output=True, text=True, env=env)
    assert 'data-swing="66"' in res.stdout
    straight = ABC_INPUT.replace("K:C", "%%MIDI swing 50\nK:C")
    res = subprocess.run(cmd, input=straight, capture_output=True, text=True, env=env)
    assert "data-swing" not in res.stdout


def test_score_pdf_merges_voices_into_onset_chords():
    from libromorph import score_pdf
    abc = """X:1
T:Two voices
M:2/4
L:1/8
%%score (M B)
V:M clef=treble-8
V:B clef=treble-8
K:C clef=treble-8
[V:M] "C6" e2 g a | "G7" B4- | B2 z2 |]
[V:B] C2 G,2 | G,4 | z4 |]
"""
    merged = score_pdf.merge_voices(abc)
    body = merged.split("K:C clef=treble-8\n")[1]
    # melody and bass start together on 1, the melody alone on 2 and 2&
    assert body.startswith('"C6"[Ce]4 [G,g]2 a2 | "G7"[G,B]8- | B4 z4 |]')
    assert "V:" not in merged and "L:1/16" in merged


def test_score_pdf_skips_listening_items_and_play_alongs(tmp_path):
    from libromorph import score_pdf
    from libromorph.config import BookConfig
    (tmp_path / "01-one.md").write_text("# One\n\n```abc\nX:1\nT:Study\nK:C\nC|\n```\n\n"
                                       "```{.abc .listen}\nX:2\nT:Item\nK:C\nC|\n```\n\n"
                                       "```abc\nX:3\nT:Play-along: loop\nK:C\nC|\n```\n")
    scores = score_pdf.book_scores(BookConfig.load(str(tmp_path)))
    assert [score_pdf._field(abc, "T") for _, abc in scores] == ["Study"]


def test_abc_audio_parse_formats_and_titles():
    assert abc_audio.parse_formats(None) == []
    assert abc_audio.parse_formats("none") == []
    assert abc_audio.parse_formats("midi, MP3,m4a") == ["midi", "mp3", "aac"]
    assert abc_audio.parse_formats(["mp3", "mp3"]) == ["mp3"]
    with pytest.raises(ValueError, match="ogg"):
        abc_audio.parse_formats("ogg")
    assert abc_audio.tune_titles("X:1\nT:One\nT:Sub\nK:C\nC|\n\nX:2\nK:G\nG|\n") == ["One", ""]
    assert abc_audio.tune_titles("K:C\nC|") == [""]


def test_abc_audio_plan_resolution(monkeypatch):
    assert abc_audio.resolve_plan([]) is None
    monkeypatch.setattr(abc_audio, "check_midi_renderer", lambda name: "missing")
    assert abc_audio.resolve_plan(["midi", "mp3"]) is None
    with pytest.raises(abc_audio.AbcAudioError, match="abcmidi"):
        abc_audio.resolve_plan(["midi"], midi_renderer="abc2midi")

    monkeypatch.setattr(abc_audio, "check_midi_renderer", lambda name: None)
    monkeypatch.setattr(abc_audio, "check_synth", lambda name, *a: "missing")
    # No synth under 'auto': keep MIDI, drop the audio formats
    plan = abc_audio.resolve_plan(["midi", "mp3"])
    assert plan.formats == ["midi"] and plan.synth is None
    assert abc_audio.resolve_plan(["aac"]) is None
    with pytest.raises(abc_audio.AbcAudioError, match="MuseScore"):
        abc_audio.resolve_plan(["mp3"], synth="musescore")

    monkeypatch.setattr(abc_audio, "check_synth", lambda name, *a: None if name == "timidity" else "missing")
    plan = abc_audio.resolve_plan(["mp3", "aac"])
    assert plan.synth == "timidity" and plan.midi_renderer == "abc2midi"


def test_abc_audio_command_synth_requires_program(monkeypatch):
    monkeypatch.setattr(abc_audio.shutil, "which", lambda name: None)
    assert "not set" in abc_audio.check_synth("command", ["mp3"])
    assert "not found" in abc_audio.check_synth("command", ["mp3"], command="nosuchsynth {input} {output}")
    monkeypatch.setattr(abc_audio, "find_musescore", lambda: "/opt/mscore")
    assert abc_audio.check_synth("musescore", ["mp3"]) is None
    assert "ffmpeg" in abc_audio.check_synth("musescore", ["aac"])


def test_render_abc_audio_writes_files(monkeypatch):
    texts = ["X:1\nT:Same Name\nK:C\nC|", "X:1\nT:Same Name\nK:G\nG|",
             "X:1\nT:First\nK:C\nC|\nX:2\nT:Second\nK:C\nE|"]
    monkeypatch.setitem(abc_audio._MIDI_FUNCS, "abc2midi",
                        lambda ts: [[b"MThd" + t.encode()[:4]] * len(abc_audio.tune_titles(t)) for t in ts])
    plan = abc_audio.AudioPlan(formats=["midi", "mp3"], midi_renderer="abc2midi", synth="command",
                               command=f"{shutil.which('cp')} {{input}} {{output}}")
    with tempfile.TemporaryDirectory() as out_dir:
        stale = os.path.join(out_dir, "audio", "mp3", "old.mp3")
        os.makedirs(os.path.dirname(stale))
        open(stale, "w").close()

        audio = abc_audio.render_abc_audio(plan, texts + texts[:1], out_dir)
        assert len(audio) == 3
        assert not os.path.exists(stale)
        assert sorted(os.listdir(os.path.join(out_dir, "audio", "midi"))) == [
            "first-1.mid", "first-2.mid", "same-name-2.mid", "same-name.mid"]
        assert sorted(os.listdir(os.path.join(out_dir, "audio", "mp3"))) == [
            "first-1.mp3", "first-2.mp3", "same-name-2.mp3", "same-name.mp3"]

        multi = audio[abc_render.abc_hash(texts[2])]
        assert [t.label for t in multi] == ["First", "Second"]
        assert multi[1].files == [("midi", "audio/midi/first-2.mid"), ("mp3", "audio/mp3/first-2.mp3")]
        assert audio[abc_render.abc_hash(texts[0])][0].label == ""


def test_config_abc_audio_settings():
    with tempfile.TemporaryDirectory() as book_dir:
        with open(os.path.join(book_dir, "book.yaml"), "w", encoding="utf-8") as f:
            f.write("abc_audio:\n  formats: [midi, aac]\n  synth: fluidsynth\n"
                    "  soundfont: sf/gm.sf2\n  base_url: https://example.com/\nabc_player: false\n")
        config = BookConfig.load(book_dir)
        assert config.abc_audio_formats == ["midi", "aac"]
        assert config.abc_synth == "fluidsynth"
        assert config.abc_soundfont == os.path.join(book_dir, "sf", "gm.sf2")
        assert config.abc_audio_base_url == "https://example.com/"
        assert config.abc_player is False

        config = BookConfig.load(book_dir, overrides={"abc_audio_formats": "none", "abc_synth": "musescore"})
        assert config.abc_audio_formats == [] and config.abc_synth == "musescore"

        with open(os.path.join(book_dir, "book.yaml"), "w", encoding="utf-8") as f:
            f.write("abc_audio: mp3\n")
        config = BookConfig.load(book_dir)
        assert config.abc_audio_formats == ["mp3"] and config.abc_player is True


def test_abc_renderer_resolution(monkeypatch):
    assert abc_render.resolve_renderer("none") is None
    with pytest.raises(abc_render.AbcRenderError, match="Unknown abc_renderer"):
        abc_render.resolve_renderer("lilypond")

    # Simulate missing tools: explicit choice errors, auto falls back to text
    monkeypatch.setattr(abc_render.shutil, "which", lambda name: None)
    monkeypatch.setattr(abc_render, "check_renderer",
                        lambda name: None if name == "abc2svg" else "missing")
    assert abc_render.resolve_renderer("auto") == "abc2svg"
    with pytest.raises(abc_render.AbcRenderError, match="abcm2ps"):
        abc_render.resolve_renderer("abcm2ps")
    monkeypatch.setattr(abc_render, "check_renderer", lambda name: "missing")
    assert abc_render.resolve_renderer("auto") is None


def test_abcm2ps_check_requires_binary(monkeypatch):
    monkeypatch.setattr(abc_render.shutil, "which", lambda name: None)
    assert "not found" in abc_render.check_renderer("abcm2ps")
    assert "not found" in abc_render.check_renderer("abc2svg")


MERMAID_INPUT = """
```{.mermaid alt="A to B"}
flowchart LR
    A --> B
```
"""


def test_mermaid_filter_html():
    cmd = ["pandoc", "-f", "markdown", "-t", "html", f"--lua-filter={FILTER_PATH}"]
    res = subprocess.run(cmd, input=MERMAID_INPUT, capture_output=True, text=True)
    assert res.returncode == 0
    assert '<div class="mermaid-diagram" id="mermaid-diagram-1" role="img" aria-label="A to B">' in res.stdout
    assert '<script type="text/x-mermaid">flowchart LR\n    A --> B</script>' in res.stdout


def _mermaid_epub_chapter(env=None):
    with tempfile.TemporaryDirectory() as tmpdir:
        epub_path = os.path.join(tmpdir, "out.epub")
        cmd = ["pandoc", "-f", "markdown", "-t", "epub3", f"--lua-filter={FILTER_PATH}", "-o", epub_path]
        res = subprocess.run(cmd, input=MERMAID_INPUT, capture_output=True, text=True,
                             env=dict(os.environ, **(env or {})))
        assert res.returncode == 0
        import zipfile
        with zipfile.ZipFile(epub_path, "r") as z:
            return z.read("EPUB/text/ch001.xhtml").decode("utf-8"), z.namelist()


def test_mermaid_filter_epub_fallback():
    content, _ = _mermaid_epub_chapter()
    assert "mermaid-diagram-epub" in content
    assert '<pre class="mermaid-source">' in content
    assert "<script" not in content


def test_mermaid_filter_epub_uses_rendered_svg():
    text = mermaid_render.extract_mermaid_blocks(MERMAID_INPUT)[0]
    with tempfile.TemporaryDirectory() as svg_dir:
        with open(os.path.join(svg_dir, f"{abc_render.abc_hash(text)}-1.svg"), "w") as f:
            f.write('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect width="10" height="10"/></svg>')
        content, names = _mermaid_epub_chapter({"LIBROMORPH_MERMAID_SVG_DIR": svg_dir})
    assert 'class="mermaid-svg"' in content
    assert 'alt="A to B"' in content
    assert "mermaid-source" not in content
    assert any(name.endswith(".svg") for name in names)


def test_mermaid_renderer_resolution(monkeypatch):
    assert mermaid_render.resolve_renderer("none") is None
    with pytest.raises(mermaid_render.MermaidRenderError, match="Unknown mermaid_renderer"):
        mermaid_render.resolve_renderer("graphviz")

    monkeypatch.setattr(mermaid_render.shutil, "which", lambda name: None)
    assert "not found" in mermaid_render.check_renderer("mmdc")
    monkeypatch.setattr(mermaid_render, "check_renderer",
                        lambda name: None if name == "mmdc" else "missing")
    assert mermaid_render.resolve_renderer("auto") == "mmdc"
    with pytest.raises(mermaid_render.MermaidRenderError, match="libromorph\[diagrams\]"):
        mermaid_render.resolve_renderer("mermaid-js")


def test_normalize_svg_sizes_percentage_width():
    from libromorph.render_utils import normalize_svg
    svg = normalize_svg('<svg width="100%" viewBox="0 0 320 120" xmlns="http://www.w3.org/2000/svg"></svg>')
    assert 'width="320"' in svg and 'height="120"' in svg and "100%" not in svg


CHORD_INPUT = """
```chord
F:  133211  fingers=134211
Am  2000
D   x,x,0,14,15,14 base=13
```
"""


def _run_filter(md, fmt="html"):
    cmd = ["pandoc", "-f", "markdown", "-t", fmt, f"--lua-filter={FILTER_PATH}"]
    return subprocess.run(cmd, input=md, capture_output=True, text=True)


RHYTHM_GRID_INPUT = """
```rhythm-grid
Count:    7   8   9  10  11  12 | 1   2   3
Guitar:   .   F   .   E   .   . | E   -   x
Meaning:             arrive       next cycle
```

```rhythm-grid
Subdivision:     1 2 3 4 5 6
Two groups:      X . . X . .    (3 + 3)
```
"""


def test_rhythm_grid_table_html():
    res = _run_filter(RHYTHM_GRID_INPUT)
    assert res.returncode == 0, res.stderr
    out = res.stdout
    assert out.count('<table class="rg-table">') == 2
    # Columns come from the header; "|" starts a group at count 1
    assert '<th class="rg-count rg-group-start" scope="col">1</th>' in out
    # Chord names stay text, "-" is held, "x" is a light mark
    assert '>F</td>' in out and 'rg-hold' in out and 'rg-light' in out
    # Multi-word phrases span columns; text past the grid becomes a note
    assert 'colspan="3"' in out and 'next cycle' in out
    assert '<td class="rg-note">(3 + 3)</td>' in out
    # Generated description names positions, including held cells
    assert 'Guitar: light on 3; held on 2; F on 8; E on 10, 1' in out
    assert 'Two groups: strong on 1, 4' in out


def test_rhythm_grid_subdivision_names():
    md = "```rhythm-grid\nCount:  3 & 4 &\nB:      . x X .\n```\n"
    res = _run_filter(md)
    assert res.returncode == 0
    assert "B: strong on 4; light on 3&amp;" in res.stdout


def test_rhythm_grid_dot_never_merges_with_content():
    # "A" and "." both fall nearest count 1 when a row is typed one column left
    md = "```rhythm-grid\nLocal count:  1 2 3 4 5 6\nCell A:      A . . Bb . Bb\n```\n"
    res = _run_filter(md)
    assert res.returncode == 0
    assert "Cell A: A on 1; Bb on 4, 6" in res.stdout
    assert ">A .<" not in res.stdout


def test_rhythm_grid_circle_html_and_epub():
    md = ('```{.rhythm-grid .circle title="Cycle"}\n'
          'Count:    1  2  3 | 4  5  6 | 7  8 | 9 10 |11 12\n'
          'Landmark: .  .  X | .  .  X | .  X | .  X | .  X\n```\n')
    res = _run_filter(md)
    assert res.returncode == 0
    assert '<svg' in res.stdout and 'class="rg-circle-svg"' in res.stdout
    assert 'Landmark: strong on 3, 6, 8, 10, 12' in res.stdout
    with tempfile.TemporaryDirectory() as tmp:
        epub_path = os.path.join(tmp, "g.epub")
        cmd = ["pandoc", "-f", "markdown", "-t", "epub3", f"--lua-filter={FILTER_PATH}", "-o", epub_path]
        res = subprocess.run(cmd, input=md, capture_output=True, text=True)
        assert res.returncode == 0, res.stderr
        with zipfile.ZipFile(epub_path) as z:
            assert any(n.endswith(".svg") for n in z.namelist())
            assert 'rg-circle-img' in z.read("EPUB/text/ch001.xhtml").decode("utf-8")


def test_rhythm_grid_error_shows_source():
    res = _run_filter("```rhythm-grid\nCount: 1 2 3\nno label here\n```\n")
    assert res.returncode == 0
    assert "rhythm-grid-error" in res.stdout and "no label here" in res.stdout
    assert "rhythm grid" in res.stderr


def test_chord_filter_html():
    res = _run_filter(CHORD_INPUT)
    assert res.returncode == 0
    out = res.stdout
    assert '<div class="chord-diagrams" id="chord-diagrams-1">' in out
    assert out.count('<div class="chord-diagram">') == 3
    assert 'aria-label="F chord: 1 3 3 2 1 1"' in out
    assert 'aria-label="Am chord: 2 0 0 0"' in out
    # F: barre for finger 1 across all six strings, nut drawn (base fret 1)
    assert 'rx="6.5"' in out
    assert ">1</text>" in out and ">4</text>" in out
    # D: explicit base fret is labelled
    assert ">13fr</text>" in out
    assert 'stroke="currentColor"' in out


def test_chord_filter_error_shows_source():
    res = _run_filter("```chords\nG 3200z3\n```\n")
    assert res.returncode == 0
    assert "chord-diagrams-error" in res.stdout
    assert "invalid fret" in res.stdout
    assert "G 3200z3" in res.stdout
    assert "invalid fret" in res.stderr

    res = _run_filter("```chord\nC x32010 fingers=x3201\n```\n")
    assert "fingers has 5 entries but there are 6 strings" in res.stdout


def test_chord_filter_epub():
    with tempfile.TemporaryDirectory() as tmpdir:
        epub_path = os.path.join(tmpdir, "out.epub")
        cmd = ["pandoc", "-f", "markdown", "-t", "epub3", f"--lua-filter={FILTER_PATH}", "-o", epub_path]
        res = subprocess.run(cmd, input=CHORD_INPUT, capture_output=True, text=True)
        assert res.returncode == 0
        import zipfile
        with zipfile.ZipFile(epub_path, "r") as z:
            content = z.read("EPUB/text/ch001.xhtml").decode("utf-8")
            svgs = [z.read(n).decode("utf-8") for n in z.namelist() if n.endswith(".svg")]
    assert "chord-diagrams-epub" in content
    assert content.count('class="chord-svg"') == 3
    assert 'alt="Am chord: 2 0 0 0"' in content
    assert len(svgs) == 3
    assert all("currentColor" not in svg and 'xmlns="http://www.w3.org/2000/svg"' in svg for svg in svgs)


FRETBOARD_INPUT = '''
```{.fretboard alt="A minor pentatonic"}
{"title":"A minor pentatonic","fretCount":8,"scale":{"root":"A","type":"minor pentatonic"}}
```
```{.fretdrom alt="Riff tab"}
{name:"Riff",tab:[{name:"e",wave:"03.."},{name:"B",wave:"...."}]}
```
'''


def test_fret_diagram_filter_html():
    res = _run_filter(FRETBOARD_INPUT)
    assert res.returncode == 0
    assert 'class="lm-fret-diagram lm-fretboard"' in res.stdout
    assert 'class="lm-fret-diagram lm-fretdrom"' in res.stdout
    assert '<script type="application/json">' in res.stdout
    assert '<script type="fretdrom">' in res.stdout
    assert 'aria-label="A minor pentatonic"' in res.stdout


def test_fret_diagram_filter_epub_embeds_svg():
    texts = (fretboard_render.extract_fretboard_blocks(FRETBOARD_INPUT),
             fretboard_render.extract_fretdrom_blocks(FRETBOARD_INPUT))
    with tempfile.TemporaryDirectory() as tmpdir:
        env = dict(os.environ)
        for kind, source in zip(("FRETBOARD", "FRETDROM"), texts):
            svg_dir = os.path.join(tmpdir, kind.lower())
            os.makedirs(svg_dir)
            with open(os.path.join(svg_dir, f"{abc_render.abc_hash(source[0])}-1.svg"), "w") as stream:
                stream.write('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"></svg>')
            env[f"LIBROMORPH_{kind}_SVG_DIR"] = svg_dir
        epub_path = os.path.join(tmpdir, "fret.epub")
        res = subprocess.run(["pandoc", "-f", "markdown", "-t", "epub3",
                              f"--lua-filter={FILTER_PATH}", "-o", epub_path],
                             input=FRETBOARD_INPUT, capture_output=True, text=True, env=env)
        assert res.returncode == 0, res.stderr
        with zipfile.ZipFile(epub_path) as archive:
            content = archive.read("EPUB/text/ch001.xhtml").decode("utf-8")
            assert content.count('class="lm-fret-diagram lm-fret-diagram-epub"') == 2
            assert len([name for name in archive.namelist() if name.endswith(".svg")]) == 2


SCORES_INPUT = """
```jianpu
T:Scale </script>
| 1 2 3 4 | 5 - - - |]
```
```{.jianpu #zen fingering=arabic view=shakuhachi alt="Kana"}
T:Scale </script>
| 1 2 3 4 | 5 - - - |]
```
```abctab
X:1
T:Lute
C:Anon
M:4/4
L:1/4
K:frenchtab
[a,bc,a1] ,c d a | [,aa,c4] |]
W:A verse
```
"""


def test_score_filter_html():
    res = _run_filter(SCORES_INPUT)
    assert res.returncode == 0, res.stderr
    assert '<div class="lm-score" id="jianpu-score-1" data-engine="jianpu" data-player>' in res.stdout
    assert 'id="zen" data-engine="jianpu" data-options="view=shakuhachi fingering=arabic" data-player>' in res.stdout
    assert 'id="abctab-score-1" data-engine="abctab"' in res.stdout
    assert 'aria-label="Kana"' in res.stdout
    assert 'aria-label="Tablature score: Lute"' in res.stdout
    # The source can't end its script element early
    assert "T:Scale <\\/script>" in res.stdout
    assert res.stdout.count("</script>") == 3
    # abc blocks still go to abcjs
    assert 'class="abc-score"' in _run_filter("```abc\nX:1\nK:C\nC\n```\n").stdout


def _score_epub(tmpdir, env):
    epub_path = os.path.join(tmpdir, "scores.epub")
    res = subprocess.run(["pandoc", "-f", "markdown", "-t", "epub3", f"--lua-filter={FILTER_PATH}", "-o", epub_path],
                         input=SCORES_INPUT, capture_output=True, text=True, env=dict(os.environ, **env))
    assert res.returncode == 0, res.stderr
    with zipfile.ZipFile(epub_path) as archive:
        return (archive.read("EPUB/text/ch001.xhtml").decode("utf-8"),
                [archive.read(n).decode("utf-8") for n in archive.namelist() if n.endswith(".svg")])


def test_score_filter_epub(tmp_path):
    content, svgs = _score_epub(str(tmp_path), {})
    assert not svgs and content.count('<pre class="abc-source">') == 3

    # Python and Lua agree on the key of each drawing, options included
    env = {}
    for name, extract, count in (("JIANPU", score_render.extract_jianpu_blocks, 2),
                                 ("ABCTAB", score_render.extract_abctab_blocks, 1)):
        svg_dir = tmp_path / name
        svg_dir.mkdir()
        keys = extract(SCORES_INPUT)
        assert len(set(keys)) == count
        for key in keys:
            (svg_dir / f"{content_hash(key)}-1.svg").write_text(
                f'<svg xmlns="http://www.w3.org/2000/svg" width="{len(key)}" height="10"></svg>')
        env[f"LIBROMORPH_{name}_SVG_DIR"] = str(svg_dir)
    content, svgs = _score_epub(str(tmp_path), env)
    assert len(svgs) == 3 and content.count('class="lm-score-svg"') == 3
    assert "abc-source" not in content


def test_score_renderer_resolution(monkeypatch):
    assert score_render.resolve_jianpu_renderer("none") is None
    with pytest.raises(RenderError, match="Unknown abctab_renderer"):
        score_render.resolve_abctab_renderer("abcjs")
    monkeypatch.setattr(score_render, "check_playwright", lambda: "missing")
    assert score_render.resolve_jianpu_renderer("auto") is None
    with pytest.raises(RenderError, match=r"libromorph\[music\]"):
        score_render.resolve_abctab_renderer("abctabjs")
    monkeypatch.setattr(score_render, "check_playwright", lambda: None)
    assert score_render.resolve_jianpu_renderer("auto") == "musojianpu"
    assert score_render.resolve_abctab_renderer("auto") == "abctabjs"


@pytest.mark.skipif(check_playwright() is not None, reason="needs Playwright and Chrome/Chromium")
def test_score_rendering(tmp_path, capsys):
    guqin = "I:instrument guqin\nM:4/4\n| 5, 6, 1 2 3 |\nq: 散勾一 散挑二"
    assert score_render.render_jianpu_blocks("musojianpu", [guqin, "%%libromorph view=jianzi\n" + guqin],
                                             str(tmp_path)) == 2
    svgs = [(tmp_path / f"{content_hash(t)}-1.svg").read_text(encoding="utf-8")
            for t in (guqin, "%%libromorph view=jianzi\n" + guqin)]
    assert svgs[0] != svgs[1]
    assert all("currentColor" not in s and "font-family=\"JianZiPu" not in s for s in svgs)
    # The bar is too long for the meter
    assert "Warning: jianpu score 'untitled', line 3: " in capsys.readouterr().out

    tunes = score_render.extract_abctab_blocks(SCORES_INPUT)[0] + "\n\nX:2\nT:Second\nL:1/4\nK:frenchtab\na b |]\n"
    score_render.render_abctab_blocks("abctabjs", [tunes], str(tmp_path))
    first, second = [(tmp_path / f"{content_hash(tunes)}-{n}.svg").read_text(encoding="utf-8") for n in (1, 2)]
    # Only the words that the page adds are text: music signs are outlines
    assert re.findall(r"<text[^>]*>([^<]*)</text>", first) == ["Anon", "Lute", "A verse"]
    assert re.findall(r"<text[^>]*>([^<]*)</text>", second) == ["Second"]

    with pytest.raises(RenderError, match="invalid view"):
        score_render.render_jianpu_blocks("musojianpu", ["%%libromorph view=x\n| 1 |"], str(tmp_path))


@pytest.mark.skipif(check_playwright() is not None, reason="needs Playwright and Chrome/Chromium")
def test_score_audio_in_epub(tmp_path, monkeypatch):
    # A book without abc blocks needs no ABC to MIDI tool
    monkeypatch.setattr(abc_audio, "check_midi_renderer", lambda name: "missing")
    book = tmp_path / "book"
    book.mkdir()
    (book / "01-a.md").write_text(
        "# A\n\n```jianpu\nT:Tune\nM:4/4\n| 1 2 3 4 |\n```\n\n"
        "```{.jianpu fingering=arabic}\nT:Tune\nM:4/4\n| 1 2 3 4 |\n```\n\n"
        "```abctab\nX:1\nT:One\nL:1/4\nK:frenchtab\na b |]\n\nX:2\nT:Two\nL:1/4\nK:frenchtab\nb a |]\n```\n",
        encoding="utf-8")
    (book / "book.yaml").write_text(
        "title: T\nabc_audio:\n  formats: [midi, mp3]\n  numbering: true\n"
        f"  command: \"{shutil.which('cp')} {{input}} {{output}}\"\n", encoding="utf-8")
    out = tmp_path / "out"
    epub = BookBuilder(config=BookConfig.load(str(book)), output_dir=str(out)).build("epub")["epub"]

    names = ["01-01-tune", "01-02-one-1", "01-02-one-2"]
    assert sorted(p.name for p in (out / "audio" / "midi").iterdir()) == [n + ".mid" for n in names]
    assert sorted(p.name for p in (out / "audio" / "mp3").iterdir()) == [n + ".mp3" for n in names]
    for name in names:
        midi = (out / "audio" / "midi" / f"{name}.mid").read_bytes()
        assert midi[:4] == b"MThd" and b"MTrk" in midi
    with zipfile.ZipFile(epub) as archive:
        content = "".join(archive.read(n).decode("utf-8") for n in archive.namelist() if "/text/ch" in n)
    # Both views link the same files; the tunes of a block have a row each
    assert content.count('href="audio/midi/01-01-tune.mid"') == 2
    assert content.count('href="audio/mp3/01-02-one-2.mp3"') == 1
    assert "Two:" in content


@pytest.mark.skipif(check_playwright() is not None, reason="needs Playwright and Chrome/Chromium")
def test_part_intro_scores_in_epub(tmp_path):
    book = tmp_path / "book"
    book.mkdir()
    score = "```jianpu\nT:{}\nM:4/4\n| 1 2 3 4 |\n```\n"
    (book / "intro.md").write_text("Welcome.\n\n" + score.format("Opening"), encoding="utf-8")
    (book / "01-a.md").write_text("# A\n\n" + score.format("Tune"), encoding="utf-8")
    (book / "book.yaml").write_text(
        "title: T\nabc_audio: {formats: [midi], numbering: true}\n"
        "chapters:\n  - part: One\n    intro: intro.md\n    chapters: [01-a.md]\n", encoding="utf-8")
    out = tmp_path / "out"
    epub = BookBuilder(config=BookConfig.load(str(book)), output_dir=str(out)).build("epub")["epub"]
    assert sorted(p.name for p in (out / "audio" / "midi").iterdir()) == ["01-01-tune.mid", "part01-01-opening.mid"]
    with zipfile.ZipFile(epub) as archive:
        content = "".join(archive.read(n).decode("utf-8") for n in archive.namelist() if "/text/ch" in n)
    assert content.count('class="lm-score-svg"') == 2
    assert "abc-source" not in content
    assert 'href="audio/midi/part01-01-opening.mid"' in content


def test_score_audio_without_browser(monkeypatch, capsys):
    monkeypatch.setattr(abc_audio, "check_playwright", lambda: "missing")
    monkeypatch.setattr(abc_audio, "check_midi_renderer", lambda name: None)
    assert abc_audio.resolve_plan(["midi"], abc=False, scores=True) is None
    assert "jianpu and tablature will have no MIDI" in capsys.readouterr().out
    plan = abc_audio.resolve_plan(["midi"], scores=True)
    assert plan.midi_renderer == "abc2midi" and not plan.scores


def test_score_libraries_only_in_books_that_use_them(tmp_path):
    book = tmp_path / "book"
    book.mkdir()
    (book / "01-a.md").write_text("# A\n\nPlain.\n", encoding="utf-8")
    vendor = tmp_path / "out" / "html" / "assets" / "js" / "vendor"

    def build():
        BookBuilder(config=BookConfig.load(str(book)), output_dir=str(tmp_path / "out")).build("html")
        return {p.name for p in vendor.iterdir()}

    assert not {"musojianpu.js", "abctabjs.js", "jianzipu-font.js"} & build()
    (book / "02-b.md").write_text("# B\n\n```jianpu\n| 1 2 3 4 |\n```\n", encoding="utf-8")
    files = build()
    assert {"musojianpu.js", "jianzipu-font.js", "musojianpu.LICENSES.txt"} <= files
    assert "abctabjs.js" not in files
    pages = [p.read_text(encoding="utf-8") for p in sorted((tmp_path / "out" / "html").glob("chapter-*.html"))]
    assert ["js/scores.js" in p for p in pages] == [False, True]
    assert "abctabjs.js" not in pages[1]


def test_callout_filter():
    md_input = """
::: note
Important observation here.
:::
"""
    cmd = ["pandoc", "-f", "markdown", "-t", "html", f"--lua-filter={FILTER_PATH}"]
    res = subprocess.run(cmd, input=md_input, capture_output=True, text=True)
    assert res.returncode == 0
    assert 'class="callout callout-note"' in res.stdout
    assert "Important observation here." in res.stdout


@pytest.mark.parametrize("fmt", ["html", "epub"])
def test_reveal_blocks(fmt, tmp_path):
    md_input = """
1. A problem with a hint.

   ::: hint
   Think about $x^2$.
   :::

   ::: {.solution #sol-1 title="Answer & notes" open=""}
   Use `code`.

   ```python
   print(1)
   ```
   :::

::: solution
Top-level solution.
:::
"""
    if fmt == "html":
        cmd = ["pandoc", "-f", "markdown", "-t", "html", f"--lua-filter={FILTER_PATH}"]
        res = subprocess.run(cmd, input=md_input, capture_output=True, text=True)
        assert res.returncode == 0, res.stderr
        out = res.stdout
    else:
        epub = tmp_path / "t.epub"
        cmd = ["pandoc", "-f", "markdown", "-t", "epub3", "-o", str(epub),
               f"--lua-filter={FILTER_PATH}", "--metadata", "title=T"]
        res = subprocess.run(cmd, input=md_input, capture_output=True, text=True)
        assert res.returncode == 0, res.stderr
        with zipfile.ZipFile(epub) as z:
            out = "".join(z.read(n).decode("utf-8") for n in z.namelist() if n.endswith(".xhtml"))
    # A hint inside a list item, collapsed by default
    assert '<details class="reveal reveal-hint"><summary class="reveal-summary">Hint</summary>' in out
    # Custom title (escaped), id and open state, with native content still processed
    assert ('<details class="reveal reveal-solution" id="sol-1" open="open">'
            '<summary class="reveal-summary">Answer &amp; notes</summary>') in out
    assert "<code>code</code>" in out and 'class="sourceCode python"' in out
    # Default title, and every block is closed
    assert '<summary class="reveal-summary">Solution</summary>' in out
    assert out.count('<details class="reveal') == out.count("</div></details>") == 3
    assert ":::" not in out


def test_indexer_extraction():
    indexer = BookIndexer()
    md = "Exploring [Quantum Entanglement]{.index entry=\"Quantum!Entanglement\"} and [Gravity]{.index}."
    transformed, discovered = indexer.process_chapter_markdown(
        markdown=md,
        chapter_num=1,
        chapter_title="Intro",
        chapter_href="ch01.html"
    )
    assert len(discovered) == 2
    assert discovered[0].main_term == "Quantum"
    assert discovered[0].sub_terms == ["Entanglement"]
    assert discovered[1].main_term == "Gravity"

    # Test markdown index rendering for EPUB and HTML
    epub_idx = indexer.render_markdown_index(for_epub=True)
    html_idx = indexer.render_markdown_index(for_epub=False)

    assert "# Index" in epub_idx
    assert "ch01.html#idx-" in html_idx


def _write_book(book_dir, index_yaml, chapters):
    with open(os.path.join(book_dir, "book.yaml"), "w", encoding="utf-8") as f:
        f.write('title: "Labels"\nauthor: "Tester"\n' + index_yaml)
    for name, text in chapters:
        with open(os.path.join(book_dir, name), "w", encoding="utf-8") as f:
            f.write(text)


LABEL_CHAPTERS = [
    ("01-preface.md", "# Preface\n\nA [Pulse]{.index} here.\n"),
    ("02-harmony.md", "# 03 — Harmony\n\nA [Shell]{.index} here.\n"),
]


def test_index_chapter_labels_default_to_build_position():
    with tempfile.TemporaryDirectory() as book_dir:
        _write_book(book_dir, "", LABEL_CHAPTERS)
        config = BookConfig.load(book_dir)
        builder = BookBuilder(config=config, output_dir=os.path.join(book_dir, "dist"))
        assert config.index_chapter_labels == "number"
        assert [builder._index_chapter_label(c) for c in config.chapters] == ["Ch. 1", "Ch. 2"]


def test_index_chapter_labels_from_titles():
    with tempfile.TemporaryDirectory() as book_dir:
        _write_book(book_dir, "index:\n  chapter_labels: title\n", LABEL_CHAPTERS)
        config = BookConfig.load(book_dir)
        builder = BookBuilder(config=config, output_dir=os.path.join(book_dir, "dist"))
        assert [builder._index_chapter_label(c) for c in config.chapters] == ["Preface", "Ch. 03"]

        indexer = BookIndexer()
        for ch, (_, text) in zip(config.chapters, LABEL_CHAPTERS):
            indexer.process_chapter_markdown(
                markdown=text, chapter_num=ch.number, chapter_title=ch.title,
                chapter_href=ch.html_filename, chapter_label=builder._index_chapter_label(ch))
        rendered = indexer.render_markdown_index(for_epub=True)
        assert "[Ch. 03](#" in rendered
        assert "[Preface](#" in rendered
        assert "Ch. 2" not in rendered


def test_index_chapter_labels_rejects_unknown_value():
    with tempfile.TemporaryDirectory() as book_dir:
        _write_book(book_dir, "index:\n  chapter_labels: roman\n", LABEL_CHAPTERS)
        with pytest.raises(ValueError, match="chapter_labels"):
            BookConfig.load(book_dir)


def test_cover_generation():
    with tempfile.TemporaryDirectory() as tmpdir:
        cover_path = os.path.join(tmpdir, "cover.png")
        generate_cover_image(
            output_path=cover_path,
            title="Test Book",
            subtitle="Testing Covers",
            author="Test Author",
            theme="classic-novel"
        )
        assert os.path.exists(cover_path)
        assert os.path.getsize(cover_path) > 1000


def test_generated_cover_goes_to_output_not_source():
    with tempfile.TemporaryDirectory() as book_dir, tempfile.TemporaryDirectory() as out_dir:
        with open(os.path.join(book_dir, "book.yaml"), "w", encoding="utf-8") as f:
            f.write('title: "No Cover Book"\nauthor: "Tester"\nindex:\n  enabled: false\n')
        with open(os.path.join(book_dir, "01-only.md"), "w", encoding="utf-8") as f:
            f.write("# Only chapter\n\nText.\n")
        before = sorted(os.listdir(book_dir))

        config = BookConfig.load(book_dir)
        results = BookBuilder(config=config, output_dir=out_dir).build(target_format="all")

        assert sorted(os.listdir(book_dir)) == before
        assert os.path.exists(os.path.join(out_dir, "generated-cover.png"))
        assert os.path.exists(results["epub"])
        assert os.path.exists(os.path.join(results["html"], "cover.png"))


def test_full_demo_book_build():
    with tempfile.TemporaryDirectory() as tmpdir:
        config = BookConfig.load(DEMO_DIR)
        builder = BookBuilder(config=config, output_dir=tmpdir)
        results = builder.build(target_format="all")

        assert "epub" in results
        assert "html" in results
        assert os.path.exists(results["epub"])
        assert os.path.isdir(results["html"])
        assert os.path.exists(os.path.join(results["html"], "index.html"))
        assert os.path.exists(os.path.join(results["html"], "book-index.html"))
        assert os.path.exists(os.path.join(results["html"], "assets", "js", "abc.js"))
        assert os.path.exists(os.path.join(results["html"], "assets", "js", "mermaid-init.js"))


def _write_linked_book(book_dir):
    os.makedirs(os.path.join(book_dir, "part"))
    with open(os.path.join(book_dir, "book.yaml"), "w", encoding="utf-8") as f:
        f.write("title: Links\nchapters:\n  - 01-one.md\n  - part/02-two.md\n")
    with open(os.path.join(book_dir, "01-one.md"), "w", encoding="utf-8") as f:
        f.write("# One\n\n[two](part/02-two.md), [setup](./part/02-two.md#setup), "
                "[web](https://example.com/x.md), [other](notes.md)\n\n"
                "```\n[code](part/02-two.md)\n```\n\n"
                "::: tip\nIn a callout: [tip](part/02-two.md#setup)\n:::\n\n"
                "::: vertical\nVertical: [vert](part/02-two.md)\n:::\n\n"
                "::: quiz\nAsk [qq](part/02-two.md#setup)?\n\n- [ ] Opt [qo](part/02-two.md)\n- [x] Yes\n\n"
                "Explained [qe](part/02-two.md#setup).\n:::\n")
    with open(os.path.join(book_dir, "part", "02-two.md"), "w", encoding="utf-8") as f:
        f.write("# Two\n\n[one](../01-one.md), [here](02-two.md#setup)\n\n## Setup {#setup}\n")


def test_chapter_links_become_book_links():
    with tempfile.TemporaryDirectory() as tmpdir:
        book_dir = os.path.join(tmpdir, "book")
        _write_linked_book(book_dir)
        out = os.path.join(tmpdir, "out")
        results = BookBuilder(BookConfig.load(book_dir), output_dir=out).build()

        with open(os.path.join(results["html"], "chapter-01-01-one.html"), encoding="utf-8") as f:
            one = f.read()
        with open(os.path.join(results["html"], "chapter-02-02-two.html"), encoding="utf-8") as f:
            two = f.read()
        assert 'href=\"chapter-02-02-two.html\"' in one
        assert 'href=\"chapter-02-02-two.html#setup\"' in one
        assert 'href="https://example.com/x.md"' in one
        assert 'href="notes.md"' in one
        assert "[code](part/02-two.md)" in one
        assert 'href=\"chapter-01-01-one.html\"' in two
        assert 'href=\"#setup\"' in two

        with zipfile.ZipFile(results["epub"]) as z:
            text = "".join(z.read(n).decode("utf-8") for n in z.namelist()
                           if n.startswith("EPUB/text/ch"))
        assert 'href="ch002.xhtml#libromorph-chapter-2"' in text
        assert 'href="ch002.xhtml#setup"' in text
        assert 'href="ch001.xhtml#libromorph-chapter-1"' in text
        assert 'libromorph-chapter-start' not in text
        # Callouts and writing-mode islands stay native, so EPUB links inside resolve too
        assert re.search(r'class="callout-content">\s*<p>In a callout: <a href="ch002.xhtml#setup"', text)
        assert re.search(r'<div class="vertical">\s*<p>Vertical: <a\s+href="ch002.xhtml#libromorph-chapter-2"', text)
        # Quiz question, options and explanation too
        assert re.search(r'Ask <a\s+href="ch002.xhtml#setup"', text)
        assert re.search(r'Opt <a\s+href="ch002.xhtml#libromorph-chapter-2"', text)
        assert re.search(r'Explained <a\s+href="ch002.xhtml#setup"', text)


PARTS_YAML = """title: Parts
author: Tester
chapters:
  - 00-preface.md
  - part: "Sound & Signals"
    intro: part-1.md
    chapters:
      - 01-sound.md
      - 02-hearing.md
  - part: Building Blocks
    chapters:
      - 03-filters.md
  - 90-appendix.md
"""

PARTS_FILES = [
    ("00-preface.md", "# Preface\n\nHi.\n"),
    ("part-1.md", "This part covers [sound]{.index}. See [hearing](02-hearing.md).\n"),
    ("01-sound.md", "# What Sound Is\n\nBack to [the part](part-1.md).\n\n## Pressure\n\n"
                    "::: note\n### Nested\n\nx\n:::\n"),
    ("02-hearing.md", "# How We Hear\n\nEars.\n"),
    ("03-filters.md", "# Filters\n\n## Low-pass\n"),
    ("90-appendix.md", "# Appendix A\n\nLogs.\n"),
]


def _write_parts_book(book_dir, yaml_text=PARTS_YAML, files=PARTS_FILES):
    with open(os.path.join(book_dir, "book.yaml"), "w", encoding="utf-8") as f:
        f.write(yaml_text)
    for name, text in files:
        with open(os.path.join(book_dir, name), "w", encoding="utf-8") as f:
            f.write(text)


def test_config_parts_reading_order_and_numbering():
    with tempfile.TemporaryDirectory() as book_dir:
        _write_parts_book(book_dir)
        config = BookConfig.load(book_dir)

        assert [c.number for c in config.chapters] == [1, 2, 3, 4, 5]
        assert [c.part for c in config.chapters] == [None, 1, 1, 2, None]
        assert [(p.label, p.title, p.html_filename) for p in config.parts] == [
            ("Part I", "Sound & Signals", "part-01.html"),
            ("Part II", "Building Blocks", "part-02.html"),
        ]
        assert [c.stem for c in config.parts[0].chapters] == ["01-sound", "02-hearing"]
        assert [p.nav_title for p in config.pages] == [
            "Preface", "Part I: Sound & Signals", "What Sound Is", "How We Hear",
            "Part II: Building Blocks", "Filters", "Appendix A"]
        assert config.parts[0].intro_path.endswith("part-1.md")
        assert config.parts[1].intro_path is None


def test_config_part_label_and_books_without_parts():
    with tempfile.TemporaryDirectory() as book_dir:
        _write_parts_book(book_dir, PARTS_YAML + "part_label: Teil\n")
        assert [p.label for p in BookConfig.load(book_dir).parts] == ["Teil I", "Teil II"]
    with tempfile.TemporaryDirectory() as book_dir:
        _write_book(book_dir, "", LABEL_CHAPTERS)
        config = BookConfig.load(book_dir)
        assert not config.has_parts
        assert config.pages == config.chapters


def test_config_chapter_and_part_start_numbers():
    with tempfile.TemporaryDirectory() as book_dir:
        _write_parts_book(book_dir, PARTS_YAML + "chapter_start: 18\npart_start: 4\n")
        config = BookConfig.load(book_dir)
        # Displayed numbers continue a series; positions, file names and anchors do not
        assert [c.ordinal for c in config.chapters] == ["18", "19", "20", "21", "22"]
        assert config.chapters[1].label == "Chapter 19"
        assert [c.number for c in config.chapters] == [1, 2, 3, 4, 5]
        assert [c.part for c in config.chapters] == [None, 1, 1, 2, None]
        assert [(p.number, p.label, p.html_filename) for p in config.parts] == [
            (1, "Part IV", "part-01.html"), (2, "Part V", "part-02.html")]
        assert config.chapters[0].html_filename == "chapter-01-00-preface.html"


def test_start_numbers_leave_front_matter_and_appendices_alone():
    with tempfile.TemporaryDirectory() as book_dir:
        _write_parts_book(book_dir, "title: M\nfront_matter: [00-preface.md]\n"
                          "chapters: [01-one.md, 02-two.md]\n"
                          "appendices: [90-maths.md]\nchapter_start: 7\n", MATTER_FILES)
        config = BookConfig.load(book_dir)
        assert [(c.ordinal, c.label) for c in config.chapters] == [
            (None, ""), ("7", "Chapter 7"), ("8", "Chapter 8"), ("A", "Appendix A")]


@pytest.mark.parametrize("value", ["0", "-2", "x", "1.5", "true"])
def test_config_rejects_bad_start_numbers(value):
    for key in ("chapter_start", "part_start"):
        with tempfile.TemporaryDirectory() as book_dir:
            _write_parts_book(book_dir, PARTS_YAML + f"{key}: {value}\n")
            with pytest.raises(ValueError, match=key):
                BookConfig.load(book_dir)


def test_start_numbers_in_built_html_epub_and_index():
    files = [(name, text + "\nA [Wave]{.index}.\n" if name == "01-sound.md" else text)
             for name, text in PARTS_FILES]
    with tempfile.TemporaryDirectory() as tmpdir:
        book_dir = os.path.join(tmpdir, "book")
        os.makedirs(book_dir)
        _write_parts_book(book_dir, PARTS_YAML + "chapter_start: 18\npart_start: 4\n", files)
        results = BookBuilder(BookConfig.load(book_dir), output_dir=os.path.join(tmpdir, "out")).build()

        html = results["html"]
        with open(os.path.join(html, "index.html"), encoding="utf-8") as f:
            landing = f.read()
        assert re.search(r'toc-ch-num">Chapter 19</span>\s*<span class="toc-ch-name">What Sound Is', landing)
        assert 'toc-ch-num">Part IV</span>' in landing
        assert "Chapter 1<" not in landing and "Part I<" not in landing
        with open(os.path.join(html, "chapter-02-01-sound.html"), encoding="utf-8") as f:
            assert "19. What Sound Is" in f.read()
        with open(os.path.join(html, "book-index.html"), encoding="utf-8") as f:
            index_page = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", f.read()))
        assert re.search(r"Wave — Ch\. 19\b", index_page)

        with zipfile.ZipFile(results["epub"]) as z:
            nav = z.read("EPUB/nav.xhtml").decode("utf-8")
        toc = re.sub(r"<span[^>]*>|</span>", "", nav)
        assert ">Part IV: Sound &amp; Signals</a>" in toc
        assert ">Part V: Building Blocks</a>" in toc


@pytest.mark.parametrize("yaml_text, message", [
    ("chapters:\n  - part: A\n    chapters:\n      - part: B\n", "cannot be nested"),
    ("chapters:\n  - title: A\n", "must be a file name or a part"),
    ("chapters:\n  - part: A\n    intro: missing.md\n", "missing.md"),
    ("chapters:\n  - part: A\n    chapters: 01-a.md\n", "must be a list"),
])
def test_config_rejects_malformed_parts(yaml_text, message):
    with tempfile.TemporaryDirectory() as book_dir:
        with open(os.path.join(book_dir, "book.yaml"), "w", encoding="utf-8") as f:
            f.write(yaml_text)
        with pytest.raises(ValueError, match=message):
            BookConfig.load(book_dir)


def test_parts_build_epub_and_html():
    with tempfile.TemporaryDirectory() as tmpdir:
        book_dir = os.path.join(tmpdir, "book")
        os.makedirs(book_dir)
        _write_parts_book(book_dir)
        results = BookBuilder(BookConfig.load(book_dir), output_dir=os.path.join(tmpdir, "out")).build()

        # EPUB: parts are top-level TOC entries with their chapters nested inside,
        # and chapters outside parts stay at the top level
        with zipfile.ZipFile(results["epub"]) as z:
            nav = z.read("EPUB/nav.xhtml").decode("utf-8")
            text = {n: z.read(n).decode("utf-8") for n in z.namelist() if n.startswith("EPUB/text/ch")}
        toc = re.sub(r"<span[^>]*>|</span>", "", nav)
        assert re.search(r">Part I: Sound &amp; Signals</a><ol[^>]*><li[^>]*><a[^>]*>What Sound Is<", toc)
        assert re.search(r">How We Hear</a></li></ol></li><li[^>]*><a[^>]*>Part II: Building Blocks<", toc)
        assert re.search(r">Filters</a>.*</ol></li></ol></li><li[^>]*><a[^>]*>Appendix A<", toc)

        sound = next(t for t in text.values() if "What Sound Is" in t)
        assert re.search(r'<h2[^>]*class="chapter-title"[^>]*>What Sound Is</h2>', sound)
        assert "<h3" in sound and ">Pressure</h3>" in sound
        assert ">Nested</h4>" in sound
        preface = next(t for t in text.values() if ">Preface<" in t)
        assert "<h1" in preface and "chapter-title" not in preface

        opener = next(t for t in text.values() if 'class="part-name">Sound' in t)
        assert 'id="libromorph-part-1"' in opener
        assert "This part covers" in opener
        assert 'href="ch' in opener and "#libromorph-chapter-3" in opener
        assert re.search(r'href="(ch\d+\.xhtml)?#libromorph-part-1"', sound)

        # HTML: one page per part, sidebar grouped, navigation in reading order
        html = results["html"]
        with open(os.path.join(html, "part-01.html"), encoding="utf-8") as f:
            part_page = f.read()
        with open(os.path.join(html, "chapter-02-01-sound.html"), encoding="utf-8") as f:
            sound_page = f.read()
        with open(os.path.join(html, "index.html"), encoding="utf-8") as f:
            landing = f.read()
        assert os.path.exists(os.path.join(html, "part-02.html"))
        assert '<section class="part-opener">' in part_page
        assert 'href="chapter-03-02-hearing.html"' in part_page
        assert re.search(r'Previous Chapter</span>\s*<span class="nav-card-title">Preface', part_page)
        assert re.search(r'Next Chapter →</span>\s*<span class="nav-card-title">What Sound Is', part_page)
        assert re.search(r'Previous Part</span>\s*<span class="nav-card-title">Part I: Sound', sound_page)
        assert 'href="part-01.html"' in sound_page
        assert re.search(r'sidebar-toc-part[^"]*">\s*<a href="part-01.html">', sound_page)
        assert re.search(r'class="sidebar-toc-item in-part\s+active"', sound_page)
        assert re.search(r'href="part-02.html" class="toc-row toc-part-row"', landing)
        assert 'class="toc-row toc-in-part"' in landing

        with open(os.path.join(html, "book-index.html"), encoding="utf-8") as f:
            assert 'href="part-01.html#idx-sound-1"' in f.read()


MATTER_FILES = [
    ("00-preface.md", "# Preface\n\nA [Pulse]{.index}.\n"),
    ("01-one.md", "# One\n\nA [Shell]{.index}.\n"),
    ("02-two.md", "# Two\n"),
    ("90-maths.md", "# Maths\n\nA [Log]{.index}.\n"),
    ("91-glossary.md", "# Glossary\n"),
]


def test_front_matter_and_appendices_numbering():
    with tempfile.TemporaryDirectory() as book_dir:
        _write_parts_book(book_dir, "title: M\nfront_matter: [00-preface.md]\n"
                          "chapters:\n  - part: P\n    chapters: [01-one.md]\n  - 02-two.md\n"
                          "appendices: [90-maths.md, 91-glossary.md]\n", MATTER_FILES)
        config = BookConfig.load(book_dir)
        builder = BookBuilder(config=config, output_dir=os.path.join(book_dir, "dist"))
        assert [(c.title, c.ordinal, c.label) for c in config.chapters] == [
            ("Preface", None, ""), ("One", "1", "Chapter 1"), ("Two", "2", "Chapter 2"),
            ("Maths", "A", "Appendix A"), ("Glossary", "B", "Appendix B")]
        # Positions still give file names, so links and anchors stay unique
        assert [c.number for c in config.chapters] == [1, 2, 3, 4, 5]
        assert [p.nav_title for p in config.pages][:3] == ["Preface", "Part I: P", "One"]
        assert [builder._index_chapter_label(c) for c in config.chapters] == [
            "Preface", "Ch. 1", "Ch. 2", "Appendix A", "Appendix B"]

        results = builder.build(target_format="html")
        with open(os.path.join(results["html"], "index.html"), encoding="utf-8") as f:
            landing = f.read()
        with open(os.path.join(results["html"], "chapter-02-01-one.html"), encoding="utf-8") as f:
            page = f.read()
        with open(os.path.join(results["html"], "book-index.html"), encoding="utf-8") as f:
            index = f.read()
        assert re.search(r'<span class="toc-ch-num"></span>\s*<span class="toc-ch-name">Preface', landing)
        assert '<span class="toc-ch-num">Appendix B</span>' in landing
        assert re.search(r'<a href="chapter-01-00-preface.html">\s*Preface\s*</a>', page)
        assert re.search(r'<a href="chapter-02-01-one.html">\s*1\. One\s*</a>', page)
        assert re.search(r'<a href="chapter-05-91-glossary.html">\s*B\. Glossary\s*</a>', page)
        index = re.sub(r"\s+", " ", index)
        assert ">Appendix A</a>" in index and ">Ch. 1</a>" in index and ">Preface</a>" in index


def test_front_matter_and_appendices_left_out_of_discovered_chapters():
    with tempfile.TemporaryDirectory() as book_dir:
        _write_parts_book(book_dir, "title: M\nfront_matter: 00-preface.md\n"
                          "appendices: [90-maths.md, 91-glossary.md]\n", MATTER_FILES)
        config = BookConfig.load(book_dir)
        assert [(c.stem, c.label) for c in config.chapters] == [
            ("00-preface", ""), ("01-one", "Chapter 1"), ("02-two", "Chapter 2"),
            ("90-maths", "Appendix A"), ("91-glossary", "Appendix B")]


def test_matter_lists_reject_nested_entries():
    with tempfile.TemporaryDirectory() as book_dir:
        with open(os.path.join(book_dir, "book.yaml"), "w", encoding="utf-8") as f:
            f.write("appendices:\n  - part: A\n")
        with pytest.raises(ValueError, match="appendices must be a list of file names"):
            BookConfig.load(book_dir)


def _build_deck(tmp_path, deck, files=None, extra_yaml=""):
    """Builds one deck without a browser; returns (project folder, slides.md)."""
    book = tmp_path / "book"
    for name, text in {"slides/talk.md": deck, **(files or {})}.items():
        path = book / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    (book / "book.yaml").write_text(
        "title: T\nslides: [slides/talk.md]\nabc_renderer: none\njianpu_renderer: none\n" + extra_yaml)
    config = BookConfig.load(str(book))
    result = BookBuilder(config, str(tmp_path / "out")).build("slides")
    assert list(result) == ["slides"]
    project = result["slides"][0]
    with open(os.path.join(project, "slides.md"), encoding="utf-8") as f:
        return project, f.read()


SLIDEV_ONLY = """---
theme: seriph
title: Deck
---

# One {.big}

---
layout: two-cols
class: text-center
---

<v-click at="1">

- a $\\{x|x>0\\}$ and `{a|b}` and {{ a|b }}

</v-click>

::right::

```ts {1|2-3|all} twoslash
const a = 1
::: tip
---
```

````md magic-move
```chord
C x32010
```
````

$$
\\{a|b\\}
$$

<!--
Notes with {a|b}
---
::: tip
-->
"""


def test_slides_pass_slidev_markdown_unchanged(tmp_path):
    _, out = _build_deck(tmp_path, SLIDEV_ONLY)
    assert out == SLIDEV_ONLY


def test_slides_convert_libromorph_syntax(tmp_path):
    _, out = _build_deck(tmp_path, """# One

{花間|huā jiān} [東京]{.ruby ruby="とうきょう"} {tcy:42} [term]{.index}{index: "x"}

- item

  ::: {.tip title="Look"}
  Inside $x$

  ```python {1|2}
  a
  ```
  :::

```{.abc #tune}
X:1
T:Tune

K:C
"{{x}}"C |
```

```chord
C x32010
```

::: quiz
**Q?**

- [ ] no
- [x] yes
:::

```{.mermaid alt="Flow"}
graph LR
```
""")
    assert "<ruby>花間<rp>(</rp><rt>huā jiān</rt><rp>)</rp></ruby> <ruby>東京" in out
    assert '<span class="tcy">42</span> term\n' in out
    # Callout: indented HTML around contents left to Slidev
    assert '\n  <div class="callout callout-tip">' in out and "Look</span>" in out
    assert "  Inside $x$\n\n  ```python {1|2}\n" in out
    # Blocks are single lines (a blank line would end the HTML) that Vue won't interpolate
    line = next(l for l in out.split("\n") if 'id="tune"' in l)
    assert line.endswith("</div>") and "T:Tune&#10;&#10;K:C" in line and "{{" not in out
    assert "currentColor" in out and "font-size=" not in out and "font-size:16px" in out
    assert "epub-quiz" in out and "Option B: yes" in out
    assert "```mermaid\ngraph LR" in out
    assert "\0" not in out and "LIBROMORPHCONTENT" not in out


def test_slides_files_imports_and_project(tmp_path):
    project, out = _build_deck(tmp_path, """---
theme: ../theme
addons: [mermaid, foo]
image: ../images/a.png
---

![A](../images/a.png "Title") <img src="b c.png"> ![x](https://x.org/a.png) ![y](/pub.png)

---
src: ./pages/*.md#1
---
""", {
        "images/a.png": "a", "slides/b c.png": "b", "slides/public/pub.png": "p",
        "slides/pages/two.md": "# Two\n\n![A](../../images/a.png) {猫|ねこ} $x$\n",
        "slides/style.css": "h1 { color: red }", "slides/package.json": '{"dependencies": {"vue": "3.5.1"}}',
    })
    assert "image: /files/images/a.png" in out
    assert '![A](/files/images/a.png "Title") <img src="/files/slides/b%20c.png">' in out
    assert "![x](https://x.org/a.png) ![y](/pub.png)" in out
    assert "src: /pages/slides/pages/*.md#1" in out
    for name in ("files/images/a.png", "files/slides/b c.png", "pub.png"):
        assert os.path.isfile(os.path.join(project, "public", name))
    with open(os.path.join(project, "pages/slides/pages/two.md"), encoding="utf-8") as f:
        page = f.read()
    assert "(/files/images/a.png) <ruby>" in page
    theme = re.search(r"theme: (.*)", out).group(1)
    assert os.path.normpath(os.path.join(project, theme)) == str(tmp_path / "book" / "theme")
    with open(os.path.join(project, "package.json")) as f:
        deps = json.load(f)["dependencies"]
    assert deps["vue"] == "3.5.1" and "slidev-addon-foo" in deps
    assert {"@slidev/cli", "@slidev/addon-katex", "@slidev/addon-mermaid"} <= set(deps)
    with open(os.path.join(project, "style.css")) as f:
        assert f.read() == '@import "./libromorph.css";\nh1 { color: red }'


def test_slides_errors(tmp_path):
    for n, (deck, message) in enumerate([
        ("# A\n\n::: tip\nx\n\n---\n\n# B\n", r"talk\.md:3: ':::' block is not closed"),
        ("::: quiz\nx\n", r"talk\.md:1: ':::' block is not closed"),
        ("---\nsrc: ./none.md\n---\n", r"talk\.md:2: slides file './none\.md' not found"),
        ("```abc {scale: 2}\nX:1\n```\n", "could not read the attributes"),
    ]):
        with pytest.raises(BuildError, match=message):
            _build_deck(tmp_path / str(n), deck)


def test_slides_config(tmp_path):
    (tmp_path / "talk.md").write_text("# Talk")
    (tmp_path / "ch.md").write_text("# Ch")
    book = tmp_path / "book.yaml"
    book.write_text("title: T\nslides: talk.md\n")
    config = BookConfig.load(str(tmp_path))
    assert [c.filename for c in config.chapters] == ["ch.md"]
    assert config.slides == [str(tmp_path / "talk.md")]
    book.write_text("slides: [no.md]\n")
    with pytest.raises(ValueError, match="'no.md' not found"):
        BookConfig.load(str(tmp_path))
    book.write_text("slides: [talk.md, ./talk.md]\n")
    with pytest.raises(ValueError, match="two decks are named 'talk'"):
        BookConfig.load(str(tmp_path))
    book.write_text("title: T\n")
    with pytest.raises(BuildError, match="No slide decks"):
        BookBuilder(BookConfig.load(str(tmp_path)), str(tmp_path / "out")).build("slides")


NARRATED_DECK = "---\nrouteAlias: intro\n---\n\n# One\n\n---\n\n# Two\n"


def _build_narrated(tmp_path, script, settings="", deck=NARRATED_DECK, files=None, overrides=None):
    """Builds a narrated deck whose voice is a command copying the text; returns the project folder."""
    book = tmp_path / "book"
    for name, text in {"talk.md": deck, "talk.narration.md": script, **(files or {})}.items():
        path = book / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    (book / "book.yaml").write_text(
        "title: T\nslides:\n  - file: talk.md\n    narration: talk.narration.md\n"
        + (settings or "narration:\n  command: cp {input} {output}\n"))
    config = BookConfig.load(str(book), overrides=overrides)
    return BookBuilder(config, str(tmp_path / "out")).build("slides")["slides"][0]


def _narration_data(project):
    with open(os.path.join(project, "libromorph-narration", "narration.json"), encoding="utf-8") as f:
        return json.load(f)


def test_narration_script():
    slides = narration.parse_script("""<!-- a
note --> 
## intro

Hello *there*, `code` and snake_case.

Second {吾輩|wagahai}.
[click] One. [click 4][voice: bf_emma] Four.
## 2
Plain
""", "s.md", ".", "af_heart")
    intro = slides["intro"]
    assert [(s.click, s.voice) for s in intro] == [(0, "af_heart"), (1, "af_heart"), (4, "bf_emma")]
    assert intro[0].speech == "Hello there, code and snake_case.\n\nSecond wagahai."
    assert intro[0].caption.endswith("Second 吾輩.")
    assert intro[0].where == "s.md:5" and intro[1].where == "s.md:8"
    assert [(s.voice, s.speech) for s in slides["2"]] == [("af_heart", "Plain")]


@pytest.mark.parametrize("script, message", [
    ("Hi\n## 1\n", r"s\.md:1: text before the first slide"),
    ("## 1\n\n## 1\n", r"s\.md:3: slide '1' is narrated twice"),
    ("## 1\n[click two] x\n", r"s\.md:2: write \[click\]"),
    ("## 1\n[click 2] a\n[click 1] b\n", r"s\.md:3: .* comes after click 2"),
    ("## 1\n[audio: no.mp3]\n", r"s\.md:2: recording 'no\.mp3' not found"),
    ("## 1\n[voice]\n", r"s\.md:2: write \[voice: name\]"),
    ("## 1\n[pause]\n", r"s\.md:2: write \[pause: 5\]"),
    ("## 1\n[pause: 0]\n", r"s\.md:2: write \[pause: 5\]"),
    ("## 1\n\n[reveal: 2]\n", r"s\.md:3: write \[reveal\]"),
])
def test_narration_script_errors(script, message):
    with pytest.raises(RenderError, match=message):
        narration.parse_script(script, "s.md", ".", "af_heart")


def test_narration_split_text():
    text = "First sentence here. " * 30 + "x" * 700
    chunks = narration.split_text(text, 300)
    assert all(0 < len(c) <= 300 for c in chunks)
    assert "".join(chunks).replace(" ", "") == text.replace(" ", "")
    assert chunks[0].endswith("here.")
    assert narration.split_text("Dr. Smith. Short.") == ["Dr. Smith. Short."]


def test_narration_project(tmp_path):
    project = _build_narrated(tmp_path, "## intro\nHello.\n[click][audio: rec/me.WAV]\n## 2\nHello.\n",
                              files={"rec/me.WAV": "riff", "package.json": '{"slidev": {"addons": ["foo"]}}'})
    data = _narration_data(project)
    assert [s["click"] for s in data["intro"]] == [0, 1]
    assert data["intro"][0]["src"] == data["2"][0]["src"]  # same text, one clip
    assert data["intro"][1]["src"].endswith(".wav")
    for segment in data["intro"]:
        assert os.path.isfile(os.path.join(project, "public", segment["src"]))
    assert os.path.isfile(os.path.join(project, "libromorph-narration", "global-top.vue"))
    with open(os.path.join(project, "package.json")) as f:
        assert json.load(f)["slidev"]["addons"] == ["foo", "@/libromorph-narration"]

    # Unchanged text is not synthesized again, changed text is
    broken = "narration:\n  command: cp {input} {output}\n"
    cache = tmp_path / "book" / ".cache" / "narration"
    clip, = cache.iterdir()
    clip.write_text("cached")
    project = _build_narrated(tmp_path, "## intro\nHello.\n## 2\nChanged.\n", broken)
    with open(os.path.join(project, "public", _narration_data(project)["intro"][0]["src"])) as f:
        assert f.read() == "cached"
    assert len(list(cache.iterdir())) == 2

    # Leaving narration out removes the addon of the earlier build
    project = _build_narrated(tmp_path, "## intro\nHello.\n", overrides={"narrate": False})
    assert not os.path.exists(os.path.join(project, "libromorph-narration"))
    with open(os.path.join(project, "package.json")) as f:
        assert json.load(f)["slidev"]["addons"] == ["foo"]


def test_narration_pause_and_reveal(tmp_path):
    project = _build_narrated(tmp_path, "## 2\nQuestion? [pause: 2.5]\n[reveal]\nAnswer. [click][pause 3]\n")
    data = _narration_data(project)["2"]
    assert [(s["click"], s["text"], s.get("pause"), s.get("reveal")) for s in data] == [
        (0, "Question?", None, None), (0, "", 2.5, None), (0, "", None, True), (0, "Answer.", None, None),
        (1, "", 3.0, None)]
    assert len(os.listdir(tmp_path / "book" / ".cache" / "narration")) == 2


def test_narration_without_engine(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    project = _build_narrated(tmp_path, "## 1\nHello there everyone.\n", "narration: {engine: kokoro}\n")
    assert _narration_data(project)["1"] == [{"click": 0, "text": "Hello there everyone.", "src": None}]
    assert "libromorph narration install" in capsys.readouterr().out


def test_narration_errors(tmp_path):
    with pytest.raises(BuildError, match="no slide has 'routeAlias: outro'.*intro"):
        _build_narrated(tmp_path / "a", "## outro\nBye.\n")
    with pytest.raises(BuildError, match="no voice 'jf_alpha'"):
        _build_narrated(tmp_path / "b", "## 1\n[voice: jf_alpha] Hi.\n", "narration: {engine: kokoro}\n")
    with pytest.raises(BuildError, match=r"talk\.narration\.md:2: narration\.command made no audio"):
        _build_narrated(tmp_path / "c", "## 1\nHi.\n", "narration:\n  command: 'false {input} {output}'\n")


def test_narration_config(tmp_path):
    for name in ("talk.md", "talk.narration.md", "ch.md"):
        (tmp_path / name).write_text("# X")
    book = tmp_path / "book.yaml"
    book.write_text("slides:\n  - file: talk.md\n    narration: talk.narration.md\n")
    config = BookConfig.load(str(tmp_path))
    assert [c.filename for c in config.chapters] == ["ch.md"]
    assert config.narration_scripts == {config.slides[0]: str(tmp_path / "talk.narration.md")}
    for text, message in (
        ("slides: [{file: talk.md, narration: no.md}]", "'no.md' not found"),
        ("slides: [{narration: talk.narration.md}]", "slides must be a list"),
        ("narration: {engine: piper}", "narration.engine must be one of"),
        ("narration: {speed: fast}", "narration.speed"),
        ("narration: {command: say}", "with {input} and {output}"),
        ("narration: {voices: x}", "unknown setting 'voices'"),
    ):
        book.write_text(text + "\n")
        with pytest.raises(ValueError, match=re.escape(message)):
            BookConfig.load(str(tmp_path))


def test_narration_uninstall_keeps_other_files(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    home = tmp_path / "libromorph" / "narration"
    (home / "models").mkdir(parents=True)
    (home / "installed.json").write_text("{}")
    (home / "mine.txt").write_text("x")
    assert narration.uninstall() == str(home)
    assert os.listdir(home) == ["mine.txt"]
    (home / "mine.txt").unlink()
    narration.uninstall()
    assert not home.exists() and narration.uninstall() is None


def test_video_config(tmp_path):
    (tmp_path / "ch.md").write_text("# X")
    book = tmp_path / "book.yaml"

    def load(text, **options):
        book.write_text(text + "\n")
        return BookConfig.load(str(tmp_path), overrides={"video_options": options}).video

    assert load("title: T") == video.VideoSettings("mkv", "ass", True, 1080)
    assert load("video: {format: mp4}") == video.VideoSettings("mp4", "ass", False, 1080)
    assert load("video: {subtitles: false}").subtitles == "none"
    assert load("video: {motion: true}").motion and load("title: T", motion=True).motion
    # The command line wins
    assert load("video: {format: mp4, height: 720}", format="mkv", subtitles="srt") == video.VideoSettings(
        "mkv", "srt", True, 720)
    assert load("video: {format: mp4, subtitles: srt}", embed_subtitles=True).embed_subtitles
    for text, message in (
        ("video: {format: avi}", "video.format must be one of"),
        ("video: {subtitles: vtt}", "video.subtitles must be one of"),
        ("video: {height: 721}", "video.height"),
        ("video: {motion: fast}", "video.motion"),
        ("video: {embed_subtitles: maybe}", "video.embed_subtitles"),
        ("video: {format: mp4, embed_subtitles: true}", "MP4 files cannot contain ASS"),
        ("video: {fps: 30}", "unknown setting 'fps'"),
        ("video: mp4", "video must be a mapping"),
    ):
        with pytest.raises(ValueError, match=re.escape(message)):
            load(text)


def test_video_plan():
    def say(click, text, src=None):
        return {"click": click, "text": text, "src": src}

    shots = [video.Shot(1, "intro", 0, "a"), video.Shot(1, "intro", 1, "b"), video.Shot(2, None, 0, "c"),
             video.Shot(3, None, 0, "d")]
    steps = video.plan(shots, {"intro": [say(0, "Hi", "x.mp3"), say(3, "Late", "y.mp3")], "3": [say(0, "z" * 28)]})
    assert [(s.image, [(p.text[:4], p.src, p.seconds) for p in s.parts]) for s in steps] == [
        ("a", [("", None, 0.5), ("Hi", "x.mp3", 0)]),
        ("b", [("", None, 1), ("Late", "y.mp3", 0)]),  # a click the slide does not have
        ("c", [("", None, 3)]),
        ("d", [("", None, 0.5), ("zzzz", None, 2), ("", None, 1)]),
    ]

    # Pauses, and answers revealed one after the other
    pause, reveal = {**say(0, ""), "pause": 5}, {**say(0, ""), "reveal": True}
    shot = video.Shot(1, None, 0, "a", ["b", "c"])
    steps = video.plan([shot, video.Shot(1, None, 1, "d")], {"1": [say(0, "Q", "q"), pause, reveal, reveal, say(1, "A", "a")]})
    assert [(s.image, s.click, s.revealed, [(p.text, p.seconds) for p in s.parts]) for s in steps] == [
        ("a", 0, 0, [("", 0.5), ("Q", 0), ("", 5)]), ("b", 0, 1, [("", 1)]), ("c", 0, 2, [("", 1)]),
        ("d", 1, 2, [("A", 0), ("", 1)])]


def test_video_frames():
    line = video.Timeline(1000, [(0, "a"), (60, "b")], [(10, 35, "x")])
    frames, keys = video.frame_times(line)
    assert frames[:7] == [(0, "a"), (10, "a"), (35, "a"), (60, "b"), (85, "b"), (110, "b"), (135, "b")]
    assert frames[-1] == (999, "b")
    ticks = [t for t, _ in frames]
    assert ticks == sorted(set(ticks)) and max(b - a for a, b in zip(ticks, ticks[1:])) <= 25
    assert keys == [0, 60, 810]
    # Motion is one scene
    line = video.Timeline(500, [(0, "a"), *((t, str(t)) for t in range(100, 120))])
    frames, keys = video.frame_times(line)
    assert keys == [0, 100] and [t for t, _ in frames if 100 <= t < 120] == list(range(100, 120))


def test_video_subtitles():
    text = ("A first sentence. Short. This one goes on for quite some time, with a comma or two, "
            "so that it cannot possibly fit on the two lines of a subtitle. " + "x" * 100)
    pieces = video.split_caption(text)
    assert pieces[0] == "A first sentence. Short."
    assert all(video._width(p) <= 84 for p in pieces)
    assert "".join(pieces).replace(" ", "") == text.replace(" ", "")
    japanese = "吾輩は猫である。名前はまだ無い。どこで生れたかとんと見当がつかぬ。何でも薄暗いじめじめした所でニャーニャー泣いていた事だけは記憶している。"
    pieces = video.split_caption(japanese)
    assert "".join(pieces) == japanese and all(video._width(p) <= 84 for p in pieces)
    assert video.split_caption("") == [] and video._cues("", 5, 10) == []

    cues = video._cues("One two three. " * 20, 100, 500)
    assert cues[0][0] == 100 and cues[-1][1] == 600
    assert all(a[1] == b[0] and a[0] < a[1] for a, b in zip(cues, cues[1:]))
    assert len(video._cues("One two three. " * 20, 0, 2)) == 2  # never longer than the clip

    cues = [(1, 90030, r"Set {x} to \N")]
    assert video.srt_text(cues) == "1\n00:00:00,040 --> 01:00:01,200\nSet {x} to \\N\n"
    assert video.ass_text(cues, 1920, 1080).endswith(
        "Dialogue: 0,0:00:00.04,1:00:01.20,Default,,0,0,0,,Set ｛x｝ to \\\u2060N\n")


@pytest.mark.skipif(not narration.find_ffmpeg(), reason="needs ffmpeg")
@pytest.mark.parametrize("fmt, subtitles, embed", [
    ("mkv", "ass", True), ("mkv", "srt", True), ("mp4", "srt", True), ("mp4", "ass", False)])
def test_video_encode(tmp_path, fmt, subtitles, embed):
    from PIL import Image
    settings = video.VideoSettings(fmt, subtitles, embed, 240)
    for name, color in (("a.png", "red"), ("b.png", "blue")):
        Image.new("RGB", (426, 240), color).save(tmp_path / name)
    with wave.open(str(tmp_path / "clip.wav"), "wb") as f:
        f.setparams((1, 2, 24000, 0, "NONE", ""))
        f.writeframes(b"\x00\x10" * 24000 * 40 + b"\x00\x10" * 10)
    steps = [video.Step(1, 0, "a.png", [video.Part("Hello there.", "clip.wav")]),
             video.Step(2, 0, "b.png", [video.Part(seconds=2)])]
    with open(tmp_path / "sound.pcm", "wb") as sound:
        line, channels = video.lay_out(steps, str(tmp_path), sound)
    assert channels == 1 and line.images == [(0, "a.png"), (1001, "b.png")] and line.ticks == 1051
    assert os.path.getsize(tmp_path / "sound.pcm") == 1051 * video.TICK_BYTES
    text = video.ass_text(line.cues, 426, 240) if subtitles == "ass" else video.srt_text(line.cues)
    (tmp_path / f"s.{subtitles}").write_text(text, encoding="utf-8")
    out = video.encode(str(tmp_path), line, channels, f"s.{subtitles}" if embed else None, settings, "T", "en")

    def ffmpeg(*args):
        return subprocess.run([narration.find_ffmpeg(), "-hide_banner", *args], capture_output=True)

    info = ffmpeg("-i", out).stderr.decode()
    # ffmpeg finds no picture format if the picture comes after all the sound in the file
    assert "yuv420p" in info and "Could not find codec parameters" not in info
    assert ("Subtitle:" in info) == embed and re.search(r"Duration: 00:00:42\.0", info)
    packets = ffmpeg("-v", "error", "-i", out, "-map", "0:v", "-c", "copy", "-f", "framecrc", "-").stdout.decode()
    assert len([l for l in packets.split("\n") if l.startswith("0,")]) == len(video.frame_times(line)[0]) < 50
    for second, blue in ((39.9, False), (40.5, True)):
        pixel = ffmpeg("-v", "error", "-copyts", "-i", out, "-vf", f"select=lte(t\\,{second}),reverse,scale=1:1", "-frames:v", "1",
                       "-pix_fmt", "rgb24", "-f", "rawvideo", "-").stdout
        assert (pixel[2] > pixel[0]) == blue


def test_video_needs_tools(tmp_path, monkeypatch):
    (tmp_path / "talk.md").write_text("# Talk")
    (tmp_path / "book.yaml").write_text("title: T\nslides: talk.md\n")
    monkeypatch.setattr("libromorph.builder.check_tools", lambda: "ffmpeg not found")
    with pytest.raises(BuildError, match="Cannot make videos: ffmpeg not found"):
        BookBuilder(BookConfig.load(str(tmp_path)), str(tmp_path / "out")).build("video")


def test_custom_css_is_found_in_the_book_folder(tmp_path):
    (tmp_path / "ch.md").write_text("# X")
    (tmp_path / "my.css").write_text("p { color: teal }")
    book = tmp_path / "book.yaml"
    book.write_text("title: T\ncustom_css: my.css\n")
    results = BookBuilder(BookConfig.load(str(tmp_path)), str(tmp_path / "out")).build("html")
    themes = [os.path.join(d, f) for d, _, files in os.walk(tmp_path / "out") for f in files if f == "theme.css"]
    assert results["html"] and themes
    with open(themes[0]) as f:
        assert f.read() == "p { color: teal }"
    book.write_text("title: T\ncustom_css: no.css\n")
    with pytest.raises(ValueError, match="custom_css: stylesheet 'no.css' not found"):
        BookConfig.load(str(tmp_path))


def test_documentation_links():
    """Every relative link and heading anchor in the README and docs exists."""
    docs = os.path.join(ROOT_DIR, "docs")
    pages = [os.path.join(ROOT_DIR, "README.md")] + [os.path.join(docs, n) for n in sorted(os.listdir(docs))]

    def read(path):
        with open(path, encoding="utf-8") as f:
            return re.sub(r"^ *(`{3,}|~{3,}).*?^ *\1 *$", "", f.read(), flags=re.M | re.S)

    def anchors(path):
        return {re.sub(r"[^\w\- ]", "", h.lower()).strip().replace(" ", "-")
                for h in re.findall(r"^#+ (.*)", read(path), re.M)}

    for page in pages:
        for link in re.findall(r"\]\(([^)\s]+)\)", re.sub(r"(?<!`)(`+)(?!`).+?(?<!`)\1(?!`)", "", read(page))):
            if re.match(r"[a-z]+:", link):
                continue
            path, _, anchor = link.partition("#")
            target = os.path.normpath(os.path.join(os.path.dirname(page), path)) if path else page
            assert os.path.exists(target), f"{page}: {link}"
            assert not anchor or anchor in anchors(target), f"{page}: {link}"
