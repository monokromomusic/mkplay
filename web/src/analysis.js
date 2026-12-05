// MKPLAY — análisis de BPM, grid y key (Open Key / Camelot).
// Entrada: audio mono a 12 kHz. Corre en un Web Worker y en Node para pruebas.
//
// BPM: envolvente de ataques (bajos + todo + agudos), espectro de tempo por
// ventanas, decisión de octava y luego afinación fina con toda la canción
// (resolución de centésimas). Si el BPM entero suena igual de bien, se queda entero.
// Grid: fase del pulso + qué tiempo del compás pega más fuerte (el 1).
// Key: picos espectrales (sin la batería), corrección de afinación (discos
// que no están en 440), cromagrama y comparación con perfiles de
// Krumhansl-Kessler + Temperley.

const MKA = (() => {
  const PI2 = Math.PI * 2;

  function fft(re, im) {
    const n = re.length;
    for (let i = 1, j = 0; i < n; i++) {
      let bit = n >> 1;
      for (; j & bit; bit >>= 1) j ^= bit;
      j ^= bit;
      if (i < j) { let t = re[i]; re[i] = re[j]; re[j] = t; t = im[i]; im[i] = im[j]; im[j] = t; }
    }
    for (let len = 2; len <= n; len <<= 1) {
      const ang = -PI2 / len, wr = Math.cos(ang), wi = Math.sin(ang), h = len >> 1;
      for (let i = 0; i < n; i += len) {
        let cr = 1, ci = 0;
        for (let k = 0; k < h; k++) {
          const a = i + k, b = a + h;
          const xr = re[b] * cr - im[b] * ci, xi = re[b] * ci + im[b] * cr;
          re[b] = re[a] - xr; im[b] = im[a] - xi; re[a] += xr; im[a] += xi;
          const t = cr * wr - ci * wi; ci = cr * wi + ci * wr; cr = t;
        }
      }
    }
  }

  // ───────────── BPM ─────────────
  function onsets(x, sr, fps) {
    const hop = Math.round(sr / fps), nF = Math.floor(x.length / hop);
    const a = 1 - Math.exp(-PI2 * 150 / sr), b = 1 - Math.exp(-PI2 * 3000 / sr);
    let y1 = 0, y2 = 0, h1 = 0;
    const eL = new Float32Array(nF), eF = new Float32Array(nF), eH = new Float32Array(nF);
    for (let f = 0, k = 0; f < nF; f++) {
      let sL = 0, sF = 0, sH = 0;
      for (let i = 0; i < hop; i++, k++) {
        const s = x[k];
        y1 += a * (s - y1); y2 += a * (y1 - y2); h1 += b * (s - h1);
        const hp = s - h1;
        sL += y2 * y2; sF += s * s; sH += hp * hp;
      }
      eL[f] = sL; eF[f] = sF; eH[f] = sH;
    }
    const comp = e => {
      let mx = 1e-12; for (let i = 0; i < e.length; i++) if (e[i] > mx) mx = e[i];
      const c = new Float32Array(e.length);
      for (let i = 0; i < e.length; i++) c[i] = Math.log1p(1000 * e[i] / mx);
      return c;
    };
    const cL = comp(eL), cF = comp(eF), cH = comp(eH);
    const o = new Float32Array(nF), oL = new Float32Array(nF);
    for (let i = 1; i < nF; i++) {
      oL[i] = Math.max(0, cL[i] - cL[i - 1]);
      o[i] = oL[i] + 0.6 * Math.max(0, cF[i] - cF[i - 1]) + 0.4 * Math.max(0, cH[i] - cH[i - 1]);
    }
    return { o: detrend(o, fps), oL: detrend(oL, fps) };
  }
  function detrend(o, fps) {
    const n = o.length, w = Math.round(fps / 2), ps = new Float64Array(n + 1);
    for (let i = 0; i < n; i++) ps[i + 1] = ps[i] + o[i];
    const r = new Float32Array(n);
    for (let i = 0; i < n; i++) {
      const lo = Math.max(0, i - w), hi = Math.min(n, i + w + 1);
      r[i] = Math.max(0, o[i] - (ps[hi] - ps[lo]) / (hi - lo));
    }
    return r;
  }
  // DFT de la envolvente en una frecuencia exacta (bpm)
  function dft(o, s, e, fps, bpm) {
    const w = PI2 * bpm / 60 / fps, cw = Math.cos(w), sw = Math.sin(w);
    let cr = 1, ci = 0, re = 0, im = 0;
    for (let n = s; n < e; n++) {
      const v = o[n]; re += v * cr; im -= v * ci;
      const t = cr * cw - ci * sw; ci = ci * cw + cr * sw; cr = t;
      if ((n & 1023) === 0) { const m = Math.hypot(cr, ci); cr /= m; ci /= m; }
    }
    // fase referida al frame 0
    const ph = Math.atan2(im, re) - w * s * 0;   // (s se compensa afuera)
    return { re, im, mag: Math.hypot(re, im), ph };
  }
  function tscore(o, s, e, fps, bpm) {
    return dft(o, s, e, fps, bpm).mag + 0.5 * dft(o, s, e, fps, bpm * 2).mag + 0.25 * dft(o, s, e, fps, bpm * 4).mag;
  }
  function prior(b) { const z = Math.log2(b / 120) / 0.9; return Math.exp(-0.5 * z * z); }

  function bpm(x, sr, opts = {}) {
    const fps = 100, { o, oL } = onsets(x, sr, fps), n = o.length;
    if (n < fps * 8) return null;
    // 1) espectro de tempo por ventanas de 20 s (incoherente = robusto)
    const W = Math.min(n, fps * 20), H = W >> 1, cands = [];
    for (let b = 50; b <= 220; b += 0.5) cands.push(b);
    const sc = new Float64Array(cands.length);
    let nw = 0;
    for (let s = 0; s + W <= n; s += H) { nw++; for (let c = 0; c < cands.length; c++) sc[c] += tscore(o, s, s + W, fps, cands[c]); }
    let bi = 0; for (let c = 1; c < cands.length; c++) if (sc[c] > sc[bi]) bi = c;
    const at = b => { const i = Math.round((b - 50) / 0.5); return i >= 0 && i < sc.length ? Math.max(sc[i], sc[i - 1] || 0, sc[i + 1] || 0) : 0; };
    // 2) octava: b/2, b, 2b, (3/2 y 2/3 para no caer en tresillos)
    let b0 = cands[bi], best = b0, bestv = -1;
    for (const m of [0.5, 1, 2, 2 / 3, 1.5]) {
      const b = b0 * m; if (b < 50 || b > 220) continue;
      const v = at(b) * prior(b) * (m === 1 ? 1 : m === 0.5 || m === 2 ? 0.95 : 0.8);
      if (v > bestv) { bestv = v; best = b; }
    }
    // 3) afinación fina con toda la canción (coherente)
    let fb = best, fv = -1;
    for (let b = best - 1; b <= best + 1; b += 0.02) { const v = tscore(o, 0, n, fps, b); if (v > fv) { fv = v; fb = b; } }
    let gb = fb;
    for (let b = fb - 0.03; b <= fb + 0.03; b += 0.002) { const v = tscore(o, 0, n, fps, b); if (v > fv) { fv = v; gb = b; } }
    let result = gb;
    const ri = Math.round(gb);
    if (Math.abs(gb - ri) < 0.08 && tscore(o, 0, n, fps, ri) >= 0.97 * fv) result = ri;
    else {
      const rh = Math.round(gb * 2) / 2;   // medio BPM
      if (Math.abs(gb - rh) < 0.04 && tscore(o, 0, n, fps, rh) >= 0.985 * fv) result = rh;
    }
    // rango elegido en ajustes
    if (opts.lo && opts.hi) { while (result < opts.lo) result *= 2; while (result >= opts.hi) result /= 2; }
    // 4) fase: peine sobre toda la canción (máximo de ataques en el grid)
    const beatF = fps * 60 / result;
    const comb = off => {
      let e = 0;
      for (let t = off; t < n - 2; t += beatF) {
        const i = Math.floor(t), fr = t - i;
        e += (o[i] * (1 - fr) + o[i + 1] * fr) + 0.5 * (o[i - 1 >= 0 ? i - 1 : 0] + o[i + 2]);
      }
      return e;
    };
    let bestOff = 0, bestE = -1;
    for (let off = 0; off < beatF; off += 0.5) { const e = comb(off); if (e > bestE) { bestE = e; bestOff = off; } }
    for (let off = bestOff - 0.5; off <= bestOff + 0.5; off += 0.1) { const e = comb(off); if (e > bestE) { bestE = e; bestOff = off; } }
    if (bestOff < 0) bestOff += beatF;
    const coarse = { bpm: result, offset: (bestOff + 0.5) / fps };
    // 5) grid fino sobre los golpes reales (envolvente de picos a 0.5 ms, la misma que se ve en la onda)
    const g = opts.env ? grid(opts.env, opts.envRate, result, coarse.offset) : null;
    if (g) return { bpm: g.bpm, offset: g.first, gridRms: g.rms, gridHits: g.n, coarseBpm: result };
    return { bpm: result, offset: coarse.offset, coarseBpm: result };
  }

  // Cada beat del grid busca su golpe en ±40 ms: el inicio del ataque (donde la onda brinca).
  // Con todos los golpes se ajusta una recta tiempo = inicio + beat × periodo (BPM exacto y fase exacta).
  // El primer beat del grid = el primer golpe claro de la rola.
  function grid(env, rate, bpm, off0) {
    const n = env.length, T0 = 60 / bpm, W = Math.round(0.04 * rate), F = Math.round(0.01 * rate), R = Math.max(2, Math.round(0.003 * rate));
    const pts = [];
    for (let k = Math.floor(-off0 / T0); ; k++) {   // un beat antes: el primer golpe puede caer justo en 0
      const tk = off0 + k * T0, c = Math.round(tk * rate);
      if (c + W + F >= n) break;
      if (c + W < 0) continue;
      // donde más sube la envolvente (antes del inicio de la rola cuenta como silencio)
      const at = j => j < 0 ? 0 : env[j];
      let ir = -1, best = 0;
      for (let i = Math.max(0, c - W); i <= c + W; i++) {
        let mn = at(i - 1); for (let j = i - R; j < i; j++) if (at(j) < mn) mn = at(j);
        const rise = env[i] - mn;
        if (rise > best) { best = rise; ir = i; }
      }
      if (ir < 0) continue;
      let floor = Infinity, peak = 0;
      for (let j = ir - F; j < ir; j++) if (at(j) < floor) floor = at(j);
      for (let j = ir; j <= ir + F; j++) if (env[j] > peak) peak = env[j];
      const thr = floor + 0.25 * (peak - floor);
      let ja = ir;
      for (let j = Math.max(0, ir - F); j <= ir; j++) if (env[j] >= thr) { ja = j; break; }
      const fr = env[ja] > at(ja - 1) ? (thr - at(ja - 1)) / (env[ja] - at(ja - 1)) : 1;
      pts.push({ k, t: (ja - 1 + Math.min(1, Math.max(0, fr))) / rate, s: peak - floor });
    }
    if (pts.length < 8) return null;
    const ss = pts.map(p => p.s).sort((a, b) => a - b), med = ss[ss.length >> 1];
    let use = pts.filter(p => p.s >= 0.5 * med);
    const fit = arr => {
      let sk = 0, st = 0, skk = 0, skt = 0; const m = arr.length;
      for (const p of arr) { sk += p.k; st += p.t; skk += p.k * p.k; skt += p.k * p.t; }
      const b = (m * skt - sk * st) / (m * skk - sk * sk), a = (st - b * sk) / m;
      return { a, b };
    };
    let f = fit(use);
    for (let it = 0; it < 3; it++) {
      const keep = use.filter(p => Math.abs(p.t - (f.a + f.b * p.k)) < 0.006);
      if (keep.length < 8) break;
      use = keep; f = fit(use);
    }
    const rms = arr => Math.sqrt(arr.reduce((q, p) => { const r = p.t - (f.a + f.b * p.k); return q + r * r; }, 0) / arr.length);
    let bpmFit = 60 / f.b, r0 = rms(use);
    // si el BPM entero alinea igual de bien, se queda entero
    const bi = Math.round(bpmFit * 100) / 100, bInt = Math.round(bpmFit);
    for (const cand of [bInt, Math.round(bpmFit * 2) / 2]) {
      if (Math.abs(cand - bpmFit) > 0.03) continue;
      const Tb = 60 / cand, ds = use.map(p => p.t - p.k * Tb).sort((a, b) => a - b), a2 = ds[ds.length >> 1];
      const r2 = Math.sqrt(use.reduce((q, p) => { const r = p.t - (a2 + Tb * p.k); return q + r * r; }, 0) / use.length);
      if (r2 <= r0 + 0.0007) { f = { a: a2, b: Tb }; bpmFit = cand; r0 = r2; break; }
    }
    // primer golpe claro (el primero que se ve en la onda)
    let kFirst = null;
    for (const p of pts) if (p.s >= 0.3 * med) { kFirst = p.k; break; }
    if (kFirst == null) kFirst = use[0].k;
    let first = f.a + f.b * kFirst;
    // si la rola arranca justo en el golpe (o 1-2 ms adentro), el primer beat se queda ahí, no brinca al siguiente
    while (first < -0.05) first += f.b;
    return { bpm: Math.round(bpmFit * 10000) / 10000, first, rms: r0, n: use.length };
  }

  // ───────────── KEY ─────────────
  const KK_MAJ = [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88];
  const KK_MIN = [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17];
  const TP_MAJ = [0.748, 0.060, 0.488, 0.082, 0.670, 0.460, 0.096, 0.715, 0.104, 0.366, 0.057, 0.400];
  const TP_MIN = [0.712, 0.084, 0.474, 0.618, 0.049, 0.460, 0.105, 0.747, 0.404, 0.067, 0.133, 0.330];

  function pearson(a, b, rot) {
    let ma = 0, mb = 0;
    for (let i = 0; i < 12; i++) { ma += a[i]; mb += b[i]; }
    ma /= 12; mb /= 12;
    let num = 0, da = 0, db = 0;
    for (let i = 0; i < 12; i++) {
      const x = a[i] - ma, y = b[(i - rot + 12) % 12] - mb;
      num += x * y; da += x * x; db += y * y;
    }
    return num / Math.sqrt(da * db + 1e-12);
  }

  function chroma(x, sr) {
    const N = 8192, hop = 4096, bf = sr / N;
    const kLo = Math.ceil(60 / bf), kHi = Math.min(N / 2 - 2, Math.floor(2100 / bf));
    const win = new Float32Array(N);
    for (let i = 0; i < N; i++) win[i] = 0.5 - 0.5 * Math.cos(PI2 * i / N);
    const re = new Float64Array(N), im = new Float64Array(N), mag = new Float64Array(N / 2), ps = new Float64Array(N / 2 + 1);
    const pm = [], pw = [];
    const Wb = 12;
    for (let s = 0; s + N <= x.length; s += hop) {
      for (let i = 0; i < N; i++) { re[i] = x[s + i] * win[i]; im[i] = 0; }
      fft(re, im);
      let tot = 0;
      for (let k = 0; k < N / 2; k++) { mag[k] = Math.hypot(re[k], im[k]); tot += mag[k]; }
      if (tot < 1e-3) continue;
      ps[0] = 0; for (let k = 0; k < N / 2; k++) ps[k + 1] = ps[k] + mag[k];
      for (let k = kLo; k <= kHi; k++) {
        const m = mag[k];
        if (!(m > mag[k - 1] && m >= mag[k + 1])) continue;
        const lo = Math.max(0, k - Wb), hi = Math.min(N / 2, k + Wb + 1);
        const mean = (ps[hi] - ps[lo]) / (hi - lo);
        if (m < 1.6 * mean) continue;
        const a = Math.log(mag[k - 1] + 1e-12), b = Math.log(m + 1e-12), c = Math.log(mag[k + 1] + 1e-12);
        const den = a - 2 * b + c, p = den !== 0 ? 0.5 * (a - c) / den : 0;
        const f = (k + p) * bf;
        pm.push(69 + 12 * Math.log2(f / 440)); pw.push(m - mean);
      }
    }
    // afinación (en semitonos, -0.5..0.5)
    let sc = 0, ss = 0;
    for (let i = 0; i < pm.length; i++) { const d = PI2 * (pm[i] - Math.round(pm[i])); sc += pw[i] * Math.cos(d); ss += pw[i] * Math.sin(d); }
    const tuning = Math.atan2(ss, sc) / PI2;
    const ch = new Float64Array(12), chB = new Float64Array(12);
    for (let i = 0; i < pm.length; i++) {
      const m = pm[i] - tuning, p = Math.round(m), d = m - p, c = Math.cos(Math.PI * d);
      ch[((p % 12) + 12) % 12] += pw[i] * c * c;
      if (p < 55) chB[((p % 12) + 12) % 12] += pw[i] * c * c;
    }
    return { ch, chB, tuning };
  }

  function key(x, sr) {
    const { ch, chB, tuning } = chroma(x, sr);
    let tot = 0, mb = 1e-12; for (let i = 0; i < 12; i++) { tot += ch[i]; if (chB[i] > mb) mb = chB[i]; }
    if (tot <= 0) return null;
    const bass = t => 0.6 * chB[t] / mb;   // el bajo suele marcar la tónica (decide mayor vs. relativa menor)
    const scores = [];
    for (let t = 0; t < 12; t++) {
      scores.push({ k: t, s: pearson(ch, KK_MAJ, t) + pearson(ch, TP_MAJ, t) + bass(t) });         // mayor
      scores.push({ k: t + 12, s: pearson(ch, KK_MIN, t) + pearson(ch, TP_MIN, t) + bass(t) });    // menor
    }
    scores.sort((a, b) => b.s - a.s);
    return { key: scores[0].k, conf: (scores[0].s - scores[1].s) / 2, second: scores[1].k, tuningCents: Math.round(tuning * 100) };
  }

  function analyze(x, sr, opts) {
    const t0 = Date.now();
    const b = bpm(x, sr, opts);
    const k = key(x, sr);
    return { ...(b || {}), ...(k ? { key: k.key, keyConf: k.conf, keySecond: k.second, tuningCents: k.tuningCents } : {}), ms: Date.now() - t0 };
  }

  // ───────────── notación ─────────────
  // key: 0-11 = C..B mayor, 12-23 = C..B menor
  const NAMES = ['C', 'Db', 'D', 'Eb', 'E', 'F', 'F#', 'G', 'Ab', 'A', 'Bb', 'B'];
  const NAMES_MIN = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'Bb', 'B'];
  function openKeyNum(k) { const minor = k >= 12, pc = k % 12, maj = minor ? (pc + 3) % 12 : pc; return ((maj * 7) % 12) + 1; }
  function notation(k, style) {
    if (k == null || k < 0) return '--';
    const minor = k >= 12, n = openKeyNum(k);
    if (style === 'camelot') return ((n - 1 + 7) % 12 + 1) + (minor ? 'A' : 'B');
    if (style === 'clasica') return minor ? NAMES_MIN[k % 12] + 'm' : NAMES[k % 12];
    return n + (minor ? 'm' : 'd');
  }
  function longName(k) { if (k == null || k < 0) return ''; return k >= 12 ? NAMES_MIN[k % 12] + ' menor' : NAMES[k % 12] + ' mayor'; }
  function transpose(k, semis) { if (k == null || k < 0) return k; const base = k >= 12 ? 12 : 0; return base + (((k % 12) + semis) % 12 + 12) % 12; }

  return { onsets, dft, analyze, bpm, key, chroma, notation, longName, transpose, openKeyNum, fft };
})();
if (typeof module !== 'undefined') module.exports = MKA;
