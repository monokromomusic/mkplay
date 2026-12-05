// Prueba del grid: el primer beat debe caer en el primer golpe y todo el grid sobre los golpes.
// Pistas a 48 kHz con intro sin bombo, arranque en un punto cualquiera y BPM con decimales.
const MKA = require('../src/analysis.js');
const SR = 48000, ENV = 2000;
let seed = 3; const rnd = () => ((seed = (seed * 1103515245 + 12345) & 0x7fffffff) / 0x7fffffff);

function track(bpm, start, introBeats, secs) {
  const n = Math.floor(SR * secs), x = new Float32Array(n), T = 60 / bpm;
  const kicks = [];
  for (let i = 0; i < n; i++) {
    const t = i / SR;
    // pad de fondo desde el inicio (no es golpe)
    let s = 0.05 * Math.sin(2 * Math.PI * 220 * t) * Math.min(1, t / 2);
    const b = (t - start) / T;
    if (b >= 0) {
      const bi = Math.floor(b), tb = (b - bi) * T;
      if (bi >= introBeats) {
        s += 0.8 * Math.sin(2 * Math.PI * (48 * tb + 140 * (1 - Math.exp(-tb * 35)) / 35)) * Math.exp(-tb * 8) * Math.min(1, tb / 0.0015);
        // bajo en contratiempo
        if (b - bi >= 0.5) { const tt = tb - T / 2; s += 0.25 * Math.sin(2 * Math.PI * 55 * tt) * Math.exp(-tt * 6); }
      }
      // hat en contratiempo también en el intro (golpecito chico)
      if (b - bi >= 0.5) { const th = tb - T / 2; s += 0.06 * (rnd() * 2 - 1) * Math.exp(-th * 80); }
    }
    x[i] = s;
  }
  for (let k = introBeats; start + k * T < secs; k++) if (start + k * T > -0.01) kicks.push(start + k * T);
  return { x, kicks };
}
function envOf(x) {
  const B = SR / ENV, n = Math.floor(x.length / B), e = new Float32Array(n);
  for (let i = 0; i < n; i++) { let m = 0; for (let j = i * B; j < (i + 1) * B; j++) { const v = Math.abs(x[j]); if (v > m) m = v; } e[i] = m; }
  return e;
}
function to12k(x) { const n = Math.floor(x.length / 4), y = new Float32Array(n); for (let i = 0; i < n; i++) y[i] = (x[4 * i] + x[4 * i + 1] + x[4 * i + 2] + x[4 * i + 3]) / 4; return y; }

let fails = 0;
for (const [bpm, start, intro] of [[124, 0, 0], [123, -0.002, 0], [123, -0.0005, 0], [124, 0.437, 0], [122.5, 1.21, 16], [123.37, 0.05, 32], [126, 3.3, 8], [118, 0.0123, 0], [128, 0.25, 64]]) {
  const secs = 150, { x, kicks } = track(bpm, start, intro, secs);
  const r = MKA.bpm(to12k(x), 12000, { env: envOf(x), envRate: ENV });
  const T = 60 / r.bpm;
  const firstErr = (r.offset - kicks[0]) * 1000;
  // error del grid en cada golpe (en ms) y el peor
  let worst = 0;
  for (const kt of kicks) { const k = Math.round((kt - r.offset) / T), g = r.offset + k * T; worst = Math.max(worst, Math.abs(g - kt) * 1000); }
  const ok = Math.abs(firstErr) <= 2 && worst <= 3 && Math.abs(r.bpm - bpm) < 0.01;
  if (!ok) fails++;
  console.log(`${ok ? 'OK  ' : 'FAIL'} ${bpm} BPM, primer golpe en ${kicks[0].toFixed(3)} s → BPM ${r.bpm}, primer beat ${r.offset.toFixed(4)} s (error ${firstErr.toFixed(2)} ms), peor error del grid ${worst.toFixed(2)} ms, rms ${(r.gridRms * 1000).toFixed(2)} ms`);
}
console.log(fails ? `\n${fails} FALLAS` : '\nTodo OK');
process.exit(fails ? 1 : 0);
