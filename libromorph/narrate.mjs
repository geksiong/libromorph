// Speaks narration with Kokoro (English), run by narration.py:
//   node narrate.mjs <install folder> < jobs.json     synthesizes clips to MP3
//   node narrate.mjs <install folder> --download      fetches the model
// Jobs: { ffmpeg, clips: [{ paragraphs: [[text, ...], ...], voice, speed, out }] }
import { spawnSync } from "node:child_process";
import { readFileSync, renameSync } from "node:fs";
import { createRequire } from "node:module";
import { join, resolve } from "node:path";

const MODEL = "onnx-community/Kokoro-82M-v1.0-ONNX";
const RATE = 24000;
const PARAGRAPH_PAUSE = 0.4; // seconds

const home = resolve(process.argv[2]);
const download = process.argv[3] === "--download";
const require = createRequire(join(home, "package.json"));
const { KokoroTTS } = require("kokoro-js");
const { env } = require("@huggingface/transformers");
env.cacheDir = join(home, "models");
env.allowRemoteModels = download; // builds stay offline

const tts = await KokoroTTS.from_pretrained(MODEL, { dtype: "q8", device: "cpu" });

if (!download) {
  const { ffmpeg, clips } = JSON.parse(readFileSync(0, "utf8"));
  for (const [n, { paragraphs, voice, speed, out }] of clips.entries()) {
    const parts = [];
    for (const [i, texts] of paragraphs.entries()) {
      if (i) parts.push(new Float32Array(RATE * PARAGRAPH_PAUSE));
      for (const text of texts) parts.push((await tts.generate(text, { voice, speed })).audio);
    }
    const pcm = Buffer.concat(parts.map((p) => Buffer.from(p.buffer, p.byteOffset, p.byteLength)));
    const args = ["-y", "-loglevel", "error", "-f", "f32le", "-ar", RATE, "-ac", "1", "-i", "pipe:0",
      "-codec:a", "libmp3lame", "-q:a", "4", "-f", "mp3", `${out}.part`];
    const res = spawnSync(ffmpeg, args.map(String), { input: pcm });
    if (res.error || res.status !== 0) {
      console.error(`ffmpeg failed: ${res.error ?? res.stderr}`);
      process.exit(1);
    }
    renameSync(`${out}.part`, out); // an interrupted build leaves no half-written clip
    console.log(`  narration clip ${n + 1}/${clips.length}`);
  }
}
