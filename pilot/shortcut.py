import ctypes
import re
import threading

from pynput import keyboard

MODS = {"Ctrl": (17, 162, 163), "Alt": (18, 164, 165), "Shift": (16, 160, 161), "Win": (91, 92)}
KEYS = {0x20: "Space", 0x0D: "Enter", 0x09: "Tab", 0x08: "Backspace", 0x13: "Pause", 0x91: "ScrollLock", 0x2D: "Insert", 0x2E: "Delete",
        0x24: "Home", 0x23: "End", 0x21: "PageUp", 0x22: "PageDown", 0x25: "Left", 0x26: "Up", 0x27: "Right", 0x28: "Down",
        0xC0: "`", 0xBD: "-", 0xBB: "=", 0xDB: "[", 0xDD: "]", 0xDC: "\\", 0xBA: ";", 0xDE: "'", 0xBC: ",", 0xBE: ".", 0xBF: "/"}
KEYS |= {vk: chr(vk) for vk in (*range(0x30, 0x3A), *range(0x41, 0x5B))} | {0x6F + n: f"F{n}" for n in range(1, 25)}
PAD = {0x60 + n: f"Num {n}" for n in range(10)} | {0x6A: "Num *", 0x6B: "Num +", 0x6D: "Num -", 0x6E: "Num .", 0x6F: "Num /"}
ALONE = {f"F{n}" for n in range(1, 25)} | {"Pause", "ScrollLock", "Insert"}
TAKEN = {f"Ctrl+{k}" for k in "ACFNPSTVWXYZ"} | {"Alt+Tab", "Alt+F4", "Ctrl+Enter", "Ctrl+Backspace", "Ctrl+Left", "Ctrl+Right", "Win+L"}
ESC = 0x1B


def code(key) -> int | None:
    return getattr(getattr(key, "value", key), "vk", None)


def modifier(vk: int) -> str | None:
    return next((name for name, codes in MODS.items() if vk in codes), None)


def title(held: set[str], vk: int) -> str:
    return "+".join([m for m in MODS if m in held] + [KEYS.get(vk, f"Key {vk}")])


def shown(name: str) -> str:
    return re.sub(r"Key (\d+)", lambda m: PAD.get(int(m[1]), m[0]), name)


def problem(name: str) -> str | None:
    *held, key = name.split("+")
    if name in TAKEN:
        return f"{name} is used by other apps. Try another."
    if key not in ALONE and not key.startswith("Key ") and not {"Ctrl", "Alt", "Win"} & set(held):
        return "Add Ctrl or Alt, so it doesn't start while you type."
    return None


class Shortcut:
    def __init__(self, name: str, pressed):
        self.name = name
        self.pressed = pressed
        self.down = None
        self.listener = keyboard.Listener(on_press=self.press, on_release=self.release)
        self.listener.start()

    def press(self, key, injected=False):
        vk = code(key)
        if injected or vk is None or vk == self.down or modifier(vk):
            return
        self.down = vk
        if title(self.held(), vk) == self.name:
            self.pressed()

    def release(self, key, injected=False):
        if code(key) == self.down:
            self.down = None

    def held(self) -> set[str]:
        return {name for name, codes in MODS.items() if any(ctypes.windll.user32.GetAsyncKeyState(c) & 0x8000 for c in codes)}

    def stop(self):
        self.listener.stop()


class Recorder:
    def __init__(self, done, seconds: float = 10):
        self.done = done
        self.down = set()
        self.name = None
        self.lock = threading.Lock()
        self.listener = keyboard.Listener(on_press=self.press, on_release=self.release, suppress=True)
        self.timer = threading.Timer(seconds, self.finish)
        self.timer.daemon = True
        self.listener.start()
        self.timer.start()

    def press(self, key, injected=False):
        vk = code(key)
        if injected or vk is None:
            return
        self.down.add(vk)
        if vk == ESC:
            self.finish()
        elif not self.name and not modifier(vk):
            self.name = title({modifier(d) for d in self.down}, vk)

    def release(self, key, injected=False):
        self.down.discard(code(key))
        if self.name and not self.down:
            self.finish()

    def finish(self):
        with self.lock:
            if not self.done:
                return
            done, self.done = self.done, None
        self.timer.cancel()
        self.listener.stop()
        done(self.name)
