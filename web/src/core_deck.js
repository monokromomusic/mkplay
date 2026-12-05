// MKPLAY — núcleo del deck (DSP puro, sin APIs del navegador).
// Corre dentro del AudioWorklet y también en Node para pruebas.
//
// Key lock = WSOLA (time-stretch): cambia la velocidad SIN cambiar el tono.
// Sin key lock = modo vinilo: la velocidad y el tono cambian juntos.

class DeckCore {
  constructor(sr) {
    this.sr = sr;
    this.L = null; this.R = null; this.len = 0; this.m4 = null;
    this.running = false;          // el cabezal avanza
    this.pos = 0;                  // posición en muestras del archivo
    this.rate = 1;                 // tempo (pitch fader)
    this.bend = 1;                 // pitch bend momentáneo
    this.nudge = 1;                // corrección de fase del SYNC
    this.dir = 1;                  // 1 adelante, -1 reversa
    this.keylock = false;
    this.loopOn = false; this.loopIn = 0; this.loopOut = 0;
    this.ended = false;
    // fades anti-click
    this.gain = 0; this.gainTarget = 0; this.fadeStep = 1 / 192;
    this.pendSeek = null; this.pendPause = false; this.pendReset = false;
    // WSOLA
    this.N = 2048; this.Hs = 1024; this.tol = 512;
    this.win = new Float32Array(this.N);
    for (let i = 0; i < this.N; i++) this.win[i] = 0.5 - 0.5 * Math.cos(2 * Math.PI * i / this.N);
    this.accL = new Float32Array(this.N); this.accR = new Float32Array(this.N);
    this.outL = new Float32Array(this.Hs); this.outR = new Float32Array(this.Hs);
    this.outIdx = this.Hs; this.wsReset = true; this.anaPos = 0; this.prevStart = 0;
  }

  load(L, R) {
    this.L = L; this.R = R || L; this.len = L.length;
    const n4 = Math.floor(this.len / 4);
    const m4 = new Float32Array(n4);
    for (let i = 0, j = 0; i < n4; i++, j += 4)
      m4[i] = (L[j] + L[j + 1] + L[j + 2] + L[j + 3] + this.R[j] + this.R[j + 1] + this.R[j + 2] + this.R[j + 3]) * 0.125;
    this.m4 = m4;
    this.running = false; this.pos = 0; this.ended = false; this.loopOn = false;
    this.gain = 0; this.gainTarget = 0; this.pendSeek = null; this.pendPause = false;
    this.wsReset = true; this.outIdx = this.Hs;
  }
  unload() { this.L = this.R = this.m4 = null; this.len = 0; this.running = false; this.gain = 0; }

  // ── comandos ──
  play() {
    if (!this.len) return;
    if (this.ended || this.pos >= this.len || this.pos < 0) { this.pos = this.dir > 0 ? 0 : this.len - 1; this.ended = false; }
    this.pendPause = false;
    if (!this.running) { this.running = true; this.gain = 0; this.wsReset = true; }
    this.gainTarget = 1;
  }
  pause() {
    if (!this.running) return;
    if (this.gain <= 0) { this.running = false; return; }
    this.pendPause = true; this.gainTarget = 0;
  }
  seek(p) {
    if (!this.len) return;
    p = Math.max(0, Math.min(this.len - 1, p));
    this.ended = false;
    if (this.running && this.gain > 0) { this.pendSeek = p; this.gainTarget = 0; }
    else { this.pos = p; this.wsReset = true; this.pendSeek = null; }
  }
  setKeylock(on) {
    if (on === this.keylock) return;
    if (this.running && this.gain > 0) { this.pendReset = true; this.gainTarget = 0; this._klNext = on; }
    else { this.keylock = on; this.wsReset = true; }
  }
  setDir(d) {
    d = d < 0 ? -1 : 1;
    if (d === this.dir) return;
    if (this.running && this.gain > 0) { this.pendReset = true; this.gainTarget = 0; this._dirNext = d; }
    else { this.dir = d; this.wsReset = true; }
  }
  setLoop(on, a, b) { this.loopOn = !!on && b > a; this.loopIn = a; this.loopOut = b; }
  msg(m) {
    switch (m.cmd) {
      case 'load': this.load(m.L, m.R); break;
      case 'unload': this.unload(); break;
      case 'play': this.play(); break;
      case 'pause': this.pause(); break;
      case 'seek': this.seek(m.pos); break;
      case 'rate': this.rate = m.v; break;
      case 'bend': this.bend = m.v; break;
      case 'nudge': this.nudge = m.v; break;
      case 'keylock': this.setKeylock(m.v); break;
      case 'dir': this.setDir(m.v); break;
      case 'loop': this.setLoop(m.on, m.a, m.b); break;
    }
  }

  // ── lectura ──
  _x(buf, i) { return i >= 0 && i < this.len ? buf[i] : 0; }
  _cubic(buf, p) {
    const i = Math.floor(p), t = p - i;
    const y0 = this._x(buf, i - 1), y1 = this._x(buf, i), y2 = this._x(buf, i + 1), y3 = this._x(buf, i + 2);
    const c1 = 0.5 * (y2 - y0), c2 = y0 - 2.5 * y1 + 2 * y2 - 0.5 * y3, c3 = 0.5 * (y3 - y0) + 1.5 * (y1 - y2);
    return ((c3 * t + c2) * t + c1) * t + y1;
  }

  // ── WSOLA ──
  _bestStart(nominal, target) {
    const m4 = this.m4, n4 = m4.length, dir = this.dir;
    const t4 = Math.floor(target / 4), c4 = Math.floor(nominal / 4);
    const tol4 = this.tol >> 2, Lo4 = (this.N >> 1) >> 2;   // 256
    let best = 0, bestScore = -Infinity;
    for (let d = -tol4; d <= tol4; d++) {
      let dot = 0, en = 1e-9;
      const c = c4 + d;
      for (let i = 0; i < Lo4; i++) {
        const ci = c + dir * i, ti = t4 + dir * i;
        if (ci < 0 || ci >= n4 || ti < 0 || ti >= n4) continue;
        const v = m4[ci];
        dot += v * m4[ti]; en += v * v;
      }
      const s = dot / Math.sqrt(en);
      if (s > bestScore) { bestScore = s; best = d * 4; }
    }
    // ajuste fino a resolución completa
    const L = this.L, R = this.R, Lo = this.N >> 1;
    let fine = best, fineScore = -Infinity;
    for (let d = best - 4; d <= best + 4; d++) {
      let dot = 0, en = 1e-9;
      const c = nominal + d;
      for (let i = 0; i < Lo; i += 2) {
        const ci = c + dir * i, ti = target + dir * i;
        if (ci < 0 || ci >= this.len || ti < 0 || ti >= this.len) continue;
        const v = L[ci] + R[ci];
        dot += v * (L[ti] + R[ti]); en += v * v;
      }
      const s = dot / Math.sqrt(en);
      if (s > fineScore) { fineScore = s; fine = d; }
    }
    return nominal + fine;
  }

  _frame() {
    const N = this.N, Hs = this.Hs, dir = this.dir;
    const tempo = this.rate * this.bend * this.nudge;
    let c;
    if (this.wsReset) {
      this.anaPos = this.pos; c = Math.round(this.anaPos);
      this.accL.fill(0); this.accR.fill(0); this.wsReset = false;
    } else {
      let nominal = Math.round(this.anaPos);
      c = this._bestStart(nominal, this.prevStart + dir * Hs);
    }
    const L = this.L, R = this.R, w = this.win, aL = this.accL, aR = this.accR;
    for (let i = 0; i < N; i++) {
      const s = c + dir * i;
      if (s >= 0 && s < this.len) { aL[i] += L[s] * w[i]; aR[i] += R[s] * w[i]; }
    }
    this.outL.set(aL.subarray(0, Hs)); this.outR.set(aR.subarray(0, Hs));
    aL.copyWithin(0, Hs); aR.copyWithin(0, Hs);
    aL.fill(0, N - Hs); aR.fill(0, N - Hs);
    this.outIdx = 0;
    this.prevStart = c;
    this.anaPos += dir * Hs * tempo;
    if (this.loopOn) {
      const ll = this.loopOut - this.loopIn;
      if (dir > 0 && this.anaPos >= this.loopOut) this.anaPos -= ll;
      else if (dir < 0 && this.anaPos < this.loopIn) this.anaPos += ll;
    }
  }

  // ── render ──
  process(oL, oR, n) {
    if (!this.len || !this.running) { oL.fill(0, 0, n); oR.fill(0, 0, n); return; }
    for (let j = 0; j < n; j++) {
      // fades y comandos que esperan silencio
      if (this.gain !== this.gainTarget) {
        if (this.gain < this.gainTarget) this.gain = Math.min(this.gainTarget, this.gain + this.fadeStep);
        else this.gain = Math.max(this.gainTarget, this.gain - this.fadeStep);
        if (this.gain === 0) {
          if (this.pendSeek !== null) { this.pos = this.pendSeek; this.pendSeek = null; this.wsReset = true; }
          if (this.pendReset) {
            this.pendReset = false; this.wsReset = true;
            if (this._klNext !== undefined) { this.keylock = this._klNext; this._klNext = undefined; }
            if (this._dirNext !== undefined) { this.dir = this._dirNext; this._dirNext = undefined; }
          }
          if (this.pendPause) { this.pendPause = false; this.running = false; oL.fill(0, j, n); oR.fill(0, j, n); return; }
          this.gainTarget = 1;
        }
      }
      let l, r;
      if (this.keylock) {
        if (this.outIdx >= this.Hs) this._frame();
        l = this.outL[this.outIdx]; r = this.outR[this.outIdx]; this.outIdx++;
      } else {
        l = this._cubic(this.L, this.pos); r = this._cubic(this.R, this.pos);
      }
      oL[j] = l * this.gain; oR[j] = r * this.gain;
      // avanza el cabezal
      this.pos += this.dir * this.rate * this.bend * this.nudge;
      if (this.loopOn) {
        const ll = this.loopOut - this.loopIn;
        if (this.dir > 0 && this.pos >= this.loopOut) this.pos -= ll;
        else if (this.dir < 0 && this.pos < this.loopIn) this.pos += ll;
      }
      if (this.pos >= this.len || this.pos < 0) {
        this.pos = this.pos >= this.len ? this.len - 1 : 0;
        this.running = false; this.ended = true; this.gain = 0;
        oL.fill(0, j + 1, n); oR.fill(0, j + 1, n); return;
      }
    }
  }
}
if (typeof module !== 'undefined') module.exports = { DeckCore };
