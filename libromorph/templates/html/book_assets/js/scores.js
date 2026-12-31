/**
 * scores.js: Draws and plays `jianpu` blocks (musojianpu) and `abctab` blocks
 * (abctabjs) in the web reader. The EPUB builder uses renderImages() from the
 * same file. Pages load it, and the libraries, only if they have such a block.
 */
(function () {
  'use strict';

  const SVG_NS = 'http://www.w3.org/2000/svg';
  const JS_URL = document.currentScript && document.currentScript.src
    ? new URL('.', document.currentScript.src).href : '';
  const IMAGE_WIDTH = { jianpu: 640, abctab: 700 };

  // Attributes of the fenced block that change the drawing
  const OPTIONS = {
    jianpu: {
      view: ['jianpu', 'jianzi', 'jianzi-vertical', 'shakuhachi'],
      school: ['kinko', 'tozan'],
      fingering: ['chinese', 'arabic']
    },
    abctab: { 'line-breaks': ['auto', 'source'] }
  };

  /** Reads "view=jianzi school=kinko". */
  function parseOptions(engine, text) {
    const options = {};
    (text || '').split(' ').filter(Boolean).forEach(function (pair) {
      const at = pair.indexOf('=');
      const name = pair.slice(0, at);
      const value = pair.slice(at + 1);
      const allowed = OPTIONS[engine][name];
      if (!allowed || !allowed.includes(value)) {
        throw new Error('invalid ' + name + ' "' + value + '"' + (allowed ? ' (use ' + allowed.join(', ') + ')' : ''));
      }
      options[name] = value;
    });
    return options;
  }

  function describe(problem) {
    return 'line ' + problem.line + ': ' + problem.message;
  }

  function noMusic(problems) {
    return new Error(problems.length ? describe(problems[0]) : 'there is no music in it');
  }

  // --- jianpu ---------------------------------------------------------------

  let jianziFont;

  /** The font for guqin 减字 is large, so pages load it only when a score needs it. */
  function loadJianziFont() {
    jianziFont = jianziFont || new Promise(function (resolve, reject) {
      if (window.LibroMorphJianZiPu) return resolve();
      const script = document.createElement('script');
      script.src = JS_URL + 'vendor/jianzipu-font.js';
      script.onload = resolve;
      script.onerror = function () { reject(new Error('could not load the font for 减字')); };
      document.head.append(script);
    }).then(function () {
      const bytes = Uint8Array.from(atob(window.LibroMorphJianZiPu), function (c) { return c.charCodeAt(0); });
      return new window.MusoJianpu.JianziFont(bytes);
    });
    return jianziFont;
  }

  function parseJianpu(source) {
    const score = window.MusoJianpu.parse(source);
    if (!score.blocks.some(function (block) { return block.kind === 'music'; })) throw noMusic(score.diagnostics);
    return score;
  }

  /** Returns a function that draws the score at a width, once any font it needs is there. */
  async function jianpuDrawer(score, options) {
    const draw = function (width) { return window.MusoJianpu.render(score, Object.assign({ width: width }, options)); };
    if (!draw(800).includes('JianZiPu')) return draw;
    options = Object.assign({ jianziFont: await loadJianziFont() }, options);
    return draw;
  }

  // --- abctab ---------------------------------------------------------------

  /** The readable tunes of a block, and the problems in all of them. */
  function parseTunes(source) {
    const tunes = [];
    const problems = [];
    window.AbcTab.findTunes(source).forEach(function (range) {
      const result = window.AbcTab.parseTune(source, range);
      if (result.score) tunes.push(result.score);
      result.diagnostics.forEach(function (d) {
        problems.push({ line: source.slice(0, d.from).split('\n').length, message: d.message });
      });
    });
    if (!tunes.length) throw noMusic(problems);
    return { tunes: tunes, problems: problems };
  }

  // --- Images for EPUB ------------------------------------------------------

  /**
   * Replaces text in the fonts of abctabjs by outlines: an SVG shown as an image
   * cannot load them. Text with other characters, such as Chinese lyrics, stays text.
   */
  function outlineText(svg, outlines) {
    svg.querySelectorAll('text').forEach(function (el) {
      const style = getComputedStyle(el);
      const latin = Number(style.fontWeight) >= 600 ? outlines.bold : outlines.text;
      const fonts = style.fontFamily.includes('Bravura') ? [outlines.music, latin] : [latin];
      const group = document.createElementNS(SVG_NS, 'g');
      for (const attr of ['class', 'fill', 'stroke', 'opacity', 'transform']) {
        if (el.hasAttribute(attr)) group.setAttribute(attr, el.getAttribute(attr));
      }
      const scale = parseFloat(style.fontSize) / 1000;
      const slant = style.fontStyle === 'normal' ? 0 : 0.25 * scale;
      let at = 0;
      for (const char of el.textContent) {
        const font = fonts.find(function (f) { return char in f; });
        if (!font && char.trim()) return;
        if (font && font[char]) {
          const start = el.getStartPositionOfChar(at);
          const path = document.createElementNS(SVG_NS, 'path');
          path.setAttribute('d', font[char]);
          path.setAttribute('transform', 'matrix(' + [scale, 0, slant, -scale, start.x, start.y]
            .map(function (n) { return Number(n.toFixed(4)); }).join(' ') + ')');
          group.append(path);
        }
        at += char.length;
      }
      el.replaceWith(group);
    });
  }

  /** Adds the title, composer and verses, which abctabjs leaves to the page. */
  function addWords(svg, score, width) {
    const lines = [];
    let height = Number(svg.getAttribute('height'));
    const add = function (text, y, attrs) {
      const el = document.createElementNS(SVG_NS, 'text');
      Object.entries(Object.assign({ y: y, 'font-family': 'Georgia, serif', stroke: 'none' }, attrs))
        .forEach(function (entry) { el.setAttribute(entry[0], entry[1]); });
      el.textContent = text;
      lines.push(el);
    };
    let top = 0;
    if (score.composer) {
      add(score.composer, top - 6, { x: width - 16, 'font-size': '14px', 'text-anchor': 'end' });
      top -= 24;
    }
    if (score.title) {
      add(score.title, top - 8, { x: width / 2, 'font-size': '21px', 'font-weight': 'bold', 'text-anchor': 'middle' });
      top -= 34;
    }
    score.words.forEach(function (stanza) {
      height += 14;
      stanza.forEach(function (line) {
        height += 20;
        add(line, height - 6, { x: 32, 'font-size': '15px' });
      });
    });
    if (score.words.length) height += 12;
    svg.append.apply(svg, lines);
    svg.setAttribute('viewBox', [0, top, width, height - top].join(' '));
    svg.setAttribute('height', height - top);
    svg.removeAttribute('style');
  }

  function abctabImage(score, options, outlines) {
    const width = IMAGE_WIDTH.abctab;
    const target = document.createElement('div');
    document.body.append(target);
    const svg = window.AbcTab.renderScore(target, score, width, { lineBreaks: options['line-breaks'] }).svg;
    // Invisible areas for the mouse
    svg.querySelectorAll('rect[opacity="0"]').forEach(function (el) { el.remove(); });
    outlineText(svg, outlines);
    addWords(svg, score, width);
    const image = new XMLSerializer().serializeToString(svg);
    target.remove();
    return image;
  }

  function titleOf(source) {
    return ((/^T:[ \t]*(.*)$/m.exec(source) || [])[1] || '').trim();
  }

  /** The title and MIDI file (base64) of each tune in each block, for the EPUB builder. */
  function renderMidi(engine, sources) {
    const encode = function (bytes) {
      return btoa(Array.from(bytes, function (b) { return String.fromCharCode(b); }).join(''));
    };
    return sources.map(function (source) {
      try {
        if (engine === 'jianpu') {
          return [{ title: titleOf(source), midi: encode(window.MusoJianpu.midiFile(parseJianpu(source))) }];
        }
        return parseTunes(source).tunes.map(function (score) {
          return { title: score.title || '', midi: encode(window.AbcTab.writeMidi(score, window.AbcTab.buildTimeline(score))) };
        });
      } catch (error) {
        throw new Error('score "' + (titleOf(source) || 'untitled') + '": ' + error.message);
      }
    });
  }

  /**
   * Draws blocks as standalone SVG images, for the EPUB builder. A block with
   * options has them in a first line "%%libromorph view=jianzi".
   */
  async function renderImages(engine, sources, outlines) {
    await document.fonts.ready;
    const results = [];
    for (const block of sources) {
      const head = /^%%libromorph (.*)\n/.exec(block);
      const source = head ? block.slice(head[0].length) : block;
      const title = titleOf(source) || 'untitled';
      try {
        const options = parseOptions(engine, head && head[1]);
        if (engine === 'jianpu') {
          const score = parseJianpu(source);
          const draw = await jianpuDrawer(score, Object.assign({ color: '#000' }, options));
          results.push({ title: title, svgs: [draw(IMAGE_WIDTH.jianpu)], problems: score.diagnostics.map(describe) });
        } else {
          const parsed = parseTunes(source);
          results.push({
            title: title,
            svgs: parsed.tunes.map(function (score) { return abctabImage(score, options, outlines); }),
            problems: parsed.problems.map(describe)
          });
        }
      } catch (error) {
        throw new Error('score "' + title + '": ' + error.message);
      }
    }
    return results;
  }

  window.LibroMorphScores = { renderImages: renderImages, renderMidi: renderMidi };

  // --- Web reader -----------------------------------------------------------

  let pauseOther = null;

  /** Buttons for a player with playing, play(), pause() and restart(). Returns a function that updates them. */
  function addControls(parent, player) {
    const bar = document.createElement('div');
    bar.className = 'lm-score-player';
    const play = document.createElement('button');
    const restart = document.createElement('button');
    play.type = restart.type = 'button';
    restart.textContent = '⏮ Restart';
    const update = function () { play.textContent = player.playing ? '⏸ Pause' : '▶ Play'; };
    const pause = function () { player.pause(); };
    play.addEventListener('click', function () {
      if (player.playing) return player.pause();
      // One score at a time
      if (pauseOther && pauseOther !== pause) pauseOther();
      pauseOther = pause;
      player.play();
    });
    restart.addEventListener('click', function () { player.restart(); });
    bar.append(play, restart);
    parent.append(bar);
    update();
    return update;
  }

  function addText(parent, className, text) {
    if (!text) return;
    const el = document.createElement('p');
    el.className = className;
    el.textContent = text;
    parent.append(el);
  }

  async function showJianpu(container, target, source, options) {
    const score = parseJianpu(source);
    const draw = await jianpuDrawer(score, options);
    const paper = document.createElement('div');
    target.append(paper);

    let width = 0;
    let lit = '';
    const redraw = function () {
      // No width: inside a closed <details>, drawn when it opens
      const now = Math.min(800, Math.max(320, paper.clientWidth));
      if (!paper.clientWidth || now === width) return;
      width = now;
      lit = '';
      paper.innerHTML = draw(width);
    };
    redraw();
    new ResizeObserver(redraw).observe(paper);
    score.diagnostics.forEach(function (d) { console.warn('[LibroMorph] jianpu ' + container.id + ', ' + describe(d)); });
    if (!container.hasAttribute('data-player')) return;

    const music = window.MusoJianpu.playback(score);
    let position = 0;
    let update = function () {};
    const highlight = function () {
      const ids = !player.playing ? [] : music.events.filter(function (e) {
        return e.start <= position + 0.01 && position + 0.01 < e.start + e.duration;
      }).map(function (e) { return e.id; });
      if (ids.join(' ') === lit) return;
      lit = ids.join(' ');
      paper.querySelectorAll('.mj-event').forEach(function (el) {
        el.classList.toggle('lm-playing', ids.includes(el.dataset.id));
      });
    };
    const sound = new window.MusoJianpu.Player(function () {
      position = 0;
      highlight();
      update();
    });
    const tick = function () {
      if (!sound.playing) return;
      position = sound.position;
      highlight();
      requestAnimationFrame(tick);
    };
    const player = {
      get playing() { return sound.playing; },
      play: function () {
        sound.start(score, music, { from: position });
        update();
        requestAnimationFrame(tick);
      },
      pause: function () {
        if (!sound.playing) return;
        position = sound.position;
        sound.stop();
        highlight();
        update();
      },
      seek: function (seconds) {
        position = seconds;
        if (sound.playing) sound.start(score, music, { from: position });
      },
      restart: function () { player.seek(0); }
    };
    update = addControls(target, player);
    paper.classList.add('lm-score-seekable');
    paper.addEventListener('click', function (e) {
      const el = e.target.closest('.mj-event');
      const event = el && music.events.find(function (ev) { return ev.id === el.dataset.id; });
      if (event) player.seek(event.start);
    });
  }

  async function showAbctab(container, target, source, options) {
    const parsed = parseTunes(source);
    parsed.problems.forEach(function (p) { console.warn('[LibroMorph] abctab ' + container.id + ', ' + describe(p)); });
    for (const score of parsed.tunes) {
      const tune = document.createElement('div');
      tune.className = 'lm-score-tune';
      target.append(tune);
      addText(tune, 'lm-score-title', score.title);
      addText(tune, 'lm-score-composer', score.composer);
      const paper = document.createElement('div');
      tune.append(paper);
      let update = function () {};
      const view = await window.AbcTab.TuneView.create(paper, {
        lineBreaks: options['line-breaks'],
        onPlayingChange: function (playing) {
          if (playing) tune.classList.add('lm-score-cued');
          update();
        },
        onSelect: function () {
          if (container.hasAttribute('data-player')) tune.classList.add('lm-score-cued');
        }
      });
      view.load(score);
      score.words.forEach(function (stanza) { addText(tune, 'lm-score-words', stanza.join('\n')); });
      if (container.hasAttribute('data-player')) {
        update = addControls(tune, {
          get playing() { return view.playing; },
          play: function () { view.play(); },
          pause: function () { view.pause(); },
          restart: function () { view.seek(0); }
        });
      }
    }
  }

  document.addEventListener('DOMContentLoaded', function () {
    document.querySelectorAll('.lm-score[data-engine]').forEach(async function (container) {
      const engine = container.dataset.engine;
      const target = container.querySelector('.lm-score-render');
      try {
        // Undo the "</" escaping the Lua filter applies inside the <script>
        const source = container.querySelector('script').textContent.replace(/<\\\//g, '</');
        const options = parseOptions(engine, container.dataset.options);
        await (engine === 'jianpu' ? showJianpu : showAbctab)(container, target, source, options);
      } catch (error) {
        console.error('[LibroMorph] ' + engine + ' ' + container.id + ':', error);
        target.replaceChildren();
        addText(target, 'abc-error', '⚠ Could not draw this score: ' + error.message);
        container.querySelector('details').open = true;
      }
    });
  });
}());
