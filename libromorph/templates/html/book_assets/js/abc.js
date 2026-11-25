/**
 * abc.js: Renders ABC music notation blocks using abcjs.
 *
 * Finds all .abc-score containers, reads the ABC source from the embedded
 * <script type="text/vnd.abc"> element, and renders sheet music SVGs into
 * the .abc-render target div. When the score has an .abc-audio placeholder,
 * abcjs's synth controls are added there to play the score in the browser,
 * highlighting each note as it sounds.
 */

(function () {
  "use strict";

  // Wait for abcjs to be available (loaded async from CDN)
  function waitForAbcjs(callback, attempts) {
    attempts = attempts || 0;
    if (typeof ABCJS !== "undefined") {
      callback();
    } else if (attempts < 50) {
      setTimeout(function () { waitForAbcjs(callback, attempts + 1); }, 100);
    } else {
      // abcjs never loaded — show the raw source as fallback
      document.querySelectorAll(".abc-score").forEach(function (container) {
        var toggle = container.querySelector(".abc-source-toggle");
        if (toggle) toggle.open = true;
      });
    }
  }

  function setupPlayer(audioEl, visualObj, renderEl) {
    if (!ABCJS.synth || !ABCJS.synth.supportsAudio()) {
      audioEl.remove();
      return;
    }

    function clearHighlight() {
      renderEl.querySelectorAll(".abc-note-playing").forEach(function (el) {
        el.classList.remove("abc-note-playing");
      });
    }

    var cursorControl = {
      onEvent: function (ev) {
        clearHighlight();
        (ev.elements || []).forEach(function (group) {
          group.forEach(function (el) { el.classList.add("abc-note-playing"); });
        });
      },
      onFinished: clearHighlight
    };

    var controller = new ABCJS.synth.SynthController();
    controller.load(audioEl, cursorControl, {
      displayLoop: true,
      displayRestart: true,
      displayPlay: true,
      displayProgress: true,
      displayWarp: true
    });
    // Sound is prepared on the first press of Play (browsers need a user gesture)
    // Swing (e.g. 66 for 2:1) comes from the book or the score's own %%MIDI swing
    var host = audioEl.closest(".abc-score");
    var swing = host && host.dataset.swing ? parseInt(host.dataset.swing, 10) : 0;
    controller.setTune(visualObj, false, swing > 50 ? { swing: swing } : undefined).catch(function (err) {
      console.warn("[LibroMorph] ABC audio unavailable:", err);
      audioEl.remove();
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    var scoreContainers = document.querySelectorAll(".abc-score");
    if (scoreContainers.length === 0) return;

    waitForAbcjs(function () {
      scoreContainers.forEach(function (container) {
        var scriptEl = container.querySelector('script[type="text/vnd.abc"]');
        var renderEl = container.querySelector(".abc-render");
        if (!scriptEl || !renderEl) return;

        // Undo the "</" escaping the Lua filter applies inside the <script>
        var abcText = scriptEl.textContent.replace(/<\\\//g, "</");

        try {
          var visualObjs = ABCJS.renderAbc(renderEl, abcText, {
            responsive: "resize",
            staffwidth: 700,
            paddingtop: 10,
            paddingbottom: 10,
            add_classes: true
          });
          renderEl.classList.add("abc-rendered");

          var audioEl = container.querySelector(".abc-audio");
          if (audioEl && visualObjs && visualObjs[0]) {
            try {
              setupPlayer(audioEl, visualObjs[0], renderEl);
            } catch (err) {
              console.warn("[LibroMorph] ABC player error:", err);
              audioEl.remove();
            }
          }
        } catch (err) {
          console.error("[LibroMorph] ABC render error:", err);
          renderEl.innerHTML = '<p class="abc-error">⚠ Could not render ABC notation.</p>';
          // Fall back to showing the source
          var toggle = container.querySelector(".abc-source-toggle");
          if (toggle) toggle.open = true;
        }
      });
    });
  });
})();
