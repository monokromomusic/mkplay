"""Virtual buttons for the TrimUI Brick (and keyboard on desktop).

The Brick's button numbers under Knulli are not hard-coded: the first time
MKPLAY sees a gamepad without controls.json it runs a short MAP CONTROLS
wizard and saves what you press. Dpad can be buttons, a hat or an axis;
L2/R2 can be buttons or analog axes — all are handled.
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

AXIS_ON = 0.6
AXIS_OFF = 0.3


class Controls:
    def __init__(self, path):
        self.path = path
        self.map = {}   # name -> ["button", n] | ["hat", n, x, y] | ["axis", n, sign, rest]
        self.held = {b: False for b in BUTTONS}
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

    def open_joysticks(self):
        pygame.joystick.init()
        self.joys = [pygame.joystick.Joystick(i) for i in range(pygame.joystick.get_count())]
        for j in self.joys:
            j.init()
        return [j.get_name() for j in self.joys]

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
