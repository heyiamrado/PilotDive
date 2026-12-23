import ctypes
import time

import mss
from PySide6.QtCore import QEasingCurve, QPointF, QPropertyAnimation, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QApplication, QWidget

from . import settings
from .glass import Glass, paint_glass, paint_rim
from .style import face, fit, label, rounded

WIDE, EDGE, GAP, SMALL = 348, 18, 12, 48
DOT, LINE = 18, 30
BLUE, GREEN, RED = QColor(48, 140, 255), QColor(38, 190, 125), QColor(255, 92, 110)
ENDS = {"checked": "Done and checked", "done": "Finished", "failed": "Not finished", "stopped": "Stopped"}
STAY = 8
THROUGH, NOACTIVATE, EXSTYLE = 0x20, 0x08000000, -20


def alone() -> bool:
    return settings.load().get("plans") == "auto"


class PlanCard(QWidget):
    opened = Signal(str, list, bool)
    moved = Signal(list)
    ended = Signal(str)
    agreed = Signal()
    chosen = Signal(str)

    def __init__(self, bar, stage, wait):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setMouseTracking(True)
        self.bar, self.stage, self.wait = bar, stage, wait
        self.glass, self.grabber = Glass(least=0.18, most=0.7, blur=4), mss.mss()
        self.goal, self.steps, self.left = "", [], []
        self.window_id = 0
        self.asking = self.small = False
        self.end, self.over = "", 0.0
        self.spots, self.hover = {}, ""
        self.opened.connect(self.begin)
        self.moved.connect(self.tick)
        self.ended.connect(self.finish)
        self.agreed.connect(self.started)
        self.beat = QTimer(self, timeout=self.pulse, interval=80)
        self.fade = QPropertyAnimation(self, b"windowOpacity", self)
        self.fade.setDuration(180)
        self.fade.setEasingCurve(QEasingCurve.OutCubic)
        self.fade.finished.connect(lambda: self.windowOpacity() or self.hide())

    def approve(self, goal: str, steps: list[str], agreed: bool = False) -> str:
        free = agreed or alone()
        self.opened.emit(goal, steps, not free)
        if free:
            return "yes"
        reply = self.wait()
        self.agreed.emit()
        return reply

    def update_left(self, left: list[int]):
        self.moved.emit(left)

    def close_plan(self, end: str):
        self.ended.emit(end)

    def begin(self, goal: str, steps: list[str], asking: bool):
        self.goal, self.steps, self.asking = goal, steps, asking
        self.left = list(range(1, len(steps) + 1))
        self.small, self.end = False, ""
        self.arrange()
        self.show()
        self.turn(1)
        self.beat.start()

    def started(self):
        self.asking = False
        self.arrange()

    def tick(self, left: list[int]):
        self.left = left
        self.update()

    def finish(self, end: str):
        if end == "declined":
            self.dismiss()
        elif self.isVisible() and not self.end:
            self.end, self.over, self.asking = end, time.monotonic(), False
            self.arrange()

    def turn(self, to: float):
        self.fade.stop()
        self.fade.setStartValue(self.windowOpacity() if self.isVisible() and to == 0 else 0.0 if to else 1.0)
        self.fade.setEndValue(to)
        self.fade.start()

    def dismiss(self):
        self.beat.stop()
        self.turn(0)

    def showEvent(self, event):
        self.window_id = int(self.winId())
        self.stage.mark(self)
        self.style_bits(NOACTIVATE, True)

    def style_bits(self, bit: int, on: bool):
        user32, window = ctypes.windll.user32, self.window_id
        old = user32.GetWindowLongW(window, EXSTYLE)
        user32.SetWindowLongW(window, EXSTYLE, old | bit if on else old & ~bit)

    def let_through(self, on: bool):
        if self.window_id:
            self.style_bits(THROUGH, on)

    def pulse(self):
        if self.end and not self.hover and time.monotonic() - self.over > STAY:
            self.dismiss()
            return
        self.place()
        self.update()

    def rows(self) -> tuple[list, float]:
        out, y = [], EDGE + 24
        if self.goal:
            font = face(self.goal, 11, QFont.DemiBold)
            text, box = fit(self.goal, font, WIDE - 2 * EDGE, 2, False)
            out.append(("goal", text, font, y, box.height()))
            y += box.height() + 10
        for i, step in enumerate(self.steps, 1):
            font = face(step, 10, QFont.Medium)
            text, box = fit(step, font, WIDE - 2 * EDGE - DOT - 12, 2, False)
            tall = max(LINE, box.height() + 10)
            out.append((i, text, font, y, tall))
            y += tall
        return out, y

    def arrange(self):
        tall = SMALL if self.small else round(self.rows()[1] + (94 if self.asking else 10))
        self.setFixedSize(WIDE + 16, tall + 16)
        self.place()
        self.update()

    def area(self) -> QRectF:
        return QRectF(8, 8, self.width() - 16, self.height() - 16)

    def place(self):
        bar = self.bar()
        screen = QApplication.screenAt(bar.center().toPoint()) or QApplication.primaryScreen()
        room, box = screen.availableGeometry(), self.area()
        sides = [bar.right() + GAP, bar.left() - GAP - box.width()]
        fits = [x for x in sides if room.left() + 6 <= x and x + box.width() <= room.right() - 6]
        if fits:
            x, y = fits[0], bar.bottom() - box.height()
        else:
            x = min(max(bar.center().x() - box.width() / 2, room.left() + 6), room.right() - box.width() - 6)
            above = bar.top() - GAP - box.height()
            y = above if above >= room.top() + 6 else bar.bottom() + GAP
        y = min(max(y, room.top() + 6), room.bottom() - box.height() - 6)
        self.move(round(x - 8), round(y - 8))
        self.behind()

    def behind(self):
        ratio, box = self.devicePixelRatioF(), self.area()
        grab = {"left": round((self.x() + box.x()) * ratio), "top": round((self.y() + box.y()) * ratio), "width": round(box.width() * ratio), "height": round(box.height() * ratio)}
        try:
            size, rgb = self.stage.behind(self.grabber, grab)
            self.glass.show(size, rgb, 20, ratio)
        except mss.ScreenShotError:
            return

    def state(self, i: int) -> str:
        if i not in self.left:
            return "checked" if self.end == "checked" else "done"
        if self.asking:
            return "waiting"
        if i == min(self.left):
            return {"": "now", "failed": "failed"}.get(self.end, "waiting")
        return "waiting"

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        box, self.spots = self.area(), {}
        outline = rounded(box, 20)
        paint_glass(p, self.glass, outline)
        paint_rim(p, outline)
        self.paint_head(p, box)
        if self.small:
            return
        p.translate(box.topLeft())
        for kind, text, font, y, tall in self.rows()[0]:
            p.setFont(font)
            if kind == "goal":
                p.setPen(self.glass.color(250))
                p.drawText(QRectF(EDGE, y, WIDE - 2 * EDGE, tall + 2), Qt.TextWordWrap, text)
                continue
            state = self.state(kind)
            self.paint_dot(p, QPointF(EDGE + DOT / 2, y + 5 + QFontMetrics(font).height() / 2), kind, state)
            p.setFont(font)
            p.setPen(self.glass.color(255 if state in ("now", "failed") or self.asking else 215))
            p.drawText(QRectF(EDGE + DOT + 12, y + 5, WIDE - 2 * EDGE - DOT - 10, tall), Qt.TextWordWrap, text)
        p.resetTransform()
        if self.asking:
            self.paint_choice(p, box)

    def spot(self, name: str, r: QRectF) -> bool:
        self.spots[name] = r
        return self.hover == name

    def paint_head(self, p: QPainter, box: QRectF):
        y = box.center().y() - 11 if self.small else box.top() + EDGE - 6
        done = len(self.steps) - len(self.left)
        title = "My plan" if self.asking else ENDS.get(self.end) or f"Step {min(done + 1, len(self.steps))} of {len(self.steps)}"
        p.setFont(label("Poppins", 9.5, QFont.DemiBold))
        p.setPen({"checked": self.tint(GREEN), "failed": self.tint(RED)}.get(self.end, self.glass.color(225)))
        p.drawText(QRectF(box.left() + EDGE, y, 150, 22), Qt.AlignVCenter, title)
        if self.small and self.left and not self.end:
            font = face(self.steps[min(self.left) - 1], 9, QFont.Medium)
            p.setFont(font)
            p.setPen(self.glass.color(215))
            p.drawText(QRectF(box.left() + 96, y, 176, 22), Qt.AlignVCenter, QFontMetrics(font).elidedText(self.steps[min(self.left) - 1], Qt.ElideRight, 176))
        if not self.asking:
            for name, icon, back in (("close", "\ue711", 38), ("fold", "\ue70e" if self.small else "\ue70d", 64)):
                r = QRectF(box.right() - back, y - 1, 24, 24)
                if self.spot(name, r):
                    p.setPen(Qt.NoPen)
                    p.setBrush(self.glass.color(45))
                    p.drawEllipse(r)
                p.setFont(label("Segoe MDL2 Assets", 7.5, QFont.Normal))
                p.setPen(self.glass.color(230))
                p.drawText(r, Qt.AlignCenter, icon)

    def tint(self, color: QColor) -> QColor:
        return color.darker(165) if self.glass.dark else color

    def paint_dot(self, p: QPainter, c: QPointF, number: int, state: str):
        r = QRectF(c.x() - DOT / 2, c.y() - DOT / 2, DOT, DOT)
        fill = {"done": BLUE, "checked": GREEN, "failed": RED}.get(state)
        p.setPen(Qt.NoPen if fill else QPen(self.glass.color(120), 1.2))
        p.setBrush(fill or self.glass.color(24))
        p.drawEllipse(r)
        if fill:
            p.setPen(QPen(QColor("white"), 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            if state == "failed":
                p.drawLine(c + QPointF(0, -4), c + QPointF(0, 0.8))
                p.drawPoint(c + QPointF(0, 4))
            else:
                p.drawPolyline([c + QPointF(-3.8, 0.2), c + QPointF(-1, 3), c + QPointF(4, -3)])
            return
        p.setFont(label("Poppins", 8, QFont.DemiBold))
        p.setPen(self.glass.color(240))
        p.drawText(r, Qt.AlignCenter, str(number))
        if state == "now":
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(BLUE, 2.2, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(r.adjusted(-1.5, -1.5, 1.5, 1.5), int(-time.perf_counter() * 300 * 16) % (360 * 16), 110 * 16)

    def paint_choice(self, p: QPainter, box: QRectF):
        low = box.bottom()
        p.setFont(label("Poppins", 8.5, QFont.Medium))
        p.setPen(self.glass.color(200))
        p.drawText(QRectF(box.left() + EDGE, low - 78, WIDE - 2 * EDGE, 18), Qt.AlignVCenter, "Say yes, no, or what to change")
        auto = QRectF(box.left() + EDGE, low - 46, 124, 32)
        hot = self.spot("auto", auto)
        knob, on = QRectF(auto.left(), auto.center().y() - 8, 30, 16), alone()
        p.setPen(QPen(self.glass.color(150 if hot else 100), 1))
        p.setBrush(BLUE if on else self.glass.color(40))
        p.drawRoundedRect(knob, 8, 8)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("white") if on else self.glass.color(235))
        p.drawEllipse(QPointF(knob.right() - 8 if on else knob.left() + 8, knob.center().y()), 5.5, 5.5)
        p.setPen(self.glass.color(235))
        p.drawText(auto.adjusted(38, 0, 0, 0), Qt.AlignVCenter, "Auto-start")
        go = QRectF(box.right() - EDGE - 76, low - 46, 76, 32)
        fill = QLinearGradient(go.topLeft(), go.bottomRight())
        warm = 255 if self.spot("yes", go) else 230
        fill.setColorAt(0, QColor(110, 231, 255, warm))
        fill.setColorAt(1, QColor(150, 130, 255, warm))
        p.setFont(label("Poppins", 9.5, QFont.DemiBold))
        p.setPen(QPen(self.glass.color(140), 1))
        p.setBrush(fill)
        p.drawRoundedRect(go, 16, 16)
        p.setPen(QColor(15, 20, 40))
        p.drawText(go, Qt.AlignCenter, "Start")
        no = go.translated(-84, 0)
        p.setPen(QPen(self.glass.color(110), 1))
        p.setBrush(self.glass.color(70 if self.spot("no", no) else 40))
        p.drawRoundedRect(no, 16, 16)
        p.setPen(self.glass.color(240))
        p.drawText(no, Qt.AlignCenter, "Cancel")

    def mouseMoveEvent(self, e):
        self.hover = next((name for name, r in self.spots.items() if r.contains(e.position())), "card")
        self.setCursor(Qt.ArrowCursor if self.hover == "card" else Qt.PointingHandCursor)
        self.update()

    def leaveEvent(self, e):
        self.hover = ""

    def mousePressEvent(self, e):
        name = next((name for name, r in self.spots.items() if r.contains(e.position())), "")
        if name in ("yes", "no"):
            self.chosen.emit(name)
        elif name == "auto":
            settings.save(plans="ask" if alone() else "auto")
            self.update()
        elif name == "close":
            self.dismiss()
        elif name == "fold":
            self.small = not self.small
            self.arrange()
