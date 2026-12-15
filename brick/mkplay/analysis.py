"""MKPLAY 0.5.4 — decodificación y análisis (BPM, grid pegado a los golpes, key).

Port en numpy del análisis de la versión web (src/analysis.js):
- BPM: envolvente de ataques (bajos + todo + agudos), espectro de tempo por
  ventanas, decisión de octava y afinación fina con toda la rola.
- Grid: cada beat busca el inicio de su golpe en ±40 ms sobre la envolvente de
  picos (la misma que dibuja la onda) y con todos los golpes se ajusta una recta.
  El primer beat del grid = el primer golpe claro de la rola.
- Key: picos espectrales sin batería, corrección de afinación, cromagrama y
  perfiles Krumhansl-Kessler + Temperley, con el bajo para decidir mayor/menor.
"""
import base64
import json
import os
import re
import shutil
import subprocess
import sys
import wave

import numpy as np

SR = 44100
AUDIO_EXT = (".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac", ".aif", ".aiff", ".opus")
ANALYSIS_V = 6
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


LOW_BLK = 5                   # envolvente del bombo: 11025 / 5 = 2205 por segundo


def low_env(x, sr, fc=140.0, f2=260.0):
    """Envolvente de la banda del bombo (< ~150 Hz) sobre la señal de 11 kHz.
    Filtro por FFT con caída suave (sin pre-eco fuerte), por pedazos con traslape."""
    n = len(x)
    N, OV = 1 << 16, 2048
    out = np.empty(n, np.float32)
    fr = np.fft.rfftfreq(N, 1 / sr)
    H = np.clip((f2 - fr) / (f2 - fc), 0, 1)
    H = 0.5 - 0.5 * np.cos(np.pi * H)
    step = N - 2 * OV
    for s in range(-OV, n, step):
        a, b = max(0, s), min(n, s + N)
        seg = np.zeros(N, np.float32)
        seg[a - s: b - s] = x[a:b]
        y = np.fft.irfft(np.fft.rfft(seg) * H, N)
        o0, o1 = s + OV, min(n, s + OV + step)
        if o1 > o0:
            out[max(0, o0):o1] = y[max(0, o0) - s: o1 - s]
    m = len(out) // LOW_BLK
    return np.abs(out[: m * LOW_BLK]).reshape(m, LOW_BLK).max(axis=1), sr / LOW_BLK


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


def bpm_grid(x, sr, env=None, env_rate=ENV_RATE, lenv=None, lrate=None):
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

    # la fase se toma del bombo (banda baja); si casi no hay bombo, de todos los ataques
    ph = oL if oL.sum() > 0.15 * o.sum() else o

    def comb(off):
        t = np.arange(off, n - 2, beatF)
        i = t.astype(np.int64); fr = t - i
        return float((ph[i] * (1 - fr) + ph[i + 1] * fr).sum() + 0.5 * (ph[np.maximum(i - 1, 0)] + ph[i + 2]).sum())

    offs = np.arange(0, beatF, 0.5)
    es = [comb(v) for v in offs]
    bo = float(offs[int(np.argmax(es))])
    fo = np.arange(bo - 0.5, bo + 0.5001, 0.1)
    es2 = [comb(v) for v in fo]
    bo = float(fo[int(np.argmax(es2))])
    if bo < 0:
        bo += beatF
    coarse_off = (bo + 0.5) / fps
    # 5) grid fino: primero sobre los bombos (qué golpe es cada beat), luego el ataque exacto
    t0 = _audio_start(env, env_rate) if env is not None else 0.0
    gl = _grid(lenv, lrate, result, coarse_off, 0.06) if lenv is not None else None
    if gl:
        a, b = gl["a"], gl["b"]
        # la envolvente del bombo sube unos ms tarde: el ataque real se busca un poco antes
        gb = _grid(env, env_rate, gl["bpm"], a - 0.025, 0.03, snap=False) if env is not None else None
        if gb:
            # el ataque exacto (todas las bandas) cerca de cada bombo; la pendiente (BPM) se queda
            d = gb["ts"] - gb["ks"] * b
            a2 = float(np.median(d[gb["use"]]))
            if abs(a2 - a) < 0.06:
                a = a2
        return _result(a, b, t0, gl["rms"], gl["bpm"])
    if env is not None:
        g = _grid(env, env_rate, result, coarse_off, 0.04)
        if g:
            return _result(g["a"], g["b"], t0, g["rms"], g["bpm"])
    return {"bpm": round(result, 4), "offset": coarse_off}


def _audio_start(env, rate, db=-36.0):
    """Dónde empieza a sonar la rola (primer punto arriba de -36 dB del pico)."""
    thr = float(env.max()) * 10 ** (db / 20)
    i = int(np.argmax(env > thr)) if (env > thr).any() else 0
    return i / rate


def _result(a, b, t0, rms, bpm):
    """Primer beat = la línea del grid donde empieza a sonar la rola (o la siguiente)."""
    k = np.ceil((t0 - 0.07 - a) / b)
    first = a + b * k
    return {"bpm": round(bpm, 4), "offset": float(first), "grid_rms": rms}


def _grid(env, rate, bpm, off0, win=0.04, snap=True):
    """Busca el ataque de cada beat cerca de la posición estimada y ajusta una recta."""
    n = len(env)
    T0 = 60 / bpm
    search = win
    W, F, R = int(round(win * rate)), int(round(0.01 * rate)), max(2, int(round(0.003 * rate)))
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
    for cand in ((round(bpm_fit), round(bpm_fit * 2) / 2) if snap else ()):
        if abs(cand - bpm_fit) > 0.035:
            continue
        Tb = 60 / cand
        a2 = float(np.sort(ts[use] - ks[use] * Tb)[use.sum() // 2])
        r2 = rms(a2, Tb)
        if r2 <= r0 + (0.0007 if search <= 0.04 else 0.002) or abs(cand - bpm_fit) < 0.012:
            a, b, bpm_fit, r0 = a2, Tb, float(cand), r2
            break
    return {"a": float(a), "b": float(b), "rms": r0, "bpm": float(bpm_fit), "ks": ks, "ts": ts, "ss": ss, "use": use}


# ───────────────────────── KEY ─────────────────────────
KK_MAJ = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
KK_MIN = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
TP_MAJ = np.array([0.748, 0.060, 0.488, 0.082, 0.670, 0.460, 0.096, 0.715, 0.104, 0.366, 0.057, 0.400])
TP_MIN = np.array([0.712, 0.084, 0.474, 0.618, 0.049, 0.460, 0.105, 0.747, 0.404, 0.067, 0.133, 0.330])


def _pearson(a, prof, rot):
    b = np.roll(prof, rot)
    a = a - a.mean(); b = b - b.mean()
    return float((a * b).sum() / np.sqrt((a * a).sum() * (b * b).sum() + 1e-12))


def _median_time(S, L=17, step=96):
    """Mediana en el tiempo por columnas (poca memoria)."""
    pad = L // 2
    out = np.empty_like(S)
    for c in range(0, S.shape[1], step):
        P = np.pad(S[:, c:c + step], ((pad, pad), (0, 0)), mode="edge")
        out[:, c:c + step] = np.median(np.lib.stride_tricks.sliding_window_view(P, L, axis=0), axis=-1)
    return out


def _median_freq(S, L=17, step=128):
    pad = L // 2
    out = np.empty_like(S)
    for r in range(0, S.shape[0], step):
        P = np.pad(S[r:r + step], ((0, 0), (pad, pad)), mode="edge")
        out[r:r + step] = np.median(np.lib.stride_tricks.sliding_window_view(P, L, axis=1), axis=-1)
    return out


def detect_key(x, sr):
    """Key: espectro sin los golpes (lo que dura = armonía), afinación, croma y perfiles
    Krumhansl + Temperley, con preferencia por menor (casi todo el house; afinado contra Serato y rekordbox)."""
    N, hop = 8192, 4096
    nfr = (len(x) - N) // hop + 1
    if nfr < 8:
        return None
    bf = sr / N
    kmax = int(2000 / bf)
    win = np.hanning(N).astype(np.float32)
    S = np.empty((nfr, kmax), np.float32)
    for s0 in range(0, nfr, 64):
        e = min(nfr, s0 + 64)
        idx = (np.arange(s0, e)[:, None] * hop) + np.arange(N)[None, :]
        S[s0:e] = np.abs(np.fft.rfft(x[idx] * win, axis=1))[:, :kmax]
    # afinación con los picos del espectro
    m = S[:, 1:-1]; l = S[:, :-2]; r = S[:, 2:]
    ok = (m > l) & (m >= r) & (m > 0.05 * S.max())
    fi, ki = np.nonzero(ok)
    if len(fi) < 50:
        return None
    a_, b_, c_ = np.log(l[fi, ki] + 1e-9), np.log(m[fi, ki] + 1e-9), np.log(r[fi, ki] + 1e-9)
    den = a_ - 2 * b_ + c_
    pk = np.where(den != 0, 0.5 * (a_ - c_) / np.where(den == 0, 1, den), 0)
    f = (ki + 1 + pk) * bf
    sel = f > 60
    pm = 69 + 12 * np.log2(f[sel] / 440); pw = m[fi, ki][sel]
    d = 2 * np.pi * (pm - np.round(pm))
    tuning = float(np.arctan2((pw * np.sin(d)).sum(), (pw * np.cos(d)).sum()) / (2 * np.pi))
    # quitar golpes: se queda lo que dura en el tiempo más que lo que se abre en frecuencia
    H = S * (_median_time(S, 9) > _median_freq(S))
    fr = np.arange(kmax) * bf
    okf = (fr >= 55) & (fr <= 1760)
    midi = 69 + 12 * np.log2(fr[okf] / 440) - tuning
    pc = np.round(midi).astype(np.int64) % 12
    wgt = np.cos(np.pi * (midi - np.round(midi))) ** 2
    spec_sum = H[:, okf].sum(0) * wgt
    ch = np.bincount(pc, weights=spec_sum, minlength=12)
    if ch.sum() <= 0:
        return None
    scores = []
    for t in range(12):
        scores.append((_pearson(ch, KK_MAJ, t) + _pearson(ch, TP_MAJ, t), t))
        scores.append((_pearson(ch, KK_MIN, t) + _pearson(ch, TP_MIN, t) + 0.3, t + 12))
    scores.sort(reverse=True)
    return {"key": scores[0][1], "tuning_cents": int(round(tuning * 100))}


def analyze(data):
    """data int16 estéreo 44.1 kHz -> dict con bpm, offset (primer golpe) y key."""
    x, sr = mono_11k(data)
    out = {"av": ANALYSIS_V}
    le, lr = low_env(x, sr)
    g = bpm_grid(x, sr, peak_env(data), ENV_RATE, le, lr)
    if g:
        out.update(g)
    k = detect_key(x, sr)
    if k:
        out.update(k)
    return out


# ───────────────────────── etiquetas del archivo (key de Mixed In Key, Beatport, rekordbox…) ─────────────────────────
_NOTE = {"C": 0, "C#": 1, "DB": 1, "D": 2, "D#": 3, "EB": 3, "E": 4, "F": 5, "F#": 6, "GB": 6, "G": 7, "G#": 8,
         "AB": 8, "A": 9, "A#": 10, "BB": 10, "B": 11}


def parse_key(txt):
    """'5A', '8m' (Open Key), 'Abm', 'G# minor', 'C', 'F#maj', '4A - 124' -> 0-23 (12+ = menor) o None."""
    if not txt:
        return None
    t = str(txt).strip().upper().replace("♯", "#").replace("♭", "B").split(" - ")[0].strip()
    m = re.fullmatch(r"(\d{1,2})\s*([AB])", t)
    if m and 1 <= int(m.group(1)) <= 12:                      # Camelot
        n, minor = int(m.group(1)), m.group(2) == "A"
        okn = (n - 1 - 7) % 12 + 1
        maj = ((okn - 1) * 7) % 12
        return (maj + 9) % 12 + 12 if minor else maj
    m = re.fullmatch(r"(\d{1,2})\s*([MD])", t)
    if m and 1 <= int(m.group(1)) <= 12:                      # Open Key
        n, minor = int(m.group(1)), m.group(2) == "M"
        maj = ((n - 1) * 7) % 12
        return (maj + 9) % 12 + 12 if minor else maj
    m = re.fullmatch(r"([A-G])([#B]?)\s*(M|MIN|MINOR|MOLL|-|MAJ|MAJOR|DUR)?", t)
    if m:
        pc = _NOTE.get(m.group(1) + m.group(2))
        if pc is None:
            return None
        q = m.group(3) or ""
        return pc + 12 if q in ("M", "MIN", "MINOR", "MOLL", "-") else pc
    return None


def _id3_text(data):
    if not data:
        return ""
    enc, b = data[0], data[1:]
    try:
        if enc == 1:
            return b.decode("utf-16").strip("\x00")
        if enc == 2:
            return b.decode("utf-16-be").strip("\x00")
        if enc == 3:
            return b.decode("utf-8", "ignore").strip("\x00")
        return b.decode("latin-1").strip("\x00")
    except UnicodeDecodeError:
        return ""


def _id3_frames(buf):
    """Frames de un bloque ID3v2 (bytes desde 'ID3'). Devuelve {id: [datos]}."""
    out = {}
    if len(buf) < 10 or buf[:3] != b"ID3":
        return out
    ver = buf[3]
    size = ((buf[6] & 127) << 21) | ((buf[7] & 127) << 14) | ((buf[8] & 127) << 7) | (buf[9] & 127)
    i, end = 10, min(len(buf), 10 + size)
    if buf[5] & 0x40 and ver >= 3:                            # cabecera extendida
        ext = int.from_bytes(buf[10:14], "big")
        i += ext if ver == 3 else ((buf[10] & 127) << 21 | (buf[11] & 127) << 14 | (buf[12] & 127) << 7 | (buf[13] & 127))
    while i + (6 if ver == 2 else 10) <= end:
        if ver == 2:
            fid, fs, hl = buf[i:i + 3].decode("latin-1"), int.from_bytes(buf[i + 3:i + 6], "big"), 6
        else:
            fid = buf[i:i + 4].decode("latin-1", "ignore")
            raw = buf[i + 4:i + 8]
            fs = ((raw[0] & 127) << 21 | (raw[1] & 127) << 14 | (raw[2] & 127) << 7 | (raw[3] & 127)) if ver == 4 else int.from_bytes(raw, "big")
            hl = 10
        if not fid.strip("\x00") or fs <= 0:
            break
        out.setdefault(fid, []).append(buf[i + hl:i + hl + fs])
        i += hl + fs
    return out


def read_tags(path):
    """key y BPM guardados en el archivo (ID3 en MP3/AIFF/WAV, Vorbis en FLAC). Nunca falla."""
    key = bpm = None
    try:
        with open(path, "rb") as fh:
            head = fh.read(12)
            fh.seek(0)
            texts = {}
            if head[:3] == b"ID3":
                hdr = fh.read(10)
                size = ((hdr[6] & 127) << 21) | ((hdr[7] & 127) << 14) | ((hdr[8] & 127) << 7) | (hdr[9] & 127)
                fr = _id3_frames(hdr + fh.read(size))
            elif head[:4] in (b"FORM", b"RIFF"):                # AIFF / WAV: bloque "ID3 " o "id3 "
                data = fh.read(64 * 1024 * 1024)
                j = max(data.find(b"ID3 "), data.find(b"id3 "))
                fr = _id3_frames(data[j + 8:]) if j >= 0 else {}
            elif head[:4] == b"fLaC":
                fh.seek(4)
                fr = {}
                while True:
                    bh = fh.read(4)
                    if len(bh) < 4:
                        break
                    last, typ, ln = bh[0] & 0x80, bh[0] & 0x7F, int.from_bytes(bh[1:4], "big")
                    blk = fh.read(ln)
                    if typ == 4:
                        vl = int.from_bytes(blk[:4], "little"); p = 4 + vl
                        n = int.from_bytes(blk[p:p + 4], "little"); p += 4
                        for _ in range(n):
                            ln2 = int.from_bytes(blk[p:p + 4], "little"); p += 4
                            k_, _, v_ = blk[p:p + ln2].decode("utf-8", "ignore").partition("=")
                            texts[k_.upper()] = v_
                            p += ln2
                    if last:
                        break
            else:
                fr = {}
            for fid in ("TKEY", "TKE"):
                for d in fr.get(fid, []):
                    texts.setdefault("KEY", _id3_text(d))
            for fid in ("TBPM", "TBP"):
                for d in fr.get(fid, []):
                    texts.setdefault("BPM", _id3_text(d))
            for d in fr.get("GEOB", []):                         # Mixed In Key: {"key":"4A",...}
                raw = d.replace(b"\x00", b"")
                cands = [raw] + [base64.b64decode(b + b"==") for b in re.findall(rb"eyJ[A-Za-z0-9+/=]+", raw)]
                for c in cands:
                    m = re.search(rb'"key"\s*:\s*"([^"]+)"', c)
                    if m:
                        texts.setdefault("MIKKEY", m.group(1).decode("latin-1"))
                        break
            for d in fr.get("COMM", []):                         # "4A - 124"
                t = _id3_text(d[:1] + d[4:]).split("\x00")[-1]
                if re.match(r"^\s*\d{1,2}[AB]\s*(-|$)", t):
                    texts.setdefault("COMMKEY", t)
            for k_ in ("KEY", "INITIALKEY", "MIKKEY", "COMMKEY"):
                key = parse_key(texts.get(k_))
                if key is not None:
                    break
            try:
                b = float((texts.get("BPM") or "").replace(",", "."))
                bpm = b if 40 <= b <= 250 else None
            except ValueError:
                bpm = None
    except OSError:
        pass
    return {"key_tag": key, "bpm_tag": bpm}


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


# ───────────────────────── proceso aparte ─────────────────────────
def _worker():
    """Analiza en otro proceso, con prioridad baja, para que el audio nunca se trabe.
    Lee una ruta por línea y responde una línea JSON por rola."""
    try:
        os.nice(10)
    except OSError:
        pass
    for line in sys.stdin:
        path = line.rstrip("\n")
        if not path:
            continue
        try:
            d = decode(path)
            r = analyze(d)
            del d
            r.update(read_tags(path))
            r["ok"] = True
        except Exception as e:      # noqa: BLE001
            r = {"ok": False, "err": str(e)[:200]}
        r["path"] = path
        sys.stdout.write(json.dumps(r) + "\n")
        sys.stdout.flush()


if __name__ == "__main__" and "--worker" in sys.argv:
    _worker()
