// Pruebas del key lock: el tono debe quedarse igual y solo cambiar la velocidad.
const { DeckCore } = require('../src/core_deck.js');
const sr = 48000;

function tone(freq, secs) {
  const n = sr * secs, L = new Float32Array(n);
  for (let i = 0; i < n; i++) L[i] = 0.5 * Math.sin(2 * Math.PI * freq * i / sr);
  return L;
}
// frecuencia dominante por DFT fina alrededor de la esperada
function peakFreq(x, lo, hi) {
  let best = 0, bf = 0;
  for (let f = lo; f <= hi; f += 0.25) {
    let re = 0, im = 0;
    for (let i = 0; i < x.length; i++) { const a = 2 * Math.PI * f * i / sr; re += x[i] * Math.cos(a); im -= x[i] * Math.sin(a); }
    const m = Math.hypot(re, im); if (m > best) { best = m; bf = f; }
  }
  return bf;
}
function render(core, secs) {
  const n = Math.floor(sr * secs), out = new Float32Array(n), tmpR = new Float32Array(128), tmpL = new Float32Array(128);
  for (let o = 0; o < n; o += 128) {
    core.process(tmpL, tmpR, 128);
    out.set(tmpL.subarray(0, Math.min(128, n - o)), o);
  }
  return out;
}
let fails = 0;
function check(name, got, want, tol) {
  const ok = Math.abs(got - want) <= tol;
  if (!ok) fails++;
  console.log(`${ok ? 'OK  ' : 'FAIL'} ${name}: ${got.toFixed(2)} (esperado ${want.toFixed(2)} ±${tol})`);
}

const src = tone(440, 8);
for (const [kl, rate, dir] of [[true, 0.92, 1], [true, 1.08, 1], [true, 0.84, 1], [true, 1.0, 1], [true, 0.92, -1], [false, 0.92, 1], [false, 1.08, 1]]) {
  const c = new DeckCore(sr); c.load(src, src);
  c.keylock = kl; c.rate = rate; c.setDir(dir);
  if (dir < 0) c.seek(src.length - 1);
  const p0 = c.pos; c.play();
  const out = render(c, 2.0);
  const seg = out.subarray(sr * 0.5, sr * 0.5 + 8192);
  const want = kl ? 440 : 440 * rate;
  check(`keylock=${kl} rate=${rate} dir=${dir} tono`, peakFreq(seg, want - 30, want + 30), want, 1);
  check(`keylock=${kl} rate=${rate} dir=${dir} avance (s)`, Math.abs(c.pos - p0) / sr, 2.0 * rate, 0.01);
}

// calidad: energía fuera del pico en un acorde con key lock (que no salga ruido/garbage)
{
  const n = sr * 6, x = new Float32Array(n);
  for (let i = 0; i < n; i++) { const t = i / sr; x[i] = 0.2 * (Math.sin(2 * Math.PI * 220 * t) + Math.sin(2 * Math.PI * 277.18 * t) + Math.sin(2 * Math.PI * 329.63 * t)); }
  const c = new DeckCore(sr); c.load(x, x); c.keylock = true; c.rate = 0.93; c.play();
  const out = render(c, 3);
  let rmsIn = 0, rmsOut = 0;
  for (let i = sr; i < 2 * sr; i++) { rmsIn += x[i] * x[i]; rmsOut += out[i] * out[i]; }
  check('acorde con key lock: nivel (dB)', 10 * Math.log10(rmsOut / rmsIn), 0, 1.5);
}
// loop: que se quede dentro
{
  const c = new DeckCore(sr); c.load(src, src); c.keylock = true; c.rate = 1.05;
  c.setLoop(true, sr, sr * 1.5); c.seek(sr); c.play(); render(c, 3);
  check('loop con key lock: posición dentro (s)', c.pos / sr, 1.25, 0.26);
}
// pause/seek con fade
{
  const c = new DeckCore(sr); c.load(src, src); c.play(); render(c, 0.1); c.seek(sr * 3); render(c, 0.05);
  check('seek con fade (s)', c.pos / sr, 3.0 + 0.05 - 0.004, 0.02);
  c.pause(); render(c, 0.05);
  check('pause detiene', c.running ? 1 : 0, 0, 0);
}
console.log(fails ? `\n${fails} FALLAS` : '\nTodo OK');
process.exit(fails ? 1 : 0);
