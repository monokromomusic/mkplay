"""MKPLAY audio engine.

One deck. The track is kept in RAM as int16 stereo at 44.1 kHz.
The SDL audio thread calls Deck.render() and gets float32 stereo back.

Timeline vs. read position
--------------------------
`pos` is the timeline (where the track "is", in samples). It moves at
`direction * tempo * bend` samples per output sample.

Key Lock OFF (vinyl): we read the track exactly at the timeline, so tempo
and pitch move together (tempo == pitch).

Key Lock ON: tempo and pitch are separate. WSOLA (waveform-similarity
overlap-add): Hann grains read the track at speed `pitch`, anchored on the
timeline every half grain; each grain's start is nudged (+/- ~11 ms) to the
offset that best matches the previous grain, so there is no phase warble.
Cheap enough for a Cortex-A53 in numpy.
"""
import os
import threading
import time
import numpy as np

SR = 44100
GRAIN = 2048          # ~46 ms grains for the key-lock shifter
SEARCH = 512          # WSOLA search range (samples, each side)
DEC = 4               # decimation for the similarity search
_INV = 1.0 / 32768.0


class Deck:
    def __init__(self):
        self.lock = threading.Lock()
        self.data = None          # np.int16 (N, 2)
        self.n = 0
        self.pos = 0.0            # timeline, samples
        self.playing = False
        self.direction = 1        # 1 forward, -1 reverse
        self.tempo = 1.0
        self.pitch = 1.0
        self.keylock = False
        self.bend = 1.0
        self.loop = None          # (in_samples, out_samples) or None
        self.ended = False        # set by audio thread at end of track
        self.gain = 1.0
        self._gen = 0             # bumps on every seek so render won't overwrite it
        self._ws_key = None       # WSOLA state is valid for this (gen, data)
        self._ws_ready = np.zeros((0, 2), np.float32)
        self._ws_tail = np.zeros((GRAIN // 2, 2), np.float32)
        self._ws_prev = None
        self._ws_nom = 0.0
        self._win = (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(GRAIN) / GRAIN)).astype(np.float32)[:, None]

    # ── control (UI thread) ────────────────────────────────────
    def load(self, data):
        with self.lock:
            self.data = data
            self.n = 0 if data is None else len(data)
            self.pos = 0.0
            self.playing = False
            self.loop = None
            self.ended = False
            self._gen += 1

    def seek(self, samples):
        with self.lock:
            self.pos = float(max(0.0, min(samples, max(0, self.n - 1))))
            self._gen += 1

    def position(self):
        return self.pos

    def rewind(self, frames):
        """Regresa la posición lo que avanzaron `frames` cuadros de salida (cola descartada)."""
        with self.lock:
            if self.data is None:
                return
            t = self.direction * self.tempo * self.bend
            self.pos = float(min(max(self.pos - frames * t, 0.0), self.n - 1))
            self._gen += 1

    # ── audio thread ───────────────────────────────────────────
    @staticmethod
    def _read(data, n, r):
        """Linear-interpolated read of the track at float positions r."""
        valid = (r >= 0) & (r < n - 1)
        rc = np.clip(r, 0, n - 2)
        i0 = rc.astype(np.int64)
        f = (rc - i0).astype(np.float32)[:, None]
        a = data[i0].astype(np.float32)
        b = data[i0 + 1].astype(np.float32)
        out = (a + (b - a) * f) * _INV
        out[~valid] = 0.0
        return out

    @staticmethod
    def _wrap(r, loop):
        if loop is None:
            return r
        lo, hi = loop
        length = hi - lo
        r = np.where(r >= hi, lo + np.mod(r - lo, length), r)
        return np.where(r < lo, hi - np.mod(lo - r, length), r)

    def _advance(self, x, t, loop, n):
        """Move a timeline value; returns (new_x, ended)."""
        if loop is not None:
            lo, hi = loop
            length = hi - lo
            if x >= hi:
                x = lo + (x - lo) % length
            elif x < lo and t < 0:
                x = hi - (lo - x) % length
            return x, False
        if (t > 0 and x >= n - 1) or (t < 0 and x <= 0):
            return x, True
        return x, False

    def _wsola(self, data, n, frames, t, p, loop):
        """Key-lock output: tempo t, pitch p (both signed)."""
        hs = GRAIN // 2
        ended = False
        idx = np.arange(GRAIN, dtype=np.float64)
        jj = np.arange(hs // DEC, dtype=np.float64) * DEC
        mm = np.arange((2 * SEARCH + hs) // DEC, dtype=np.float64) * DEC
        while len(self._ws_ready) < frames:
            nom = self._ws_nom
            if self._ws_prev is None:
                a = nom
            else:
                target = self._ws_prev + p * hs
                ref = self._read(data, n, self._wrap(target + p * jj, loop)).mean(1)
                reg = self._read(data, n, self._wrap(nom + p * (mm - SEARCH), loop)).mean(1)
                corr = np.correlate(reg, ref, "valid")
                e = np.convolve(reg * reg, np.ones(len(ref)), "valid") + 1e-9
                k = int(np.argmax(corr / np.sqrt(e)))
                a = nom + p * (k * DEC - SEARCH)
            grain = self._read(data, n, self._wrap(a + p * idx, loop)) * self._win
            chunk = self._ws_tail + grain[:hs]
            self._ws_tail = grain[hs:].copy()
            self._ws_ready = np.concatenate([self._ws_ready, chunk])
            self._ws_prev = a
            self._ws_nom, end = self._advance(nom + t * hs, t, loop, n)
            if end:
                ended = True
                break
        out = self._ws_ready[:frames]
        if len(out) < frames:
            out = np.concatenate([out, np.zeros((frames - len(out), 2), np.float32)])
        self._ws_ready = self._ws_ready[frames:]
        return out, self._ws_nom, ended

    def render(self, frames):
        with self.lock:
            if not self.playing or self.data is None or self.n < 2:
                self._ws_key = None
                return np.zeros((frames, 2), np.float32)
            gen = self._gen
            pos = self.pos
            t = self.direction * self.tempo * self.bend
            p = self.direction * self.pitch * self.bend
            keylock = self.keylock
            loop = self.loop
            gain = self.gain
            data, n = self.data, self.n
        if loop is not None and loop[1] - loop[0] <= GRAIN:
            loop = None if loop[1] - loop[0] <= 32 else loop

        if keylock and abs(p - t) > 1e-6:
            key = (gen, id(data), t > 0)
            if self._ws_key != key:      # seek / load / mode change -> restart
                self._ws_key = key
                self._ws_ready = np.zeros((0, 2), np.float32)
                self._ws_tail = np.zeros((GRAIN // 2, 2), np.float32)
                self._ws_prev = None
                self._ws_nom = pos
            out, new_pos, ended = self._wsola(data, n, frames, t, p, loop)
        else:
            self._ws_key = None
            i = np.arange(frames, dtype=np.float64)
            out = self._read(data, n, self._wrap(pos + t * i, loop))
            new_pos, ended = self._advance(pos + t * frames, t, loop, n)

        if gain != 1.0:
            out = out * gain

        with self.lock:
            if self._gen == gen and self.data is data:   # no seek/load meanwhile
                if ended:
                    self.playing = False
                    self.ended = True
                    self.pos = float(n - 1) if t > 0 else 0.0
                else:
                    self.pos = float(new_pos)
        return out.astype(np.float32, copy=False)


def _sdl_lib():
    """The libSDL2 that pygame already loaded (so we share its state)."""
    import ctypes
    path = None
    try:
        with open("/proc/self/maps") as f:
            for line in f:
                name = os.path.basename(line.split()[-1])
                if name.startswith(("libSDL2-", "libSDL2.")):
                    path = line.split()[-1]
                    break
    except OSError:
        pass
    lib = ctypes.CDLL(path or "libSDL2-2.0.so.0")
    lib.SDL_GetError.restype = ctypes.c_char_p
    lib.SDL_GetCurrentAudioDriver.restype = ctypes.c_char_p
    return lib


def _sdl_init_audio(lib, driver):
    """(Re)start SDL's audio subsystem with a given driver, without opening
    pygame.mixer (which would grab the sound card)."""
    lib.SDL_QuitSubSystem(0x00000010)                 # SDL_INIT_AUDIO
    if driver:
        os.environ["SDL_AUDIODRIVER"] = driver
    else:
        os.environ.pop("SDL_AUDIODRIVER", None)
    if lib.SDL_InitSubSystem(0x00000010) != 0:
        raise RuntimeError((lib.SDL_GetError() or b"?").decode())
    cur = lib.SDL_GetCurrentAudioDriver()
    return cur.decode() if cur else "?"


class AudioOut:
    """SDL2 callback output (pygame._sdl2.audio). Falls back to a
    pygame.mixer queue if the SDL2 audio API is not available."""

    def __init__(self, deck, chunk=1024, ahead=4):
        self.deck = deck
        self.chunk = chunk
        self.ahead = ahead
        self.queued = 0
        self.dev = None
        self.mode = None
        self._run = False
        self.driver = None
        explicit = os.environ.get("SDL_AUDIODRIVER")
        tries = [explicit] if explicit else [None, "pipewire", "pulseaudio", "alsa"]
        try:
            from pygame._sdl2 import audio as sdla
            lib = _sdl_lib()
        except Exception as e:  # noqa: BLE001
            print("[audio] SDL2 audio API unavailable:", e, flush=True)
            self._start_mixer()
            return

        def cb(_dev, mem):
            frames = len(mem) // 8
            mem[:] = self.deck.render(frames).astype(np.float32).tobytes()

        # Primero: el dispositivo POR DEFECTO de SDL (en Knulli, ALSA "default" pasa por
        # PipeWire, que mezcla todo). pygame no deja abrirlo sin nombre, así que se abre
        # con SDL directo. Abrir la tarjeta por su nombre da "Device or resource busy".
        try:
            got = _sdl_init_audio(lib, explicit)
            if self._open_default(lib):
                self.mode, self.driver = "sdl2-default", got
                print(f"[audio] driver: {got}  device: default", flush=True)
                return
        except Exception as e:  # noqa: BLE001
            print(f"[audio] default device failed: {e}", flush=True)

        for drv in tries:
            try:
                got = _sdl_init_audio(lib, drv)
                names = sdla.get_audio_device_names(False)
            except Exception as e:  # noqa: BLE001
                print(f"[audio] {drv or 'default'} failed: {e}", flush=True)
                continue
            # Primero el dispositivo por defecto (en Knulli, ALSA "default" pasa por
            # PipeWire, que mezcla todo); abrir la tarjeta directo da "Device or resource busy".
            for name in list(names or []):
                try:
                    self.dev = sdla.AudioDevice(
                        devicename=name, iscapture=False, frequency=SR,
                        audioformat=sdla.AUDIO_F32, numchannels=2, chunksize=chunk,
                        allowed_changes=0, callback=cb)
                    self.dev.pause(0)
                    self.mode, self.driver = "sdl2-callback", got
                    print(f"[audio] driver: {got}  device: {name or 'default'}", flush=True)
                    return
                except Exception as e:  # noqa: BLE001
                    print(f"[audio] {got} / {name or 'default'} failed: {e}", flush=True)
        self._start_mixer()

    def _open_default(self, lib):
        import ctypes

        class Spec(ctypes.Structure):
            _fields_ = [("freq", ctypes.c_int), ("format", ctypes.c_uint16),
                        ("channels", ctypes.c_uint8), ("silence", ctypes.c_uint8),
                        ("samples", ctypes.c_uint16), ("padding", ctypes.c_uint16),
                        ("size", ctypes.c_uint32), ("callback", ctypes.c_void_p),
                        ("userdata", ctypes.c_void_p)]

        # Modo cola: el hilo de audio de SDL (en C) toma el sonido de su propia cola, sin
        # pasar por Python. Un hilo de Python la mantiene llena unos ms adelante; si la
        # pantalla o una carga detienen a Python un momento, la cola cubre el hueco.
        want, have = Spec(), Spec()
        want.freq, want.format, want.channels = SR, 0x8120, 2   # AUDIO_F32LSB, estéreo
        want.samples = self.chunk
        want.callback = None
        lib.SDL_OpenAudioDevice.restype = ctypes.c_uint32
        lib.SDL_OpenAudioDevice.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.POINTER(Spec),
                                            ctypes.POINTER(Spec), ctypes.c_int]
        dev = lib.SDL_OpenAudioDevice(None, 0, ctypes.byref(want), ctypes.byref(have), 0)
        if not dev:
            print("[audio] default device:", (lib.SDL_GetError() or b"?").decode(), flush=True)
            return False
        self._sdl_dev, self._lib = dev, lib
        lib.SDL_QueueAudio.argtypes = [ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32]
        lib.SDL_QueueAudio.restype = ctypes.c_int
        lib.SDL_GetQueuedAudioSize.argtypes = [ctypes.c_uint32]
        lib.SDL_GetQueuedAudioSize.restype = ctypes.c_uint32
        lib.SDL_ClearQueuedAudio.argtypes = [ctypes.c_uint32]
        self.queue_mode = True
        self.underruns = 0
        self._run = True
        threading.Thread(target=self._pump, daemon=True).start()
        lib.SDL_PauseAudioDevice(ctypes.c_uint32(dev), 0)
        return True

    def _pump(self):
        """Mantiene la cola de SDL con ~AHEAD bloques. Un seek/pausa vacía la cola al instante."""
        lib, dev, d = self._lib, self._sdl_dev, self.deck
        blk = self.chunk
        target = blk * self.ahead
        gen, playing = d._gen, d.playing
        state = (d.loop, d.keylock, d.direction)
        last_log = time.time()
        while self._run and self._sdl_dev:
            if d._gen != gen or d.playing != playing:
                gen, playing = d._gen, d.playing
                lib.SDL_ClearQueuedAudio(dev)
                self.queued = 0
            elif (d.loop, d.keylock, d.direction) != state:
                # loop, key lock o reversa: lo que ya estaba en la cola se descarta y el deck
                # regresa a lo que se está oyendo, para que el cambio suene al instante
                q = lib.SDL_GetQueuedAudioSize(dev) // 8
                lib.SDL_ClearQueuedAudio(dev)
                self.queued = 0
                d.rewind(q)
                gen = d._gen
            state = (d.loop, d.keylock, d.direction)
            q = lib.SDL_GetQueuedAudioSize(dev) // 8
            if q == 0 and playing and self.queued > 0:
                self.underruns += 1           # la cola se vació mientras sonaba: hueco real
            self.queued = q
            if q < target:
                buf = d.render(blk)
                if d._gen != gen:            # hubo seek mientras se generaba: se tira
                    continue
                b = np.ascontiguousarray(buf, np.float32)
                lib.SDL_QueueAudio(dev, b.ctypes.data, b.nbytes)
            else:
                time.sleep(blk / SR / 4)
            if time.time() - last_log > 30:
                last_log = time.time()
                if self.underruns:
                    print(f"[audio] huecos en los últimos 30 s: {self.underruns}", flush=True)
                    self.underruns = 0

    def delay_frames(self):
        """Cuadros que ya salieron del deck pero todavía no se oyen."""
        if getattr(self, "queue_mode", False):
            return getattr(self, "queued", 0) + self.chunk
        return self.chunk

    def _start_mixer(self):
        import pygame
        try:
            pygame.mixer.init(SR, -16, 2, self.chunk)
            pygame.mixer.set_num_channels(2)
        except Exception as e:  # noqa: BLE001
            print("[audio] mixer failed too, NO SOUND:", e, flush=True)
            self.mode = "none"
            return
        self.mode = "mixer-queue"
        self._run = True
        threading.Thread(target=self._feed, daemon=True).start()

    def _feed(self):
        import time
        import pygame
        ch = pygame.mixer.Channel(0)
        while self._run:
            if ch.get_queue() is None:
                buf = self.deck.render(self.chunk)
                pcm = (np.clip(buf, -1, 1) * 32767).astype(np.int16)
                snd = pygame.mixer.Sound(buffer=pcm.tobytes())
                if ch.get_busy():
                    ch.queue(snd)
                else:
                    ch.play(snd)
            time.sleep(0.002)

    def close(self):
        self._run = False
        if getattr(self, "_sdl_dev", None):
            try:
                import ctypes
                self._lib.SDL_PauseAudioDevice(ctypes.c_uint32(self._sdl_dev), 1)
                self._lib.SDL_CloseAudioDevice(ctypes.c_uint32(self._sdl_dev))
            except Exception:  # noqa: BLE001
                pass
            self._sdl_dev = None
        if self.dev is not None:
            try:
                self.dev.pause(1)
                self.dev.close()
            except Exception:  # noqa: BLE001
                pass
