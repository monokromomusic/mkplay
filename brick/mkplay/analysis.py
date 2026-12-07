"""MKPLAY 0.5.0 — decodificación y análisis (BPM, grid pegado a los golpes, key).

Port en numpy del análisis de la versión web (src/analysis.js):
- BPM: envolvente de ataques (bajos + todo + agudos), espectro de tempo por
  ventanas, decisión de octava y afinación fina con toda la rola.
- Grid: cada beat busca el inicio de su golpe en ±40 ms sobre la envolvente de
  picos (la misma que dibuja la onda) y con todos los golpes se ajusta una recta.
  El primer beat del grid = el primer golpe claro de la rola.
- Key: picos espectrales sin batería, corrección de afinación, cromagrama y
  perfiles Krumhansl-Kessler + Temperley, con el bajo para decidir mayor/menor.
"""
import json
import os
import shutil
import subprocess
import wave

import numpy as np

SR = 44100
AUDIO_EXT = (".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac", ".aif", ".aiff", ".opus")
ANALYSIS_V = 4
PEAK_BLK = 64                 # muestras por punto de la onda
ENV_BLK = 22                  # envolvente para el grid: ~0.5 ms
ENV_RATE = SR / ENV_BLK


class DecodeError(Exception):
    pass


# ───────────────────────── decodificación ─────────────────────────
def _decode_ffmpeg(path):
    p = subprocess.run(
        ["ffmpeg", "-v", "error", "-nostdin", "-i", path,
         "-f", "s16le", "-acodec", "pcm_s16le", "-ac", "2", "-ar", str(SR), "-"],
        capture_output=True)
    if p.returncode != 0 or not p.stdout:
        raise DecodeError(p.stderr.decode(errors="ignore")[-200:] or "ffmpeg failed")
    return np.frombuffer(p.stdout, dtype=np.int16).reshape(-1, 2).copy()


def _decode_wav(path):
    with wave.open(path, "rb") as w:
        ch, sw, sr, nf = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        raw = w.readframes(nf)
    if sw != 2:
        raise DecodeError("sin ffmpeg solo WAV de 16 bits")
    a = np.frombuffer(raw, dtype=np.int16).reshape(-1, ch)
    a = np.repeat(a, 2, axis=1) if ch == 1 else a[:, :2]
    if sr != SR:
        n_out = int(len(a) * SR / sr)
        x = np.linspace(0, len(a) - 1, n_out)
        a = np.stack([np.interp(x, np.arange(len(a)), a[:, c]) for c in range(2)], 1).astype(np.int16)
    return np.ascontiguousarray(a)


def _decode_miniaudio(path):
    import miniaudio
    d = miniaudio.decode_file(path, output_format=miniaudio.SampleFormat.SIGNED16, nchannels=2, sample_rate=SR)
    return np.frombuffer(d.samples, dtype=np.int16).reshape(-1, 2).copy()


def _has_miniaudio():
    try:
        import miniaudio  # noqa: F401
        return True
    except ImportError:
        return False


def decode(path):
    """int16 estéreo a 44.1 kHz. ffmpeg si existe (Knulli); si no, miniaudio (MP3, FLAC, WAV, OGG)."""
    if shutil.which("ffmpeg"):
        return _decode_ffmpeg(path)
    ext = os.path.splitext(path)[1].lower()
    if ext in (".mp3", ".flac", ".wav", ".ogg") and _has_miniaudio():
        try:
            return _decode_miniaudio(path)
        except Exception as e:     # noqa: BLE001
            if ext != ".wav":
                raise DecodeError(f"no pude leer el archivo: {e}")
    if ext == ".wav":
        return _decode_wav(path)
    raise DecodeError("este formato necesita ffmpeg (usa MP3, FLAC, WAV u OGG)")


def list_music(root):
    """Todas las rolas debajo de root (recursivo), ordenadas."""
    out = []
    for d, dirs, files in os.walk(root):
        dirs[:] = sorted(x for x in dirs if not x.startswith("."))
        for f in sorted(files, key=str.lower):
            if f.lower().endswith(AUDIO_EXT) and not f.startswith("."):
                out.append(os.path.join(d, f))
    return out


def parse_name(path):
    base = os.path.splitext(os.path.basename(path))[0].replace("_", " ").strip()
    if " - " in base:
        a, t = base.split(" - ", 1)
        return a.strip(), t.strip()
    return "", base


# ───────────────────────── onda ─────────────────────────
def peaks(data):
    """(picos por bloque de 64 normalizados, vista general de 480, primer sonido en s)."""
    n = len(data) // PEAK_BLK
    a = np.abs(data[: n * PEAK_BLK].astype(np.int32)).max(axis=1).reshape(n, PEAK_BLK).max(axis=1).astype(np.float32)
    m = float(a.max()) or 1.0
    a /= m
    ov = np.array([a[i * n // 480:(i + 1) * n // 480].max() if (i + 1) * n // 480 > i * n // 480 else 0.0
                   for i in range(480)], np.float32)
    nz = np.nonzero(a > 0.02)[0]
    first = float(nz[0] * PEAK_BLK / SR) if len(nz) else 0.0
    return a, ov, first


def peak_env(data):
    n = len(data) // ENV_BLK
    return np.abs(data[: n * ENV_BLK].astype(np.int32)).max(axis=1).reshape(n, ENV_BLK).max(axis=1).astype(np.float32) / 32768.0


def mono_11k(data):
    n = len(data) // 4
    m = data[: n * 4].astype(np.float32).mean(axis=1) / 32768.0
    return m.reshape(n, 4).mean(axis=1), SR / 4


# ───────────────────────── BPM ─────────────────────────
def _onsets(x, sr):
    hop = int(round(sr / 100))
    fps = sr / hop
    nf = len(x) // hop - 1
    if nf < 10:
        return None, None, fps
    win = 2 * hop
    sl, sf, sh = (np.empty(nf, np.float64) for _ in range(3))
    w = np.hanning(win).astype(np.float32)
    freqs = np.fft.rfftfreq(win, 1 / sr)
    lo, hi = freqs <= 150, freqs >= 3000
    for s in range(0, nf, 4000):
        e = min(nf, s + 4000)
        idx = np.arange(s, e)[:, None] * hop + np.arange(win)[None, :]   # por pedazos: poca memoria
        p = np.abs(np.fft.rfft(x[idx] * w, axis=1)) ** 2
        sl[s:e] = p[:, lo].sum(1); sf[s:e] = p.sum(1); sh[s:e] = p[:, hi].sum(1)

    def comp(e):
        return np.log1p(1000 * e / (e.max() + 1e-12))

    cl, cf, ch = comp(sl), comp(sf), comp(sh)
    dl = np.maximum(0, np.diff(cl, prepend=cl[0]))
    o = dl + 0.6 * np.maximum(0, np.diff(cf, prepend=cf[0])) + 0.4 * np.maximum(0, np.diff(ch, prepend=ch[0]))

    def detrend(v):
        wd = int(round(fps / 2))
        ps = np.concatenate([[0], np.cumsum(v)])
        i = np.arange(len(v))
        lo_, hi_ = np.maximum(0, i - wd), np.minimum(len(v), i + wd + 1)
        return np.maximum(0, v - (ps[hi_] - ps[lo_]) / (hi_ - lo_))

    return detrend(o), detrend(dl), fps


class _Spec:
    """|DFT| de la envolvente en cualquier frecuencia (FFT con relleno de ceros)."""

    def __init__(self, v, fps, nfft):
        self.m = np.abs(np.fft.rfft(v, nfft))
        self.k = nfft / fps                  # bins por Hz

    def at(self, bpm):
        i = np.rint(np.asarray(bpm) / 60 * self.k).astype(np.int64)
        return self.m[np.clip(i, 0, len(self.m) - 1)]

    def score(self, bpm):
        bpm = np.asarray(bpm, np.float64)
        return self.at(bpm) + 0.5 * self.at(bpm * 2) + 0.25 * self.at(bpm * 4)


def _prior(b):
    z = np.log2(b / 120) / 0.9
    return np.exp(-0.5 * z * z)


def bpm_grid(x, sr, env=None, env_rate=ENV_RATE):
    o, oL, fps = _onsets(x, sr)
    if o is None or len(o) < fps * 8:
        return None
    n = len(o)
    # 1) espectro de tempo por ventanas de 20 s
    W = int(min(n, fps * 20)); H = W // 2
    cands = np.arange(50, 220.001, 0.5)
    sc = np.zeros(len(cands))
    nw = 0
    for s in range(0, n - W + 1, H):
        sc += _Spec(o[s:s + W], fps, 1 << 16).score(cands); nw += 1
    bi = int(np.argmax(sc))

    def at(b):
        i = int(round((b - 50) / 0.5))
        if i < 0 or i >= len(sc):
            return 0.0
        return max(sc[i], sc[i - 1] if i > 0 else 0, sc[i + 1] if i + 1 < len(sc) else 0)

    # 2) octava
    b0 = cands[bi]; best, bestv = b0, -1
    for mlt in (0.5, 1, 2, 2 / 3, 1.5):
        b = b0 * mlt
        if b < 50 or b > 220:
            continue
        v = at(b) * _prior(b) * (1 if mlt == 1 else 0.95 if mlt in (0.5, 2) else 0.8)
        if v > bestv:
            bestv, best = v, b
    # 3) afinación fina con toda la rola
    full = _Spec(o, fps, 1 << max(20, int(np.ceil(np.log2(n))) + 4))
    fine = np.arange(best - 1, best + 1.0001, 0.002)
    fs = full.score(fine)
    gb = float(fine[int(np.argmax(fs))]); fv = float(fs.max())
    result = gb
    ri = round(gb)
    if abs(gb - ri) < 0.08 and full.score(ri) >= 0.97 * fv:
        result = float(ri)
    else:
        rh = round(gb * 2) / 2
        if abs(gb - rh) < 0.04 and full.score(rh) >= 0.985 * fv:
            result = rh
    # 4) fase aproximada (peine sobre la envolvente de ataques)
    beatF = fps * 60 / result

    def comb(off):
        t = np.arange(off, n - 2, beatF)
        i = t.astype(np.int64); fr = t - i
        return float((o[i] * (1 - fr) + o[i + 1] * fr).sum() + 0.5 * (o[np.maximum(i - 1, 0)] + o[i + 2]).sum())

    offs = np.arange(0, beatF, 0.5)
    es = [comb(v) for v in offs]
    bo = float(offs[int(np.argmax(es))])
    fo = np.arange(bo - 0.5, bo + 0.5001, 0.1)
    es2 = [comb(v) for v in fo]
    bo = float(fo[int(np.argmax(es2))])
    if bo < 0:
        bo += beatF
    coarse_off = (bo + 0.5) / fps
    # 5) grid fino sobre los golpes reales
    if env is not None:
        g = _grid(env, env_rate, result, coarse_off)
        if g:
            return g
    return {"bpm": round(result, 4), "offset": coarse_off}


def _grid(env, rate, bpm, off0):
    n = len(env)
    T0 = 60 / bpm
    W, F, R = int(round(0.04 * rate)), int(round(0.01 * rate)), max(2, int(round(0.003 * rate)))
    padded = np.concatenate([np.zeros(W + F + R, np.float32), env])   # antes del inicio = silencio
    P = W + F + R
    pts = []
    k = int(np.floor(-off0 / T0))   # un beat antes: el primer golpe puede caer justo en 0
    while True:
        tk = off0 + k * T0
        c = int(round(tk * rate))
        if c + W + F >= n:
            break
        if c + W < 0:
            k += 1
            continue
        i0 = max(0, c - W) + P
        seg = padded[i0 - R: c + W + 1 + P]
        # subida respecto al mínimo de los R puntos anteriores
        win = np.lib.stride_tricks.sliding_window_view(seg, R + 1)
        rise = win[:, -1] - win[:, :-1].min(axis=1)
        j = int(np.argmax(rise))
        if rise[j] <= 0:
            k += 1
            continue
        ir = i0 + j
        floor = padded[ir - F: ir].min()
        peak = padded[ir: ir + F + 1].max()
        thr = floor + 0.25 * (peak - floor)
        seg2 = padded[ir - F: ir + 1]
        ja = ir - F + int(np.argmax(seg2 >= thr))
        prev, cur = padded[ja - 1], padded[ja]
        fr = (thr - prev) / (cur - prev) if cur > prev else 1.0
        pts.append((k, (ja - P - 1 + min(1.0, max(0.0, fr))) / rate, peak - floor))
        k += 1
    if len(pts) < 8:
        return None
    ks = np.array([p[0] for p in pts], np.float64)
    ts = np.array([p[1] for p in pts], np.float64)
    ss = np.array([p[2] for p in pts], np.float64)
    med = float(np.sort(ss)[len(ss) // 2])
    use = ss >= 0.5 * med

    def fit(m):
        b, a = np.polyfit(ks[m], ts[m], 1)
        return a, b

    a, b = fit(use)
    for _ in range(3):
        keep = use & (np.abs(ts - (a + b * ks)) < 0.006)
        if keep.sum() < 8:
            break
        use = keep
        a, b = fit(use)

    def rms(a_, b_):
        r = ts[use] - (a_ + b_ * ks[use])
        return float(np.sqrt((r * r).mean()))

    bpm_fit, r0 = 60 / b, rms(a, b)
    for cand in (round(bpm_fit), round(bpm_fit * 2) / 2):
        if abs(cand - bpm_fit) > 0.03:
            continue
        Tb = 60 / cand
        a2 = float(np.sort(ts[use] - ks[use] * Tb)[use.sum() // 2])
        r2 = rms(a2, Tb)
        if r2 <= r0 + 0.0007:
            a, b, bpm_fit, r0 = a2, Tb, float(cand), r2
            break
    first_k = None
    for kk, s in zip(ks, ss):
        if s >= 0.3 * med:
            first_k = kk
            break
    if first_k is None:
        first_k = ks[use][0]
    first = a + b * first_k
    while first < -0.05:      # si arranca justo en el golpe, el primer beat se queda ahí
        first += b
    return {"bpm": round(bpm_fit, 4), "offset": float(first), "grid_rms": r0}


# ───────────────────────── KEY ─────────────────────────
KK_MAJ = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
KK_MIN = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
TP_MAJ = np.array([0.748, 0.060, 0.488, 0.082, 0.670, 0.460, 0.096, 0.715, 0.104, 0.366, 0.057, 0.400])
TP_MIN = np.array([0.712, 0.084, 0.474, 0.618, 0.049, 0.460, 0.105, 0.747, 0.404, 0.067, 0.133, 0.330])


def _pearson(a, prof, rot):
    b = np.roll(prof, rot)
    a = a - a.mean(); b = b - b.mean()
    return float((a * b).sum() / np.sqrt((a * a).sum() * (b * b).sum() + 1e-12))


def detect_key(x, sr):
    N, hop = 8192, 4096
    bf = sr / N
    kLo, kHi = int(np.ceil(60 / bf)), min(N // 2 - 2, int(2100 / bf))
    nfr = (len(x) - N) // hop + 1
    if nfr < 2:
        return None
    win = np.hanning(N).astype(np.float32)
    Wb = 12
    pm, pw = [], []
    for s in range(0, nfr, 32):
        e = min(nfr, s + 32)
        idx = (np.arange(s, e)[:, None] * hop) + np.arange(N)[None, :]
        mag = np.abs(np.fft.rfft(x[idx] * win, axis=1)).astype(np.float64)
        tot = mag.sum(1)
        mag = mag[tot >= 1e-3]
        if not len(mag):
            continue
        ps = np.concatenate([np.zeros((len(mag), 1)), np.cumsum(mag, axis=1)], axis=1)
        k = np.arange(kLo, kHi + 1)
        lo_, hi_ = np.maximum(0, k - Wb), np.minimum(N // 2, k + Wb + 1)
        mean = (ps[:, hi_] - ps[:, lo_]) / (hi_ - lo_)
        m = mag[:, k]; l = mag[:, k - 1]; r = mag[:, k + 1]
        ok = (m > l) & (m >= r) & (m >= 1.6 * mean)
        fi, ki = np.nonzero(ok)
        if not len(fi):
            continue
        a_ = np.log(l[fi, ki] + 1e-12); b_ = np.log(m[fi, ki] + 1e-12); c_ = np.log(r[fi, ki] + 1e-12)
        den = a_ - 2 * b_ + c_
        p = np.where(den != 0, 0.5 * (a_ - c_) / np.where(den == 0, 1, den), 0)
        f = (k[ki] + p) * bf
        pm.append(69 + 12 * np.log2(f / 440)); pw.append(m[fi, ki] - mean[fi, ki])
    if not pm:
        return None
    pm, pw = np.concatenate(pm), np.concatenate(pw)
    d = 2 * np.pi * (pm - np.round(pm))
    tuning = np.arctan2((pw * np.sin(d)).sum(), (pw * np.cos(d)).sum()) / (2 * np.pi)
    mm = pm - tuning
    pc = np.round(mm).astype(np.int64)
    wgt = pw * np.cos(np.pi * (mm - pc)) ** 2
    ch = np.bincount(pc % 12, weights=wgt, minlength=12)
    chB = np.bincount(pc[pc < 55] % 12, weights=wgt[pc < 55], minlength=12)
    if ch.sum() <= 0:
        return None
    mb = chB.max() or 1e-12
    scores = []
    for t in range(12):
        bass = 0.6 * chB[t] / mb
        scores.append((_pearson(ch, KK_MAJ, t) + _pearson(ch, TP_MAJ, t) + bass, t))
        scores.append((_pearson(ch, KK_MIN, t) + _pearson(ch, TP_MIN, t) + bass, t + 12))
    scores.sort(reverse=True)
    return {"key": scores[0][1], "tuning_cents": int(round(tuning * 100))}


def analyze(data):
    """data int16 estéreo 44.1 kHz -> dict con bpm, offset (primer golpe) y key."""
    x, sr = mono_11k(data)
    out = {"av": ANALYSIS_V}
    g = bpm_grid(x, sr, peak_env(data))
    if g:
        out.update(g)
    k = detect_key(x, sr)
    if k:
        out.update(k)
    return out


# ───────────────────────── notación ─────────────────────────
NAMES = ['C', 'Db', 'D', 'Eb', 'E', 'F', 'F#', 'G', 'Ab', 'A', 'Bb', 'B']
NAMES_MIN = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'Bb', 'B']


def open_key_num(k):
    minor, pc = k >= 12, k % 12
    maj = (pc + 3) % 12 if minor else pc
    return (maj * 7) % 12 + 1


def notation(k, style="camelot"):
    if k is None or k < 0:
        return "--"
    minor, n = k >= 12, open_key_num(k)
    if style == "camelot":
        return f"{(n - 1 + 7) % 12 + 1}{'A' if minor else 'B'}"
    if style == "clasica":
        return NAMES_MIN[k % 12] + "m" if minor else NAMES[k % 12]
    return f"{n}{'m' if minor else 'd'}"


def long_name(k):
    if k is None or k < 0:
        return ""
    return NAMES_MIN[k % 12] + " menor" if k >= 12 else NAMES[k % 12] + " mayor"


def transpose(k, semis):
    if k is None or k < 0:
        return k
    base = 12 if k >= 12 else 0
    return base + ((k % 12) + semis) % 12


# ───────────────────────── caché ─────────────────────────
class Cache:
    """Análisis, CUE y hotcues por rola (cache.json junto a la app)."""

    def __init__(self, path):
        self.path = path
        try:
            with open(path) as f:
                self.d = json.load(f)
        except (OSError, ValueError):
            self.d = {}

    @staticmethod
    def key(path):
        try:
            st = os.stat(path)
            return f"{os.path.basename(path)}|{st.st_size}"
        except OSError:
            return os.path.basename(path)

    def get(self, path):
        return self.d.get(self.key(path), {})

    def put(self, path, **kw):
        e = self.d.setdefault(self.key(path), {})
        e.update(kw)
        self.save()

    def save(self):
        try:
            tmp = self.path + ".tmp"
            with open(tmp, "w") as f:
                json.dump(self.d, f)
            os.replace(tmp, self.path)
        except OSError:
            pass
