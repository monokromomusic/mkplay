#!/usr/bin/env python3
"""MKPLAY audio test. Run over SSH:
    python3 /userdata/roms/ports/mkplay/audio_test.py
Shows who holds the sound card and tries each SDL audio driver with a
short beep. Result is also saved to audio_test.txt.
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
lines = []


def out(s=""):
    print(s, flush=True)
    lines.append(s)


def holders():
    found = []
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            for fd in os.listdir(f"/proc/{pid}/fd"):
                t = os.readlink(f"/proc/{pid}/fd/{fd}")
                if t.startswith("/dev/snd/pcm"):
                    with open(f"/proc/{pid}/cmdline", "rb") as f:
                        cmd = f.read().replace(b"\0", b" ").decode(errors="ignore").strip()
                    found.append(f"  pid {pid}: {t}  <- {cmd[:120]}")
        except OSError:
            continue
    return found


CHILD = r'''
import os, sys, time, math
os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"
sys.path.insert(0, sys.argv[1])
import pygame
pygame.display.init()
import engine
lib = engine._sdl_lib()
from pygame._sdl2 import audio as sdla
got = engine._sdl_init_audio(lib, sys.argv[2] if sys.argv[2] != "-" else None)
names = sdla.get_audio_device_names(False)
if not names:
    raise SystemExit("FAIL no output devices (driver %s)" % got)
ph = [0.0]
def cb(dev, mem):
    n = len(mem) // 8
    import array
    a = array.array("f")
    for i in range(n):
        v = 0.2 * math.sin(ph[0]); ph[0] += 2 * math.pi * 440 / 44100
        a.append(v); a.append(v)
    mem[:] = a.tobytes()
res = []
for name in names:
    try:
        d = sdla.AudioDevice(devicename=name, iscapture=False, frequency=44100,
                             audioformat=sdla.AUDIO_F32, numchannels=2, chunksize=1024,
                             allowed_changes=0, callback=cb)
        d.pause(0); time.sleep(0.8); d.pause(1); d.close()
        res.append("OK[%s]" % name)
    except Exception as e:
        res.append("FAIL[%s: %s]" % (name, e))
print(("OK " if any(r.startswith("OK") for r in res) else "FAIL ") + "driver=%s " % got + " ".join(res))
'''

out("=== MKPLAY AUDIO TEST ===")
out("--- processes using the sound card ---")
h = holders()
out("\n".join(h) if h else "  (none)")
out("--- audio daemons ---")
ps = subprocess.run(["ps"], capture_output=True, text=True).stdout
for ln in ps.splitlines():
    if any(k in ln for k in ("pipewire", "pulse", "wireplumber", "emulationstation", "mkplay")):
        out("  " + ln.strip())
out("--- env ---")
for k in ("XDG_RUNTIME_DIR", "PULSE_SERVER", "PIPEWIRE_RUNTIME_DIR", "SDL_AUDIODRIVER"):
    out(f"  {k}={os.environ.get(k)}")
out("--- SDL drivers (you should hear a beep on the OK one) ---")
for drv in ("-", "pipewire", "pulseaudio", "alsa"):
    try:
        r = subprocess.run([sys.executable, "-c", CHILD, HERE, drv],
                           capture_output=True, text=True, timeout=15)
        res = (r.stdout.strip().splitlines() or [""])[-1]
        if not res:
            err = (r.stderr.strip().splitlines() or ["?"])[-1]
            res = err if err.startswith("FAIL") else "FAIL " + err
    except subprocess.TimeoutExpired:
        res = "FAIL timeout"
    out(f"  {('default' if drv == '-' else drv):11s} {res}")
out("=== END ===")
with open(os.path.join(HERE, "audio_test.txt"), "w") as f:
    f.write("\n".join(lines) + "\n")
