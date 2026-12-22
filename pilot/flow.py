import math
import time

import numpy as np
from PySide6.QtCore import QPointF
from PySide6.QtGui import QPainterPath, QPolygonF

OPEN = (9.0, 0.8, 0.95)
CLOSE = (9.5, 0.6, 1.05)
TAIL = 0.42
NECK = 0.5
JELLY = 0.2
WAVE = 1.4


def ease(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


class Flow:
    def __init__(self, wide: float, high: float):
        self.wide, self.high = wide, high
        self.began = -10.0
        self.opening = False
        self.slide = 0.0

    def start(self, opening: bool, slide: float):
        self.opening, self.slide, self.began = opening, slide, time.perf_counter()

    @property
    def active(self) -> bool:
        return time.perf_counter() - self.began < (OPEN if self.opening else CLOSE)[2]

    def at(self, t: float) -> tuple[float, float]:
        speed, damp, length = OPEN if self.opening else CLOSE
        t = min(max(t, 0), length)
        turn = speed * math.sqrt(1 - damp * damp)
        fall = math.exp(-damp * speed * t)
        left = fall * (math.cos(turn * t) + damp * speed / turn * math.sin(turn * t))
        rush = fall * speed / turn * math.sin(turn * t) * math.e / 2
        left *= 1 - ease((t / length - 0.8) / 0.2)
        return (1 - left if self.opening else left), max(0.0, min(1.0, rush))

    def now(self) -> tuple[float, float]:
        return self.at(time.perf_counter() - self.began)

    def left(self, open_: float) -> float:
        return self.slide * open_

    def outline(self, open_: float, rush: float, t: float):
        w, h = self.wide - self.high, self.high
        start = self.left(open_)
        if open_ < 0:
            stretch = 1 + JELLY * open_ * 5
            return lambda inset: self.drop(start + h / 2, h / 2 * stretch, h / 2 / stretch, inset)
        long = h + w * open_
        return lambda inset: self.stream(start, long, rush, t, inset)

    def drop(self, x: float, rx: float, ry: float, inset: float) -> QPainterPath:
        path = QPainterPath()
        path.addEllipse(QPointF(x, self.high / 2), rx - inset, ry - inset)
        return path

    def stream(self, start: float, long: float, rush: float, t: float, inset: float) -> QPainterPath:
        h, big = self.high, self.high / 2 - inset
        gap = min(1.0, max(0.0, long - h) / (2 * h))
        small = big * (1 - TAIL * rush * gap)
        a, b = start + inset + big, start + long - inset - small
        turn = np.linspace(0, np.pi / 2, 24)
        u = np.linspace(0, 1, 48)[1:-1]
        body = big + (small - big) * ease(u)
        bend = np.sin(np.pi * u) ** 2
        body = body - bend * gap * rush * (NECK * small - WAVE * np.sin(u * 14 - t * 26))
        x = np.concatenate([a - big * np.cos(turn), a + (b - a) * u, b + small * np.sin(turn)])
        y = np.concatenate([big * np.sin(turn), body, small * np.cos(turn)])
        points = [QPointF(px, h / 2 - py) for px, py in zip(x, y)] + [QPointF(px, h / 2 + py) for px, py in zip(x[::-1], y[::-1])]
        path = QPainterPath()
        path.addPolygon(QPolygonF(points))
        path.closeSubpath()
        return path
