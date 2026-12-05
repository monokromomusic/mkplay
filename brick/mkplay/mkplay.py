#!/usr/bin/env python3
"""MKPLAY — single-deck DJ player. Port of MKPLAY 1.5 (web) to
Python + pygame (SDL2) for the TrimUI Brick running Knulli.

Run:  python3 mkplay.py [--fullscreen] [--music DIR] [file]
"""
import argparse
import json
import os
import threading
import time

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import numpy as np   # noqa: E402
import pygame        # noqa: E402

import analysis      # noqa: E402
from controls import BUTTONS, Controls, default_path   # noqa: E402
from engine import SR, AudioOut, Deck   # noqa: E402

VERSION = "1.5"
HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 512, 384                      # logical canvas, scaled x2 to 1024x768

G, GD, GK = (57, 255, 20), (26, 122, 9), (13, 61, 4)
AM, RE, CY = (255, 140, 0), (255, 34, 0), (0, 255, 255)
BG, BLACK = (6, 6, 6), (0, 0, 0)
CUE_COLORS = [(57, 255, 20), (255, 140, 0), (0, 255, 255), (255, 34, 0),
              (204, 0, 255), (255, 255, 0), (255, 102, 153), (153, 255, 153)]
LOOP_SIZES = [0.5, 1, 2, 4, 8, 16]
RANGES = [8, 16, 50, 100]
# R1 + button -> hotcue index (same positions: left, up, right, down)
HOTCUE_KEYS = {"LEFT": 0, "UP": 1, "RIGHT": 2, "DOWN": 3, "Y": 4, "X": 5, "A": 6, "B": 7}
SPECIAL = "←↑→↓▶◀⏸"


def fmt(s):
    s = max(0.0, s or 0.0)
    return f"{int(s // 60):02d}:{int(s % 60):02d}:{int((s % 1) * 100):02d}"


def fmt_short(s):
    s = max(0.0, s or 0.0)
    return f"{int(s // 60):02d}:{int(s % 60):02d}"


def beats_label(b):
    return "1/2" if b == 0.5 else str(int(b))


# ── text rendering with letter spacing + hand-drawn glyphs ────────────────
class Text:
    def __init__(self):
        path = os.path.join(HERE, "fonts", "VT323-Regular.ttf")
        self.fonts = {}
        self.path = path
        self.cache = {}

    def font(self, size):
        if size not in self.fonts:
            self.fonts[size] = pygame.font.Font(self.path, size)
        return self.fonts[size]

    def _glyph(self, ch, size, color):
        h = self.font(size).get_height()
        g = int(h * 0.55)
        surf = pygame.Surface((g + 2, h), pygame.SRCALPHA)
        cy, x0 = h // 2, 1
        if ch == "▶" or ch == "→":
            pts = [(x0, cy - g // 2), (x0 + g, cy), (x0, cy + g // 2)]
        elif ch == "◀" or ch == "←":
            pts = [(x0 + g, cy - g // 2), (x0, cy), (x0 + g, cy + g // 2)]
        elif ch == "↑":
            pts = [(x0, cy + g // 2), (x0 + g // 2, cy - g // 2), (x0 + g, cy + g // 2)]
        elif ch == "↓":
            pts = [(x0, cy - g // 2), (x0 + g // 2, cy + g // 2), (x0 + g, cy - g // 2)]
        else:  # ⏸
            bw = max(1, g // 3)
            pygame.draw.rect(surf, color, (x0, cy - g // 2, bw, g))
            pygame.draw.rect(surf, color, (x0 + g - bw, cy - g // 2, bw, g))
            return surf
        if ch in "←→↑↓":   # thinner arrows
            pygame.draw.polygon(surf, color, pts, 0)
        else:
            pygame.draw.polygon(surf, color, pts)
        return surf

    def render(self, s, size, color, spacing=0):
        key = (s, size, color, spacing)
        surf = self.cache.get(key)
        if surf is not None:
            return surf
        f = self.font(size)
        if spacing == 0 and not any(c in SPECIAL for c in s):
            surf = f.render(s, False, color)
        else:
            parts = [self._glyph(c, size, color) if c in SPECIAL else f.render(c, False, color) for c in s]
            w = sum(p.get_width() for p in parts) + spacing * max(0, len(parts) - 1)
            surf = pygame.Surface((max(1, w), f.get_height()), pygame.SRCALPHA)
            x = 0
            for p in parts:
                surf.blit(p, (x, 0))
                x += p.get_width() + spacing
        if len(self.cache) > 600:
            self.cache.clear()
        self.cache[key] = surf
        return surf

    def draw(self, dst, s, size, color, pos, spacing=0, anchor="topleft"):
        surf = self.render(s, size, color, spacing)
        r = surf.get_rect(**{anchor: pos})
        dst.blit(surf, r)
        return r


def glow(surf, color):
    """Cheap CRT glow: blurred copy added under the text."""
    w, h = surf.get_size()
    small = pygame.transform.smoothscale(surf, (max(1, w // 4), max(1, h // 4)))
    blur = pygame.transform.smoothscale(small, (w + 8, h + 8))
    blur.fill((*[c // 2 for c in color], 255), special_flags=pygame.BLEND_RGBA_MULT)
    return blur


# ── app ───────────────────────────────────────────────────────────────────
class App:
    def __init__(self, args):
        self.cfg = self.load_cfg()
        self.fullscreen = args.fullscreen or self.cfg.get("fullscreen", False)
        self.screen = self.open_display()
        pygame.font.init()
        pygame.joystick.init()
        pygame.mouse.set_visible(False)
        pygame.display.set_caption("MKPLAY " + VERSION)
        sw, sh = self.screen.get_size()
        self.scale = max(1, min(sw // W, sh // H))
        self.offset = ((sw - W * self.scale) // 2, (sh - H * self.scale) // 2)
        self.canvas = pygame.Surface((W, H))
        self.scan = pygame.Surface((W, H), pygame.SRCALPHA)
        for y in range(1, H, 2):
            pygame.draw.line(self.scan, (0, 0, 0, 26), (0, y), (W, y))
        self.txt = Text()
        self.clock = pygame.time.Clock()

        self.deck = Deck()
        self.audio = AudioOut(self.deck, chunk=int(self.cfg.get("audio_chunk", 1024)))
        print("[audio]", self.audio.mode, flush=True)
        self.no_audio = self.audio.mode == "none"

        self.ctl = Controls(default_path())
        names = self.ctl.open_joysticks()
        print("[input] joysticks:", names, flush=True)
        self.axis_rest = {}

        self.music_dir = args.music or self.cfg.get("music_dir") or self.find_music_dir()
        self.reset_track_state()
        self.status = "NO AUDIO" if self.no_audio else "READY"
        self.overlay = None              # None | "menu" | "browser" | "about" | "wizard"
        self.menu_idx = 0
        self.br_dir = self.cfg.get("last_dir") or self.music_dir
        self.br_idx, self.br_entries = 0, []
        self.wiz_idx, self.wiz_block = 0, 0.0
        self.time_mode = "elapsed"
        self.pitch_range = 8
        self.keylock = False
        self.zoom = 1
        self.loop_size = 4
        self.running = True
        self.t0 = time.time()
        # hold state
        self.seek_dir, self.seek_next = 0, 0.0
        self.pitch_dir, self.pitch_next, self.pitch_held_t = 0, 0.0, 0.0
        self.nav_dir, self.nav_next = 0, 0.0
        self.combo_used = False
        self.load_job = None
        self.pending = self.pending_bpm = self.pending_key = None

        if self.ctl.joys and not self.ctl.has_mapping():
            self.open_wizard()
        if args.file:
            self.load(args.file)

    def open_display(self):
        """Try SDL's default video driver first, then the ones handhelds use."""
        explicit = os.environ.get("SDL_VIDEODRIVER")
        tries = [explicit] if explicit else []
        tries += [None, "kmsdrm", "mali", "wayland", "x11"]
        last = None
        for drv in tries:
            if drv:
                os.environ["SDL_VIDEODRIVER"] = drv
            else:
                os.environ.pop("SDL_VIDEODRIVER", None)
            try:
                pygame.display.init()
                if self.fullscreen:
                    scr = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
                else:
                    scr = pygame.display.set_mode((W * 2, H * 2))
                got = pygame.display.get_driver()
                if got in ("offscreen", "dummy") and got != explicit:
                    raise pygame.error(f"only got '{got}' (no real screen)")
                print("[video] driver:", got, "size:", scr.get_size(), flush=True)
                return scr
            except pygame.error as e:
                print(f"[video] {drv or 'default'} failed: {e}", flush=True)
                last = e
                pygame.display.quit()
        raise SystemExit(f"no video driver worked: {last}")

    # ── config ──
    def load_cfg(self):
        try:
            with open(os.path.join(HERE, "config.json")) as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def save_cfg(self):
        try:
            with open(os.path.join(HERE, "config.json"), "w") as f:
                json.dump(self.cfg, f, indent=1)
        except OSError:
            pass

    @staticmethod
    def find_music_dir():
        for d in ("/userdata/music", "/userdata/roms/music", os.path.expanduser("~/Music"), HERE):
            if os.path.isdir(d):
                return d
        return "/"

    def reset_track_state(self):
        self.track_name = None
        self.dur = 0.0
        self.sr_orig, self.ch_orig = None, None
        self.wave = None
        self.bpm_auto = None
        self.bpm = None
        self.key = None
        self.analyzing = False
        self.cue = 0.0
        self.hotcues = [None] * 8
        self.loop_in = self.loop_out = None
        self.loop_on = False
        self.loop_beats = None
        self.pitch_pct = 0.0
        self.reverse = False
        self.cue_preview = False
        self.paused = False
        self.taps, self.last_tap = [], 0.0
        self.tap_info = "TAP TO SET MANUAL BPM"
        self.tap_val = None

    # ── helpers ──
    @property
    def loaded(self):
        return self.deck.data is not None

    def cur(self):
        return self.deck.position() / SR

    def set_status(self, s):
        self.status = s

    def rate(self):
        return 1 + self.pitch_pct / 100

    def sync_loop(self):
        if self.loop_on and self.loaded:
            lo = self.loop_in if self.loop_in is not None else 0.0
            hi = self.loop_out if self.loop_out is not None else self.dur
            self.deck.loop = (lo * SR, hi * SR) if hi > lo else None
        else:
            self.deck.loop = None

    # ── load / eject ──
    def load(self, path):
        if self.load_job and self.load_job.is_alive():
            return
        self.set_status("LOADING...")
        self.analyzing = True
        self.overlay = None

        def job():
            try:
                data, sr, ch = analysis.decode(path)
                wave = analysis.build_wave(data)
            except Exception as e:  # noqa: BLE001
                print("[load] error:", e)
                self.pending = ("error", None)
                return
            self.pending = ("ok", (path, data, sr, ch, wave))
            bpm = analysis.detect_bpm(data)
            self.pending_bpm = bpm
            key = analysis.detect_key(data)
            self.pending_key = key

        self.pending = self.pending_bpm = self.pending_key = None
        self.load_job = threading.Thread(target=job, daemon=True)
        self.load_job.start()

    def poll_load(self):
        if self.pending is not None:
            kind, payload = self.pending
            self.pending = None
            if kind == "error":
                self.set_status("ERROR")
                self.analyzing = False
                return
            path, data, sr, ch, wave = payload
            keep = (self.pitch_range, self.keylock)
            self.reset_track_state()
            self.pitch_range, self.keylock = keep
            self.deck.load(data)
            self.deck.direction = 1
            self.apply_pitch(0.0)
            self.dur = len(data) / SR
            self.sr_orig, self.ch_orig = sr, ch
            self.wave = wave
            self.zoom = 1
            self.analyzing = True
            self.track_name = os.path.splitext(os.path.basename(path))[0].upper()
            self.set_status("LOADED")
            d = os.path.dirname(path)
            if d:
                self.cfg["last_dir"] = d
                self.save_cfg()
        if self.pending_bpm is not None:
            self.bpm_auto = self.bpm = self.pending_bpm
            self.pending_bpm = None
        if self.pending_key is not None:
            self.key = self.pending_key.upper()
            self.pending_key = None
            self.analyzing = False

    def eject(self):
        self.stop()
        self.deck.load(None)
        keep = (self.pitch_range, self.keylock)
        self.reset_track_state()
        self.pitch_range, self.keylock = keep
        self.zoom = 1
        self.set_status("READY")

    # ── transport ──
    def play(self):
        if not self.loaded:
            self.open_browser()
            return
        self.deck.ended = False
        self.deck.playing = True
        self.paused = False
        self.set_status("PLAYING")

    def pause(self):
        if self.deck.playing:
            self.deck.playing = False
            self.paused = True
            self.set_status("PAUSED")

    def stop(self):
        self.deck.playing = False
        self.paused = False
        if self.loaded:
            self.deck.seek(self.dur * SR if self.reverse else 0)
        self.set_status("STOPPED")

    def toggle_play(self):
        if self.deck.playing:
            self.pause()
        else:
            self.play()

    def seek_to(self, s):
        if self.loaded:
            self.deck.seek(max(0.0, min(s, self.dur)) * SR)

    def cue_press(self):
        if not self.loaded:
            return
        if self.deck.playing:
            self.seek_to(self.cue)
            self.pause()
            self.set_status("◀ CUE")
        else:
            c = self.cur()
            if abs(c - self.cue) < 0.05:
                self.cue_preview = True
                self.play()
                self.set_status("CUE PREVIEW")
            else:
                self.cue = c
                self.set_status("CUE SET")

    def cue_release(self):
        if self.cue_preview:
            self.cue_preview = False
            self.seek_to(self.cue)
            self.pause()
            self.set_status("◀ CUE")

    def toggle_reverse(self):
        if not self.loaded:
            return
        self.reverse = not self.reverse
        self.deck.direction = -1 if self.reverse else 1
        self.set_status("REVERSE" if self.reverse else "FORWARD")

    # ── pitch / key lock (same mapping as 1.5) ──
    def apply_pitch(self, pct):
        self.pitch_pct = max(-self.pitch_range, min(self.pitch_range, round(pct, 1)))
        self.deck.keylock = self.keylock
        if self.keylock:
            # Key Lock ON: tempo stays 1.0, pitch moves 1% = 1 semitone
            self.deck.tempo = 1.0
            self.deck.pitch = 2 ** (self.pitch_pct / 12)
        else:
            r = abs(self.rate())
            self.deck.tempo = self.deck.pitch = r

    def displayed_bpm(self):
        if self.bpm is None:
            return None
        return self.bpm if self.keylock else self.bpm * abs(self.rate())

    def toggle_keylock(self):
        self.keylock = not self.keylock
        self.apply_pitch(self.pitch_pct)
        self.set_status("KEY LOCK ON" if self.keylock else "KEY LOCK OFF")

    def cycle_range(self, d=1):
        i = (RANGES.index(self.pitch_range) + d) % len(RANGES)
        self.pitch_range = RANGES[i]
        self.apply_pitch(0.0)
        self.set_status(f"PITCH ±{self.pitch_range}%")

    def bend(self, d):
        if not self.loaded:
            return
        if d and not self.deck.playing:
            self.play()
        self.deck.bend = 1.05 if d > 0 else 0.95 if d < 0 else 1.0

    # ── tap ──
    def tap(self):
        now = time.time()
        if self.last_tap and now - self.last_tap < 3.0:
            self.taps.append(now - self.last_tap)
            self.taps = self.taps[-8:]
            avg = sum(self.taps) / len(self.taps)
            bpm = round(60 / avg * 10) / 10
            self.bpm = bpm
            self.tap_val = round(bpm)
            self.tap_info = f"TAP {len(self.taps) + 1} — {round(bpm)} BPM"
        else:
            self.taps = []
            self.tap_val = None
            self.tap_info = "KEEP TAPPING..."
        self.last_tap = now

    def tap_auto(self):
        self.taps, self.last_tap, self.tap_val = [], 0.0, None
        self.tap_info = "TAP TO SET MANUAL BPM"
        self.bpm = self.bpm_auto
        self.set_status("AUTO BPM")

    # ── loops ──
    def loop_toggle(self):
        if not self.loaded:
            return
        if self.loop_on:
            self.loop_on, self.loop_beats = False, None
            self.sync_loop()
            self.set_status("LOOP OFF")
            return
        if not self.bpm:
            self.set_status("NO BPM YET")
            return
        c = self.cur()
        self.loop_in = c
        self.loop_out = min(c + 60 / self.bpm * self.loop_size, self.dur)
        self.loop_beats = self.loop_size
        self.loop_on = True
        self.sync_loop()
        if not self.deck.playing:
            self.play()
        self.set_status(f"LOOP {beats_label(self.loop_size)} BEATS")

    def loop_resize(self, d):
        if self.loop_on and self.loop_beats is not None and self.loop_in is not None and self.loop_out is not None:
            nb = self.loop_beats * (2 if d > 0 else 0.5)
            if nb < 0.5:
                self.set_status("MIN LOOP: 1/2 BEAT")
                return
            if nb > 16:
                self.set_status("MAX LOOP: 16 BEATS")
                return
            ln = self.loop_out - self.loop_in
            self.loop_out = min(self.loop_in + (ln * 2 if d > 0 else ln / 2), self.dur)
            self.loop_beats = self.loop_size = nb
            self.sync_loop()
            sym = "×2" if d > 0 else "÷2"
            self.set_status(f"LOOP {sym} = {beats_label(nb)} BEAT{'' if nb == 1 else 'S'}")
        else:
            i = max(0, min(len(LOOP_SIZES) - 1, LOOP_SIZES.index(self.loop_size) + (1 if d > 0 else -1)))
            self.loop_size = LOOP_SIZES[i]
            self.set_status(f"LOOP SIZE {beats_label(self.loop_size)}")

    def loop_set_in(self):
        if self.loaded:
            self.loop_in, self.loop_beats = self.cur(), None
            self.sync_loop()
            self.set_status("LOOP IN SET")

    def loop_set_out(self):
        if self.loaded:
            self.loop_out, self.loop_beats = self.cur(), None
            self.loop_on = True
            self.sync_loop()
            if not self.deck.playing:
                self.play()
            self.set_status("LOOP OUT SET")

    def loop_clear(self):
        self.loop_in = self.loop_out = self.loop_beats = None
        self.loop_on = False
        self.sync_loop()
        self.set_status("LOOP CLEARED")

    # ── hotcues ──
    def hotcue(self, i, clear=False):
        if not self.loaded:
            return
        if clear:
            self.hotcues[i] = None
            self.set_status(f"CUE {i + 1} CLEARED")
        elif self.hotcues[i] is not None:
            self.seek_to(self.hotcues[i])
            if not self.deck.playing:
                self.play()
        else:
            self.hotcues[i] = self.cur()
            self.set_status(f"CUE {i + 1} SET")

    # ── overlays ──
    def open_browser(self):
        if not os.path.isdir(self.br_dir):
            self.br_dir = self.music_dir
        self.refresh_browser()
        self.overlay = "browser"

    def refresh_browser(self):
        dirs, files = analysis.list_dir(self.br_dir)
        self.br_entries = ([("..", True)] if os.path.dirname(self.br_dir) != self.br_dir else [])
        self.br_entries += [(d, True) for d in dirs] + [(f, False) for f in files]
        self.br_idx = 0

    def open_wizard(self):
        self.overlay = "wizard"
        self.wiz_idx = 0
        self.wiz_map = {}
        self.wiz_block = time.time() + 0.6
        self.axis_rest = {}
        for ji, j in enumerate(self.ctl.joys):
            for a in range(j.get_numaxes()):
                self.axis_rest[a] = round(j.get_axis(a))

    def menu_items(self):
        return [
            ("KEY LOCK", "ON" if self.keylock else "OFF"),
            ("PITCH RANGE", f"±{self.pitch_range}%"),
            ("PITCH RESET", ""),
            ("REVERSE", "ON" if self.reverse else "OFF"),
            ("TIME", "ELAPSED" if self.time_mode == "elapsed" else "REMAIN"),
            ("ZOOM 1:1", ""),
            ("AUTO BPM", ""),
            ("EJECT", ""),
            ("MAP CONTROLS", ""),
            ("ABOUT", ""),
            ("QUIT", ""),
        ]

    def menu_activate(self, d=0):
        name = self.menu_items()[self.menu_idx][0]
        if name == "KEY LOCK":
            self.toggle_keylock()
        elif name == "PITCH RANGE":
            self.cycle_range(-1 if d < 0 else 1)
        elif name == "PITCH RESET":
            self.apply_pitch(0)
            self.set_status("PITCH 0")
        elif name == "REVERSE":
            self.toggle_reverse()
        elif name == "TIME":
            self.time_mode = "remain" if self.time_mode == "elapsed" else "elapsed"
        elif name == "ZOOM 1:1":
            self.zoom = 1
            self.set_status("ZOOM 1x")
        elif d == 0:
            if name == "AUTO BPM":
                self.tap_auto()
            elif name == "EJECT":
                self.eject()
                self.overlay = None
            elif name == "MAP CONTROLS":
                self.open_wizard()
            elif name == "ABOUT":
                self.overlay = "about"
            elif name == "QUIT":
                self.running = False

    # ── input dispatch ──
    def on_button(self, b, down):
        held = self.ctl.held
        now = time.time()
        if self.overlay == "wizard":
            return
        # SELECT+START = quit (actions for these two fire on release)
        if b in ("SELECT", "START"):
            other = "START" if b == "SELECT" else "SELECT"
            if down and held.get(other):
                self.running = False
            if down:
                self.combo_used = bool(held.get(other))
                return
            if self.combo_used:
                return
        if self.overlay:
            self.overlay_button(b, down)
            return
        shift, hot = held.get("L1"), held.get("R1")

        if not down:
            if b == "B":
                self.cue_release()
            if b in ("LEFT", "RIGHT"):
                if self.seek_dir:
                    self.seek_dir = 0
                self.bend(0)
            if b in ("UP", "DOWN"):
                self.pitch_dir = 0
            if b == "SELECT":
                if held.get("L1"):
                    self.eject()
                else:
                    self.open_browser()
            if b == "START":
                self.overlay, self.menu_idx = "menu", 0
            return

        if hot and b in HOTCUE_KEYS:
            self.hotcue(HOTCUE_KEYS[b], clear=bool(shift))
            return
        if shift:
            if b in ("LEFT", "RIGHT"):
                d = -1 if b == "LEFT" else 1
                self.seek_dir = d
                self.seek_to(self.cur() + d * 0.08)
                self.seek_next = now + 0.08
            elif b == "UP":
                self.zoom = min(self.zoom * 2, 32)
                self.set_status(f"ZOOM {self.zoom}x")
            elif b == "DOWN":
                self.zoom = max(self.zoom // 2, 1)
                self.set_status(f"ZOOM {self.zoom}x")
            elif b == "A":
                self.toggle_reverse()
            elif b == "B":
                self.apply_pitch(0)
                self.set_status("PITCH 0")
            elif b == "X":
                self.loop_clear()
            elif b == "Y":
                self.tap_auto()
            elif b == "L2":
                self.loop_set_in()
            elif b == "R2":
                self.loop_set_out()
            return
        if b == "A":
            self.toggle_play()
        elif b == "B":
            self.cue_press()
        elif b == "X":
            self.loop_toggle()
        elif b == "Y":
            self.tap()
        elif b in ("LEFT", "RIGHT"):
            self.bend(-1 if b == "LEFT" else 1)
        elif b in ("UP", "DOWN"):
            self.pitch_dir = 1 if b == "UP" else -1
            self.apply_pitch(self.pitch_pct + 0.1 * self.pitch_dir)
            self.pitch_next, self.pitch_held_t = now + 0.3, now
        elif b == "L2":
            self.loop_resize(-1)
        elif b == "R2":
            self.loop_resize(1)

    def overlay_button(self, b, down):
        if not down:
            if b in ("UP", "DOWN"):
                self.nav_dir = 0
            if b in ("SELECT", "START"):
                self.overlay = None
            return
        now = time.time()
        if self.overlay == "about":
            if b in ("A", "B"):
                self.overlay = None
        elif self.overlay == "menu":
            n = len(self.menu_items())
            if b in ("UP", "DOWN"):
                self.menu_idx = (self.menu_idx + (1 if b == "DOWN" else -1)) % n
            elif b == "A":
                self.menu_activate(0)
            elif b in ("LEFT", "RIGHT"):
                self.menu_activate(-1 if b == "LEFT" else 1)
            elif b == "B":
                self.overlay = None
        elif self.overlay == "browser":
            n = len(self.br_entries)
            if b in ("UP", "DOWN") and n:
                self.nav_dir = 1 if b == "DOWN" else -1
                self.br_idx = (self.br_idx + self.nav_dir) % n
                self.nav_next = now + 0.3
            elif b in ("LEFT", "RIGHT") and n:
                self.br_idx = max(0, min(n - 1, self.br_idx + (10 if b == "RIGHT" else -10)))
            elif b == "A" and n:
                name, is_dir = self.br_entries[self.br_idx]
                if is_dir:
                    self.br_dir = os.path.dirname(self.br_dir) if name == ".." else os.path.join(self.br_dir, name)
                    self.refresh_browser()
                else:
                    self.load(os.path.join(self.br_dir, name))
            elif b == "B":
                parent = os.path.dirname(self.br_dir)
                if parent != self.br_dir:
                    self.br_dir = parent
                    self.refresh_browser()

    def wizard_event(self, ev):
        if ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE:
            self.overlay = None
            return
        if time.time() < self.wiz_block:
            return
        d = Controls.describe(ev, self.axis_rest)
        if d is None or d in self.wiz_map.values():
            return
        self.wiz_map[BUTTONS[self.wiz_idx]] = d
        self.wiz_idx += 1
        self.wiz_block = time.time() + 0.35
        if self.wiz_idx >= len(BUTTONS):
            self.ctl.map = self.wiz_map
            self.ctl.save()
            self.ctl.held = {b: False for b in BUTTONS}
            self.overlay = None
            self.set_status("CONTROLS SAVED")

    # ── per-frame ──
    def update(self):
        now = time.time()
        self.poll_load()
        if self.deck.ended:
            self.deck.ended = False
            self.stop()
        if self.seek_dir and now >= self.seek_next:
            self.seek_to(self.cur() + self.seek_dir * 0.4)
            self.seek_next = now + 0.08
        if self.pitch_dir and now >= self.pitch_next:
            step = 0.5 if now - self.pitch_held_t > 1.5 and self.pitch_range >= 50 else 0.1
            self.apply_pitch(self.pitch_pct + step * self.pitch_dir)
            self.pitch_next = now + 0.04
        if self.overlay == "browser" and self.nav_dir and now >= self.nav_next and self.br_entries:
            self.br_idx = (self.br_idx + self.nav_dir) % len(self.br_entries)
            self.nav_next = now + 0.06

    # ── drawing ──
    def box(self, rect, border, fill=None, w=1):
        if fill is not None:
            pygame.draw.rect(self.canvas, fill, rect)
        pygame.draw.rect(self.canvas, border, rect, w)

    def draw(self):
        c, T = self.canvas, self.txt
        c.fill(BLACK)
        cur = self.cur() if self.loaded else 0.0
        prog = (cur / self.dur) if self.dur else 0.0
        playing = self.deck.playing

        # top bar
        pygame.draw.rect(c, G, (0, 0, W, 18))
        T.draw(c, "MKPLAY", 20, BLACK, (8, 9), spacing=4, anchor="midleft")
        T.draw(c, VERSION, 13, (40, 110, 20), (W // 2, 9), spacing=2, anchor="center")
        T.draw(c, self.status, 16, BLACK, (W - 8, 9), spacing=2, anchor="midright")

        # info bar
        pygame.draw.rect(c, (2, 2, 2), (0, 18, W, 14))
        x = 10
        for lbl, val in (("DUR ", fmt_short(self.dur) if self.loaded else "--:--"),
                         ("SR ", f"{self.sr_orig / 1000:.1f}K" if self.sr_orig else "---"),
                         ("CH ", ("ST" if self.ch_orig == 2 else "MN") if self.ch_orig else "-")):
            r = T.draw(c, lbl, 13, GD, (x, 25), anchor="midleft")
            r = T.draw(c, val, 13, G, (r.right, 25), anchor="midleft")
            x = r.right + 14
        tm = "ELAPSED" if self.time_mode == "elapsed" else "REMAIN"
        tms = T.render(tm, 12, GD, 2)
        r = tms.get_rect(midright=(W - 12, 25))
        self.box(r.inflate(8, 2), GK)
        c.blit(tms, r)
        kl = "KEY LOCK: " + ("ON" if self.keylock else "OFF")
        kc = CY if self.keylock else GD
        ks = T.render(kl, 12, kc, 2)
        kr = ks.get_rect(midright=(r.left - 16, 25))
        self.box(kr.inflate(8, 2), kc)
        c.blit(ks, kr)
        if self.analyzing and int(time.time() * 2.5) % 2 == 0:
            T.draw(c, "ANALYZING...", 12, GD, (kr.left - 14, 25), spacing=2, anchor="midright")
        pygame.draw.line(c, GK, (0, 32), (W, 32))

        # time row
        ts = fmt(cur) if self.time_mode == "elapsed" else "-" + fmt(self.dur - cur)
        col = G if playing else (AM if self.paused else GD)
        surf = T.render(ts, 72, col, 3)
        if col != GD and self.cfg.get("glow", True):
            c.blit(glow(surf, col), (6, 32), special_flags=pygame.BLEND_ADD)
        c.blit(surf, (10, 36))
        rx = W - 10
        T.draw(c, "BPM", 11, GD, (rx, 36), spacing=3, anchor="topright")
        bpm = self.displayed_bpm()
        T.draw(c, f"{bpm:.1f}" if bpm else "---", 34, AM, (rx, 42), spacing=2, anchor="topright")
        T.draw(c, "KEY", 11, GD, (rx, 72), spacing=3, anchor="topright")
        T.draw(c, self.key or "---", 24, CY, (rx, 79), spacing=2, anchor="topright")
        pygame.draw.line(c, GD, (0, 104), (W, 104))

        # track name (marquee)
        pygame.draw.rect(c, (3, 3, 3), (0, 105, W, 18))
        name = self.track_name or "NO FILE LOADED"
        ncol = G if self.track_name else GD
        ns = T.render(name, 19, ncol, 2)
        area = pygame.Rect(10, 105, W - 20, 18)
        c.set_clip(area)
        if ns.get_width() > area.width:
            gap = 40
            span = ns.get_width() + gap
            off = int((time.time() - self.t0) * 27) % span
            c.blit(ns, (area.x - off, 105))
            c.blit(ns, (area.x - off + span, 105))
        else:
            c.blit(ns, (area.x, 105))
        c.set_clip(None)
        pygame.draw.line(c, GK, (0, 123), (W, 123))

        # waveform
        self.draw_wave(pygame.Rect(0, 124, W, 88), prog)
        T.draw(c, f"ZOOM {self.zoom}x", 11, GD, (6, 126), spacing=2)
        pygame.draw.line(c, GD, (0, 212), (W, 212))

        # progress
        pb = pygame.Rect(10, 216, W - 20, 8)
        self.box(pb, GD, GK)
        pygame.draw.rect(c, G, (pb.x + 1, pb.y + 1, int((pb.w - 2) * prog), pb.h - 2))
        pygame.draw.line(c, GD, (0, 228), (W, 228))

        # transport indicators
        held = self.ctl.held
        cells = [(1.3, "CUE", AM, held.get("B") and not held.get("L1") and not held.get("R1")),
                 (2.0, "⏸ PAUSE" if playing else "▶ PLAY", G, playing),
                 (1.0, "◀◀", G, self.seek_dir < 0),
                 (1.0, "▶▶", G, self.seek_dir > 0),
                 (1.0, "REV", G, self.reverse)]
        tot = sum(w for w, *_ in cells)
        x0, gap, avail = 10, 5, W - 20 - 5 * 4
        for wgt, label, colr, active in cells:
            w = int(avail * wgt / tot)
            r = pygame.Rect(x0, 232, w, 22)
            if active:
                self.box(r, colr, colr)
                T.draw(c, label, 17, BLACK, r.center, spacing=1, anchor="center")
            else:
                dim = colr if label in ("CUE",) or "PLAY" in label else (60, 60, 60)
                self.box(r, dim if label != "CUE" else AM, BLACK)
                T.draw(c, label, 17, dim, r.center, spacing=1, anchor="center")
            x0 += w + gap

        # hotcues
        pygame.draw.rect(c, (4, 4, 4), (0, 258, W, 40))
        T.draw(c, "HOT CUES — R1 + ←↑→↓ / Y X A B · L1+R1+BTN: CLEAR", 11, GD, (10, 259), spacing=1)
        cw = (W - 20 - 7 * 4) // 8
        for i, hc in enumerate(self.hotcues):
            r = pygame.Rect(10 + i * (cw + 4), 271, cw, 24)
            colr = CUE_COLORS[i]
            on = hc is not None
            self.box(r, colr if on else (24, 24, 24), (10, 10, 10) if on else (8, 8, 8))
            T.draw(c, str(i + 1), 11, colr if on else (50, 50, 50), (r.centerx, r.y + 1), anchor="midtop")
            T.draw(c, fmt_short(hc) if on else "--:--", 13, colr if on else (40, 40, 40), (r.centerx, r.bottom - 1), anchor="midbottom")
        pygame.draw.line(c, GD, (0, 298), (W, 298))

        # pitch row
        pygame.draw.rect(c, (8, 8, 8), (0, 299, W, 44))
        T.draw(c, "PITCH", 11, GD, (10, 309), spacing=3, anchor="midleft")
        rr = T.draw(c, f"±{self.pitch_range}%", 14, AM, (52, 309), anchor="midleft")
        self.box(rr.inflate(6, 0), AM)
        bar = pygame.Rect(rr.right + 12, 307, W - rr.right - 12 - 90, 4)
        self.box(bar, GD, GK)
        pygame.draw.line(c, GD, (bar.centerx, bar.y - 4), (bar.centerx, bar.bottom + 3))
        px = bar.x + int((self.pitch_pct + self.pitch_range) / (2 * self.pitch_range) * bar.w)
        pygame.draw.rect(c, G, (px - 2, bar.y - 5, 5, 14))
        sign = "+" if self.pitch_pct >= 0 else ""
        T.draw(c, f"{sign}{self.pitch_pct:.1f}%", 19, AM, (W - 10, 309), spacing=1, anchor="midright")
        # tap + loop
        r = T.draw(c, "TAP", 13, (60, 60, 60) if not self.taps else CY, (10, 331), spacing=2, anchor="midleft")
        r = T.draw(c, str(self.tap_val) if self.tap_val else "---", 15, CY, (r.right + 8, 331), spacing=2, anchor="midleft")
        T.draw(c, self.tap_info, 11, GD, (r.right + 10, 331), spacing=1, anchor="midleft")
        lp = f"LOOP {beats_label(self.loop_beats if self.loop_on and self.loop_beats else self.loop_size)}: " + ("ON" if self.loop_on else "OFF")
        ls = T.render(lp, 13, G if self.loop_on else (70, 70, 70), 2)
        lr = ls.get_rect(midright=(W - 12, 331))
        self.box(lr.inflate(8, 2), GD if self.loop_on else (34, 34, 34))
        c.blit(ls, lr)
        pygame.draw.line(c, GD, (0, 343), (W, 343))

        # hints
        pygame.draw.rect(c, (4, 4, 4), (0, 344, W, 40))
        if held.get("R1"):
            lines = ["HOTCUES  ← 1  ↑ 2  → 3  ↓ 4   Y 5  X 6  A 7  B 8",
                     "PRESS: GO (OR SET IF EMPTY)   + L1: CLEAR"]
            colr = CY
        elif held.get("L1"):
            lines = ["SHIFT  ←→ SEEK  ↑↓ ZOOM  A REV  B PITCH 0  X LOOP CLEAR",
                     "Y AUTO BPM  L2 LOOP IN  R2 LOOP OUT  SELECT EJECT"]
            colr = AM
        else:
            lines = ["A PLAY  B CUE  X LOOP  Y TAP  ←→ BEND  ↑↓ PITCH  L2/R2 LOOP",
                     "L1 SHIFT  R1 HOTCUES  SELECT LOAD  START MENU"]
            colr = GD
        for i, ln in enumerate(lines):
            T.draw(c, ln, 13, colr, (W // 2, 355 + i * 15), spacing=1, anchor="center")

        if self.overlay:
            self.draw_overlay()
        if self.cfg.get("scanlines", True):
            c.blit(self.scan, (0, 0))

        if self.scale == 1:
            self.screen.blit(c, self.offset)
        else:
            self.screen.blit(pygame.transform.scale(c, (W * self.scale, H * self.scale)), self.offset)
        pygame.display.flip()

    def draw_wave(self, rect, prog):
        c = self.canvas
        pygame.draw.rect(c, BLACK, rect)
        if self.wave is None:
            for x in range(0, rect.w, 28):
                pygame.draw.line(c, GK, (x, rect.y), (x, rect.bottom - 1))
            pygame.draw.line(c, GK, (0, rect.centery), (rect.w, rect.centery))
            return
        Wd, Hd = rect.w, rect.h
        win = 1 / self.zoom
        ws = max(0.0, min(prog - win / 2, 1 - win))
        played_x = int((prog - ws) / win * Wd)
        L = len(self.wave)
        idx = ((ws + np.arange(Wd) / Wd * win) * L).astype(np.int64)
        idx = np.clip(idx, 0, L - 1)
        vals = np.maximum.reduceat(self.wave, idx)
        amp = Hd / 2
        bh = np.maximum(2, (vals * amp * 0.9).astype(np.int32))
        ys = np.abs(np.arange(Hd)[None, :] - amp)       # (1, H)
        mask = ys < bh[:, None]                          # (W, H)
        arr = np.zeros((Wd, Hd, 3), np.uint8)
        played = (np.arange(Wd) < played_x)[:, None]
        arr[mask & played] = G
        arr[mask & ~played] = (26, 92, 10)
        surf = pygame.Surface((Wd, Hd))
        pygame.surfarray.blit_array(surf, arr)
        c.blit(surf, rect.topleft)

        def to_x(t):
            n = t / self.dur
            if n < ws or n > ws + win:
                return None
            return rect.x + int((n - ws) / win * Wd)

        if self.loop_in is not None and self.loop_out is not None:
            x1, x2 = to_x(self.loop_in), to_x(self.loop_out)
            if x1 is not None and x2 is not None and x2 > x1:
                ov = pygame.Surface((x2 - x1, Hd), pygame.SRCALPHA)
                ov.fill((57, 255, 20, 26))
                c.blit(ov, (x1, rect.y))
                pygame.draw.line(c, G, (x1, rect.y), (x1, rect.bottom - 1))
                pygame.draw.line(c, G, (x2, rect.y), (x2, rect.bottom - 1))
        for i, hc in enumerate(self.hotcues):
            if hc is None:
                continue
            x = to_x(hc)
            if x is not None:
                pygame.draw.rect(c, CUE_COLORS[i], (x - 1, rect.y, 2, Hd))
                self.txt.draw(c, str(i + 1), 11, CUE_COLORS[i], (x + 3, rect.y + 1))
        x = to_x(self.cue)
        if x is not None:
            pygame.draw.rect(c, AM, (x - 1, rect.y, 2, Hd))
        pygame.draw.rect(c, RE, (rect.x + played_x - 1, rect.y, 2, Hd))

    def modal(self, title, w, h):
        c = self.canvas
        dim = pygame.Surface((W, H), pygame.SRCALPHA)
        dim.fill((0, 0, 0, 235))
        c.blit(dim, (0, 0))
        r = pygame.Rect(0, 0, w, h)
        r.center = (W // 2, H // 2)
        self.box(r, G, BG, 2)
        pygame.draw.rect(c, G, (r.x, r.y, r.w, 20))
        self.txt.draw(c, title, 19, BLACK, (r.x + 10, r.y + 10), spacing=4, anchor="midleft")
        return r

    def draw_overlay(self):
        c, T = self.canvas, self.txt
        if self.overlay == "about":
            r = self.modal("ABOUT MKPLAY", 320, 250)
            T.draw(c, "MKPLAY", 40, G, (r.x + 18, r.y + 28), spacing=5)
            T.draw(c, "DJ PLAYER SOFTWARE", 16, GD, (r.x + 18, r.y + 66), spacing=3)
            pygame.draw.line(c, GD, (r.x + 18, r.y + 88), (r.right - 18, r.y + 88))
            rows = [("VERSION", VERSION), ("CREATED BY", "MONOKROMO"), ("PRODUCT", "MKPLAY"),
                    ("PLATFORM", "TRIMUI BRICK / KNULLI"), ("YEAR", "2025")]
            for i, (a, b) in enumerate(rows):
                T.draw(c, a, 15, GD, (r.x + 18, r.y + 94 + i * 16))
                T.draw(c, b, 15, G, (r.x + 120, r.y + 94 + i * 16))
            pygame.draw.line(c, GD, (r.x + 18, r.y + 180), (r.right - 18, r.y + 180))
            for i, ln in enumerate(["© 2025 MONOKROMO. ALL RIGHTS RESERVED.",
                                    "UNAUTHORIZED REPRODUCTION PROHIBITED.",
                                    "MKPLAY IS A TRADEMARK OF MONOKROMO."]):
                T.draw(c, ln, 12, GD, (r.x + 18, r.y + 186 + i * 14))
        elif self.overlay == "menu":
            items = self.menu_items()
            r = self.modal("MENU", 300, 30 + len(items) * 20 + 16)
            for i, (name, val) in enumerate(items):
                y = r.y + 28 + i * 20
                sel = i == self.menu_idx
                if sel:
                    pygame.draw.rect(c, GK, (r.x + 6, y - 1, r.w - 12, 19))
                    T.draw(c, "▶", 16, G, (r.x + 12, y + 8), anchor="midleft")
                T.draw(c, name, 17, G if sel else GD, (r.x + 28, y + 8), spacing=2, anchor="midleft")
                if val:
                    T.draw(c, val, 17, CY if sel else GD, (r.right - 14, y + 8), spacing=2, anchor="midright")
            T.draw(c, "A SELECT · ←→ CHANGE · B CLOSE", 11, GD, (r.centerx, r.bottom - 8), spacing=1, anchor="center")
        elif self.overlay == "browser":
            r = self.modal("LOAD", 470, 330)
            path = self.br_dir if len(self.br_dir) < 60 else "…" + self.br_dir[-58:]
            T.draw(c, path.upper(), 13, GD, (r.x + 10, r.y + 26))
            rows = 13
            top = max(0, min(self.br_idx - rows // 2, len(self.br_entries) - rows))
            if not self.br_entries:
                T.draw(c, "NO AUDIO FILES HERE", 17, GD, (r.x + 14, r.y + 50))
            for k, (name, is_dir) in enumerate(self.br_entries[top: top + rows]):
                i = top + k
                y = r.y + 44 + k * 20
                sel = i == self.br_idx
                if sel:
                    pygame.draw.rect(c, GK, (r.x + 6, y - 1, r.w - 12, 19))
                label = ("[" + name + "]") if is_dir else os.path.splitext(name)[0]
                label = label.upper()
                if len(label) > 50:
                    label = label[:49] + "…"
                T.draw(c, label, 17, (G if sel else GD) if not is_dir else (CY if sel else (0, 140, 140)),
                       (r.x + 14, y + 8), spacing=1, anchor="midleft")
            T.draw(c, "A OPEN/LOAD · B BACK · ←→ PAGE · SELECT CLOSE", 11, GD,
                   (r.centerx, r.bottom - 8), spacing=1, anchor="center")
        elif self.overlay == "wizard":
            r = self.modal("MAP CONTROLS", 360, 170)
            done = self.wiz_idx
            T.draw(c, "PRESS", 17, GD, (r.centerx, r.y + 40), spacing=3, anchor="center")
            name = BUTTONS[min(done, len(BUTTONS) - 1)]
            T.draw(c, name, 48, G, (r.centerx, r.y + 80), spacing=5, anchor="center")
            T.draw(c, f"{done + 1} / {len(BUTTONS)}", 15, AM, (r.centerx, r.y + 118), spacing=2, anchor="center")
            T.draw(c, "D-PAD, A B X Y, L1 R1, L2 R2, SELECT, START", 11, GD,
                   (r.centerx, r.y + 140), spacing=1, anchor="center")
            T.draw(c, "ESC ON KEYBOARD: SKIP", 11, (60, 60, 60), (r.centerx, r.y + 154), spacing=1, anchor="center")

    # ── main loop ──
    def run(self):
        while self.running:
            for ev in pygame.event.get():
                if ev.type == pygame.QUIT:
                    self.running = False
                elif ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE and self.overlay != "wizard":
                    if self.overlay:
                        self.overlay = None
                    else:
                        self.running = False
                elif ev.type == pygame.JOYDEVICEADDED:
                    names = self.ctl.open_joysticks()
                    print("[input] joysticks:", names)
                    if not self.ctl.has_mapping() and self.overlay != "wizard":
                        self.open_wizard()
                if self.overlay == "wizard":
                    self.wizard_event(ev)
                    continue
                # desktop shortcut: number keys = hotcues like 1.5
                if ev.type == pygame.KEYDOWN and pygame.K_1 <= ev.key <= pygame.K_8 and not self.overlay:
                    self.hotcue(ev.key - pygame.K_1, clear=bool(ev.mod & pygame.KMOD_SHIFT))
                    continue
                for name, down in self.ctl.translate(ev):
                    self.on_button(name, down)
            self.update()
            self.draw()
            self.clock.tick(30)
        self.audio.close()
        pygame.quit()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("file", nargs="?")
    ap.add_argument("--fullscreen", action="store_true")
    ap.add_argument("--music")
    App(ap.parse_args()).run()


if __name__ == "__main__":
    main()
