import ctypes
import math
import time

import pyautogui

FRAME = 1 / 120
HOLD = 0.04
MOVE = 0x0001 | 0x4000 | 0x8000
user32 = ctypes.windll.user32


def move(x: int, y: int):
    left, top, wide, tall = (user32.GetSystemMetrics(i) for i in (76, 77, 78, 79))
    user32.mouse_event(MOVE, round((x - left) * 65535 / (wide - 1)), round((y - top) * 65535 / (tall - 1)), 0, 0)


def press(x: int, y: int, button: str = "left", clicks: int = 1):
    user32.SetCursorPos(x, y)
    for _ in range(clicks):
        pyautogui.mouseDown(button=button)
        time.sleep(HOLD)
        pyautogui.mouseUp(button=button)


def path(start: tuple[int, int], end: tuple[int, int], t: float) -> tuple[int, int]:
    t = t * t * t * (10 - 15 * t + 6 * t * t)
    dx, dy = end[0] - start[0], end[1] - start[1]
    far = math.hypot(dx, dy) or 1
    bend = min(far * 0.12, 70) * math.sin(math.pi * t) * (1 if dx >= 0 else -1)
    return round(start[0] + dx * t + dy / far * bend), round(start[1] + dy * t - dx / far * bend)


def glide(x: int, y: int, slow: float = 1, move=user32.SetCursorPos):
    start = tuple(pyautogui.position())
    far = math.dist(start, (x, y))
    if far > 4:
        length = min(0.16 + far / 5000, 0.45) * slow
        began = time.perf_counter()
        while (t := (time.perf_counter() - began) / length) < 1:
            move(*path(start, (x, y), t))
            time.sleep(FRAME)
    move(x, y)
