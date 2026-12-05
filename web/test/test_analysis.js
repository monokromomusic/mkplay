// Pruebas de BPM y key con pistas sintéticas tipo house (bombo, hats, bajo, acordes).
const MKA = require('../src/analysis.js');
const sr = 12000;
let seed = 7; const rnd = () => ((seed = (seed * 1103515245 + 12345) & 0x7fffffff) / 0x7fffffff);

// progresiones típicas por modo (grados relativos a la tónica, en semitonos)
const MAJ_PROG = [[0, 4, 7, 11], [0, 4, 7, 14], [5, 9, 12, 16], [7, 11, 14, 17]];   // I  I  IV  V
const MIN_PROG = [[0, 3, 7, 10], [0, 3, 7, 14], [8, 12, 15, 19], [10, 14, 17, 21]];  // i  i  VI VII
function synth(bpm, tonic, minor, secs, detuneCents = 0) {
  const n = Math.floor(sr * secs), x = new Float32Array(n);
  const beat = 60 / bpm, prog = minor ? MIN_PROG : MAJ_PROG, tune = Math.pow(2, detuneCents / 1200);
  const f = m => 440 * Math.pow(2, (m - 69) / 12) * tune;
  for (let i = 0; i < n; i++) {
    const t = i / sr, b = t / beat, bi = Math.floor(b), ph = b - bi, bar = Math.floor(bi / 4);
    const tb = ph * beat;
    let s = 0;
    // bombo four-on-the-floor
    s += 0.9 * Math.sin(2 * Math.PI * (50 * tb + 120 * (1 - Math.exp(-tb * 30)) / 30)) * Math.exp(-tb * 9);
    // hat en contratiempo
    if (ph >= 0.5) { const th = (ph - 0.5) * beat; s += 0.15 * (rnd() * 2 - 1) * Math.exp(-th * 60); }
    // clap en 2 y 4
    if (bi % 2 === 1) s += 0.2 * (rnd() * 2 - 1) * Math.exp(-tb * 25);
    // acordes (cambian cada compás)
    const ch = prog[bar % 4];
    for (let v = 0; v < ch.length; v++) {
      const fr = f(60 + tonic + ch[v]);
      s += 0.06 * (Math.sin(2 * Math.PI * fr * t) + 0.4 * Math.sin(4 * Math.PI * fr * t) + 0.2 * Math.sin(6 * Math.PI * fr * t));
    }
    // bajo en octavas con la raíz del acorde
    const root = 36 + tonic + ch[0] % 12;
    const fb = f(root + (bi % 2 ? 12 : 0));
    s += 0.25 * Math.sin(2 * Math.PI * fb * t) * (ph > 0.5 ? 1 : 0.6);
    x[i] = s * 0.5;
  }
  return x;
}

let ok = 0, tot = 0, bOk = 0, bTot = 0, gOk = 0;
const cases = [];
for (let k = 0; k < 24; k++) cases.push({ bpm: [118, 122, 124, 125, 126, 128, 123.5, 120.7][k % 8], tonic: k % 12, minor: k >= 12, det: [0, -18, 25, 0, 12, -30][k % 6] });
cases.push({ bpm: 174, tonic: 9, minor: true, det: 0 }, { bpm: 86, tonic: 2, minor: true, det: 0 }, { bpm: 140, tonic: 7, minor: true, det: 0 }, { bpm: 75, tonic: 5, minor: false, det: 0 });
for (const c of cases) {
  const x = synth(c.bpm, c.tonic, c.minor, 90, c.det);
  const r = MKA.analyze(x, sr);
  const want = c.tonic + (c.minor ? 12 : 0);
  const kOk = r.key === want, bpmOk = Math.abs(r.bpm - c.bpm) < 0.05;
  // primer tiempo: debe caer en múltiplo del beat (desfase < 15 ms)
  const beat = 60 / c.bpm, off = ((r.offset % beat) + beat) % beat, gridOk = Math.min(off, beat - off) < 0.015;
  tot++; bTot++; if (kOk) ok++; if (bpmOk) bOk++; if (gridOk) gOk++;
  console.log(`${bpmOk ? 'OK ' : 'XX '} bpm ${c.bpm} → ${r.bpm}   ${kOk ? 'OK ' : 'XX '} key ${MKA.notation(want)} (${MKA.longName(want)}) → ${MKA.notation(r.key)} (${MKA.longName(r.key)})  afin ${c.det}c→${r.tuningCents}c  grid ${gridOk ? 'OK' : 'XX ' + off.toFixed(3)}  ${r.ms}ms`);
}
console.log(`\nBPM ${bOk}/${bTot}   KEY ${ok}/${tot}   GRID ${gOk}/${tot}`);
