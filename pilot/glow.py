import ctypes
import math
import time

from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QCursor, QPainter, QRadialGradient
from PySide6.QtWidgets import QWidget

SIZE = 130
FOLLOW = 0.5
FADE = 0.09
EXCLUDE_FROM_CAPTURE = 0x11


class Glow(QWidget):
    def __init__(self, working):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus | Qt.WindowTransparentForInput | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.resize(SIZE, SIZE)
        self.working = working
        self.light = 0.0
        self.spot = QPointF()
        QTimer(self, timeout=self.tick, interval=16, timerType=Qt.PreciseTimer).start()

    def showEvent(self, event):
        ctypes.windll.user32.SetWindowDisplayAffinity(int(self.winId()), EXCLUDE_FROM_CAPTURE)

    def tick(self):
        goal = 1.0 if self.working() else 0.0
        if not goal and not self.isVisible():
            return
        mouse = QPointF(QCursor.pos())
        if not self.isVisible():
            self.spot = mouse
            self.show()
        self.light += max(-FADE, min(FADE, goal - self.light))
        self.spot += (mouse - self.spot) * FOLLOW
        self.move((self.spot - QPointF(SIZE / 2, SIZE / 2)).toPoint())
        self.update()
        if not goal and self.light < 0.01:
            self.hide()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        breath = 0.88 + 0.12 * math.sin(time.monotonic() * 3)
        shade = QRadialGradient(QPointF(SIZE / 2, SIZE / 2), SIZE / 2 * breath)
        for at, color, alpha in ((0, (170, 225, 255), 150), (0.22, (120, 180, 255), 105), (0.5, (150, 130, 255), 50), (0.78, (205, 140, 255), 14), (1, (205, 140, 255), 0)):
            shade.setColorAt(at, QColor(*color, int(alpha * self.light)))
        p.setBrush(shade)
        p.drawEllipse(self.rect())
