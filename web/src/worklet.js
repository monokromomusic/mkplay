// AudioWorklet: envuelve DeckCore (core_deck.js va pegado antes de este archivo).
class MkDeck extends AudioWorkletProcessor {
  constructor() {
    super();
    this.c = new DeckCore(sampleRate);
    this.k = 0;
    this.port.onmessage = e => this.msg(e.data);
  }
  msg(m) { this.c.msg(m); this.report(); }
  report() {
    const c = this.c;
    this.port.postMessage({ pos: c.pos, run: c.running, ended: c.ended, t: currentTime });
    if (c.ended) c.ended = false;
  }
  process(ins, outs) {
    const o = outs[0];
    if (!o || !o[0]) return true;
    this.c.process(o[0], o[1] || o[0], o[0].length);
    if (++this.k >= 4) { this.k = 0; this.report(); }
    return true;
  }
}
registerProcessor('mk-deck', MkDeck);
