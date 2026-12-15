#!/usr/bin/env python3
"""MKPLAY 0.5.4 alpha — un reproductor para DJ en la palma de tu mano (TrimUI Brick, Knulli).

Misma pantalla y controles que la versión web 0.5.0: lienzo de 512×384 a 2x
(1024×768), sistema visual de AcidGen. Todo se controla con los botones:
SELECT mantenido = SHIFT, SELECT tocado = siguiente pantalla, SELECT + START = salir.
"""
import argparse
import json
import math
import os
import signal
import subprocess
import sys
import threading
import time

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import numpy as np            # noqa: E402
import pygame                 # noqa: E402
import pygame.gfxdraw         # noqa: E402

import analysis as A          # noqa: E402
from controls import BUTTONS, EXTRA, STICKS, Controls, default_path   # noqa: E402
from engine import SR, AudioOut, Deck                  # noqa: E402

VERSION, PHASE = "0.5.4", "alpha"
LW, LH, S = 512, 384, 2
YEL, INK, PAPER = (254, 223, 8), (0, 0, 0), (255, 255, 255)
HERE = os.path.dirname(os.path.abspath(__file__))
SCREENS = ["deck", "musica", "ajustes", "info"]
LOOP_SIZES = [0.25, 0.5, 1, 2, 4, 8, 16, 32]
ZOOMS = [2, 4, 8, 16, 32]
HOT_KEYS = ["A", "B", "X", "Y"]
DEFAULTS = {
    "pitchRange": 8, "pitchStep": 0.05, "bendAmt": 4, "hotGate": False, "quantize": True,
    "keyStyle": "camelot", "bpmRange": "auto", "timeMode": "restante", "autoCue": True,
    "music_dir": "/userdata/music", "audio_chunk": 1024, "layout": "auto", "keySource": "audio", "anaPlaying": False,
}
DPAD = ["LEFT", "UP", "RIGHT", "DOWN"]     # con dos sticks, las flechas son los hotcues 1-4
DPAD_SYM = ["←", "↑", "→", "↓"]
STICK_STEPS = [("LX", "Stick izquierdo", "muévelo a la derecha →"), ("LY", "Stick izquierdo", "muévelo hacia arriba ↑"),
               ("RX", "Stick derecho", "muévelo a la derecha →"), ("RY", "Stick derecho", "muévelo hacia arriba ↑"),
               ("L3", "Stick izquierdo", "apriétalo como botón"), ("R3", "Stick derecho", "apriétalo como botón")]
sys.setswitchinterval(0.002)   # el hilo de audio pide el GIL seguido


def now():
    return time.monotonic() * 1000.0


def clamp(v, a, b):
    return a if v < a else b if v > b else v


def mix(c, a, bg=INK):
    return tuple(int(round(bg[i] + (c[i] - bg[i]) * a)) for i in range(3))


def fmt_len(s):
    s = max(0, s)
    return f"{int(s // 60)}:{int(s % 60):02d}"


# ───────────────────────── dibujo (mismo sistema que la web) ─────────────────────────
class Gfx:
    FONTS = {"UI": ("Rubik-Medium", 11), "UIB": ("Rubik-Bold", 12), "SMALL": ("Rubik-Medium", 9),
             "SMALLB": ("Rubik-Bold", 9), "DISP": ("Righteous", 20), "BIG": ("Righteous", 34),
             "HUGE": ("Righteous", 46), "MEGA": ("Righteous", 64)}
    SYMS = "⇧◀▶←→↑↓↔↕"   # no vienen en las fuentes: se dibujan

    def __init__(self, surf):
        self.s = surf
        self.f, self.dy = {}, {}
        for k, (name, size) in self.FONTS.items():
            fnt = pygame.font.Font(os.path.join(HERE, "assets", name + ".ttf"), max(6, int(round(size * S))))
            self.f[k] = fnt
            asc, desc = fnt.get_ascent(), fnt.get_descent()
            self.dy[k] = fnt.get_height() * asc / (asc - desc) - asc     # 'top' como en el canvas
        self.cache = {}
        face = pygame.image.load(os.path.join(HERE, "assets", "carita.png")).convert_alpha()
        logo = pygame.image.load(os.path.join(HERE, "assets", "logo.png")).convert_alpha()
        self.face = {c: self._tint(face, c) for c in (INK, YEL)}
        self.logo, self.logo_ink = logo, self._tint(logo, INK)
        self.mk = pygame.image.load(os.path.join(HERE, "assets", "mkplay-logo.png")).convert_alpha()
        self._scaled = {}

    @staticmethod
    def _tint(img, c):
        o = img.copy()
        px = pygame.surfarray.pixels3d(o)
        px[:, :, 0], px[:, :, 1], px[:, :, 2] = c
        del px
        return o

    @staticmethod
    def P(v):
        return int(round(v * S))

    def rect(self, x, y, w, h, c):
        if w > 0 and h > 0:
            pygame.draw.rect(self.s, c, pygame.Rect(self.P(x), self.P(y), max(1, self.P(x + w) - self.P(x)), max(1, self.P(y + h) - self.P(y))))

    def rrect(self, x, y, w, h, r, c, width=0):
        R = pygame.Rect(self.P(x), self.P(y), self.P(w), self.P(h))
        pygame.draw.rect(self.s, c, R, width=int(width * S) if width else 0, border_radius=int(min(r, h / 2, w / 2) * S))

    def disc(self, x, y, r, c):
        X, Y, R = self.P(x), self.P(y), max(1, self.P(r))
        pygame.gfxdraw.filled_circle(self.s, X, Y, R, c)
        pygame.gfxdraw.aacircle(self.s, X, Y, R, c)

    def ring(self, x, y, r, th, c):
        X, Y, R = self.P(x), self.P(y), self.P(r)
        pygame.draw.circle(self.s, c, (X, Y), R, max(1, self.P(th)))
        pygame.gfxdraw.aacircle(self.s, X, Y, R, c)

    def tri(self, pts, c):
        q = [(self.P(x), self.P(y)) for x, y in pts]
        pygame.gfxdraw.filled_polygon(self.s, q, c)
        pygame.gfxdraw.aapolygon(self.s, q, c)

    # ── texto (con flechas dibujadas) ──
    def _render(self, f, s, c):
        k = (f, s, c)
        r = self.cache.get(k)
        if r is None:
            if len(self.cache) > 700:
                self.cache.clear()
            r = self.f[f].render(s, True, c)
            self.cache[k] = r
        return r

    def _parts(self, s):
        out, buf = [], ""
        for ch in s:
            if ch in self.SYMS:
                if buf:
                    out.append(buf); buf = ""
                out.append(("sym", ch))
            else:
                buf += ch
        if buf:
            out.append(buf)
        return out

    def size(self, f):
        return self.FONTS[f][1]

    def tw(self, f, s):
        w = 0
        for p in self._parts(s):
            w += self.size(f) * 0.9 * S if isinstance(p, tuple) else self.f[f].size(p)[0]
        return w / S

    def _sym(self, f, ch, X, Y, c):
        sz = self.size(f) * S
        w, h = sz * 0.9, sz
        cx, cy = X + w / 2, Y + h * 0.58
        a = sz * 0.34
        if ch == "◀":
            pts = [(cx + a * 0.8, cy - a), (cx + a * 0.8, cy + a), (cx - a, cy)]
        elif ch == "▶":
            pts = [(cx - a * 0.8, cy - a), (cx - a * 0.8, cy + a), (cx + a, cy)]
        elif ch == "⇧":
            pts = [(cx, cy - a * 1.15), (cx + a, cy), (cx + a * 0.45, cy), (cx + a * 0.45, cy + a),
                   (cx - a * 0.45, cy + a), (cx - a * 0.45, cy), (cx - a, cy)]
            q = [(int(px), int(py)) for px, py in pts]
            pygame.draw.polygon(self.s, c, q, max(1, int(sz * 0.09)))
            return
        elif ch in "↔↕":   # doble flecha
            hor = ch == "↔"
            dx, dy = (1, 0) if hor else (0, 1)
            pygame.draw.line(self.s, c, (cx - dx * a, cy - dy * a), (cx + dx * a, cy + dy * a), max(1, int(sz * 0.11)))
            for sg in (1, -1):
                tx, ty = cx + sg * dx * (a + 2), cy + sg * dy * (a + 2)
                bx, by = cx + sg * dx * a * 0.35, cy + sg * dy * a * 0.35
                hx, hy = dy * a * 0.6, dx * a * 0.6
                pygame.draw.polygon(self.s, c, [(tx, ty), (bx + hx, by + hy), (bx - hx, by - hy)])
            return
        else:   # flechas ← → ↑ ↓
            d = {"←": (-1, 0), "→": (1, 0), "↑": (0, -1), "↓": (0, 1)}[ch]
            x1, y1, x2, y2 = cx - d[0] * a, cy - d[1] * a, cx + d[0] * a, cy + d[1] * a
            pygame.draw.line(self.s, c, (x1, y1), (x2, y2), max(1, int(sz * 0.11)))
            hx, hy = d[1] * a * 0.6, d[0] * a * 0.6
            bx, by = x2 - d[0] * a * 0.7, y2 - d[1] * a * 0.7
            pts = [(x2 + d[0] * 2, y2 + d[1] * 2), (bx + hx, by + hy), (bx - hx, by - hy)]
        q = [(int(px), int(py)) for px, py in pts]
        pygame.gfxdraw.filled_polygon(self.s, q, c)
        pygame.gfxdraw.aapolygon(self.s, q, c)

    def txt(self, f, x, y, s, c, align="left"):
        if not s:
            return
        w = self.tw(f, s) * S
        X = x * S - (w if align == "right" else w / 2 if align == "center" else 0)
        Y = y * S + self.dy[f]
        for p in self._parts(s):
            if isinstance(p, tuple):
                self._sym(f, p[1], X, Y, c)
                X += self.size(f) * 0.9 * S
            else:
                img = self._render(f, p, c)
                self.s.blit(img, (int(X), int(Y)))
                X += img.get_width()

    def txtC(self, f, x, y, s, c):
        self.txt(f, x, y, s, c, "center")

    def txtR(self, f, x, y, s, c):
        self.txt(f, x, y, s, c, "right")

    def fit(self, f, s, w):
        if self.tw(f, s) <= w:
            return s
        while len(s) > 1 and self.tw(f, s + "…") > w:
            s = s[:-1]
        return s + "…"

    def para(self, f, x, y, w, lh, s, c):
        ln, yy = "", y
        for wd in s.split(" "):
            t = (ln + " " + wd) if ln else wd
            if self.tw(f, t) > w and ln:
                self.txt(f, x, yy, ln, c); yy += lh; ln = wd
            else:
                ln = t
        if ln:
            self.txt(f, x, yy, ln, c)

    def image(self, img, x, y, w, key):
        k = (key, int(w * S))
        sc = self._scaled.get(k)
        if sc is None:
            h = img.get_height() * w * S / img.get_width()
            sc = pygame.transform.smoothscale(img, (int(w * S), int(h)))
            self._scaled[k] = sc
        self.s.blit(sc, (self.P(x), self.P(y)))
        return sc.get_height() / S


_ip = [0.0, None]


def local_ip():
    """IP de la Brick en la red (para pasar música por Wi-Fi). No manda nada."""
    if time.time() - _ip[0] > 5:
        _ip[0] = time.time()
        try:
            import socket
            so = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            so.connect(("192.0.2.1", 9))
            _ip[1] = so.getsockname()[0]
            so.close()
        except OSError:
            _ip[1] = None
    return _ip[1]


# ───────────────────────── app ─────────────────────────
class App:
    def __init__(self, args):
        self.cfg = dict(DEFAULTS)
        self.cfg_path = os.path.join(HERE, "config.json")
        try:
            with open(self.cfg_path) as f:
                self.cfg.update(json.load(f))
        except (OSError, ValueError):
            pass
        if args.music:
            self.cfg["music_dir"] = args.music
        self.screen = self.open_display(args.fullscreen, getattr(args, "size", None))
        global S
        sw, sh = self.screen.get_size()
        S = min(sw / LW, sh / LH)
        pygame.mouse.set_visible(False)
        pygame.display.set_caption("MKPLAY " + VERSION)
        cw, ch = int(round(LW * S)), int(round(LH * S))
        self.canvas = self.screen if self.screen.get_size() == (cw, ch) else pygame.Surface((cw, ch))
        self.g = Gfx(self.canvas)
        self.clock = pygame.time.Clock()
        self.cache = A.Cache(os.path.join(HERE, "cache.json"))

        self.deck = Deck()
        self.chunk = int(self.cfg.get("audio_chunk", 1024))
        self.audio = AudioOut(self.deck, chunk=self.chunk)
        print("[audio]", self.audio.mode, flush=True)

        self.ctl = Controls(default_path())
        self.ana_t = now()
        print("[input] joysticks:", self.ctl.open_joysticks(), flush=True)

        # estado (igual que st en la web)
        self.screen_name, self.sub = "deck", None
        self.splash_t = now()
        self.track = None
        self.lib, self.lib_sel, self.set_sel = [], 0, 0
        self.playing = False
        self.pitch, self.keylock, self.reverse = 0.0, True, False
        self.cue, self.cue_manual = 0.0, False
        self.hot = [None] * 4
        self.loop = {"on": False, "a": 0.0, "b": 0.0}
        self.loop_idx, self.zoom, self.bend = 4, 2, 1.0
        self.cue_preview, self.gate = False, -1
        self.tap_times, self.toast_s, self.toast_until = [], "", 0
        self.pop, self.held, self.sel_used = {}, {}, False
        self.press_t, self.last_raw, self.confirm = 0, "", None
        self.running = True
        self.pending, self.loading = None, False
        self.wiz = None
        self.refresh_lib()
        self.apply_rate()
        threading.Thread(target=self.analyzer, daemon=True).start()
        if self.ctl.joys and not self.ctl.has_mapping():
            self.try_auto_map()

    def open_display(self, fullscreen, size=None):
        explicit = os.environ.get("SDL_VIDEODRIVER")
        tries = ([explicit] if explicit else []) + [None, "kmsdrm", "mali", "wayland", "x11"]
        last = None
        for drv in tries:
            if drv:
                os.environ["SDL_VIDEODRIVER"] = drv
            else:
                os.environ.pop("SDL_VIDEODRIVER", None)
            try:
                pygame.display.init()
                pygame.font.init()
                win = tuple(int(v) for v in size.lower().split("x")) if size else (LW * S, LH * S)
                scr = pygame.display.set_mode((0, 0), pygame.FULLSCREEN) if fullscreen else pygame.display.set_mode(win)
                got = pygame.display.get_driver()
                if got in ("offscreen", "dummy") and got != explicit:
                    raise pygame.error(f"solo hay '{got}'")
                print("[video] driver:", got, "size:", scr.get_size(), flush=True)
                return scr
            except pygame.error as e:
                print(f"[video] {drv or 'default'} failed: {e}", flush=True)
                last = e
                pygame.display.quit()
        raise SystemExit(f"no video driver worked: {last}")

    def save_cfg(self):
        try:
            with open(self.cfg_path, "w") as f:
                json.dump(self.cfg, f, indent=1)
        except OSError:
            pass

    def toast(self, s):
        self.toast_s, self.toast_until = s, now() + 1700

    def pop_btn(self, k):
        self.pop[k] = now()

    # ── tiempo y grid ──
    def rate(self):
        return 1 + self.pitch / 100

    def speed(self):
        return (-1 if self.reverse else 1) * self.rate() * self.bend

    def pos_now(self):
        """Lo que se está oyendo (el motor va un bloque adelante)."""
        if not self.track:
            return 0.0
        p = self.deck.pos / SR
        if self.deck.playing:
            p -= self.audio.delay_frames() / SR * self.speed()
        return clamp(p, 0.0, self.track["dur"])

    def bpm_base(self):
        t = self.track
        if not t:
            return None
        if t.get("bpmTap"):
            return t["bpmTap"]
        b = t.get("bpm")
        if not b:
            return None
        if self.cfg["bpmRange"] != "auto":
            lo, hi = map(float, self.cfg["bpmRange"].split("-"))
            while b < lo:
                b *= 2
            while b >= hi:
                b /= 2
        return b

    def bpm_now(self):
        b = self.bpm_base()
        return b * self.rate() if b else None

    def beat_len(self):
        b = self.bpm_base()
        return 60 / b if b else None

    def grid_off(self):
        return self.track.get("offset") or 0.0 if self.track else 0.0

    def beat_idx(self, t):
        bl = self.beat_len()
        return (t - self.grid_off()) / bl if bl else 0

    def nearest_beat(self, t):
        bl = self.beat_len()
        return self.grid_off() + round((t - self.grid_off()) / bl) * bl if bl else t

    def floor_beat(self, t):
        bl = self.beat_len()
        return self.grid_off() + math.floor((t - self.grid_off()) / bl + 1e-6) * bl if bl else t

    def Q(self, t):
        return max(0.0, self.nearest_beat(t)) if self.cfg["quantize"] and self.beat_len() else t

    # ── motor ──
    def apply_rate(self):
        r = self.rate()
        self.deck.tempo = r
        self.deck.pitch = 1.0 if self.keylock else r
        self.deck.keylock = self.keylock

    def seek(self, s):
        if not self.track:
            return
        s = clamp(s, 0, self.track["dur"] - 0.01)
        self.deck.seek(s * SR)

    def play(self):
        if not self.track:
            return
        if self.deck.ended or (not self.reverse and self.deck.pos >= self.deck.n - 2):
            self.deck.seek(0)
        self.deck.ended = False
        self.deck.playing = True
        self.playing = True

    def pause(self):
        self.deck.playing = False
        self.playing = False

    def toggle_play(self):
        if not self.track:
            self.toast("Primero carga una rola: SELECT → Música")
            return
        self.pop_btn("START")
        # como en un CDJ: si suena porque mantienes CUE (o un hotcue con gate), PLAY lo deja sonando
        if self.cue_preview or self.gate >= 0:
            self.cue_preview, self.gate = False, -1
            if not self.playing:
                self.play()
            return
        self.pause() if self.playing else self.play()

    def set_loop_deck(self):
        self.deck.loop = (self.loop["a"] * SR, self.loop["b"] * SR) if self.loop["on"] else None

    # ── música ──
    def refresh_lib(self):
        paths = A.list_music(self.cfg["music_dir"])
        old = {it["path"]: it for it in self.lib}
        lib = []
        for p in paths:
            it = old.get(p)
            if not it:
                artist, title = A.parse_name(p)
                it = {"path": p, "artist": artist, "title": title}
                c = self.cache.get(p)
                if c.get("av") == A.ANALYSIS_V:
                    it.update(bpm=c.get("bpm"), key=self.pick_key(c), offset=c.get("offset"), analyzed=True)
            lib.append(it)
        self.lib = lib
        self.lib_sel = clamp(self.lib_sel, 0, max(0, len(lib) - 1))

    def pick_key(self, c):
        """Key de la etiqueta del archivo (Mixed In Key, Beatport, rekordbox…) si existe y así está en Ajustes."""
        kt = c.get("key_tag")
        return kt if self.cfg.get("keySource") == "tag" and kt is not None else c.get("key")

    def apply_key_source(self):
        for it in self.lib:
            c = self.cache.get(it["path"])
            if c.get("av") == A.ANALYSIS_V:
                it["key"] = self.pick_key(c)
        if self.track:
            self.track["key"] = self.track["item"].get("key")

    def _worker_proc(self):
        p = getattr(self, "_wp", None)
        if p is None or p.poll() is not None:
            env = dict(os.environ, OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", MKL_NUM_THREADS="1")
            p = self._wp = subprocess.Popen([sys.executable, "-u", os.path.join(HERE, "analysis.py"), "--worker"],
                                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env, bufsize=1)
        return p

    def analyzer(self):
        """Analiza en segundo plano (en otro proceso, prioridad baja) las rolas sin BPM ni key.
        Primero la rola cargada, luego las demás en orden."""
        while self.running:
            pr = getattr(self, "prio", None)
            it = pr if pr is not None and not pr.get("analyzed") and not pr.get("failed") else \
                next((x for x in self.lib if not x.get("analyzed") and not x.get("failed")), None)
            self.prio = None if it is pr else pr
            if not it:
                time.sleep(0.4)
                continue
            it["busy"] = True
            try:
                p = self._worker_proc()
                p.stdin.write(it["path"] + "\n"); p.stdin.flush()
                line = p.stdout.readline()
                r = json.loads(line) if line else {"ok": False, "err": "el análisis se cerró"}
                if not r.get("ok"):
                    raise RuntimeError(r.get("err"))
                r = {k: v for k, v in r.items() if k not in ("ok", "path")}
                self.cache.put(it["path"], **r)
                key = self.pick_key(r)
                it.update(bpm=r.get("bpm"), key=key, offset=r.get("offset"), analyzed=True)
                if self.track and self.track["item"] is it:
                    self.pending_an = r
            except Exception as e:  # noqa: BLE001
                print("[analysis]", it["path"], e, flush=True)
                it["failed"] = True
            it["busy"] = False

    def rescan(self, items):
        """Vuelve a analizar (BPM, grid, key). El CUE puesto a mano y los hotcues se quedan."""
        for it in items:
            c = self.cache.get(it["path"])
            if c:
                c.pop("av", None)
            it.update(analyzed=False, failed=False)
        self.cache.save()
        if self.track and self.track["item"] in items:
            self.track["analyzing"] = True
            self.prio = self.track["item"]

    def load(self, it):
        if self.loading:
            return
        self.pause()
        self.loop["on"] = False
        self.set_loop_deck()
        self.tap_times, self.cue_preview, self.gate = [], False, -1
        self.loading = True
        self.toast("Cargando…")

        def job():
            try:
                d = A.decode(it["path"])
                pk, ov, first = A.peaks(d)
                if not it.get("analyzed"):
                    self.prio = it          # el análisis va en otro proceso: primero esta
                self.pending = ("ok", it, d, pk, ov, first, None)
            except Exception as e:  # noqa: BLE001
                print("[load]", e, flush=True)
                self.pending = ("error",)

        threading.Thread(target=job, daemon=True).start()

    def poll_analysis(self):
        """Llegó el análisis de la rola que está cargada: BPM, grid, key y CUE automático."""
        r, self.pending_an = getattr(self, "pending_an", None), None
        if not r or not self.track:
            return
        it = self.track["item"]
        self.track.update(bpm=it.get("bpm"), key=it.get("key"), offset=it.get("offset"), analyzing=False)
        if self.cfg["autoCue"] and not self.cue_manual and it.get("offset") is not None:
            at_cue = abs(self.pos_now() - self.cue) < 0.05
            self.cue = max(0.0, it["offset"])
            if at_cue and not self.playing:
                self.seek(self.cue)
        self.apply_rate()

    def gate_worker(self):
        """Mientras suena, el análisis de las demás rolas se detiene (vuelve al pausar).
        La rola cargada sí se analiza aunque esté sonando."""
        wp = getattr(self, "_wp", None)
        if wp is None or wp.poll() is not None:
            return
        cur = next((x for x in self.lib if x.get("busy")), None)
        mine = self.track is not None and cur is self.track["item"]
        stop = self.playing and not self.cfg.get("anaPlaying") and not mine
        if stop != getattr(self, "_wstop", False):
            try:
                os.kill(wp.pid, signal.SIGSTOP if stop else signal.SIGCONT)
                self._wstop = stop
            except OSError:
                pass

    def poll_load(self):
        self.gate_worker()
        self.poll_analysis()
        if not self.pending:
            return
        p, self.pending = self.pending, None
        self.loading = False
        if p[0] == "error":
            self.toast("No pude leer ese archivo")
            return
        _, it, d, pk, ov, first, r = p
        meta = self.cache.get(it["path"])
        self.deck.load(d)
        self.deck.direction = -1 if self.reverse else 1
        self.track = {"item": it, "title": it["title"], "artist": it["artist"], "dur": len(d) / SR,
                      "peaks": pk, "ov": ov, "first": first, "bpm": it.get("bpm"), "key": it.get("key"),
                      "offset": it.get("offset"), "bpmTap": None, "analyzing": not it.get("analyzed")}
        self.cue_manual = bool(meta.get("cueManual") and meta.get("cue") is not None)
        if self.cue_manual:
            self.cue = meta["cue"]
        elif self.cfg["autoCue"]:
            self.cue = max(0.0, it["offset"]) if it.get("offset") is not None else first
        else:
            self.cue = 0.0
        hot = meta.get("hot") or []
        self.hot = (list(hot) + [None] * 4)[:4]
        self.apply_rate()
        self.seek(self.cue)
        self.screen_name = "deck"
        self.toast(self.g.fit("UIB", (it["title"] or "Rola") + " cargada", 300))

    def persist_cues(self):
        if self.track:
            self.cache.put(self.track["item"]["path"], cue=self.cue, cueManual=self.cue_manual, hot=self.hot)

    # ── funciones del deck (las mismas de la web) ──
    def cue_press(self):
        if not self.track:
            self.toast("Primero carga una rola"); return
        self.pop_btn("A")
        p = self.pos_now()
        if self.playing:
            self.seek(self.cue); self.pause(); return
        if abs(p - self.cue) < 0.04:
            self.cue_preview = True; self.play(); return
        self.cue = self.Q(p); self.cue_manual = True
        self.seek(self.cue); self.persist_cues(); self.toast("CUE aquí")

    def cue_release(self):
        if self.cue_preview:
            self.cue_preview = False; self.pause(); self.seek(self.cue)

    def hot_press(self, i):
        if not self.track:
            self.toast("Primero carga una rola"); return
        self.pop_btn("h%d" % i)
        if "L2" in self.held:
            if self.hot[i] is not None:
                self.hot[i] = None; self.persist_cues(); self.toast(f"Hotcue {i + 1} borrado")
            return
        p = self.pos_now()
        if self.hot[i] is None:
            self.hot[i] = self.Q(p); self.persist_cues(); self.toast(f"Hotcue {i + 1} guardado"); return
        if self.cfg["hotGate"]:
            self.gate = i; self.seek(self.hot[i]); self.play(); return
        target = self.hot[i]
        if self.playing and self.cfg["quantize"] and self.beat_len():
            target += p - self.nearest_beat(p)      # salta sin perder el ritmo
        self.seek(target)
        if not self.playing:
            self.play()

    def hot_delete(self, i):
        self.pop_btn("h%d" % i)
        if self.hot[i] is not None:
            self.hot[i] = None; self.persist_cues(); self.toast(f"Hotcue {i + 1} borrado")

    def hot_release(self, i):
        if self.gate == i:
            self.gate = -1; self.pause(); self.seek(self.hot[i])

    def loop_label(self):
        b = LOOP_SIZES[self.loop_idx]
        return (f"1/{int(1 / b)}" if b < 1 else str(b)) + (" beat" if b == 1 else " de beat" if b < 1 else " beats")

    def set_loop(self, a, b):
        self.loop = {"on": True, "a": a, "b": min(b, self.track["dur"])}
        self.set_loop_deck()
        p, L = self.pos_now(), self.loop["b"] - a
        if p > self.loop["b"] or p < a - 0.01:
            self.seek(a + ((p - a) % L))

    def loop_toggle(self):
        if not self.track:
            return
        self.pop_btn("B")
        if self.loop["on"]:
            self.loop["on"] = False; self.set_loop_deck(); self.toast("Loop fuera"); return
        bl = self.beat_len()
        if not bl:
            self.toast("Necesito el BPM para el loop"); return
        p = self.pos_now()
        a = max(0.0, self.floor_beat(p)) if self.cfg["quantize"] else p
        self.set_loop(a, a + LOOP_SIZES[self.loop_idx] * bl)
        self.toast("¡Loop de " + self.loop_label() + "!")

    def loop_size(self, d):
        self.loop_idx = clamp(self.loop_idx + d, 0, len(LOOP_SIZES) - 1)
        self.pop_btn("L1" if d < 0 else "R1")
        if self.loop["on"] and self.beat_len():
            self.set_loop(self.loop["a"], self.loop["a"] + LOOP_SIZES[self.loop_idx] * self.beat_len())
        self.toast("Loop " + self.loop_label())

    def beat_jump(self, d):
        bl = self.beat_len()
        if not self.track or not bl:
            self.toast("Necesito el BPM para saltar"); return
        nb = max(1, LOOP_SIZES[self.loop_idx])
        j = d * nb * bl
        if self.loop["on"]:
            self.loop["a"] += j; self.loop["b"] += j; self.set_loop_deck()
        self.seek(self.pos_now() + j)
        self.toast(("Salto +" if d > 0 else "Salto −") + f"{nb:g} beats")

    def set_pitch(self, p):
        r = self.cfg["pitchRange"]
        self.pitch = round(clamp(p, -r, r), 2)
        self.apply_rate()

    def toggle_keylock(self):
        self.keylock = not self.keylock
        self.apply_rate(); self.pop_btn("R2")
        self.toast("Key lock: el tono no cambia" if self.keylock else "Key lock apagado: modo vinilo")

    def toggle_reverse(self):
        if not self.track:
            return
        self.reverse = not self.reverse
        self.deck.direction = -1 if self.reverse else 1
        self.pop_btn("X"); self.toast("Reversa" if self.reverse else "Hacia adelante")

    def start_point(self):
        t = self.track
        if not t or not self.cfg["autoCue"]:
            return 0.0
        return max(0.0, t["offset"]) if t.get("offset") is not None else t["first"]

    def restart(self):
        if not self.track:
            return
        if self.loop["on"]:
            self.loop["on"] = False; self.set_loop_deck()
        self.seek(self.start_point()); self.pop_btn("Y"); self.toast("Al inicio de la rola")

    def restart_press(self):
        if not self.track:
            self.toast("Primero carga una rola"); return
        if not self.playing:
            self.restart(); return
        self.toast("Mantén Y para reiniciar")

    def tap(self):
        self.pop_btn("L2")
        t = now()
        self.tap_times = [x for x in self.tap_times if t - x < 2200] + [t]
        if len(self.tap_times) >= 3 and self.track:
            ts = self.tap_times
            d = (ts[-1] - ts[0]) / (len(ts) - 1)
            self.track["bpmTap"] = round(60000 / d / self.rate(), 1)
            if self.track.get("offset") is None:
                self.track["offset"] = self.pos_now() % (60 / self.track["bpmTap"])
            self.toast(f"TAP {self.track['bpmTap'] * self.rate():.1f} BPM")
        else:
            self.toast("Sigue tocando L2…")

    # ── botones ──
    def sticks(self):
        """True con dos sticks (R36S): flechas = hotcues, stick izq. = buscar/zoom, stick der. = pitch/bend."""
        lay = self.cfg.get("layout", "auto")
        return lay == "sticks" or (lay == "auto" and self.ctl.has_sticks())

    def shift(self):
        return "SELECT" in self.held

    def press(self, b):
        if b in self.held:
            return
        self.held[b] = {"t": now(), "shift": self.shift() and b != "SELECT"}
        self.press_t, self.last_raw = now(), b
        if now() - self.splash_t < 1300:
            self.splash_t = 0
            return
        if b == "SELECT":
            self.sel_used = False
            return
        if self.shift():
            self.sel_used = True
        if self.sub == "test":
            if b == "START":
                self.sub = None
            return
        if b == "START":
            if self.shift():
                self.running = False
            else:
                self.toggle_play()
            return
        {"deck": self.deck_press, "musica": self.lib_press, "ajustes": self.set_press, "info": self.info_press}[self.screen_name](b)

    def release(self, b):
        h = self.held.pop(b, None)
        if not h:
            return
        if b == "SELECT":
            if not self.sel_used and now() - h["t"] < 600 and not self.sub:
                self.next_screen()
            return
        if self.screen_name != "deck":
            return
        if b == "A" and not h["shift"]:
            self.cue_release()
        if b in HOT_KEYS and h["shift"]:
            self.hot_release(HOT_KEYS.index(b))
        if self.sticks():
            if b in DPAD and not h["shift"]:
                self.hot_release(DPAD.index(b))
        elif b in ("LEFT", "RIGHT") and not h["shift"]:
            self.bend = 1.0; self.deck.bend = 1.0

    def next_screen(self):
        i = SCREENS.index(self.screen_name)
        self.screen_name = SCREENS[(i + 1) % len(SCREENS)]
        self.confirm = None
        self.bend = 1.0; self.deck.bend = 1.0
        if self.screen_name == "musica":
            self.refresh_lib()

    def deck_press(self, b):
        if self.sticks():
            if b in DPAD:
                i = DPAD.index(b)
                if self.shift():
                    self.hot_delete(i)
                else:
                    self.hot_press(i)
                return
            if b == "R3":
                self.set_pitch(0); self.pop_btn("R2"); self.toast("Pitch a 0"); return
            if b == "L3":
                return
        if self.shift():
            if b in HOT_KEYS:
                self.hot_press(HOT_KEYS.index(b))
            elif b == "UP":
                self.zoom = clamp(self.zoom - 1, 0, len(ZOOMS) - 1); self.toast(f"Zoom {ZOOMS[self.zoom]} s")
            elif b == "DOWN":
                self.zoom = clamp(self.zoom + 1, 0, len(ZOOMS) - 1); self.toast(f"Zoom {ZOOMS[self.zoom]} s")
            elif b == "L1":
                self.beat_jump(-1)
            elif b == "R1":
                self.beat_jump(1)
            elif b == "R2":
                self.set_pitch(0); self.pop_btn("R2"); self.toast("Pitch a 0")
            elif b == "L2":
                self.toast("Borrar: mantén SHIFT + L2 y toca la letra")
            return
        if b == "A":
            self.cue_press()
        elif b == "B":
            self.loop_toggle()
        elif b == "X":
            self.toggle_reverse()
        elif b == "Y":
            self.restart_press()
        elif b == "UP":
            self.set_pitch(self.pitch + self.cfg["pitchStep"]); self.pop_btn("UP")
        elif b == "DOWN":
            self.set_pitch(self.pitch - self.cfg["pitchStep"]); self.pop_btn("DOWN")
        elif b == "L1":
            self.loop_size(-1)
        elif b == "R1":
            self.loop_size(1)
        elif b == "L2":
            self.tap()
        elif b == "R2":
            self.toggle_keylock()

    def hold_tick(self):
        t = now()
        if self.screen_name == "deck" and self.track and not self.sub and self.sticks():
            self.stick_tick(t)
        elif self.screen_name == "deck" and self.track and not self.sub:
            for b in ("UP", "DOWN"):
                h = self.held.get(b)
                if not h or h["shift"]:
                    continue
                age = t - h["t"]
                if age > 350 and t - h.get("last", 0) > 70:
                    h["last"] = t
                    k = 5 if age > 1500 else 1
                    self.set_pitch(self.pitch + (1 if b == "UP" else -1) * self.cfg["pitchStep"] * k)
            for b in ("LEFT", "RIGHT"):
                h = self.held.get(b)
                if not h:
                    continue
                d, age = (1 if b == "RIGHT" else -1), t - h["t"]
                if h["shift"]:
                    if t - h.get("last", 0) > 60:
                        h["last"] = t
                        self.seek(self.pos_now() + d * min(4, 0.3 + age / 600))
                else:
                    amt = self.cfg["bendAmt"] / 100 * min(1, 0.4 + age / 700)
                    self.bend = 1 + d * amt
                    self.deck.bend = self.bend
        if self.screen_name == "deck" and self.track and not self.sub:
            hy = self.held.get("Y")
            if hy and not hy["shift"] and not hy.get("done") and self.playing and t - hy["t"] > 500:
                hy["done"] = True; self.restart()
            l2 = self.held.get("L2")
            if l2 and not l2["shift"] and not l2.get("long") and t - l2["t"] > 900:
                l2["long"] = True
                if self.track:
                    self.track["bpmTap"] = None; self.tap_times = []; self.toast("BPM automático")
        if self.screen_name in ("musica", "ajustes"):
            if self.sticks():   # el stick izquierdo también mueve las listas
                ly = self.ctl.analog["LY"]
                if abs(ly) > 0.5 and t - getattr(self, "_ly_t", 0) > (110 if abs(ly) > 0.9 else 220):
                    self._ly_t = t
                    (self.lib_press if self.screen_name == "musica" else self.set_press)("UP" if ly > 0 else "DOWN", True)
            for b in ("UP", "DOWN"):
                h = self.held.get(b)
                if h and t - h["t"] > 380 and t - h.get("last", 0) > 90:
                    h["last"] = t
                    (self.lib_press if self.screen_name == "musica" else self.set_press)(b, True)

    def stick_tick(self, t):
        """Dos sticks: izquierdo ↔ buscar, ↕ zoom; derecho ↕ pitch, ↔ empujar (bend)."""
        a = self.ctl.analog
        dt = min(0.1, (t - self.ana_t) / 1000)
        self.ana_t = t
        lx, ly, rx, ry = a["LX"], a["LY"], a["RX"], a["RY"]
        # buscar: más lejos el stick, más rápido (hasta 40x)
        if lx:
            if t - getattr(self, "_lx_t", 0) > 60:
                self._lx_t = t
                self.seek(self.pos_now() + (1 if lx > 0 else -1) * (0.15 + 2.2 * lx * lx))
            self.held_ana = "LX"
        # zoom: un empujón = un paso; si lo mantienes, repite
        if abs(ly) > 0.6:
            if t - getattr(self, "_zy_t", 0) > 380:
                self._zy_t = t
                self.zoom = clamp(self.zoom + (-1 if ly > 0 else 1), 0, len(ZOOMS) - 1)
                self.toast(f"Zoom {ZOOMS[self.zoom]} s")
        else:
            self._zy_t = 0
        # pitch: la velocidad del cambio depende de qué tanto empujas
        if ry:
            self._pacc = getattr(self, "_pacc", 0.0) + ry * abs(ry) * 0.75 * dt * self.cfg["pitchRange"]
            st = self.cfg["pitchStep"]
            if abs(self._pacc) >= st:
                n = int(self._pacc / st)
                self._pacc -= n * st
                self.set_pitch(self.pitch + n * st)
        else:
            self._pacc = 0.0
        # bend proporcional, como empujar el plato
        b = 1 + rx * self.cfg["bendAmt"] / 100 if rx else 1.0
        if b != self.bend:
            self.bend = b; self.deck.bend = b

    # ── pantalla Música ──
    def lib_press(self, b, rep=False):
        n = len(self.lib)
        if b == "UP":
            if n:
                self.lib_sel = (self.lib_sel - 1) % n
            return
        if b == "DOWN":
            if n:
                self.lib_sel = (self.lib_sel + 1) % n
            return
        if rep:
            return
        if b == "B":
            self.screen_name = "deck"; return
        if b == "X":
            self.refresh_lib(); self.toast("Lista actualizada"); return
        if b == "Y" and n:
            it = self.lib[self.lib_sel]
            self.rescan([it]); self.toast("Analizando otra vez: " + self.g.fit("UI", it["title"] or "rola", 200)); return
        if not n or b != "A":
            return
        it = self.lib[self.lib_sel]
        if self.playing and not (self.confirm and self.confirm[0] == "load" and now() - self.confirm[1] < 2500):
            self.confirm = ("load", now()); self.toast("Está sonando: A otra vez para cargar"); return
        self.confirm = None
        self.load(it)

    # ── pantalla Ajustes ──
    SETTINGS = [
        ("pitchRange", "Rango de pitch", [6, 8, 10, 16, 50], lambda v: f"±{v} %", "Hasta dónde sube o baja la velocidad con ↑ ↓. Para house ±8 % alcanza; ±50 % para jugar."),
        ("pitchStep", "Paso del pitch", [0.02, 0.05, 0.1, 0.5], lambda v: f"{v:g} %", "Cuánto cambia el pitch con cada toque de ↑ ↓. Si mantienes el botón, va más rápido."),
        ("bendAmt", "Fuerza del empujón", [2, 4, 8], lambda v: f"±{v} %", "Qué tan fuerte empujan ← → para emparejar los beats a mano (como tocar el plato)."),
        ("hotGate", "Hotcues", [False, True], lambda v: "Con gate" if v else "Sin gate", "Sin gate: el hotcue salta y sigue sonando. Con gate: suena solo mientras lo mantienes y al soltar regresa al punto."),
        ("quantize", "Cuantizar", [True, False], lambda v: "Sí" if v else "No", "El CUE, los hotcues, los loops y los saltos caen justo en el beat y no se pierde el ritmo."),
        ("keyStyle", "Mostrar key como", ["camelot", "clasica", "openkey"], lambda v: {"camelot": "Camelot (10A)", "clasica": "Key (Bm)", "openkey": "Open Key (3m)"}[v], "Camelot: números vecinos mezclan bien (10A con 9A, 11A y 10B). Key: la nota y si es mayor o menor. Lo que no elijas sale chiquito abajo."),
        ("bpmRange", "Rango de BPM", ["auto", "60-120", "70-140", "80-160", "90-180"], lambda v: "Automático" if v == "auto" else v.replace("-", "–"), "Si una rola sale al doble o a la mitad, elige el rango de tu género. House 80–160, lo-fi y hip-hop 60–120."),
        ("timeMode", "Tiempo", ["restante", "transcurrido"], lambda v: "Restante" if v == "restante" else "Transcurrido", "Qué reloj ves en grande: lo que falta para que acabe la rola o lo que lleva."),
        ("autoCue", "CUE automático", [True, False], lambda v: "Sí" if v else "No", "Al cargar una rola, el CUE se pone en el primer golpe (el primer punto amarillo del grid). INICIO (Y) también regresa ahí."),
        ("layout", "Controles", ["auto", "brick", "sticks"], lambda v: {"auto": "Automático", "brick": "Botones (Brick)", "sticks": "Dos sticks (R36S)"}[v], "Dos sticks: las flechas son los hotcues, el stick izquierdo busca (↔) y hace zoom (↕), el derecho cambia el pitch (↕) y empuja (↔). Automático elige solo si tu consola tiene sticks."),
        ("keySource", "Key", ["audio", "tag"], lambda v: "Del análisis" if v == "audio" else "De la etiqueta", "Del análisis: MKPLAY escucha la rola (coincide con rekordbox en la mayoría). De la etiqueta: usa la key que trae el archivo (Mixed In Key, Beatport…) si la tiene."),
        ("anaPlaying", "Analizar mientras suena", [False, True], lambda v: "Sí" if v else "No", "No: mientras suena una rola, el análisis de las demás espera (el audio va más seguro). Sí: sigue analizando, termina antes pero usa más la consola."),
        ("_rescan", "Analizar todo otra vez", None, None, "Vuelve a sacar BPM, grid y key de todas tus rolas. Tus CUE puestos a mano y tus hotcues se quedan."),
        ("_test", "Probar botones", None, None, "Muestra qué botón estás presionando. START para salir."),
        ("_map", "Volver a mapear botones", None, None, "Si un botón no responde o hace otra cosa, vuelve a decirle a MKPLAY cuál es cuál."),
        ("_reset", "Valores de fábrica", None, None, "Regresa todos los ajustes a como venían."),
    ]

    def set_press(self, b, rep=False):
        n = len(self.SETTINGS)
        if b == "UP":
            self.set_sel = (self.set_sel - 1) % n; return
        if b == "DOWN":
            self.set_sel = (self.set_sel + 1) % n; return
        if rep:
            return
        if b == "B":
            self.screen_name = "deck"; return
        k, _, vals, _, _ = self.SETTINGS[self.set_sel]
        if vals is None:
            if b != "A":
                return
            if k == "_test":
                self.sub = "test"
            elif k == "_map":
                self.open_wizard()
            elif k == "_rescan":
                if not (self.confirm and self.confirm[0] == "rescan" and now() - self.confirm[1] < 2500):
                    self.confirm = ("rescan", now()); self.toast("A otra vez para analizar todo"); return
                self.confirm = None
                self.rescan(list(self.lib)); self.toast(f"Analizando {len(self.lib)} rolas en segundo plano")
            elif k == "_reset":
                if not (self.confirm and self.confirm[0] == "reset" and now() - self.confirm[1] < 2500):
                    self.confirm = ("reset", now()); self.toast("A otra vez para confirmar"); return
                keep = self.cfg.get("music_dir")
                self.cfg = dict(DEFAULTS); self.cfg["music_dir"] = keep
                self.save_cfg(); self.set_pitch(self.pitch); self.confirm = None
                self.toast("Listo: valores de fábrica")
            return
        if b in ("LEFT", "RIGHT", "A"):
            i = vals.index(self.cfg[k]) if self.cfg[k] in vals else 0
            i = (i + (-1 if b == "LEFT" else 1)) % len(vals)
            self.cfg[k] = vals[i]
            self.save_cfg()
            if k == "pitchRange":
                self.set_pitch(self.pitch)
            if k == "keySource":
                self.apply_key_source()

    def info_press(self, b):
        if b == "Y":
            self.sub = "test"
        elif b == "B":
            self.screen_name = "deck"

    # ── mapeo de botones ──
    def try_auto_map(self):
        m = self.ctl.auto_map()
        if not m:
            self.open_wizard(); return
        print("[input] mapeo automático (SDL):", m, flush=True)
        self.wiz = {"i": 0, "map": m, "block": time.time() + 0.6, "rest": {}, "check": True,
                    "steps": [("A", "A", None)]}

    def open_wizard(self):
        steps = [(b, b, None) for b in BUTTONS] + list(STICK_STEPS)
        self.wiz = {"i": 0, "map": {}, "block": time.time() + 0.6, "rest": {}, "steps": steps}
        for j in self.ctl.joys:
            for a in range(j.get_numaxes()):
                self.wiz["rest"][a] = round(j.get_axis(a))

    def wizard_event(self, ev):
        w = self.wiz
        if time.time() < w["block"]:
            return
        d = Controls.describe(ev, w["rest"])
        if d is None:
            return
        if w.get("check"):        # confirmar que la A es la A (algunas consolas vienen cruzadas)
            m = w["map"]
            if d == m.get("A"):
                self.wizard_done("Listo: botones configurados")
            elif d == m.get("B"):
                m["A"], m["B"] = m["B"], m["A"]
                if "X" in m and "Y" in m:
                    m["X"], m["Y"] = m["Y"], m["X"]
                self.wizard_done("Listo: botones configurados")
            return
        name = w["steps"][w["i"]][0]
        if w["i"] >= len(BUTTONS) and d == w["map"].get("START"):
            self.wizard_done("Botones guardados (sin sticks)"); return    # START = no tengo sticks
        if d in w["map"].values():
            return
        if name in STICKS and d[0] != "axis":
            return
        if name in EXTRA and d[0] != "button":
            return
        w["map"][name] = d
        w["i"] += 1
        w["block"] = time.time() + (0.6 if name in STICKS else 0.35)
        if w["i"] >= len(w["steps"]):
            self.wizard_done("Botones y sticks guardados")

    def wizard_done(self, msg):
        self.ctl.map = self.wiz["map"]; self.ctl.save()
        self.ctl.held = {b: False for b in BUTTONS + EXTRA}
        self.ctl.analog = {a: 0.0 for a in STICKS}
        self.wiz = None
        self.toast(msg)

    # ───────────────────────── dibujo ─────────────────────────
    def pop_scale(self, k):
        t = self.pop.get(k)
        if not t:
            return 0
        d = now() - t
        return 0 if d > 220 else 3 * (1 - d / 220)

    def header(self, title, sub, no_face=False):
        g = self.g
        g.rect(0, 0, LW, 46, YEL)
        tx = 14 if no_face else 54
        if not no_face:
            g.image(g.face[INK], 6, 3, 40, "faceK40")
        g.txt("DISP", tx, 3, g.fit("DISP", title, 384 - tx), INK)
        if sub:
            g.txt("SMALL", tx + 1, 29, g.fit("SMALL", sub, 384 - tx), mix(INK, 0.75, YEL))
        b = self.bpm_now()
        g.txtR("DISP", LW - 50, 3, (str(round(b)) if abs(b - round(b)) < 0.05 else f"{b:.1f}") if b else "---", INK)
        g.txtR("SMALL", LW - 50, 29, "bpm", mix(INK, 0.75, YEL))
        pp = 2 if now() - self.pop.get("START", 0) < 140 else 0
        g.disc(LW - 25, 23, 15 + pp, INK)
        if self.playing:
            g.rect(LW - 30, 16, 4, 14, YEL); g.rect(LW - 23, 16, 4, 14, YEL)
        else:
            g.tri([(LW - 29, 15), (LW - 29, 31), (LW - 16, 23)], YEL)

    def footer(self, hints):
        g, y = self.g, LH - 18
        if now() < self.toast_until:
            g.txt("UIB", 12, y - 2, g.fit("UIB", self.toast_s, 440), YEL)
        else:
            g.txt("SMALL", 12, y, g.fit("SMALL", hints, 448), mix(PAPER, 0.6))
        cur = SCREENS.index(self.screen_name)
        for i in range(4):
            g.disc(LW - 50 + i * 12, y + 6, 3.5 if i == cur else 2.5, YEL if i == cur else mix(PAPER, 0.35))

    def pill(self, x, y, label, on):
        g = self.g
        w = g.tw("SMALLB", label) + 14
        g.rrect(x, y, w, 15, 7.5, YEL if on else mix(PAPER, 0.1))
        g.txt("SMALLB", x + 7, y + 3, label, INK if on else mix(PAPER, 0.5))
        return w

    def key_text(self, k):
        return A.notation(k, self.cfg["keyStyle"])

    def draw_deck(self):
        g, t, p = self.g, self.track, self.pos_now()
        self.header((t["title"] or "Rola") if t else "Sin rola",
                    f"{t['artist'] or 'MKPLAY'}   {fmt_len(t['dur'])}" if t else "SELECT → Música para cargar una", True)
        # tiempo
        rem = self.cfg["timeMode"] == "restante"
        tv = (t["dur"] - p if rem else p) if t else 0
        g.txt("SMALL", 14, 54, "restante" if rem else "transcurrido", mix(PAPER, 0.55))
        main = ("-" if rem and t else "") + f"{int(tv // 60)}:{int(tv % 60):02d}"
        g.txt("BIG", 12, 64, main, PAPER if t else mix(PAPER, 0.3))
        g.txt("DISP", 16 + g.tw("BIG", main), 75, f".{int((tv % 1) * 10)}", mix(PAPER, 0.5 if t else 0.2))
        # key
        g.txtC("SMALL", LW / 2, 54, "key", mix(PAPER, 0.55))
        if not t or t.get("key") is None:
            g.txtC("DISP", LW / 2, 64, "···" if t and t["analyzing"] else "--", mix(PAPER, 0.35))
            if t and t["analyzing"]:
                g.txtC("SMALL", LW / 2, 88, "escuchando la rola…", mix(PAPER, 0.5))
        else:
            semis = 0 if self.keylock else round(12 * math.log2(self.rate()))
            k = A.transpose(t["key"], semis)
            sub = A.notation(k, "camelot") if self.cfg["keyStyle"] == "clasica" else A.long_name(k)
            g.txtC("DISP", LW / 2, 64, self.key_text(k), YEL)
            g.txtC("SMALL", LW / 2, 88, sub + (f"  ({'+' if semis > 0 else ''}{semis} st)" if semis else ""), mix(PAPER, 0.7))
        # pitch
        if self.bend != 1:
            g.txtR("SMALLB", 500, 54, f"bend {'+' if self.bend > 1 else '−'}{abs(self.bend - 1) * 100:.1f} %", YEL)
        else:
            g.txtR("SMALL", 500, 54, f"pitch ±{self.cfg['pitchRange']} %" + ("   R↕" if self.sticks() else ""), mix(PAPER, 0.55))
        g.txtR("DISP", 500, 64, f"{'+' if self.pitch >= 0 else '−'}{abs(self.pitch):.2f} %", PAPER if self.pitch == 0 else YEL)
        N, fx0, fx1, cy, v = 25, 384, 500, 96, self.pitch / self.cfg["pitchRange"]
        for i in range(N):
            u = i / (N - 1) * 2 - 1
            x = fx0 + (fx1 - fx0) * i / (N - 1)
            on = (0 <= u <= v + 1e-6) if v >= 0 else (v - 1e-6 <= u <= 0)
            center = i == (N - 1) // 2
            lit = on and self.pitch != 0
            g.disc(x, cy, 2.6 if center else 2.2 if on else 1.5, YEL if lit else mix(PAPER, 0.8 if center else 0.25))
        g.disc(fx0 + (fx1 - fx0) * (v + 1) / 2, cy, 4, PAPER)
        if self.bend != 1:
            vb = clamp((self.pitch + (self.bend - 1) * 100) / self.cfg["pitchRange"], -1.15, 1.15)
            g.disc(fx0 + (fx1 - fx0) * (vb + 1) / 2, cy, 3, YEL)
        # Q + contador del compás
        py = 108
        if self.cfg["quantize"]:
            self.pill(14, py, "Q", True)
        bi = self.beat_idx(p) if t and self.beat_len() and t.get("offset") is not None else -1
        bb = int(math.floor(bi + 0.02)) % 4 if bi >= -0.02 else -1
        cw, cg = 18, 5
        cx0 = LW / 2 - (4 * cw + 3 * cg) / 2
        for i in range(4):
            g.rrect(cx0 + i * (cw + cg), py + 4, cw, 7, 2, YEL if i == bb else mix(PAPER, 0.18))
        self.draw_wave(t, p)
        self.draw_overview(t, p)
        self.draw_controls(t)
        if self.sticks():
            self.footer("SHIFT   flecha = borrar hotcue   L1 R1 saltar   R2 pitch 0"
                        if self.shift() else "stick izq. ↔ buscar ↕ zoom   stick der. ↕ pitch ↔ empujar   R3 pitch 0")
        else:
            self.footer("SHIFT   A B X Y hotcues   ←→ buscar   ↑↓ zoom   L1 R1 saltar   R2 pitch 0   L2 + letra borra"
                        if self.shift() else "↑↓ pitch   mantén SELECT = SHIFT   toca SELECT = otra pantalla   SELECT + START salir")

    def draw_wave(self, t, p):
        g = self.g
        y0, h = 130, 84
        cy = y0 + h / 2
        bg = mix(PAPER, 0.04)
        g.rect(0, y0, LW, h, bg)
        if not t:
            for x in range(8, LW, 8):
                g.disc(x, cy, 1, mix(PAPER, 0.25))
            g.txtC("UI", LW / 2, cy - 22, "Carga una rola para empezar", mix(PAPER, 0.6))
            g.txtC("SMALL", LW / 2, cy + 12, "SELECT → Música", mix(PAPER, 0.4))
            return
        win = ZOOMS[self.zoom]
        pps, t0 = LW / win, p - win / 2
        bps = SR / A.PEAK_BLK
        bl, off = self.beat_len(), self.grid_off()
        # onda en numpy: 1024 columnas reales
        W, H = int(round(LW * S)), int(round(h * S))
        ta = t0 + np.arange(W) * (win / W)
        ia = np.clip(np.floor(ta * bps).astype(np.int64), 0, len(t["peaks"]) - 1)
        ib = np.clip(np.ceil((ta + win / W) * bps).astype(np.int64), 1, len(t["peaks"]))
        pk = t["peaks"]
        m = np.maximum.reduceat(pk, ia)
        m[-1] = pk[ia[-1]:max(ia[-1] + 1, ib[-1])].max()     # reduceat llega hasta el final en la última
        m = np.where(ib > ia, m, pk[ia])
        inside = (ta + win / W >= 0) & (ta <= t["dur"])
        hh = np.where(inside, np.maximum(0.5, m * (h / 2 - 8)) * S, 0)
        played = (ta > p) if self.reverse else (ta + win / W < p)
        rows = np.abs(np.arange(H)[None, :] + 0.5 - H / 2)
        mask = rows <= hh[:, None]
        img = np.empty((W, H, 3), np.uint8)
        img[:] = bg
        if self.loop["on"]:
            lm = (ta >= self.loop["a"]) & (ta <= self.loop["b"])
            img[lm] = mix(YEL, 0.16, bg)
        colw = np.where(played[:, None], 1, 0)
        c_play, c_up = np.array(mix(PAPER, 0.3), np.uint8), np.array(YEL, np.uint8)
        sel_p, sel_u = mask & (colw == 1), mask & (colw == 0)
        img[sel_p] = c_play
        img[sel_u] = c_up
        surf = pygame.surfarray.make_surface(img)
        self.canvas.blit(surf, (0, int(round(y0 * S))))
        # grid: línea suave por compás, punto por beat (desde el primer golpe)
        if bl and t.get("offset") is not None:
            k0 = max(0, math.ceil((t0 - off) / bl))
            k1 = math.floor((t0 + win - off) / bl)
            if k1 - k0 < 200:
                for k in range(k0, k1 + 1):
                    x = (off + k * bl - t0) * pps
                    bar = k % 4 == 0
                    if bar:
                        g.rect(x - 0.25, y0, 0.5, h, mix(PAPER, 0.12, bg))
                    g.disc(x, y0 + h - 4, 2.4 if bar else 1.4, YEL if bar else mix(PAPER, 0.5))
        if self.loop["on"]:
            for v in (self.loop["a"], self.loop["b"]):
                g.rect((v - t0) * pps - 0.5, y0, 1, h, YEL)
        for i, hc in enumerate(self.hot):
            if hc is None:
                continue
            x = (hc - t0) * pps
            if -8 < x < LW + 8:
                g.rect(x - 0.5, y0, 1, h, mix(YEL, 0.7))
                g.disc(x, y0 + 9, 7, YEL)
                g.txtC("SMALLB", x, y0 + 4, str(i + 1), INK)
        g.rect(LW / 2 - 0.75, y0 - 2, 1.5, h + 4, PAPER)
        g.tri([(LW / 2 - 5, y0 - 4), (LW / 2 + 5, y0 - 4), (LW / 2, y0 + 2)], PAPER)
        g.tri([(LW / 2 - 5, y0 + h + 4), (LW / 2 + 5, y0 + h + 4), (LW / 2, y0 + h - 2)], PAPER)
        if t["analyzing"]:
            g.txt("SMALL", 8, y0 + 4, "analizando BPM y key…", mix(PAPER, 0.7))

    def draw_overview(self, t, p):
        g = self.g
        x0, w, y0, h = 12, LW - 24, 222, 18
        g.rrect(x0, y0, w, h, 6, mix(PAPER, 0.08))
        if not t:
            return
        ov, n, px = t["ov"], len(t["ov"]), p / t["dur"]
        if self.loop["on"]:
            g.rect(x0 + self.loop["a"] / t["dur"] * w, y0, (self.loop["b"] - self.loop["a"]) / t["dur"] * w, h, mix(YEL, 0.25, mix(PAPER, 0.08)))
        # la vista general se dibuja una vez por rola (dos colores) y luego solo se recorta
        if t.get("_ov") is None:
            surfs = []
            for col in (mix(PAPER, 0.35), mix(YEL, 0.9)):
                sf = pygame.Surface((int(w * S), int(h * S)))
                sf.fill((0, 0, 0)); sf.set_colorkey((0, 0, 0))
                for i in range(n):
                    v = ov[i] * (h / 2 - 2)
                    if v >= 0.3:
                        x = (i + 0.5) / n * w
                        pygame.draw.rect(sf, col, pygame.Rect(int((x - 0.4) * S), int((h / 2 - v) * S), max(1, int(0.8 * S)), max(1, int(v * 2 * S))))
                surfs.append(sf)
            t["_ov"] = surfs
        played, up = t["_ov"]
        cut = int(px * w * S)
        X, Y = int(x0 * S), int(y0 * S)
        if self.reverse:
            self.canvas.blit(up, (X, Y), pygame.Rect(0, 0, cut, int(h * S)))
            self.canvas.blit(played, (X + cut, Y), pygame.Rect(cut, 0, int(w * S) - cut, int(h * S)))
        else:
            self.canvas.blit(played, (X, Y), pygame.Rect(0, 0, cut, int(h * S)))
            self.canvas.blit(up, (X + cut, Y), pygame.Rect(cut, 0, int(w * S) - cut, int(h * S)))
        xc = x0 + self.cue / t["dur"] * w
        g.tri([(xc - 4, y0 - 1), (xc + 4, y0 - 1), (xc, y0 + 5)], PAPER)
        for i, hc in enumerate(self.hot):
            if hc is None:
                continue
            x = x0 + hc / t["dur"] * w
            g.disc(x, y0 + h + 6, 5, YEL)
            g.txtC("SMALLB", x, y0 + h + 1.5, str(i + 1), INK)
        g.rect(x0 + px * w - 1, y0 - 3, 2, h + 6, PAPER)

    def chip(self, cx, y, label, hi, a=1.0):
        g = self.g
        w = g.tw("SMALLB", label) + 8
        g.rrect(cx - w / 2, y, w, 12, 3, mix(YEL, a) if hi else mix(PAPER, 0.16 * a))
        g.txtC("SMALLB", cx, y + 1.5, label, INK if hi else mix(PAPER, 0.75 * a))

    def button(self, x, y, w, h, label, on, key, pop=0.0, dim=False, fill=0.0):
        g = self.g
        a = 0.35 if dim else 1.0
        if on:
            g.rrect(x - pop, y - pop, w + pop * 2, h + pop * 2, 7, mix(YEL, a))
        else:
            g.rrect(x - pop, y - pop, w + pop * 2, h + pop * 2, 7, mix(PAPER, 0.08 * a))
            g.rrect(x - pop, y - pop, w + pop * 2, h + pop * 2, 7, mix(PAPER, 0.18 * a), width=0.5)
            if fill > 0:
                g.rrect(x, y, max(14, w * fill), h, 7, mix(YEL, 0.5 * a))
        kw = g.tw("SMALLB", key) + 8 if key else 0
        g.txt("SMALLB", x + 7, y + h / 2 - 5, label, INK if on else mix(PAPER, 0.85 * a))
        if key:
            g.rrect(x + w - kw - 4, y + h / 2 - 6, kw, 12, 3, mix(INK, 0.85, mix(YEL, a)) if on else mix(PAPER, 0.16 * a))
            g.txtC("SMALLB", x + w - 4 - kw / 2, y + h / 2 - 4.5, key, YEL if on else mix(PAPER, 0.75 * a))

    def draw_controls(self, t):
        g = self.g
        sh = self.shift()
        dele = sh and "L2" in self.held
        blink = int(now() / 400) % 2 == 0
        p = self.pos_now()
        at_cue = bool(t) and not self.playing and abs(p - self.cue) < 0.05
        cue_lit = self.cue_preview or at_cue
        cue_blink = bool(t) and not self.playing and not at_cue
        cx, px, cy, r = 34, 87, 284, 22
        rc, rp = r + self.pop_scale("A"), r + self.pop_scale("START")
        if cue_lit:
            g.disc(cx, cy, rc, YEL)
        else:
            g.ring(cx, cy, rc, 2.5, mix(YEL, 0.3) if cue_blink and not blink else YEL)
        g.txtC("UIB", cx, cy - 7, "CUE", INK if cue_lit else YEL)
        if self.playing:
            g.disc(px, cy, rp, YEL)
            g.rect(px - 7, cy - 8, 5, 16, INK); g.rect(px + 2, cy - 8, 5, 16, INK)
        else:
            g.ring(px, cy, rp, 2.5, mix(YEL, 0.3) if t and not blink else YEL)
            g.tri([(px - 6, cy - 9), (px - 6, cy + 9), (px + 9, cy)], YEL)
        self.chip(cx, 314, "A", False, 0.4 if sh else 1)
        self.chip(px, 314, "START", False)
        # hotcues
        stk = self.sticks()
        if stk:
            dele = sh
        g.txt("SMALLB", 122, 250, "HOT CUE", YEL if sh else mix(PAPER, 0.55))
        if dele and stk:
            g.txt("SMALL", 122 + g.tw("SMALLB", "HOT CUE") + 6, 250, "borrar: toca la flecha", YEL)
        elif dele:
            g.txt("SMALL", 122 + g.tw("SMALLB", "HOT CUE") + 6, 250, "borrar: toca la letra", YEL)
        for i in range(4):
            x, y, w, h = 122 + i * 50, 262, 44, 38
            pp, is_set = self.pop_scale("h%d" % i), self.hot[i] is not None
            if is_set:
                g.rrect(x - pp, y - pp, w + pp * 2, h + pp * 2, 8, YEL)
            else:
                g.rrect(x, y, w, h, 8, mix(PAPER, 0.08))
                g.rrect(x, y, w, h, 8, mix(PAPER, 0.18), width=0.5)
            g.txtC("SMALLB", x + w / 2, y + 6, str(i + 1), mix(INK, 0.55, YEL) if is_set else mix(PAPER, 0.35))
            g.txtC("UIB", x + w / 2, y + 19, ("borrar" if dele else fmt_len(self.hot[i])) if is_set else "—",
                   INK if is_set else mix(PAPER, 0.3))
            if self.gate == i:
                g.rrect(x - 3, y - 3, w + 6, h + 6, 10, PAPER, width=1)
            self.chip(x + w / 2, 305, DPAD_SYM[i] if stk else "⇧" + HOT_KEYS[i], sh if not stk else False)
        # loop
        ly, lh = 324, 24
        bs = LOOP_SIZES[self.loop_idx]
        jb = max(1, bs)
        self.button(122, ly, 66, lh, "LOOP", self.loop["on"], "B", self.pop_scale("B"), dim=sh)
        self.button(194, ly, 44, lh, f"◀{jb:g}" if sh else "÷2", "L1" in self.held, "L1", self.pop_scale("L1"))
        g.txtC("UIB", 266, ly + 2, f"1/{int(1 / bs)}" if bs < 1 else f"{bs:g}", YEL if self.loop["on"] else PAPER)
        g.txtC("SMALL", 266, ly + 15, "salto" if sh else "beat" if bs == 1 else "beats", mix(PAPER, 0.5))
        self.button(294, ly, 44, lh, f"{jb:g}▶" if sh else "×2", "R1" in self.held, "R1", self.pop_scale("R1"))
        # funciones
        c1, c2, bw = 348, 427, 77
        hy = self.held.get("Y")
        ry = bool(hy) and not hy["shift"]
        rk = min(1, (now() - hy["t"]) / 500) if ry and self.playing else (1 if ry else 0)
        self.button(c1, 262, bw, 24, "INICIO", rk >= 1, "Y", self.pop_scale("Y"), dim=sh, fill=rk)
        self.button(c2, 262, bw, 24, "PITCH 0" if sh else "KEY LOCK", (not sh) and self.keylock, "R2", self.pop_scale("R2"))
        self.button(c1, 292, bw, 24, "REV", self.reverse, "X", self.pop_scale("X"), dim=sh)
        if stk:
            self.button(c2, 292, bw, 24, "TAP", bool(t and t.get("bpmTap")), "L2", self.pop_scale("L2"))
            a = self.ctl.analog
            self.button(c1, ly, bw, lh, "◀◀ ▶▶", bool(a["LX"]), "L↔")
            self.button(c2, ly, bw, lh, "BEND", bool(a["RX"]), "R↔")
            return
        self.button(c2, 292, bw, 24, "BORRAR" if sh else "TAP", dele if sh else bool(t and t.get("bpmTap")), "L2", self.pop_scale("L2"))
        hl, hr = self.held.get("LEFT"), self.held.get("RIGHT")
        bl = bool(hl) and (hl["shift"] if sh else not hl["shift"])
        br = bool(hr) and (hr["shift"] if sh else not hr["shift"])
        self.button(c1, ly, bw, lh, "◀◀" if sh else "− BEND", bl, "←")
        self.button(c2, ly, bw, lh, "▶▶" if sh else "BEND +", br, "→")

    def draw_music(self):
        g = self.g
        busy = any(it.get("busy") for it in self.lib)
        n = len(self.lib)
        self.header("Música", (f"{n} rola" if n == 1 else f"{n} rolas") + ("   analizando…" if busy else "") if n else self.cfg["music_dir"], no_face=True)
        if not n:
            g.txt("DISP", 24, 58, "Todavía no hay rolas", PAPER)
            ip = local_ip()
            # opción 1: la microSD como memoria
            g.rrect(24, 92, LW - 48, 68, 14, YEL)
            g.txt("UIB", 40, 102, "1  Con la microSD", INK)
            g.para("UI", 40, 122, LW - 80, 15, "Apaga la Brick, mete la tarjeta a tu compu y arrastra tus canciones a la carpeta music. Expúlsala antes de sacarla.", mix(INK, 0.85, YEL))
            # opción 2: por Wi-Fi
            g.rrect(24, 168, LW - 48, 92, 14, mix(PAPER, 0.1))
            g.txt("UIB", 40, 178, "2  Por Wi-Fi, sin sacar nada", PAPER)
            g.txt("DISP", 40, 196, f"smb://{ip}" if ip else "smb://KNULLI", YEL)
            g.para("UI", 40, 224, LW - 80, 15, "Carpeta share → music. Usuario root. Si no conecta, activa SAMBA en Ajustes del sistema → Servicios.", mix(PAPER, 0.7))
            g.txt("SMALL", 24, 270, "MP3, WAV, FLAC, AIFF, M4A, OGG · luego presiona X", mix(PAPER, 0.5))
            self.footer("X actualizar   B volver al deck")
            return
        g.txtC("SMALL", 412, 54, "BPM", mix(PAPER, 0.6))
        g.txtC("SMALL", 470, 54, "Key", mix(PAPER, 0.6))
        rows, rh = 8, 33
        first = clamp(self.lib_sel - 3, 0, max(0, n - rows))
        for r in range(rows):
            i = first + r
            if i >= n:
                break
            it, y, cur = self.lib[i], 68 + r * rh, i == self.lib_sel
            bgc = mix(PAPER, 0.1) if cur else INK
            if cur:
                g.rrect(8, y - 3, LW - 16, rh - 3, 10, bgc)
            if self.track and self.track["item"] is it:
                g.disc(18, y + 13, 4, YEL)
            g.txt("UIB", 28, y, g.fit("UIB", it["title"] or os.path.basename(it["path"]), 340), mix(PAPER, 1 if cur else 0.7, bgc))
            g.txt("UI", 28, y + 14, g.fit("UI", it["artist"] or os.path.basename(it["path"]), 340), YEL if cur else mix(PAPER, 0.45))
            bb = it.get("bpm")
            if bb and self.cfg["bpmRange"] != "auto":
                lo, hi = map(float, self.cfg["bpmRange"].split("-"))
                while bb < lo:
                    bb *= 2
                while bb >= hi:
                    bb /= 2
            bt = "···" if it.get("busy") else (str(round(bb)) if abs(bb - round(bb)) < 0.05 else f"{bb:.1f}") if bb else ("×" if it.get("failed") else "–")
            g.txtC("UIB", 412, y + 6, bt, mix(PAPER, 1 if cur else 0.7, bgc))
            kt = self.key_text(it["key"]) if it.get("key") is not None else ("···" if it.get("busy") else "–")
            g.txtC("UIB", 470, y + 6, kt, YEL if cur else mix(PAPER, 0.7))
        self.footer("A cargar   X actualizar lista   Y analizar otra vez   B volver")

    def draw_settings(self):
        g = self.g
        self.header("Ajustes", "se guardan solos", no_face=True)
        rows, rh, n = 8, 26, len(self.SETTINGS)
        first = clamp(self.set_sel - 3, 0, n - rows)
        for r in range(rows):
            i = first + r
            k, name, vals, fmt, _ = self.SETTINGS[i]
            y, cur = 56 + r * rh, i == self.set_sel
            bgc = mix(PAPER, 0.1) if cur else INK
            if cur:
                g.rrect(8, y - 2, LW - 16, rh - 3, 9, bgc)
            g.txt("UIB", 20, y + 4, name, mix(PAPER, 1 if cur else 0.7, bgc))
            if vals is not None:
                v = g.fit("UIB", fmt(self.cfg[k]), 200)
                vw = g.tw("UIB", v)
                g.txtR("UIB", 476, y + 4, v, YEL if cur else mix(PAPER, 0.6))
                if cur:
                    g.tri([(476 - vw - 14, y + 10), (476 - vw - 8, y + 5), (476 - vw - 8, y + 15)], YEL)
                    g.tri([(490, y + 10), (484, y + 5), (484, y + 15)], YEL)
            else:
                g.txtR("UIB", 490, y + 4, "A", YEL if cur else mix(PAPER, 0.4))
        g.rrect(LW - 6, 56 + 206 * first / n, 3, 206 * rows / n, 1.5, mix(PAPER, 0.3))
        _, name, _, _, desc = self.SETTINGS[self.set_sel]
        g.rrect(12, 272, LW - 24, 76, 12, YEL)
        g.txt("UIB", 24, 280, name, INK)
        g.para("UI", 24, 297, LW - 52, 14, desc, mix(INK, 0.85, YEL))
        self.footer("↑↓ elegir   ←→ cambiar   A cambiar   B volver")

    def draw_info(self):
        g = self.g
        g.image(g.mk, LW / 2 - 170, 52, 340, "mk340")
        g.txtC("DISP", LW / 2, 122, f"v{VERSION}  {PHASE}", YEL)
        g.txtC("UI", LW / 2, 156, "Un reproductor para DJ en la palma de tu mano.", mix(PAPER, 0.8))
        g.rrect(LW / 2 - 84, 186, 168, 36, 12, mix(PAPER, 0.1))
        g.txtC("UIB", LW / 2, 191, "Probar botones", PAPER)
        g.txtC("SMALL", LW / 2, 207, "Y para abrir", mix(PAPER, 0.55, mix(PAPER, 0.1)))
        g.txtC("SMALL", LW / 2, 258, "hecho por", mix(PAPER, 0.45))
        g.image(g.logo, LW / 2 - 75, 274, 150, "logo150")
        g.txtC("SMALL", LW / 2, 312, "© 2026 Monokromo", mix(PAPER, 0.4))
        self.footer("SELECT siguiente pantalla   SELECT + START salir")

    def draw_test(self):
        g = self.g
        self.header("Botones", "presiona cualquier botón", no_face=True)
        g.txtC("HUGE", LW / 2, 84, self.last_raw or "...", YEL)
        x, y = 40, 182
        for b in BUTTONS:
            w = g.tw("UIB", b) + 22
            if x + w > LW - 40:
                x, y = 40, y + 32
            on = b in self.held
            g.rrect(x, y, w, 24, 12, YEL if on else mix(PAPER, 0.12))
            g.txt("UIB", x + 11, y + 5, b, INK if on else PAPER)
            x += w + 8
        self.footer("START volver")

    def draw_wizard(self):
        g = self.g
        self.header("Botones", "dile a MKPLAY cuál es cuál", no_face=True)
        i, steps = self.wiz["i"], self.wiz["steps"]
        n = len(steps)
        key, title, hint = steps[min(i, n - 1)]
        if self.wiz.get("check"):
            g.txtC("UI", LW / 2, 96, "Presiona el botón", mix(PAPER, 0.6))
            g.txtC("HUGE", LW / 2, 112, "A", YEL)
            g.txtC("UI", LW / 2, 180, "el que dice A en tu consola", mix(PAPER, 0.6))
            self.footer("Solo una vez")
            return
        if hint is None:
            g.txtC("UI", LW / 2, 96, "Presiona", mix(PAPER, 0.6))
            g.txtC("HUGE", LW / 2, 112, title, YEL)
        else:
            g.txtC("UI", LW / 2, 90, title, mix(PAPER, 0.6))
            g.txtC("BIG", LW / 2, 112, hint, YEL)
            g.txtC("UI", LW / 2, 156, "¿Tu consola no tiene sticks? Presiona START", mix(PAPER, 0.6))
        g.txtC("SMALL", LW / 2, 180, f"{i + 1} de {n}", mix(PAPER, 0.5))
        for j in range(n):
            g.disc(LW / 2 - (n - 1) * 6 + j * 12, 206, 3, YEL if j < i else mix(PAPER, 0.25))
        self.footer("Se guarda solo al terminar")

    def draw_splash(self):
        g = self.g
        el = now() - self.splash_t
        k = min(1, el / 420)
        e = 1 - (1 - k) ** 3
        g.rect(0, 0, LW, LH, INK)
        w = 400
        h = g.mk.get_height() * w / g.mk.get_width()
        g.image(g.mk, LW / 2 - w / 2, 150 - h / 2 + 24 * (1 - e), w, "mk400")
        if e > 0.5:
            g.txtC("DISP", LW / 2, 214, f"v{VERSION}  {PHASE}", YEL)

    def render(self):
        self.canvas.fill(INK)
        if now() - self.splash_t < 1300:
            self.draw_splash()
        elif self.wiz:
            self.draw_wizard()
        elif self.sub == "test":
            self.draw_test()
        else:
            {"deck": self.draw_deck, "musica": self.draw_music, "ajustes": self.draw_settings, "info": self.draw_info}[self.screen_name]()
        if self.canvas is not self.screen:
            sw, sh = self.screen.get_size()
            self.screen.blit(self.canvas, ((sw - self.canvas.get_width()) // 2, (sh - self.canvas.get_height()) // 2))
        pygame.display.flip()

    # ───────────────────────── bucle ─────────────────────────
    def step(self):
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                self.running = False
            elif ev.type == pygame.JOYDEVICEADDED:
                print("[input] joysticks:", self.ctl.open_joysticks(), flush=True)
                if not self.ctl.has_mapping() and not self.wiz:
                    self.try_auto_map()
            if self.wiz:
                self.wizard_event(ev)
                continue
            if ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE and not self.ctl.joys:
                self.running = False       # en la consola se sale con SELECT + START
            for name, down in self.ctl.translate(ev):
                self.press(name) if down else self.release(name)
        if self.deck.ended and self.playing:
            self.playing = False
            self.deck.ended = False
            self.toast("Se acabó la rola")
        self.poll_load()
        self.hold_tick()
        self.render()

    def run(self):
        while self.running:
            self.step()
            self.clock.tick(30)
        self.audio.close()
        wp = getattr(self, "_wp", None)
        if wp and wp.poll() is None:
            try:
                os.kill(wp.pid, signal.SIGCONT)
            except OSError:
                pass
            wp.terminate()
        pygame.quit()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fullscreen", action="store_true")
    ap.add_argument("--music")
    ap.add_argument("--size", help="ventana en la compu, p. ej. 640x480 (como la R36S)")
    App(ap.parse_args()).run()


if __name__ == "__main__":
    main()
