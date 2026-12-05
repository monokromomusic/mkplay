"""Decoding and analysis — numpy ports of detectBPM / detectKey / buildWave
from MKPLAY 1.5 (web)."""
import json
import math
import os
import shutil
import subprocess
import wave

import numpy as np

SR = 44100
AUDIO_EXT = (".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac", ".aif", ".aiff", ".opus")
WAVE_BINS = 16384     # enough detail for zoom 32x on a 512 px wide waveform


class DecodeError(Exception):
    pass


def _probe(path):
    """Original sample rate and channel count (for the info bar)."""
    if shutil.which("ffprobe"):
        try:
            out = subprocess.run(
                ["ffprobe", "-v", "error", "-select_streams", "a:0",
                 "-show_entries", "stream=sample_rate,channels", "-of", "json", path],
                capture_output=True, timeout=10).stdout
            st = json.loads(out)["streams"][0]
            return int(st["sample_rate"]), int(st["channels"])
        except Exception:  # noqa: BLE001
            pass
    return None, None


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
        raise DecodeError("only 16-bit WAV without ffmpeg")
    a = np.frombuffer(raw, dtype=np.int16).reshape(-1, ch)
    a = np.repeat(a, 2, axis=1) if ch == 1 else a[:, :2]
    if sr != SR:   # simple linear resample
        n_out = int(len(a) * SR / sr)
        x = np.linspace(0, len(a) - 1, n_out)
        a = np.stack([np.interp(x, np.arange(len(a)), a[:, c]) for c in range(2)], 1)
        a = a.astype(np.int16)
    return np.ascontiguousarray(a), sr, ch


def decode(path):
    """Returns (int16 stereo array at 44.1k, original_sr, original_channels)."""
    if shutil.which("ffmpeg"):
        sr, ch = _probe(path)
        data = _decode_ffmpeg(path)
        return data, sr or SR, ch or 2
    if path.lower().endswith(".wav"):
        return _decode_wav(path)
    raise DecodeError("ffmpeg not found (only 16-bit WAV supported)")


# ── BPM (autocorrelation of onset envelope, normalized to 80-160) ──
def detect_bpm(data, sr=SR):
    x = np.abs(data[: min(len(data), sr * 60), 0].astype(np.float32))
    step = math.ceil(sr / 4000)
    m = len(x) // step
    if m < 100:
        return None
    ds = x[: m * step].reshape(m, step).max(1)
    dsr = sr / step
    filt = np.maximum(0.0, np.diff(ds, prepend=ds[0]))
    min_lag = int(math.floor(dsr * 60 / 175))
    max_lag = int(math.ceil(dsr * 60 / 70))
    best_c, best_lag = 0.0, min_lag
    for lag in range(min_lag, max_lag + 1):
        ln = int(min(len(ds) - lag, dsr * 30))
        if ln <= 0:
            break
        c = float(np.dot(filt[:ln], filt[lag:lag + ln])) / ln
        if c > best_c:
            best_c, best_lag = c, lag
    bpm = 60 / (best_lag / dsr)
    while bpm < 80:
        bpm *= 2
    while bpm > 160:
        bpm /= 2
    return round(bpm * 10) / 10


# ── KEY (chromagram, major/minor by 3rd) ──
NOTES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


def detect_key(data, sr=SR):
    x = data[:, 0].astype(np.float32) * (1 / 32768)
    s, e = int(len(x) * 0.15), int(len(x) * 0.65)
    chunk = x[s: min(e, s + sr * 45)]
    N = 8192
    if len(chunk) < N:
        return None
    hops = max(1, (len(chunk) - N) // 120)          # ~120 frames is plenty
    win = np.hanning(N).astype(np.float32)
    spec = np.zeros(N // 2 + 1, np.float32)
    for k in range(0, len(chunk) - N, hops):
        spec += np.abs(np.fft.rfft(chunk[k:k + N] * win))
    freqs = np.fft.rfftfreq(N, 1 / sr)
    sel = (freqs >= 60) & (freqs <= 4200)
    f, mag = freqs[sel], spec[sel]
    mag = np.where(mag > mag.max() * 1e-3, mag, 0)
    midi = np.round(12 * np.log2(f / 440) + 69).astype(int)
    chroma = np.bincount(midi % 12, weights=mag, minlength=12)
    mx = int(np.argmax(chroma))
    mode = "maj" if chroma[(mx + 4) % 12] >= chroma[(mx + 3) % 12] else "min"
    return f"{NOTES[mx]} {mode}"


# ── WAVEFORM peaks ──
def build_wave(data, bins=WAVE_BINS):
    x = np.abs(data[:, 0].astype(np.float32)) * (1 / 32768)
    block = max(1, len(x) // bins)
    m = len(x) // block
    return x[: m * block].reshape(m, block).max(1)


def list_dir(path):
    """(dirs, files) sorted, audio files only."""
    try:
        names = os.listdir(path)
    except OSError:
        return [], []
    dirs = sorted([n for n in names if not n.startswith(".") and os.path.isdir(os.path.join(path, n))], key=str.lower)
    files = sorted([n for n in names if n.lower().endswith(AUDIO_EXT)], key=str.lower)
    return dirs, files
