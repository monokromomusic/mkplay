'use strict';
// ═══════════════════════════════════════════════════════════════════
//  MKPLAY — deck de bolsillo para la TrimUI Brick (prototipo web)
//  Diseño: el mismo sistema de AcidGen (512×384 lógicos a 2x = 1024×768)
//  para que la pantalla se pueda portar 1:1 a la Brick.
// ═══════════════════════════════════════════════════════════════════
const VERSION = '0.3.0', PHASE = 'alpha';
const LW = 512, LH = 384, S = 2;
const YEL = '#FEDF08', INK = '#000000', PAPER = '#FFFFFF';
const F = {
  UI: '500 11px Rubik', UIB: '700 12px Rubik', SMALL: '500 9px Rubik', SMALLB: '700 9px Rubik',
  DISP: '20px Righteous', BIG: '34px Righteous', HUGE: '46px Righteous',
};
const clamp = (v, a, b) => v < a ? a : v > b ? b : v;
const now = () => performance.now();

// ───────────────────────── canvas / primitivas (como app.c de AcidGen) ─────────────────────────
const cv = document.getElementById('scr');
const g = cv.getContext('2d');
function col(c, a = 1) { g.globalAlpha = a; g.fillStyle = c; g.strokeStyle = c; }
function rect(x, y, w, h, c, a = 1) { col(c, a); g.fillRect(x, y, w, h); }
function rrect(x, y, w, h, r, c, a = 1) { col(c, a); g.beginPath(); g.roundRect(x, y, w, h, Math.min(r, h / 2, w / 2)); g.fill(); }
function rrectStroke(x, y, w, h, r, th, c, a = 1) { col(c, a); g.lineWidth = th; g.beginPath(); g.roundRect(x, y, w, h, Math.min(r, h / 2, w / 2)); g.stroke(); }
function disc(x, y, r, c, a = 1) { col(c, a); g.beginPath(); g.arc(x, y, Math.max(0, r), 0, Math.PI * 2); g.fill(); }
function ring(x, y, r, th, c, a = 1) { col(c, a); g.lineWidth = th; g.beginPath(); g.arc(x, y, r - th / 2, 0, Math.PI * 2); g.stroke(); }
function tri(x1, y1, x2, y2, x3, y3, c, a = 1) { col(c, a); g.beginPath(); g.moveTo(x1, y1); g.lineTo(x2, y2); g.lineTo(x3, y3); g.closePath(); g.fill(); }
function line(x1, y1, x2, y2, w, c, a = 1) { col(c, a); g.lineWidth = w; g.lineCap = 'round'; g.beginPath(); g.moveTo(x1, y1); g.lineTo(x2, y2); g.stroke(); }
function txt(f, x, y, s, c, a = 1, align = 'left') { col(c, a); g.font = f; g.textAlign = align; g.textBaseline = 'top'; g.fillText(s, x, y); }
const txtC = (f, x, y, s, c, a) => txt(f, x, y, s, c, a, 'center');
const txtR = (f, x, y, s, c, a) => txt(f, x, y, s, c, a, 'right');
function tw(f, s) { g.font = f; return g.measureText(s).width; }
function fit(f, s, w) { if (tw(f, s) <= w) return s; while (s.length > 1 && tw(f, s + '…') > w) s = s.slice(0, -1); return s + '…'; }
function para(f, x, y, w, lh, s, c, a) {
  const words = s.split(' '); let ln = '', yy = y;
  for (const wd of words) { const t = ln ? ln + ' ' + wd : wd; if (tw(f, t) > w && ln) { txt(f, x, yy, ln, c, a); yy += lh; ln = wd; } else ln = t; }
  if (ln) txt(f, x, yy, ln, c, a);
}
// carita y logo de Monokromo (máscaras teñidas)
const IMG = {};
function loadImg(id) { return new Promise(r => { const i = new Image(); i.onload = () => r(i); i.src = document.getElementById(id).textContent.trim(); }); }
function tint(img, c) {
  const o = document.createElement('canvas'); o.width = img.width; o.height = img.height;
  const x = o.getContext('2d'); x.drawImage(img, 0, 0); x.globalCompositeOperation = 'source-in'; x.fillStyle = c; x.fillRect(0, 0, o.width, o.height);
  return o;
}
function face(x, y, s, c) { g.globalAlpha = 1; g.drawImage(c === YEL ? IMG.faceY : c === PAPER ? IMG.faceW : IMG.faceK, x, y, s, s); }
function logo(cx, y, w, ink) { const im = ink ? IMG.logoK : IMG.logo; const h = w * im.height / im.width; g.globalAlpha = 1; g.drawImage(im, cx - w / 2, y, w, h); }

// ───────────────────────── ajustes ─────────────────────────
const DEFAULTS = {
  pitchRange: 8, pitchStep: 0.05, bendAmt: 4, hotGate: false, quantize: true, keyStyle: 'openkey',
  bpmRange: 'auto', timeMode: 'restante', autoCue: true,
  midiIn: '', midiInTransport: true, midiOut: '', midiOutTransport: true,
  link: false, linkUrl: 'ws://localhost:17000',
};
const store = {
  get(k, d) { try { const v = localStorage.getItem(k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { } },
};
const cfg = Object.assign({}, DEFAULTS, store.get('mk.cfg', {}));
const saveCfg = () => store.set('mk.cfg', cfg);

// ───────────────────────── estado ─────────────────────────
const SCREENS = ['deck', 'musica', 'ajustes', 'info'];
const LOOP_SIZES = [0.25, 0.5, 1, 2, 4, 8, 16, 32];
const ZOOMS = [2, 4, 8, 16, 32];
const st = {
  screen: 'deck', sub: null, splash: true, splashT: 0, started: false,
  track: null, lib: [], libSel: 0, setSel: 0,
  playing: false, pitch: 0, keylock: true, reverse: false, sync: false,
  cue: 0, hot: [null, null, null, null], loop: { on: false, a: 0, b: 0 }, loopIdx: 4,
  zoom: 2, bend: 1, nudge: 1, cuePreview: false, gate: -1,
  tapTimes: [], toast: '', toastUntil: 0, bobT: 0, lastBeat: null,
  pop: {}, confirm: null, dragOver: false, lastRaw: '',
};
const HOT_KEYS = ['A', 'B', 'X', 'Y'];

function toast(s) { st.toast = s; st.toastUntil = now() + 1700; }
function popBtn(k) { st.pop[k] = now(); }

// ───────────────────────── audio ─────────────────────────
let AC = null, node = null, worker = null, rep = null, sr = 48000;
const srcOf = id => document.getElementById(id).textContent;
const blobURL = id => URL.createObjectURL(new Blob([srcOf(id)], { type: 'text/javascript' }));
const dataURL = id => 'data:text/javascript;charset=utf-8,' + encodeURIComponent(srcOf(id));
let audioMode = '';
async function initAudio() {
  AC = new (window.AudioContext || window.webkitAudioContext)({ latencyHint: 'interactive' });
  sr = AC.sampleRate;
  // AudioWorklet (blob en http://, data: si abriste el archivo con doble clic); si no, ScriptProcessor
  for (const url of [blobURL, dataURL]) {
    try { await AC.audioWorklet.addModule(url('src-worklet')); node = new AudioWorkletNode(AC, 'mk-deck', { numberOfInputs: 0, numberOfOutputs: 1, outputChannelCount: [2] }); audioMode = 'worklet'; break; }
    catch (e) { node = null; }
  }
  if (!node) { node = spDeck(); audioMode = 'scriptprocessor'; }
  node.connect(AC.destination);
  node.port.onmessage = onDeck;
  for (const url of [blobURL, dataURL]) { try { worker = new Worker(url('src-worker')); break; } catch (e) { worker = null; } }
  deck('keylock', { v: st.keylock });
}
function spDeck() {   // respaldo para navegadores sin AudioWorklet: el mismo DeckCore en el hilo principal
  const core = new DeckCore(AC.sampleRate), sp = AC.createScriptProcessor(1024, 0, 2);
  const shim = { port: { onmessage: null, postMessage: m => { core.msg(m); report(); } }, connect: d => sp.connect(d) };
  function report() { if (shim.port.onmessage) shim.port.onmessage({ data: { pos: core.pos, run: core.running, ended: core.ended, t: AC.currentTime } }); core.ended = false; }
  sp.onaudioprocess = e => { const o = e.outputBuffer; core.process(o.getChannelData(0), o.getChannelData(1), o.length); report(); };
  return shim;
}
function deck(cmd, d = {}) { if (node) node.port.postMessage(Object.assign({ cmd }, d)); }
function onDeck(e) {
  const m = e.data;
  let perf = now();
  try { const ts = AC.getOutputTimestamp(); if (ts.performanceTime) perf = ts.performanceTime + (m.t - ts.contextTime) * 1000; } catch (err) { }
  rep = { pos: m.pos / sr, perf, run: m.run };
  if (m.ended && st.playing) { st.playing = false; midiOutStop(); toast('Se acabó la rola'); }
}
const rate = () => 1 + st.pitch / 100;
const speed = () => (st.reverse ? -1 : 1) * rate() * st.bend * st.nudge;
function posNow(t = now()) {
  if (!rep || !st.track) return 0;
  if (!rep.run) return rep.pos;
  return clamp(rep.pos + (t - rep.perf) / 1000 * speed(), 0, st.track.dur);
}
function seek(s) { if (!st.track) return; s = clamp(s, 0, st.track.dur - 0.01); deck('seek', { pos: Math.round(s * sr) }); rep = { pos: s, perf: now(), run: rep ? rep.run : false }; }
function play() { if (!st.track) return; if (AC.state === 'suspended') AC.resume(); deck('play'); st.playing = true; if (rep) { rep.run = true; rep.perf = now(); } linkPublish(true); }
function pause() { deck('pause'); st.playing = false; midiOutStop(); }
function togglePlay() {
  if (!st.track) { toast('Primero carga una rola: SELECT → Música'); return; }
  st.cuePreview = false; st.gate = -1;
  if (st.playing) pause(); else play();
  popBtn('START');
}

// ───────────────────────── beat grid ─────────────────────────
function bpmBase() {
  const t = st.track; if (!t) return null;
  if (t.bpmTap) return t.bpmTap;
  if (!t.bpmRaw) return null;
  let b = t.bpmRaw;
  if (cfg.bpmRange !== 'auto') { const [lo, hi] = cfg.bpmRange.split('-').map(Number); while (b < lo) b *= 2; while (b >= hi) b /= 2; }
  return b;
}
const bpmNow = () => { const b = bpmBase(); return b ? b * rate() : null; };
const beatLen = () => { const b = bpmBase(); return b ? 60 / b : null; };
const gridOff = () => st.track && st.track.offset != null ? st.track.offset : 0;
function beatIdx(t) { const bl = beatLen(); return bl ? (t - gridOff()) / bl : 0; }
function nearestBeat(t) { const bl = beatLen(); return bl ? gridOff() + Math.round((t - gridOff()) / bl) * bl : t; }
function floorBeat(t) { const bl = beatLen(); return bl ? gridOff() + Math.floor((t - gridOff()) / bl + 1e-6) * bl : t; }
const Q = t => cfg.quantize && beatLen() ? Math.max(0, nearestBeat(t)) : t;

// ───────────────────────── carga y análisis ─────────────────────────
function parseName(fn) {
  const base = fn.replace(/\.[^.]+$/, '').replace(/_/g, ' ').trim();
  const i = base.indexOf(' - ');
  return i > 0 ? { artist: base.slice(0, i).trim(), title: base.slice(i + 3).trim() } : { artist: '', title: base };
}
const trackKey = it => 'mk.t.' + it.name + '|' + it.size;
function addFiles(files) {
  let n = 0;
  for (const f of files) {
    if (!/^audio\//.test(f.type) && !/\.(mp3|wav|aiff?|flac|m4a|aac|ogg|opus)$/i.test(f.name)) continue;
    if (st.lib.some(x => x.name === f.name && x.size === f.size)) continue;
    const it = Object.assign({ file: f, name: f.name, size: f.size }, parseName(f.name));
    const c = store.get(trackKey(it), null);
    if (c) Object.assign(it, { bpmRaw: c.bpmRaw, key: c.key, offset: c.offset, analyzed: true });
    st.lib.push(it); n++;
  }
  if (n) { toast(n === 1 ? '1 rola agregada' : n + ' rolas agregadas'); queueAnalysis(); }
  return n;
}
async function decode(file) { const ab = await file.arrayBuffer(); return await AC.decodeAudioData(ab); }
async function analyzeBuffer(buf) {
  const n = Math.ceil(buf.duration * 12000);
  const oc = new OfflineAudioContext(1, n, 12000);
  const s = oc.createBufferSource(); s.buffer = buf; s.connect(oc.destination); s.start();
  const r = await oc.startRendering();
  const x = r.getChannelData(0).slice();
  if (!worker) { await new Promise(r => setTimeout(r, 30)); return MKA.analyze(x, 12000, {}); }
  return await new Promise(res => {
    const h = e => { worker.removeEventListener('message', h); res(e.data); };
    worker.addEventListener('message', h);
    worker.postMessage({ x, sr: 12000 }, [x.buffer]);
  });
}
function saveTrackMeta(it) {
  store.set(trackKey(it), { bpmRaw: it.bpmRaw, key: it.key, offset: it.offset, cue: it.cue, hot: it.hot });
}
let analyzing = false;
async function queueAnalysis() {
  if (analyzing || !AC) return;
  const it = st.lib.find(x => !x.analyzed && !x.failed);
  if (!it) return;
  analyzing = true; it.busy = true;
  try {
    const buf = await decode(it.file);
    const r = await analyzeBuffer(buf);
    Object.assign(it, { bpmRaw: r.bpm, key: r.key, offset: r.offset, analyzed: true });
    const old = store.get(trackKey(it), {}); store.set(trackKey(it), Object.assign(old, { bpmRaw: r.bpm, key: r.key, offset: r.offset }));
    if (st.track && st.track.item === it) Object.assign(st.track, { bpmRaw: r.bpm, key: r.key, offset: r.offset, analyzing: false });
  } catch (e) { it.failed = true; }
  it.busy = false; analyzing = false;
  setTimeout(queueAnalysis, 50);
}
async function loadTrack(it) {
  if (st.playing) pause();
  st.loop.on = false; deck('loop', { on: false, a: 0, b: 0 });
  st.sync = false; st.tapTimes = []; st.cuePreview = false; st.gate = -1;
  toast('Cargando…');
  let buf;
  try { buf = await decode(it.file); } catch (e) { toast('No pude leer ese archivo'); return; }
  const L = buf.getChannelData(0), R = buf.numberOfChannels > 1 ? buf.getChannelData(1) : L;
  // picos para la onda (bloques de 64 muestras)
  const B = 64, nb = Math.ceil(L.length / B), peaks = new Float32Array(nb);
  let gmax = 1e-6;
  for (let i = 0; i < nb; i++) {
    let m = 0; const e = Math.min(L.length, (i + 1) * B);
    for (let j = i * B; j < e; j++) { const v = Math.max(Math.abs(L[j]), Math.abs(R[j])); if (v > m) m = v; }
    peaks[i] = m; if (m > gmax) gmax = m;
  }
  for (let i = 0; i < nb; i++) peaks[i] /= gmax;
  const OV = 480, ov = new Float32Array(OV);
  for (let c = 0; c < OV; c++) { let m = 0; const a = Math.floor(c * nb / OV), b = Math.floor((c + 1) * nb / OV); for (let i = a; i < b; i++) if (peaks[i] > m) m = peaks[i]; ov[c] = m; }
  // primer sonido (auto cue)
  let first = 0; for (let i = 0; i < nb; i++) if (peaks[i] > 0.02) { first = i * B / buf.sampleRate; break; }
  const meta = store.get(trackKey(it), {});
  st.track = {
    item: it, name: it.name, title: it.title, artist: it.artist, dur: buf.duration, sr: buf.sampleRate, ch: buf.numberOfChannels,
    peaks, ov, blk: B, first,
    bpmRaw: it.bpmRaw || null, key: it.key != null ? it.key : null, offset: it.offset != null ? it.offset : null,
    bpmTap: null, analyzing: !it.analyzed,
  };
  st.cue = meta.cue != null ? meta.cue : (cfg.autoCue ? first : 0);
  st.hot = Array.isArray(meta.hot) ? meta.hot.slice(0, 4).concat([null, null, null, null]).slice(0, 4) : [null, null, null, null];
  const Lc = L.slice(), Rc = R === L ? Lc : R.slice();
  node.port.postMessage({ cmd: 'load', L: Lc, R: Rc }, Rc === Lc ? [Lc.buffer] : [Lc.buffer, Rc.buffer]);
  deck('rate', { v: rate() }); deck('keylock', { v: st.keylock }); deck('dir', { v: st.reverse ? -1 : 1 });
  rep = { pos: 0, perf: now(), run: false };
  seek(st.cue);
  toast(fit(F.UIB, (it.title || it.name) + ' cargada', 300));
  st.screen = 'deck';
  if (!it.analyzed) {
    it.busy = true;
    try {
      const r = await analyzeBuffer(buf);
      Object.assign(it, { bpmRaw: r.bpm, key: r.key, offset: r.offset, analyzed: true });
      if (st.track && st.track.item === it) {
        Object.assign(st.track, { bpmRaw: r.bpm, key: r.key, offset: r.offset, analyzing: false });
        if (cfg.autoCue && meta.cue == null) { st.cue = Q(first); if (!st.playing) seek(st.cue); }
      }
      const old = store.get(trackKey(it), {}); store.set(trackKey(it), Object.assign(old, { bpmRaw: r.bpm, key: r.key, offset: r.offset }));
    } catch (e) { if (st.track) st.track.analyzing = false; }
    it.busy = false;
  }
  queueAnalysis();
}
function persistCues() { if (!st.track) return; const it = st.track.item; it.cue = st.cue; it.hot = st.hot; saveTrackMeta(Object.assign(it, { bpmRaw: st.track.bpmRaw, key: st.track.key, offset: st.track.offset })); }

// ───────────────────────── funciones del deck ─────────────────────────
function cuePress() {
  if (!st.track) { toast('Primero carga una rola'); return; }
  popBtn('A');
  const p = posNow();
  if (st.playing) { seek(st.cue); pause(); return; }
  if (Math.abs(p - st.cue) < 0.04) { st.cuePreview = true; play(); return; }
  st.cue = Q(p); seek(st.cue); persistCues(); toast('CUE aquí');
}
function cueRelease() { if (st.cuePreview) { st.cuePreview = false; pause(); seek(st.cue); } }

function hotPress(i) {
  if (!st.track) { toast('Primero carga una rola'); return; }
  popBtn('h' + i);
  if (held.L2) { if (st.hot[i] != null) { st.hot[i] = null; persistCues(); toast('Hotcue ' + (i + 1) + ' borrado'); } return; }
  const p = posNow();
  if (st.hot[i] == null) { st.hot[i] = Q(p); persistCues(); toast('Hotcue ' + (i + 1) + ' guardado'); st.hotSetPress = i; return; }
  st.hotSetPress = -1;
  if (cfg.hotGate) { st.gate = i; seek(st.hot[i]); play(); return; }
  let target = st.hot[i];
  if (st.playing && cfg.quantize && beatLen()) target += p - nearestBeat(p);   // salta sin perder el ritmo
  seek(target); if (!st.playing) play();
}
function hotRelease(i) { if (st.gate === i) { st.gate = -1; pause(); seek(st.hot[i]); } }

function loopToggle() {
  if (!st.track) return;
  popBtn('B');
  if (st.loop.on) { st.loop.on = false; deck('loop', { on: false, a: 0, b: 0 }); toast('Loop fuera'); return; }
  const bl = beatLen(); if (!bl) { toast('Necesito el BPM para el loop'); return; }
  const p = posNow(), beats = LOOP_SIZES[st.loopIdx];
  const a = cfg.quantize ? Math.max(0, floorBeat(p)) : p;
  setLoop(a, a + beats * bl);
  toast('¡Loop de ' + loopLabel() + '!');
}
function setLoop(a, b) {
  st.loop = { on: true, a, b: Math.min(b, st.track.dur) };
  deck('loop', { on: true, a: Math.round(a * sr), b: Math.round(st.loop.b * sr) });
  const p = posNow();
  if (p > st.loop.b || p < a - 0.01) seek(a + ((p - a) % (st.loop.b - a) + (st.loop.b - a)) % (st.loop.b - a));
}
function loopLabel() { const b = LOOP_SIZES[st.loopIdx]; return (b < 1 ? '1/' + (1 / b) : b) + (b === 1 ? ' beat' : b < 1 ? ' de beat' : ' beats'); }
function loopSize(d) {
  st.loopIdx = clamp(st.loopIdx + d, 0, LOOP_SIZES.length - 1);
  popBtn(d < 0 ? 'L1' : 'R1');
  if (st.loop.on) { const bl = beatLen(); if (bl) setLoop(st.loop.a, st.loop.a + LOOP_SIZES[st.loopIdx] * bl); }
  toast('Loop ' + loopLabel());
}
function beatJump(d) {
  const bl = beatLen(); if (!st.track || !bl) { toast('Necesito el BPM para saltar'); return; }
  const j = d * Math.max(1, LOOP_SIZES[st.loopIdx]) * bl;
  if (st.loop.on) { st.loop.a += j; st.loop.b += j; deck('loop', { on: true, a: Math.round(st.loop.a * sr), b: Math.round(st.loop.b * sr) }); }
  seek(posNow() + j);
  toast((d > 0 ? 'Salto +' : 'Salto −') + Math.max(1, LOOP_SIZES[st.loopIdx]) + ' beats');
}
function setPitch(p, byUser) {
  const r = cfg.pitchRange;
  st.pitch = Math.round(clamp(p, -r, r) * 100) / 100;
  deck('rate', { v: rate() });
  if (byUser && st.sync) { st.sync = false; st.nudge = 1; deck('nudge', { v: 1 }); toast('SYNC apagado'); }
  if (byUser) linkPublish(true);
}
function toggleKeylock() { st.keylock = !st.keylock; deck('keylock', { v: st.keylock }); popBtn('R2'); toast(st.keylock ? 'Key lock: el tono no cambia' : 'Key lock apagado: modo vinilo'); }
function toggleReverse() { if (!st.track) return; st.reverse = !st.reverse; deck('dir', { v: st.reverse ? -1 : 1 }); popBtn('X'); toast(st.reverse ? 'Reversa' : 'Hacia adelante'); }
function toggleSync() {
  popBtn('Y');
  if (st.sync) { st.sync = false; st.nudge = 1; deck('nudge', { v: 1 }); toast('SYNC apagado'); return; }
  if (!st.track || !bpmBase()) { toast('Necesito el BPM de la rola'); return; }
  const m = master();
  if (!m) { toast('Sin master: activa MIDI IN o Link en Ajustes'); return; }
  st.sync = true; st.syncJump = true; toast('SYNC con ' + m.name + ' · ' + m.bpm.toFixed(1));
}
function tap() {
  popBtn('L2');
  const t = now();
  st.tapTimes = st.tapTimes.filter(x => t - x < 2200); st.tapTimes.push(t);
  if (st.tapTimes.length >= 3 && st.track) {
    const ts = st.tapTimes, d = (ts[ts.length - 1] - ts[0]) / (ts.length - 1);
    let b = 60000 / d / rate();
    st.track.bpmTap = Math.round(b * 10) / 10;
    if (st.track.offset == null) st.track.offset = posNow() % (60 / st.track.bpmTap);
    toast('TAP ' + (st.track.bpmTap * rate()).toFixed(1) + ' BPM');
  } else toast('Sigue tocando L2…');
}
function bpmAuto() { if (st.track) { st.track.bpmTap = null; st.tapTimes = []; toast('BPM automático'); } }

// ───────────────────────── botones ─────────────────────────
const BUTTONS = ['UP', 'DOWN', 'LEFT', 'RIGHT', 'A', 'B', 'X', 'Y', 'L1', 'R1', 'L2', 'R2', 'SELECT', 'START'];
const KEYMAP = {
  ArrowUp: 'UP', ArrowDown: 'DOWN', ArrowLeft: 'LEFT', ArrowRight: 'RIGHT',
  KeyW: 'UP', KeyS: 'DOWN', KeyA: 'LEFT', KeyD: 'RIGHT',
  KeyL: 'A', KeyK: 'B', KeyI: 'X', KeyJ: 'Y',
  KeyQ: 'L1', Digit1: 'L2', KeyO: 'R1', Digit0: 'R2',
  ShiftLeft: 'SELECT', ShiftRight: 'SELECT', Tab: 'SELECT', Enter: 'START', Space: 'START',
};
const KEYLABEL = { UP: '↑ / W', DOWN: '↓ / S', LEFT: '← / A', RIGHT: '→ / D', A: 'L', B: 'K', X: 'I', Y: 'J', L1: 'Q', L2: '1', R1: 'O', R2: '0', SELECT: 'Shift', START: 'Enter' };
const held = {};      // nombre -> { t, shift }
let selUsed = false;
const shift = () => !!held.SELECT;

function press(b) {
  if (held[b]) return;
  held[b] = { t: now(), shift: shift() && b !== 'SELECT' };
  st.lastRaw = b;
  if (st.splash) { if (now() - st.splashT > 300) startApp(); return; }
  if (b === 'SELECT') { selUsed = false; return; }
  if (held.SELECT) selUsed = true;
  if (st.sub === 'test') { if (b === 'START') st.sub = null; return; }
  if (b === 'START') { if (shift()) toast('En la Brick: SELECT + START sale de MKPLAY'); else togglePlay(); return; }
  if (st.screen === 'deck') deckPress(b);
  else if (st.screen === 'musica') libPress(b);
  else if (st.screen === 'ajustes') setPress(b);
  else if (st.screen === 'info') { if (b === 'Y') { st.sub = 'test'; } else if (b === 'B') st.screen = 'deck'; }
}
function release(b) {
  const h = held[b]; delete held[b];
  if (!h) return;
  if (b === 'SELECT') {
    if (!selUsed && now() - h.t < 600 && !st.splash && !st.sub) nextScreen();
    return;
  }
  if (st.screen !== 'deck') return;
  if (b === 'A' && !h.shift) cueRelease();
  const hi = HOT_KEYS.indexOf(b);
  if (hi >= 0 && h.shift) hotRelease(hi);
  if ((b === 'LEFT' || b === 'RIGHT') && !h.shift) { st.bend = 1; deck('bend', { v: 1 }); }
}
function nextScreen() {
  const i = SCREENS.indexOf(st.screen);
  st.screen = SCREENS[(i + 1) % SCREENS.length];
  st.confirm = null; st.bend = 1; deck('bend', { v: 1 });
}
function deckPress(b) {
  const sh = shift();
  const hi = HOT_KEYS.indexOf(b);
  if (sh) {
    if (hi >= 0) { hotPress(hi); return; }
    switch (b) {
      case 'UP': st.zoom = clamp(st.zoom - 1, 0, ZOOMS.length - 1); toast('Zoom ' + ZOOMS[st.zoom] + ' s'); break;
      case 'DOWN': st.zoom = clamp(st.zoom + 1, 0, ZOOMS.length - 1); toast('Zoom ' + ZOOMS[st.zoom] + ' s'); break;
      case 'L1': beatJump(-1); break;
      case 'R1': beatJump(1); break;
      case 'R2': setPitch(0, true); popBtn('R2'); toast('Pitch a 0'); break;
      case 'L2': toast('Borrar: mantén SHIFT + L2 y toca la letra'); break;
    }
    return;
  }
  switch (b) {
    case 'A': cuePress(); break;
    case 'B': loopToggle(); break;
    case 'X': toggleReverse(); break;
    case 'Y': toggleSync(); break;
    case 'UP': setPitch(st.pitch + cfg.pitchStep, true); popBtn('UP'); break;
    case 'DOWN': setPitch(st.pitch - cfg.pitchStep, true); popBtn('DOWN'); break;
    case 'L1': loopSize(-1); break;
    case 'R1': loopSize(1); break;
    case 'L2': tap(); break;
    case 'R2': toggleKeylock(); break;
  }
}
// acciones que se repiten mientras mantienes
function holdTick() {
  const t = now();
  if (st.screen === 'deck' && st.track && !st.splash && !st.sub) {
    for (const b of ['UP', 'DOWN']) {
      const h = held[b]; if (!h || h.shift) continue;
      const age = t - h.t;
      if (age > 350) { h.last = h.last || 0; if (t - h.last > 70) { h.last = t; const k = age > 1500 ? 5 : 1; setPitch(st.pitch + (b === 'UP' ? 1 : -1) * cfg.pitchStep * k, true); } }
    }
    for (const b of ['LEFT', 'RIGHT']) {
      const h = held[b]; if (!h) continue;
      const d = b === 'RIGHT' ? 1 : -1, age = t - h.t;
      if (h.shift) {   // buscar
        h.last = h.last || 0;
        if (t - h.last > 60) { h.last = t; seek(posNow() + d * Math.min(4, 0.3 + age / 600)); }
      } else {         // pitch bend (empujar)
        const amt = cfg.bendAmt / 100 * Math.min(1, 0.4 + age / 700);
        const v = 1 + d * amt;
        if (Math.abs(v - st.bend) > 0.002) { st.bend = v; deck('bend', { v }); }
      }
    }
    const l2 = held.L2;
    if (l2 && !l2.shift && !l2.long && t - l2.t > 900) { l2.long = true; bpmAuto(); }
  }
  for (const b of ['UP', 'DOWN']) {   // repetición en listas
    const h = held[b]; if (!h || (st.screen !== 'musica' && st.screen !== 'ajustes')) continue;
    if (t - h.t > 380) { h.last = h.last || 0; if (t - h.last > 90) { h.last = t; (st.screen === 'musica' ? libPress : setPress)(b, true); } }
  }
}
// teclado
const keysDown = new Set();
window.addEventListener('keydown', e => {
  const b = KEYMAP[e.code]; if (!b) return;
  e.preventDefault();
  if (e.repeat || keysDown.has(e.code)) return;
  keysDown.add(e.code); press(b);
});
window.addEventListener('keyup', e => {
  const b = KEYMAP[e.code]; if (!b) return;
  e.preventDefault(); keysDown.delete(e.code);
  if (![...keysDown].some(c => KEYMAP[c] === b)) release(b);
});
window.addEventListener('blur', () => { for (const b of Object.keys(held)) release(b); keysDown.clear(); });
// gamepad (mapeo estándar por posición: abajo=B, derecha=A, izquierda=Y, arriba=X, como en la Brick)
const PADMAP = { 0: 'B', 1: 'A', 2: 'Y', 3: 'X', 4: 'L1', 5: 'R1', 6: 'L2', 7: 'R2', 8: 'SELECT', 9: 'START', 12: 'UP', 13: 'DOWN', 14: 'LEFT', 15: 'RIGHT' };
const padState = {};
function pollPads() {
  const pads = navigator.getGamepads ? navigator.getGamepads() : [];
  for (const p of pads) {
    if (!p) continue;
    for (const [i, b] of Object.entries(PADMAP)) {
      const on = !!(p.buttons[i] && (p.buttons[i].pressed || p.buttons[i].value > 0.5));
      const k = p.index + ':' + i;
      if (on !== !!padState[k]) { padState[k] = on; on ? press(b) : release(b); }
    }
  }
}

// ───────────────────────── pantalla MÚSICA ─────────────────────────
const fileInput = document.getElementById('files');
fileInput.addEventListener('change', () => { addFiles(fileInput.files); fileInput.value = ''; });
function openPicker() { try { fileInput.click(); } catch (e) { toast('Arrastra archivos a la ventana'); } }
function libPress(b, rep) {
  const n = st.lib.length;
  if (b === 'UP') { if (n) st.libSel = (st.libSel - 1 + n) % n; return; }
  if (b === 'DOWN') { if (n) st.libSel = (st.libSel + 1) % n; return; }
  if (rep) return;
  if (b === 'X') { openPicker(); return; }
  if (b === 'B') { st.screen = 'deck'; return; }
  if (!n) { if (b === 'A') openPicker(); return; }
  const it = st.lib[st.libSel];
  if (b === 'A') {
    if (st.playing && !(st.confirm && st.confirm.k === 'load' && now() - st.confirm.t < 2500)) { st.confirm = { k: 'load', t: now() }; toast('Está sonando: A otra vez para cargar'); return; }
    st.confirm = null; loadTrack(it);
  }
  if (b === 'Y') {
    if (st.track && st.track.item === it) { toast('Esa rola está en el deck'); return; }
    st.lib.splice(st.libSel, 1); st.libSel = clamp(st.libSel, 0, Math.max(0, st.lib.length - 1)); toast('Quitada de la lista');
  }
}
window.addEventListener('dragover', e => { e.preventDefault(); st.dragOver = true; });
window.addEventListener('dragleave', e => { if (e.target === document.documentElement || e.clientX <= 0 || e.clientY <= 0) st.dragOver = false; });
window.addEventListener('drop', e => { e.preventDefault(); st.dragOver = false; if (!st.started) return; if (addFiles(e.dataTransfer.files) && st.screen !== 'deck') st.screen = 'musica'; });

// ───────────────────────── pantalla AJUSTES ─────────────────────────
const onoff = v => v ? 'Sí' : 'No';
const SETTINGS = [
  { k: 'pitchRange', name: 'Rango de pitch', vals: [6, 8, 10, 16, 50], fmt: v => '±' + v + ' %', desc: 'Hasta dónde sube o baja la velocidad con ↑ ↓. Para house ±8 % alcanza; ±50 % para jugar.' },
  { k: 'pitchStep', name: 'Paso del pitch', vals: [0.02, 0.05, 0.1, 0.5], fmt: v => v + ' %', desc: 'Cuánto cambia el pitch con cada toque de ↑ ↓. Si mantienes el botón, va más rápido.' },
  { k: 'bendAmt', name: 'Fuerza del empujón', vals: [2, 4, 8], fmt: v => '±' + v + ' %', desc: 'Qué tan fuerte empujan ← → para emparejar los beats a mano (como tocar el plato).' },
  { k: 'hotGate', name: 'Hotcues', vals: [false, true], fmt: v => v ? 'Con gate' : 'Sin gate', desc: 'Sin gate: el hotcue salta y sigue sonando. Con gate: suena solo mientras lo mantienes y al soltar regresa al punto.' },
  { k: 'quantize', name: 'Cuantizar', vals: [true, false], fmt: onoff, desc: 'El CUE, los hotcues, los loops y los saltos caen justo en el beat y no se pierde el ritmo.' },
  { k: 'keyStyle', name: 'Notación de key', vals: ['openkey', 'camelot', 'clasica'], fmt: v => ({ openkey: 'Open Key (1m)', camelot: 'Camelot (8A)', clasica: 'Clásica (Am)' })[v], desc: 'Open Key: números vecinos mezclan bien (5m con 4m, 6m y 5d). Camelot es lo mismo con otros números.' },
  { k: 'bpmRange', name: 'Rango de BPM', vals: ['auto', '60-120', '70-140', '80-160', '90-180'], fmt: v => v === 'auto' ? 'Automático' : v.replace('-', '–'), desc: 'Si una rola sale al doble o a la mitad, elige el rango de tu género. House 80–160, lo-fi y hip-hop 60–120.' },
  { k: 'timeMode', name: 'Tiempo', vals: ['restante', 'transcurrido'], fmt: v => v === 'restante' ? 'Restante' : 'Transcurrido', desc: 'Qué reloj ves en grande: lo que falta para que acabe la rola o lo que lleva.' },
  { k: 'autoCue', name: 'CUE automático', vals: [true, false], fmt: onoff, desc: 'Al cargar una rola nueva, el CUE se pone en el primer sonido.' },
  { k: 'midiIn', name: 'MIDI clock IN', vals: () => [''].concat(midiNames('in')), fmt: v => v || 'Apagado', desc: 'Recibe el clock de otro equipo por USB‑C. Con Y (SYNC) el deck sigue su tempo y su beat.' },
  { k: 'midiInTransport', name: 'Start/Stop del MIDI IN', vals: [true, false], fmt: onoff, desc: 'El Start y el Stop del equipo maestro también dan play y pausa aquí.' },
  { k: 'midiOut', name: 'MIDI clock OUT', vals: () => ['', '*'].concat(midiNames('out')), fmt: v => v === '*' ? 'Todos los puertos' : v || 'Apagado', desc: 'Manda clock (24 ppqn) pegado al beat de la rola: tu caja de ritmos o tu 303 tocan a tempo con el deck.' },
  { k: 'midiOutTransport', name: 'Mandar Start/Stop', vals: [true, false], fmt: onoff, desc: 'Al dar play o pausa, también arranca o para el equipo conectado.' },
  { k: 'link', name: 'Ableton Link', vals: [false, 'seguir', 'guiar'], fmt: v => v === 'guiar' ? 'Guiar' : v ? 'Seguir' : 'Apagado', desc: 'Sincroniza por WiFi con Ableton, otra Brick o apps con Link (necesita el puente link_bridge.py). Seguir: con Y (SYNC) el deck se pega a la sesión. Guiar: la sesión toma el tempo de este deck.' },
  { k: '_test', name: 'Probar botones', action: () => { st.sub = 'test'; }, desc: 'Muestra qué botón estás presionando. START para salir.' },
  { k: '_reset', name: 'Valores de fábrica', action: () => {
      if (!(st.confirm && st.confirm.k === 'reset' && now() - st.confirm.t < 2500)) { st.confirm = { k: 'reset', t: now() }; toast('A otra vez para confirmar'); return; }
      Object.assign(cfg, DEFAULTS); saveCfg(); applyCfg(); st.confirm = null; toast('Listo: valores de fábrica');
    }, desc: 'Regresa todos los ajustes a como venían.' },
];
function setPress(b, rep) {
  const n = SETTINGS.length;
  if (b === 'UP') { st.setSel = (st.setSel - 1 + n) % n; return; }
  if (b === 'DOWN') { st.setSel = (st.setSel + 1) % n; return; }
  if (rep) return;
  if (b === 'B') { st.screen = 'deck'; return; }
  const s = SETTINGS[st.setSel];
  if (s.action) { if (b === 'A') s.action(); return; }
  if (b === 'LEFT' || b === 'RIGHT' || b === 'A') {
    const vals = typeof s.vals === 'function' ? s.vals() : s.vals;
    let i = vals.indexOf(cfg[s.k]); if (i < 0) i = 0;
    i = (i + (b === 'LEFT' ? -1 : 1) + vals.length) % vals.length;
    cfg[s.k] = vals[i]; saveCfg(); applyCfg(s.k);
  }
}
function applyCfg(k) {
  if (!k || k === 'pitchRange') setPitch(st.pitch, false);
  if (!k || k === 'midiIn' || k === 'midiOut') bindMidi();
  if (!k || k === 'link') { if (cfg.link) linkConnect(); else linkClose(); }
  if (k === 'midiOut' && !cfg.midiOut) midiOutStop();
}

// ───────────────────────── MIDI (USB‑C) ─────────────────────────
let midi = null, midiErr = '';
const mIn = { times: [], ticks: 0, last: 0, start: false, bpm: null, flash: 0 };
const mOut = { running: false, k: 0, needStart: false, flash: 0, lastBeatAt: 0 };
async function initMidi() {
  if (!navigator.requestMIDIAccess) { midiErr = 'Este navegador no tiene MIDI (usa Chrome)'; return; }
  try { midi = await navigator.requestMIDIAccess({ sysex: false }); midi.onstatechange = bindMidi; bindMidi(); }
  catch (e) { midiErr = 'Sin permiso de MIDI'; }
}
function midiNames(dir) { if (!midi) return []; const m = dir === 'in' ? midi.inputs : midi.outputs; return [...m.values()].map(p => p.name); }
function bindMidi() {
  if (!midi) return;
  for (const p of midi.inputs.values()) p.onmidimessage = cfg.midiIn && p.name === cfg.midiIn ? onMidiIn : null;
}
function outPorts() {
  if (!midi || !cfg.midiOut) return [];
  return [...midi.outputs.values()].filter(p => cfg.midiOut === '*' || p.name === cfg.midiOut);
}
function midiSend(msg, at) { for (const p of outPorts()) try { p.send(msg, at); } catch (e) { } }
function onMidiIn(e) {
  const s = e.data[0], t = e.timeStamp || now();
  if (s === 0xF8) {
    mIn.ticks++; mIn.last = t; mIn.times.push(t); if (mIn.times.length > 72) mIn.times.shift();
    if (mIn.ticks % 24 === 0) mIn.flash = t;
    const n = mIn.times.length;
    if (n >= 12) { const iv = (mIn.times[n - 1] - mIn.times[0]) / (n - 1); const b = 60000 / (iv * 24); mIn.bpm = mIn.bpm ? mIn.bpm * 0.85 + b * 0.15 : b; }
  } else if (s === 0xFA) { mIn.ticks = 0; mIn.start = true; mIn.last = t; if (cfg.midiInTransport && st.track && !st.playing) { seek(st.cue); play(); } }
  else if (s === 0xFB) { mIn.start = true; if (cfg.midiInTransport && st.track && !st.playing) play(); }
  else if (s === 0xFC) { if (cfg.midiInTransport && st.playing) pause(); }
  else if (s === 0xF2) { mIn.ticks = ((e.data[2] << 7) | e.data[1]) * 6; mIn.start = true; }
}
const midiInAlive = () => cfg.midiIn && mIn.bpm && now() - mIn.last < 500;
// clock OUT: cada tick cae donde la rola llega a ese 1/24 de beat (incluye la latencia de salida)
function midiOutTick() {
  if (!outPorts().length) { mOut.running = false; return; }
  const t = now(), bl = beatLen(), sp = speed();
  if (!st.playing || !st.track || !bl || sp <= 0 || !rep || !rep.run) return;
  const tk = bl / 24, off = gridOff(), p = posNow(t);
  if (!mOut.running) { mOut.k = Math.ceil((p - off) / bl - 1e-6) * 24; mOut.running = true; mOut.needStart = true; }
  let tp = off + mOut.k * tk;
  if (tp < p - 2 * tk || tp > p + bl * 1.05) { mOut.k = Math.ceil((p - off) / tk); }   // hubo salto (cue, loop, hotcue)
  for (let guard = 0; guard < 96; guard++) {
    tp = off + mOut.k * tk;
    const at = t + (tp - p) / sp * 1000;
    if (at > t + 50) break;
    const when = Math.max(at, t);
    if (mOut.needStart) {
      if (mOut.k % 24 !== 0) { mOut.k++; continue; }
      if (cfg.midiOutTransport) midiSend([0xFA], when);
      mOut.needStart = false;
    }
    midiSend([0xF8], when);
    if (mOut.k % 24 === 0) mOut.flash = when;
    mOut.k++;
  }
}
function midiOutStop() { if (mOut.running && cfg.midiOutTransport) midiSend([0xFC]); mOut.running = false; }

// ───────────────────────── Ableton Link (WiFi, vía puente) ─────────────────────────
const lk = { ws: null, ok: false, peers: 0, tempo: null, beat: null, at: 0, lastPub: 0, retry: null, flashBeat: -1, flash: 0 };
function linkConnect() {
  if (!cfg.link || lk.ws) return;
  clearTimeout(lk.retry);
  try { lk.ws = new WebSocket(cfg.linkUrl); } catch (e) { lk.ws = null; return; }
  lk.ws.onopen = () => { lk.ok = true; toast('Link conectado'); };
  lk.ws.onmessage = e => {
    try { const m = JSON.parse(e.data); if (m.t === 'state') { lk.tempo = m.tempo; lk.beat = m.beat; lk.peers = m.peers; lk.at = now(); } } catch (err) { }
  };
  lk.ws.onclose = () => { const was = lk.ok; lk.ok = false; lk.ws = null; if (was) toast('Link desconectado'); if (cfg.link) lk.retry = setTimeout(linkConnect, 3000); };
  lk.ws.onerror = () => { };
}
function linkClose() { cfg.link = false; clearTimeout(lk.retry); if (lk.ws) lk.ws.close(); lk.ws = null; lk.ok = false; }
const linkBeatNow = () => lk.beat == null ? null : lk.beat + (now() - lk.at) / 1000 * lk.tempo / 60;
function linkPublish(force) {   // modo Guiar: la sesión toma el tempo del deck (nunca mientras estás en SYNC)
  if (!lk.ok || cfg.link !== 'guiar' || st.sync || !st.playing || !bpmNow()) return;
  const b = Math.round(bpmNow() * 100) / 100;
  if (force || Math.abs(b - lk.lastPub) > 0.005) { lk.lastPub = b; try { lk.ws.send(JSON.stringify({ t: 'tempo', bpm: b })); } catch (e) { } }
}

// ───────────────────────── SYNC (seguir al master) ─────────────────────────
function master() {
  if (lk.ok && lk.tempo) return { name: 'Link', bpm: lk.tempo, beat: linkBeatNow() };
  if (midiInAlive()) {
    let beat = null;
    if (mIn.start) { const iv = 60000 / (mIn.bpm * 24); beat = (mIn.ticks + (now() - mIn.last) / iv) / 24; }
    return { name: 'MIDI', bpm: mIn.bpm, beat };
  }
  return null;
}
function syncTick() {
  if (!st.sync) return;
  const m = master(), base = bpmBase();
  if (!m || !base) { st.sync = false; st.nudge = 1; deck('nudge', { v: 1 }); toast('Se perdió el master: SYNC apagado'); return; }
  const want = (m.bpm / base - 1) * 100;
  if (Math.abs(want) > cfg.pitchRange) { if (!st.syncWarn) toast('El master está fuera de tu rango de pitch'); st.syncWarn = true; }
  else st.syncWarn = false;
  if (Math.abs(want - st.pitch) > 0.004) setPitch(want, false);
  // fase: acerca el beat de la rola al beat del master (corrección suave)
  let nudge = 1;
  if (m.beat != null && st.playing && !st.reverse && st.track.offset != null) {
    let err = m.beat - beatIdx(posNow()); err -= Math.round(err);
    if (st.syncJump) { st.syncJump = false; if (Math.abs(err) > 0.04) { seek(posNow() + err * beatLen()); return; } }   // primero salta al beat
    if (Math.abs(err) > 0.005) nudge = 1 + clamp(err * 0.3, -0.04, 0.04);                                        // luego lo sostiene
  }
  if (Math.abs(nudge - st.nudge) > 0.0005) { st.nudge = nudge; deck('nudge', { v: nudge }); }
}

// ───────────────────────── dibujo ─────────────────────────
function bob() { const dt = now() - st.bobT; if (!st.bobT || dt > 160) return 0; const k = 1 - dt / 160; return -5 * k * k; }
function header(title, sub, noFace) {
  rect(0, 0, LW, 46, YEL);
  const tx = noFace ? 14 : 54;
  if (!noFace) face(6, 3 + bob(), 40, INK);
  txt(F.DISP, tx, 3, fit(F.DISP, title, 384 - tx), INK);
  if (sub) txt(F.SMALL, tx + 1, 29, fit(F.SMALL, sub, 384 - tx), INK, 0.75);
  const b = bpmNow();
  txtR(F.DISP, LW - 50, 3, b ? (Math.abs(b - Math.round(b)) < 0.05 ? Math.round(b) + '' : b.toFixed(1)) : '---', INK);
  txtR(F.SMALL, LW - 50, 29, 'bpm', INK, 0.75);
  const pp = st.pop.START && now() - st.pop.START < 140 ? 2 : 0;
  disc(LW - 25, 23, 15 + pp, INK);
  if (st.playing) { rect(LW - 30, 16, 4, 14, YEL); rect(LW - 23, 16, 4, 14, YEL); }
  else tri(LW - 29, 15, LW - 29, 31, LW - 16, 23, YEL);
}
function footer(hints) {
  const y = LH - 18;
  if (now() < st.toastUntil) txt(F.UIB, 12, y - 2, fit(F.UIB, st.toast, 440), YEL);
  else txt(F.SMALL, 12, y, fit(F.SMALL, hints, 448), PAPER, 0.6);
  const cur = SCREENS.indexOf(st.screen);
  for (let i = 0; i < 4; i++) disc(LW - 50 + i * 12, y + 6, i === cur ? 3.5 : 2.5, i === cur ? YEL : PAPER, i === cur ? 1 : 0.35);
}
function pill(x, y, label, on, flash) {
  const w = tw(F.SMALLB, label) + (flash !== undefined ? 22 : 14);
  if (on) rrect(x, y, w, 15, 7.5, YEL); else rrect(x, y, w, 15, 7.5, PAPER, 0.1);
  txt(F.SMALLB, x + 7, y + 3, label, on ? INK : PAPER, on ? 1 : 0.5);
  if (flash !== undefined) disc(x + w - 9, y + 7.5, 3, on ? INK : YEL, flash ? 1 : 0.25);
  return w;
}
const keyText = k => MKA.notation(k, cfg.keyStyle);

function drawDeck() {
  const t = st.track, p = posNow(), b = bpmNow();
  if (t && st.playing && beatLen()) { const bi = Math.floor(beatIdx(p)); if (bi !== st.lastBeat) { st.lastBeat = bi; st.bobT = now(); } }
  header(t ? t.title || t.name : 'Sin rola', t ? (t.artist || (t.sr / 1000).toFixed(1) + ' kHz') + '   ' + fmtLen(t.dur) : 'SELECT → Música para cargar una', true);

  // ── tiempo ──
  const rem = cfg.timeMode === 'restante';
  const tv = t ? (rem ? t.dur - p : p) : 0;
  txt(F.SMALL, 14, 54, rem ? 'restante' : 'transcurrido', PAPER, 0.55);
  const m = Math.floor(tv / 60), s = Math.floor(tv % 60), d = Math.floor((tv % 1) * 10);
  const main = (rem && t ? '-' : '') + m + ':' + String(s).padStart(2, '0');
  txt(F.BIG, 12, 64, main, t ? PAPER : PAPER, t ? 1 : 0.3);
  txt(F.DISP, 16 + tw(F.BIG, main), 75, '.' + d, PAPER, t ? 0.5 : 0.2);

  // ── tarjeta de KEY ──
  const kx = 196, ky = 56, kw = 120, kh = 46;
  rrect(kx, ky, kw, kh, 14, YEL);
  if (!t) { txtC(F.DISP, LW / 2, ky + 6, '--', INK, 0.5); txtC(F.SMALL, LW / 2, ky + 30, 'key', INK, 0.6); }
  else if (t.key == null) { txtC(F.DISP, LW / 2, ky + 6, t.analyzing ? '···' : '--', INK, 0.6); txtC(F.SMALL, LW / 2, ky + 30, t.analyzing ? 'escuchando la rola…' : 'sin key', INK, 0.7); }
  else {
    const semis = st.keylock ? 0 : Math.round(12 * Math.log2(rate()));
    const k = MKA.transpose(t.key, semis);
    txtC(F.DISP, LW / 2, ky + 5, keyText(k), INK);
    txtC(F.SMALL, LW / 2, ky + 30, MKA.longName(k) + (semis ? (semis > 0 ? '  (+' : '  (') + semis + ' st)' : ''), INK, 0.75);
  }

  // ── pitch ──
  if (st.bend !== 1) txtR(F.SMALLB, 500, 54, 'bend ' + (st.bend > 1 ? '+' : '−') + (Math.abs(st.bend - 1) * 100).toFixed(1) + ' %', YEL);
  else txtR(F.SMALL, 500, 54, 'pitch ±' + cfg.pitchRange + ' %', PAPER, 0.55);
  const ps = (st.pitch >= 0 ? '+' : '−') + Math.abs(st.pitch).toFixed(2) + ' %';
  txtR(F.DISP, 500, 64, ps, st.pitch === 0 ? PAPER : YEL);
  const N = 25, fx0 = 384, fx1 = 500, cy = 96, v = st.pitch / cfg.pitchRange;
  for (let i = 0; i < N; i++) {
    const u = i / (N - 1) * 2 - 1, x = fx0 + (fx1 - fx0) * i / (N - 1);
    const on = v >= 0 ? u >= 0 && u <= v + 1e-6 : u <= 0 && u >= v - 1e-6;
    const center = i === (N - 1) / 2;
    disc(x, cy, center ? 2.6 : on ? 2.2 : 1.5, on && st.pitch !== 0 ? YEL : PAPER, on && st.pitch !== 0 ? 1 : center ? 0.8 : 0.25);
  }
  disc(fx0 + (fx1 - fx0) * (v + 1) / 2, cy, 4, PAPER);
  if (st.bend !== 1) { const vb = clamp((st.pitch + (st.bend - 1) * 100) / cfg.pitchRange, -1.15, 1.15); disc(fx0 + (fx1 - fx0) * (vb + 1) / 2, cy, 3, YEL); }

  // ── estado (pastillas) ──
  let x = 14; const py = 108;
  // contador del compás (1 2 3 4), como en un CDJ
  const bb = t && beatLen() && t.offset != null ? ((Math.floor(beatIdx(p) + 1e-6) % 4) + 4) % 4 : -1;
  for (let i = 0; i < 4; i++) rrect(x + i * 15, py + 4, 12, 7, 2, i === bb ? YEL : PAPER, i === bb ? 1 : 0.18);
  x += 4 * 15 + 8;
  if (cfg.quantize) x += pill(x, py, 'Q', true) + 5;
  // MIDI / Link a la derecha
  const right = [];
  const fl = ts => now() - ts < 90;
  if (cfg.midiIn) right.push(['MIDI IN', midiInAlive(), fl(mIn.flash)]);
  if (cfg.midiOut) right.push(['MIDI OUT', mOut.running, fl(mOut.flash)]);
  if (cfg.link) { const lb = linkBeatNow(); if (lb != null && Math.floor(lb) !== lk.flashBeat) { lk.flashBeat = Math.floor(lb); lk.flash = now(); } right.push([(cfg.link === 'guiar' ? 'LINK ▲' : 'LINK') + (lk.ok ? ' ' + lk.peers : ''), lk.ok, fl(lk.flash)]); }
  let rx = 500;
  for (let i = right.length - 1; i >= 0; i--) { const [l, on, f] = right[i]; const w = tw(F.SMALLB, l) + 22; rx -= w; pill(rx, py, l, on, f); rx -= 5; }

  drawWave(t, p);
  drawOverview(t, p);
  drawControls(t);

  footer(shift() ? 'SHIFT   A B X Y hotcues   ←→ buscar   ↑↓ zoom   L1 R1 saltar   R2 pitch 0   L2 + letra borra'
    : '↑↓ pitch   mantén SELECT = SHIFT   toca SELECT = otra pantalla');
}
function fmtLen(s) { return Math.floor(s / 60) + ':' + String(Math.floor(s % 60)).padStart(2, '0'); }

function drawWave(t, p) {
  const y0 = 130, h = 84, cy = y0 + h / 2;
  rect(0, y0, LW, h, PAPER, 0.04);
  if (!t) {
    for (let x = 8; x < LW; x += 8) disc(x, cy, 1, PAPER, 0.25);
    txtC(F.UI, LW / 2, cy - 22, 'Carga una rola para empezar', PAPER, 0.6);
    txtC(F.SMALL, LW / 2, cy + 12, 'SELECT → Música  ·  o arrastra archivos aquí', PAPER, 0.4);
    return;
  }
  const win = ZOOMS[st.zoom], pps = LW / win, t0 = p - win / 2, bps = t.sr / t.blk;
  const bl = beatLen(), off = gridOff();
  // grid: línea suave por compás, punto por beat
  if (bl && t.offset != null) {
    const k0 = Math.ceil((t0 - off) / bl), k1 = Math.floor((t0 + win - off) / bl);
    if (k1 - k0 < 200) for (let k = k0; k <= k1; k++) {
      const x = (off + k * bl - t0) * pps, bar = ((k % 4) + 4) % 4 === 0;
      if (bar) rect(x - 0.25, y0, 0.5, h, PAPER, 0.12);
      disc(x, y0 + h - 4, bar ? 2.4 : 1.4, bar ? YEL : PAPER, bar ? 1 : 0.5);
    }
  }
  // loop
  if (st.loop.on) {
    const xa = (st.loop.a - t0) * pps, xb = (st.loop.b - t0) * pps;
    rect(xa, y0, xb - xa, h, YEL, 0.16); rect(xa - 0.5, y0, 1, h, YEL); rect(xb - 0.5, y0, 1, h, YEL);
  }
  // onda (1024 columnas reales)
  const cols = LW * S, dt = win / cols;
  for (let c = 0; c < cols; c++) {
    const ta = t0 + c * dt, tb = ta + dt;
    if (tb < 0 || ta > t.dur) continue;
    const ia = Math.max(0, Math.floor(ta * bps)), ib = Math.min(t.peaks.length, Math.ceil(tb * bps));
    let m = 0; for (let i = ia; i < ib; i++) if (t.peaks[i] > m) m = t.peaks[i];
    const hh = Math.max(0.5, m * (h / 2 - 8));
    const played = st.reverse ? ta > p : tb < p;
    rect(c / S, cy - hh, 1 / S, hh * 2, played ? PAPER : YEL, played ? 0.3 : 1);
  }
  // cue y hotcues
  const cx = (st.cue - t0) * pps;
  if (cx > -6 && cx < LW + 6) tri(cx - 5, y0, cx + 5, y0, cx, y0 + 7, PAPER);
  st.hot.forEach((hc, i) => {
    if (hc == null) return; const x = (hc - t0) * pps; if (x < -8 || x > LW + 8) return;
    rect(x - 0.5, y0, 1, h, YEL, 0.7); disc(x, y0 + 9, 7, YEL); txtC(F.SMALLB, x, y0 + 4, String(i + 1), INK);
  });
  // cabezal
  rect(LW / 2 - 0.75, y0 - 2, 1.5, h + 4, PAPER);
  tri(LW / 2 - 5, y0 - 4, LW / 2 + 5, y0 - 4, LW / 2, y0 + 2, PAPER);
  tri(LW / 2 - 5, y0 + h + 4, LW / 2 + 5, y0 + h + 4, LW / 2, y0 + h - 2, PAPER);
  if (t.analyzing) txt(F.SMALL, 8, y0 + 4, 'analizando BPM y key…', PAPER, 0.7);
}
function drawOverview(t, p) {
  const x0 = 12, w = LW - 24, y0 = 222, h = 18;
  rrect(x0, y0, w, h, 6, PAPER, 0.08);
  if (!t) return;
  const n = t.ov.length, px = p / t.dur;
  if (st.loop.on) rect(x0 + st.loop.a / t.dur * w, y0, (st.loop.b - st.loop.a) / t.dur * w, h, YEL, 0.25);
  for (let i = 0; i < n; i++) {
    const v = t.ov[i] * (h / 2 - 2), x = x0 + (i + 0.5) / n * w;
    const played = st.reverse ? i / n > px : i / n < px;
    rect(x - 0.4, y0 + h / 2 - v, 0.8, v * 2, played ? PAPER : YEL, played ? 0.35 : 0.9);
  }
  tri(x0 + st.cue / t.dur * w - 4, y0 - 1, x0 + st.cue / t.dur * w + 4, y0 - 1, x0 + st.cue / t.dur * w, y0 + 5, PAPER);
  st.hot.forEach((hc, i) => { if (hc == null) return; const x = x0 + hc / t.dur * w; disc(x, y0 + h + 6, 5, YEL); txtC(F.SMALLB, x, y0 + h + 1.5, String(i + 1), INK); });
  rect(x0 + px * w - 1, y0 - 3, 2, h + 6, PAPER);
}
// ───────── controles del deck: botones de verdad, con la tecla de la Brick que los acciona ─────────
function popScale(k) { const t = st.pop[k]; if (!t) return 0; const d = now() - t; return d > 220 ? 0 : 3 * (1 - d / 220); }
function chip(cx, y, label, hi, a = 1) {   // etiqueta de tecla, como la serigrafía de un botón
  const w = tw(F.SMALLB, label) + 8;
  rrect(cx - w / 2, y, w, 12, 3, hi ? YEL : PAPER, hi ? a : 0.16 * a);
  txtC(F.SMALLB, cx, y + 1.5, label, hi ? INK : PAPER, hi ? a : 0.75 * a);
}
function button(x, y, w, h, label, on, key, opts = {}) {
  const pp = opts.pop || 0, a = opts.dim ? 0.35 : 1;
  if (on) rrect(x - pp, y - pp, w + pp * 2, h + pp * 2, 7, YEL, a);
  else { rrect(x - pp, y - pp, w + pp * 2, h + pp * 2, 7, PAPER, 0.08 * a); rrectStroke(x - pp + 0.5, y - pp + 0.5, w + pp * 2 - 1, h + pp * 2 - 1, 7, 1, PAPER, 0.18 * a); }
  const kw = key ? tw(F.SMALLB, key) + 8 : 0;
  txt(F.SMALLB, x + 7, y + h / 2 - 5, label, on ? INK : PAPER, (on ? 1 : 0.85) * a);
  if (key) { rrect(x + w - kw - 4, y + h / 2 - 6, kw, 12, 3, on ? INK : PAPER, (on ? 0.85 : 0.16) * a); txtC(F.SMALLB, x + w - 4 - kw / 2, y + h / 2 - 4.5, key, on ? YEL : PAPER, (on ? 1 : 0.75) * a); }
}
function drawControls(t) {
  const sh = shift(), del = sh && held.L2, blink = Math.floor(now() / 400) % 2 === 0;
  // ── CUE y PLAY (redondos, como en un CDJ) ──
  const p = posNow(), atCue = t && !st.playing && Math.abs(p - st.cue) < 0.05;
  const cueLit = st.cuePreview || atCue, cueBlink = t && !st.playing && !atCue;
  const cx = 34, px = 87, cy = 284, r = 22;
  const rc = r + popScale('A'), rp = r + popScale('START');
  if (cueLit) disc(cx, cy, rc, YEL); else ring(cx, cy, rc, 2.5, YEL, cueBlink && !blink ? 0.3 : 1);
  txtC(F.UIB, cx, cy - 7, 'CUE', cueLit ? INK : YEL);
  if (st.playing) disc(px, cy, rp, YEL); else ring(px, cy, rp, 2.5, YEL, t && !blink ? 0.3 : 1);
  const ic = st.playing ? INK : YEL;
  if (st.playing) { rect(px - 7, cy - 8, 5, 16, ic); rect(px + 2, cy - 8, 5, 16, ic); }
  else tri(px - 6, cy - 9, px - 6, cy + 9, px + 9, cy, ic);
  chip(cx, 314, 'A', false, sh ? 0.4 : 1);
  chip(px, 314, 'START', false);
  // ── HOT CUES ──
  txt(F.SMALLB, 122, 250, 'HOT CUE', sh ? YEL : PAPER, sh ? 1 : 0.55);
  if (del) txt(F.SMALL, 122 + tw(F.SMALLB, 'HOT CUE') + 6, 250, 'borrar: toca la letra', YEL);
  for (let i = 0; i < 4; i++) {
    const x = 122 + i * 50, y = 262, w = 44, h = 38, pp = popScale('h' + i), set = st.hot[i] != null;
    if (set) rrect(x - pp, y - pp, w + pp * 2, h + pp * 2, 8, YEL);
    else { rrect(x, y, w, h, 8, PAPER, 0.08); rrectStroke(x + 0.5, y + 0.5, w - 1, h - 1, 8, 1, PAPER, 0.18); }
    txtC(F.SMALLB, x + w / 2, y + 6, String(i + 1), set ? INK : PAPER, set ? 0.55 : 0.35);
    txtC(F.UIB, x + w / 2, y + 19, set ? (del ? 'borrar' : fmtLen(st.hot[i])) : '—', set ? INK : PAPER, set ? 1 : 0.3);
    if (st.gate === i) rrectStroke(x - 3, y - 3, w + 6, h + 6, 10, 1.5, PAPER);
    chip(x + w / 2, 305, '⇧' + HOT_KEYS[i], sh);
  }
  // ── LOOP ──
  const ly = 324, lh = 24, bs = LOOP_SIZES[st.loopIdx], jb = Math.max(1, bs);
  button(122, ly, 66, lh, 'LOOP', st.loop.on, 'B', { pop: popScale('B'), dim: sh });
  button(194, ly, 44, lh, sh ? '◀' + jb : '÷2', held.L1 && true, 'L1', { pop: popScale('L1') });
  txtC(F.UIB, 266, ly + 2, bs < 1 ? '1/' + (1 / bs) : String(bs), st.loop.on ? YEL : PAPER);
  txtC(F.SMALL, 266, ly + 15, sh ? 'salto' : bs === 1 ? 'beat' : 'beats', PAPER, 0.5);
  button(294, ly, 44, lh, sh ? jb + '▶' : '×2', held.R1 && true, 'R1', { pop: popScale('R1') });
  // ── funciones a la derecha ──
  const c1 = 348, c2 = 427, bw = 77;
  button(c1, 262, bw, 24, 'SYNC', st.sync, 'Y', { pop: popScale('Y'), dim: sh });
  button(c2, 262, bw, 24, sh ? 'PITCH 0' : 'KEY LOCK', !sh && st.keylock, 'R2', { pop: popScale('R2') });
  button(c1, 292, bw, 24, 'REV', st.reverse, 'X', { pop: popScale('X'), dim: sh });
  button(c2, 292, bw, 24, sh ? 'BORRAR' : 'TAP', sh ? del : !!(t && t.bpmTap), 'L2', { pop: popScale('L2') });
  // ── pitch bend (o búsqueda con SHIFT) ──
  const bl = held.LEFT && (sh ? held.LEFT.shift : !held.LEFT.shift), br = held.RIGHT && (sh ? held.RIGHT.shift : !held.RIGHT.shift);
  button(c1, ly, bw, lh, sh ? '◀◀' : '− BEND', !!bl, '←');
  button(c2, ly, bw, lh, sh ? '▶▶' : 'BEND +', !!br, '→');
}

function drawMusic() {
  header('Música', st.lib.length ? st.lib.length + (st.lib.length === 1 ? ' rola' : ' rolas') + (analyzing ? '   analizando…' : '') : 'tus rolas para esta sesión');
  if (!st.lib.length) {
    rrect(24, 90, LW - 48, 120, 16, YEL);
    txt(F.DISP, 44, 104, 'Todavía no hay rolas', INK);
    para(F.UI, 44, 136, LW - 96, 15, 'Arrastra canciones a esta ventana o presiona X (o A) para abrir archivos. En la Brick van a salir solas de /userdata/music.', INK, 0.85);
    footer('X abrir archivos   B volver al deck');
    return;
  }
  txtC(F.SMALL, 412, 54, 'BPM', PAPER, 0.6); txtC(F.SMALL, 470, 54, 'Key', PAPER, 0.6);
  const rows = 8, rh = 33, first = clamp(st.libSel - 3, 0, Math.max(0, st.lib.length - rows));
  for (let r = 0; r < rows && first + r < st.lib.length; r++) {
    const i = first + r, it = st.lib[i], y = 68 + r * rh, cur = i === st.libSel;
    if (cur) rrect(8, y - 3, LW - 16, rh - 3, 10, PAPER, 0.1);
    const loaded = st.track && st.track.item === it;
    if (loaded) disc(18, y + 13, 4, YEL);
    txt(F.UIB, 28, y, fit(F.UIB, it.title || it.name, 340), PAPER, cur ? 1 : 0.7);
    txt(F.UI, 28, y + 14, fit(F.UI, it.artist || it.name, 340), cur ? YEL : PAPER, cur ? 1 : 0.45);
    let bb = it.bpmRaw;
    if (bb && cfg.bpmRange !== 'auto') { const [lo, hi] = cfg.bpmRange.split('-').map(Number); while (bb < lo) bb *= 2; while (bb >= hi) bb /= 2; }
    txtC(F.UIB, 412, y + 6, it.busy ? '···' : bb ? (Math.abs(bb - Math.round(bb)) < 0.05 ? String(Math.round(bb)) : bb.toFixed(1)) : it.failed ? '×' : '–', PAPER, cur ? 1 : 0.7);
    txtC(F.UIB, 470, y + 6, it.key != null ? keyText(it.key) : it.busy ? '···' : '–', cur ? YEL : PAPER, cur ? 1 : 0.7);
  }
  footer('A cargar   X abrir archivos   Y quitar   B volver   ↑↓ elegir');
}

function drawSettings() {
  header('Ajustes', 'se guardan solos');
  const rows = 8, rh = 26, n = SETTINGS.length, first = clamp(st.setSel - 3, 0, n - rows);
  for (let r = 0; r < rows; r++) {
    const i = first + r, s = SETTINGS[i], y = 56 + r * rh, cur = i === st.setSel;
    if (cur) rrect(8, y - 2, LW - 16, rh - 3, 9, PAPER, 0.1);
    txt(F.UIB, 20, y + 4, s.name, PAPER, cur ? 1 : 0.7);
    if (!s.action) {
      const v = s.fmt(cfg[s.k]);
      const vw = tw(F.UIB, v);
      txtR(F.UIB, 476, y + 4, fit(F.UIB, v, 200), cur ? YEL : PAPER, cur ? 1 : 0.6);
      if (cur) { tri(476 - Math.min(vw, 200) - 14, y + 10, 476 - Math.min(vw, 200) - 8, y + 5, 476 - Math.min(vw, 200) - 8, y + 15, YEL); tri(490, y + 10, 484, y + 5, 484, y + 15, YEL); }
    } else txtR(F.UIB, 490, y + 4, 'A', cur ? YEL : PAPER, cur ? 1 : 0.4);
  }
  // barra de scroll
  const sbh = 206 * rows / n;
  rrect(LW - 6, 56 + 206 * first / n, 3, sbh, 1.5, PAPER, 0.3);
  const s = SETTINGS[st.setSel];
  rrect(12, 272, LW - 24, 76, 12, YEL);
  txt(F.UIB, 24, 280, s.name, INK);
  let d = s.desc;
  if ((s.k === 'midiIn' || s.k === 'midiOut') && midiErr) d = midiErr + '. ' + d;
  if ((s.k === 'midiIn' || s.k === 'midiOut') && midi && !midiNames(s.k === 'midiIn' ? 'in' : 'out').length) d = 'No veo equipos MIDI: conecta uno por USB‑C. ' + d;
  if (s.k === 'link') d += lk.ok ? '  Conectado: ' + lk.peers + (lk.peers === 1 ? ' equipo' : ' equipos') + ' en la sesión.' : cfg.link ? '  Buscando el puente en ' + cfg.linkUrl + '…' : '';
  para(F.UI, 24, 297, LW - 52, 14, d, INK, 0.85);
  footer('↑↓ elegir   ←→ cambiar   A cambiar   B volver');
}

function drawInfo() {
  const big = '64px Righteous', wMK = tw(big, 'MK'), wAll = tw(big, 'MKPLAY'), x0 = LW / 2 - wAll / 2;
  txt(big, x0, 46, 'MK', PAPER); txt(big, x0 + wMK, 46, 'PLAY', YEL);
  txtC(F.DISP, LW / 2, 122, 'v' + VERSION + '  ' + PHASE, YEL);
  txtC(F.UI, LW / 2, 156, 'Un deck de bolsillo. Dos Bricks son dos CDJs. Hecho para jugar.', PAPER, 0.8);
  rrect(LW / 2 - 84, 186, 168, 36, 12, PAPER, 0.1);
  txtC(F.UIB, LW / 2, 191, 'Probar botones', PAPER);
  txtC(F.SMALL, LW / 2, 207, 'Y para abrir', PAPER, 0.55);
  txtC(F.SMALL, LW / 2, 258, 'hecho por', PAPER, 0.45);
  logo(LW / 2, 274, 150, false);
  txtC(F.SMALL, LW / 2, 312, '© 2026 Monokromo', PAPER, 0.4);
  footer('SELECT siguiente pantalla   SELECT + START salir (en la Brick)');
}
function drawTest() {
  header('Botones', 'presiona cualquier botón');
  txtC(F.HUGE, LW / 2, 84, st.lastRaw || '...', YEL);
  txtC(F.UI, LW / 2, 146, 'En la compu: teclado o control. En la Brick: sus botones.', PAPER, 0.6);
  let x = 40, y = 182;
  for (const b of BUTTONS) {
    const lab = b + '  ' + KEYLABEL[b], w = tw(F.UIB, lab) + 22;
    if (x + w > LW - 40) { x = 40; y += 32; }
    if (held[b]) rrect(x, y, w, 24, 12, YEL); else rrect(x, y, w, 24, 12, PAPER, 0.12);
    txt(F.UIB, x + 11, y + 5, b, held[b] ? INK : PAPER);
    txt(F.UI, x + 11 + tw(F.UIB, b + '  '), y + 6, KEYLABEL[b], held[b] ? INK : PAPER, 0.55);
    x += w + 8;
  }
  footer('START volver');
}
function drawSplash() {
  const el = now() - st.splashT, k = Math.min(1, el / 420), e = 1 - Math.pow(1 - k, 3);
  rect(0, 0, LW, LH, YEL);
  const s = 150 + 30 * e + (st.started ? 0 : Math.sin(el / 260) * 3);
  face(LW / 2 - s / 2, 112 - s / 2 + 50 * (1 - e), s, INK);
  logo(LW / 2, 228, 320, true);
  txtC(F.UIB, LW / 2, 292, 'MKPLAY  v' + VERSION + ' ' + PHASE, INK, e);
  if (el > 600) txtC(F.UI, LW / 2, 330, 'presiona cualquier botón', INK, 0.5 + 0.5 * Math.sin(el / 220));
}
function drawDrop() {
  if (!st.dragOver) return;
  rect(0, 0, LW, LH, INK, 0.8);
  rrectStroke(20, 60, LW - 40, LH - 120, 20, 3, YEL);
  txtC(F.DISP, LW / 2, LH / 2 - 20, 'Suelta tus rolas aquí', YEL);
}

function render() {
  g.setTransform(S, 0, 0, S, 0, 0);
  rect(0, 0, LW, LH, INK);
  if (st.splash) drawSplash();
  else if (st.sub === 'test') drawTest();
  else if (st.screen === 'deck') drawDeck();
  else if (st.screen === 'musica') drawMusic();
  else if (st.screen === 'ajustes') drawSettings();
  else drawInfo();
  if (!st.splash) drawDrop();
}

// ───────────────────────── arranque ─────────────────────────
async function startApp() {
  if (st.started) return;
  st.started = true;
  try { await initAudio(); } catch (e) { console.error(e); toast('No pude abrir el audio: ' + e.message); }
  st.splash = false;
  initMidi().then(() => applyCfg());
  if (cfg.link) linkConnect();
  queueAnalysis();
}
function loop() {
  pollPads(); holdTick(); syncTick(); midiOutTick();
  if (st.playing && lk.ok) linkPublish(false);
  render();
  requestAnimationFrame(loop);
}
setInterval(() => { if (st.started) midiOutTick(); }, 10);   // el clock no depende de los cuadros de la pantalla
(async () => {
  const [f, l] = await Promise.all([loadImg('img-face'), loadImg('img-logo')]);
  IMG.faceK = tint(f, INK); IMG.faceY = tint(f, YEL); IMG.faceW = tint(f, PAPER); IMG.logo = l; IMG.logoK = tint(l, INK);
  await Promise.all(['500 11px Rubik', '700 12px Rubik', '20px Righteous'].map(x => document.fonts.load(x)));
  st.splashT = now();
  cv.addEventListener('pointerdown', () => { if (st.splash) startApp(); });
  requestAnimationFrame(loop);
})();
window.MK = { st, cfg, addFiles, press, release, posNow, loadTrack };   // para pruebas
