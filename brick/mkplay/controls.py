"""Virtual buttons for the TrimUI Brick, R36S and similar handhelds (and keyboard on desktop).

The Brick's button numbers under Knulli are not hard-coded: the first time
MKPLAY sees a gamepad without controls.json it runs a short MAP CONTROLS
wizard and saves what you press. Dpad can be buttons, a hat or an axis;
L2/R2 can be buttons or analog axes — all are handled.
Handhelds with two analog sticks (R36S) also map LX LY RX RY (analog) and L3 R3.
"""
import json
import os

import pygame

BUTTONS = ["UP", "DOWN", "LEFT", "RIGHT", "A", "B", "X", "Y",
           "L1", "R1", "L2", "R2", "SELECT", "START"]

KEYMAP = {
    pygame.K_UP: "UP", pygame.K_DOWN: "DOWN", pygame.K_LEFT: "LEFT", pygame.K_RIGHT: "RIGHT",
    pygame.K_SPACE: "A", pygame.K_c: "B", pygame.K_v: "X", pygame.K_t: "Y",
    pygame.K_q: "L1", pygame.K_e: "R1", pygame.K_LEFTBRACKET: "L2", pygame.K_RIGHTBRACKET: "R2",
    pygame.K_TAB: "SELECT", pygame.K_RETURN: "START",
}

STICKS = ["LX", "LY", "RX", "RY"]     # analógicos: LX/RX derecha = +, LY/RY arriba = +
EXTRA = ["L3", "R3"]                   # click de los sticks (opcionales)

# teclado en la compu para simular los sticks
KEY_STICK = {pygame.K_j: ("LX", -1), pygame.K_l: ("LX", 1), pygame.K_i: ("LY", 1), pygame.K_k: ("LY", -1),
             pygame.K_a: ("RX", -1), pygame.K_d: ("RX", 1), pygame.K_w: ("RY", 1), pygame.K_s: ("RY", -1)}
KEYMAP.update({pygame.K_u: "L3", pygame.K_o: "R3"})

# nombres de SDL GameController (los que manda PortMaster en SDL_GAMECONTROLLERCONFIG)
SDL_NAMES = {"a": "A", "b": "B", "x": "X", "y": "Y", "leftshoulder": "L1", "rightshoulder": "R1",
             "lefttrigger": "L2", "righttrigger": "R2", "back": "SELECT", "start": "START",
             "dpup": "UP", "dpdown": "DOWN", "dpleft": "LEFT", "dpright": "RIGHT",
             "leftstick": "L3", "rightstick": "R3", "leftx": "LX", "lefty": "LY", "rightx": "RX", "righty": "RY"}

AXIS_ON = 0.6
AXIS_OFF = 0.3
DEAD = 0.2


class Controls:
    def __init__(self, path):
        self.path = path
        self.map = {}   # name -> ["button", n] | ["hat", n, x, y] | ["axis", n, sign, rest]
        self.held = {b: False for b in BUTTONS + EXTRA}
        self.analog = {a: 0.0 for a in STICKS}
        self.key_axes = {}
        self.joys = []
        self.load()

    # ── persistence ──
    def load(self):
        try:
            with open(self.path) as f:
                self.map = json.load(f)
        except (OSError, ValueError):
            self.map = {}

    def save(self):
        with open(self.path, "w") as f:
            json.dump(self.map, f, indent=1)

    def has_mapping(self):
        return all(b in self.map for b in BUTTONS)

    def has_sticks(self):
        return all(a in self.map for a in STICKS)

    def open_joysticks(self):
        pygame.joystick.init()
        self.joys = [pygame.joystick.Joystick(i) for i in range(pygame.joystick.get_count())]
        for j in self.joys:
            j.init()
        return [j.get_name() for j in self.joys]

    # ── mapeo automático desde SDL GameController ──
    def auto_map(self):
        """Arma el mapeo con la base de controles de SDL (PortMaster la trae para cada consola).
        Las letras A/B/X/Y pueden venir cruzadas: la app lo confirma pidiendo A una vez."""
        try:
            from pygame._sdl2 import controller
            controller.init()
        except Exception:      # noqa: BLE001
            return None
        for i, j in enumerate(self.joys):
            try:
                if not controller.is_controller(i):
                    continue
                c = controller.Controller(i)
                m = c.get_mapping()
            except Exception:  # noqa: BLE001
                continue
            out = {}
            for k, v in m.items():
                name = SDL_NAMES.get(k)
                d = self._parse_sdl(v, j, name) if name and isinstance(v, str) else None
                if d:
                    out[name] = d
            if all(b in out for b in BUTTONS):
                return out
        return None

    @staticmethod
    def _parse_sdl(v, joy, name):
        v = v.strip()
        try:
            if v.startswith("b"):
                return ["button", int(v[1:])]
            if v.startswith("h"):
                h, mask = v[1:].split(".")
                mask = int(mask)
                x = 1 if mask & 2 else -1 if mask & 8 else 0
                y = 1 if mask & 1 else -1 if mask & 4 else 0
                return ["hat", int(h), x, y]
            sign, inv = 1, v.endswith("~")
            v = v.rstrip("~")
            if v[0] in "+-":
                sign, v = (1 if v[0] == "+" else -1), v[1:]
            n = int(v[1:])
            if inv:
                sign = -sign
            if name in STICKS:
                return ["axis", n, -sign if name in ("LY", "RY") else sign, 0.0]
            rest = round(joy.get_axis(n)) if n < joy.get_numaxes() else 0.0
            return ["axis", n, sign, float(rest) if name in ("L2", "R2") else 0.0]
        except (ValueError, IndexError):
            return None

    # ── raw event -> descriptor (used by wizard) ──
    @staticmethod
    def describe(ev, rests=None):
        if ev.type == pygame.JOYBUTTONDOWN:
            return ["button", ev.button]
        if ev.type == pygame.JOYHATMOTION and ev.value != (0, 0):
            return ["hat", ev.hat, ev.value[0], ev.value[1]]
        if ev.type == pygame.JOYAXISMOTION:
            rest = (rests or {}).get(ev.axis, 0.0)
            dv = ev.value - rest
            if abs(dv) > AXIS_ON:
                return ["axis", ev.axis, 1 if dv > 0 else -1, rest]
        return None

    # ── event -> list of (name, pressed) ──
    def translate(self, ev):
        out = []
        if ev.type in (pygame.KEYDOWN, pygame.KEYUP) and self.joys and self.map:
            return []      # en la consola el teclado virtual (gptokeyb) duplicaría los botones
        if ev.type in (pygame.KEYDOWN, pygame.KEYUP) and ev.key in KEY_STICK:
            a, sg = KEY_STICK[ev.key]
            if ev.type == pygame.KEYDOWN:
                self.key_axes[ev.key] = (a, sg)
            else:
                self.key_axes.pop(ev.key, None)
            for ax in STICKS:
                self.analog[ax] = float(sum(g for k, (b, g) in self.key_axes.items() if b == ax))
            return []
        if ev.type in (pygame.KEYDOWN, pygame.KEYUP):
            name = KEYMAP.get(ev.key)
            if name:
                out.append((name, ev.type == pygame.KEYDOWN))
        elif ev.type in (pygame.JOYBUTTONDOWN, pygame.JOYBUTTONUP):
            down = ev.type == pygame.JOYBUTTONDOWN
            for name, d in self.map.items():
                if d[0] == "button" and d[1] == ev.button:
                    out.append((name, down))
        elif ev.type == pygame.JOYHATMOTION:
            for name, d in self.map.items():
                if d[0] == "hat" and d[1] == ev.hat:
                    x, y = d[2], d[3]
                    on = (x != 0 and ev.value[0] == x) or (y != 0 and ev.value[1] == y)
                    out.append((name, on))
        elif ev.type == pygame.JOYAXISMOTION:
            for name, d in self.map.items():
                if name in STICKS and d[0] == "axis" and d[1] == ev.axis:
                    v = (ev.value - (d[3] if len(d) > 3 else 0.0)) * d[2]
                    m = abs(v)
                    self.analog[name] = 0.0 if m < DEAD else max(-1.0, min(1.0, (m - DEAD) / (1 - DEAD))) * (1 if v > 0 else -1)
                    continue
                if d[0] == "axis" and d[1] == ev.axis:
                    rest = d[3] if len(d) > 3 else 0.0
                    v = (ev.value - rest) * d[2]
                    if v > AXIS_ON:
                        out.append((name, True))
                    elif v < AXIS_OFF:
                        out.append((name, False))
        # only report changes
        res = []
        for name, on in out:
            if self.held.get(name) != on:
                self.held[name] = on
                res.append((name, on))
        return res

    def set_held(self, name, on):
        self.held[name] = on


def default_path():
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "controls.json")
