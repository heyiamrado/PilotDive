import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ["QT_SCALE_FACTOR"] = "2"
ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

import imageio_ffmpeg
from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient, QRegion
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication, QWidget

from pilot import flow, glow, overlay, settings, style

W, H, SCALE, FPS, LONG = 960, 540, 2, 60, 20.0
SPOT = (228, 436)
BAR = 24
FIRST = "Pilot, open Notepad and write a packing list for a beach trip"
SECOND = "switch Windows to dark mode"
NOTE = ["Beach trip packing list", "", "•  Sunscreen and sunglasses", "•  Swimsuit and towel", "•  Hat and sandals", "•  Water bottle and snacks", "•  Book and headphones", "•  Phone charger"]
LIGHT = {"sky": ("#BFE3FF", "#F3E4FF"), "waves": ("#8FC7FF", "#8BA6FF", "#A48CF7", "#D79BEF"), "pane": "#FFFFFF", "head": "#EEF2FA", "ink": "#1D2233", "soft": "#6B7288", "bar": (246, 249, 255, 215)}
DARK = {"sky": ("#0B1026", "#1C1438"), "waves": ("#16305F", "#25306F", "#3A2C78", "#55306F"), "pane": "#1D2030", "head": "#272B3E", "ink": "#EEF1FF", "soft": "#9AA2BD", "bar": (22, 25, 40, 220)}
ICONS = [("#5AA9FF", "\ue80f"), ("#FFB648", "\ue8b7"), ("#58D0A8", "\ue774"), ("#8B7BFF", "\ue70b"), ("#FF7AC6", "\ue8d6")]


def part(t: float, start: float, long: float) -> float:
    x = min(1.0, max(0.0, (t - start) / long))
    return x * x * x * (x * (6 * x - 15) + 10)


def spring(t: float, start: float) -> float:
    x = max(0.0, t - start)
    return 1 - math.exp(-9 * x) * math.cos(9 * x)


def font(size: float, weight=QFont.DemiBold, family: str = "Poppins") -> QFont:
    return style.label(family, size, weight)


def canvas(wide: float = W, high: float = H) -> QImage:
    image = QImage(round(wide * SCALE), round(high * SCALE), QImage.Format_ARGB32_Premultiplied)
    image.setDevicePixelRatio(SCALE)
    image.fill(Qt.transparent)
    return image


def painter(image: QImage) -> QPainter:
    p = QPainter(image)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    return p


def desktop(look: dict) -> QImage:
    image = canvas()
    p = painter(image)
    sky = QLinearGradient(0, 0, W, H)
    sky.setColorAt(0, QColor(look["sky"][0]))
    sky.setColorAt(1, QColor(look["sky"][1]))
    p.fillRect(QRectF(0, 0, W, H), sky)
    p.setPen(Qt.NoPen)
    for i, color in enumerate(look["waves"]):
        base = 250 + i * 66
        path = QPainterPath(QPointF(0, base + 40))
        path.cubicTo(W * 0.25, base - 110 + i * 22, W * 0.5, base + 120 - i * 14, W, base - 60 + i * 18)
        path.lineTo(W, H)
        path.lineTo(0, H)
        fill = QLinearGradient(0, base - 80, 0, H)
        top, low = QColor(color), QColor(color)
        top.setAlpha(205)
        low.setAlpha(120)
        fill.setColorAt(0, top)
        fill.setColorAt(1, low)
        p.fillPath(path, fill)
    p.fillRect(QRectF(0, H - BAR, W, BAR), QColor(*look["bar"]))
    left = W / 2 - len(ICONS) * 13
    for i, (color, glyph) in enumerate(ICONS):
        box = QRectF(left + i * 26 + 4, H - BAR + 3, 18, 18)
        p.setBrush(QColor(color))
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(box, 5, 5)
        p.setPen(QColor("white"))
        p.setFont(font(6.5, QFont.Normal, "Segoe MDL2 Assets"))
        p.drawText(box, Qt.AlignCenter, glyph)
    p.setPen(QColor(look["ink"]))
    p.setFont(font(6.5, QFont.Medium))
    p.drawText(QRectF(W - 80, H - BAR, 68, BAR), Qt.AlignVCenter | Qt.AlignRight, "10:24")
    p.end()
    return image


PAD = QRectF(210, 38, 540, 356)


def notepad(look: dict, typed: int, t: float) -> QImage:
    image = canvas()
    p = painter(image)
    p.setPen(Qt.NoPen)
    for i in range(14):
        p.setBrush(QColor(10, 14, 50, 5))
        p.drawRoundedRect(PAD.adjusted(-i, -i + 5, i, i + 5), 10 + i, 10 + i)
    shape = QPainterPath()
    shape.addRoundedRect(PAD, 10, 10)
    p.setClipPath(shape)
    p.fillRect(PAD, QColor(look["pane"]))
    p.fillRect(QRectF(PAD.left(), PAD.top(), PAD.width(), 32), QColor(look["head"]))
    p.setPen(QColor(look["ink"]))
    p.setFont(font(8.5, QFont.Medium))
    p.drawText(QRectF(PAD.left() + 16, PAD.top(), 300, 32), Qt.AlignVCenter, "Packing list - Notepad")
    p.setPen(QPen(QColor(look["soft"]), 1.1, Qt.SolidLine, Qt.RoundCap))
    x, y = PAD.right() - 18, PAD.top() + 16
    p.drawLine(QPointF(x - 4, y - 4), QPointF(x + 4, y + 4))
    p.drawLine(QPointF(x + 4, y - 4), QPointF(x - 4, y + 4))
    p.drawRect(QRectF(x - 32, y - 4, 8, 8))
    p.drawLine(QPointF(x - 60, y), QPointF(x - 52, y))
    left, at = typed, PAD.top() + 48
    end = QPointF(PAD.left() + 24, at)
    for i, line in enumerate(NOTE):
        shown = line[: max(0, left)]
        p.setFont(font(15 if i == 0 else 11.5, QFont.DemiBold if i == 0 else QFont.Medium))
        tall = 34 if i == 0 else 12 if not line else 31
        p.setPen(QColor(look["ink"]))
        p.drawText(QRectF(PAD.left() + 24, at, 480, tall), Qt.AlignVCenter, shown)
        if shown or i == 0:
            end = QPointF(PAD.left() + 25 + p.fontMetrics().horizontalAdvance(shown), at + tall / 2)
        left -= len(line)
        at += tall
    if t % 1 < 0.55 or 0 < typed < sum(map(len, NOTE)):
        p.setPen(QPen(QColor("#308CFF"), 1.4))
        p.drawLine(end - QPointF(0, 9), end + QPointF(0, 9))
    p.end()
    return image


def arrow(p: QPainter, at: QPointF):
    path = QPainterPath(at)
    for x, y in ((0, 17), (4, 13.4), (6.8, 19.6), (9.4, 18.4), (6.7, 12.4), (12, 12)):
        path.lineTo(at + QPointF(x, y))
    path.closeSubpath()
    p.setPen(QPen(QColor(20, 22, 40), 1.1, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(QColor("white"))
    p.drawPath(path)


def spoken(p: QPainter, t: float):
    away = part(t, 4.5, 0.4)
    if t < 1.3 or away == 1:
        return
    p.setFont(font(23))
    metrics, rows = p.fontMetrics(), [[]]
    words = f"“{FIRST}”".split()
    for word in words:
        if metrics.horizontalAdvance(" ".join([*rows[-1], word])) > 640:
            rows.append([])
        rows[-1].append(word)
    order = 0
    for i, row in enumerate(rows):
        x = W / 2 - metrics.horizontalAdvance(" ".join(row)) / 2
        for word in row:
            come = part(t, 1.35 + order * 0.23, 0.35)
            p.setOpacity(come * (1 - away))
            p.setPen(QColor("#1D2350"))
            p.drawText(QPointF(x, 196 + i * 44 + 12 * (1 - come) - 14 * away), word)
            x += metrics.horizontalAdvance(word + " ")
            order += 1
    p.setOpacity(1)


def ending(p: QPainter, t: float, logo: QSvgRenderer):
    come = part(t, 17.0, 0.7)
    if not come:
        return
    p.setOpacity(come)
    back = QLinearGradient(0, 0, W, H)
    for at, color in ((0, "#0B0D1C"), (0.55, "#1A1B3C"), (1, "#2B1B42")):
        back.setColorAt(at, QColor(color))
    p.fillRect(QRectF(0, 0, W, H), back)
    light = QRadialGradient(QPointF(W / 2, 200), 330)
    light.setColorAt(0, QColor(139, 123, 255, round(70 + 20 * math.sin(t * 2.4))))
    light.setColorAt(1, QColor(139, 123, 255, 0))
    p.fillRect(QRectF(0, 0, W, H), light)
    grow = 0.7 + 0.3 * spring(t, 17.25)
    p.setOpacity(part(t, 17.25, 0.4))
    logo.render(p, QRectF(W / 2 - 78 * grow, 176 - 78 * grow, 156 * grow, 156 * grow))
    p.setOpacity(part(t, 17.6, 0.5))
    p.setFont(font(40, QFont.Bold))
    wide = p.fontMetrics().horizontalAdvance
    x, y = W / 2 - wide("PilotDive") / 2, 332 + 14 * (1 - part(t, 17.6, 0.5))
    p.setPen(QColor("white"))
    p.drawText(QPointF(x, y), "Pilot")
    x += wide("Pilot")
    color = QLinearGradient(x, 0, x + wide("Dive"), 0)
    for at, name in ((0, "#6EE7FF"), (0.5, "#8B7BFF"), (1, "#FF7AC6")):
        color.setColorAt(at, QColor(name))
    p.setPen(QPen(color, 1))
    p.drawText(QPointF(x, y), "Dive")
    for text, size, at, start, ink in (("Say it. Your PC does it.", 16, 372, 17.9, "#D5D8F5"), ("Free and open source  ·  github.com/heyiamrado/PilotDive", 10.5, 416, 18.2, "#9AA0CC")):
        p.setOpacity(part(t, start, 0.5))
        p.setFont(font(size, QFont.Medium))
        p.setPen(QColor(ink))
        p.drawText(QRectF(0, at - 20 + 10 * (1 - part(t, start, 0.5)), W, 40), Qt.AlignCenter, text)
    p.setOpacity(1)


class Ear:
    active = busy = False
    live = SimpleNamespace(text="")
    bands = [0.0] * 28

    def hear(self, t: float, start: float, long: float):
        inside = min(1.0, max(0.0, (t - start) * 6)) * min(1.0, max(0.0, (start + long - t) * 6))
        beat = 0.35 + 0.65 * abs(math.sin(t * 7.3) * math.cos(t * 3.1 + 0.6))
        self.bands = [inside * beat * math.exp(-(((i - 13.5) / 11) ** 2)) * (0.3 + 0.7 * abs(math.sin(t * (4.1 + i % 5) + i * 1.7))) for i in range(28)]


class Film:
    def __init__(self):
        self.t = 0.0
        clock = SimpleNamespace(perf_counter=lambda: self.t + 100, monotonic=lambda: self.t + 100, strftime=lambda _: "")
        overlay.time = flow.time = glow.time = clock
        overlay.print = lambda *_: None
        settings.FILE = Path(tempfile.mkdtemp()) / "settings.json"
        settings.save(mini=False, spot=SPOT, updates=False)
        overlay.Overlay.prepare = overlay.Overlay.work = lambda _: None
        overlay.Overlay.use_shortcut = lambda ui, _: setattr(ui, "keys", SimpleNamespace(name="F9"))
        overlay.Microphone = overlay.Listener = lambda *_, **__: mock.MagicMock()
        self.ui = overlay.Overlay(None, SimpleNamespace(auto=True), SimpleNamespace(jobs=[]), {}, 5)
        self.ui.listener = self.ear = Ear()
        self.ui.mic = SimpleNamespace(found=True)
        self.ui.knob = 1.0
        self.ui.stage = SimpleNamespace(open=False, behind=self.behind)
        self.ui.provider = SimpleNamespace(used=SimpleNamespace(now="Haiku 5.5", path=lambda: "Haiku 5.5"))
        self.ui.move(round(SPOT[0] - overlay.SIDE), round(SPOT[1] - overlay.UP))
        self.looks = [(look, desktop(look)) for look in (LIGHT, DARK)]
        self.logo = QSvgRenderer(str(ROOT / "assets" / "logo.svg"))
        self.scene = canvas()
        self.ui.set_status("idle", overlay.IDLE)
        self.cues = [(1.0, self.listen), (4.5, lambda: self.work("Opening it…")), (6.0, lambda: self.work("Writing the list…")), (8.4, lambda: self.done("List is ready")), (10.2, self.ui.switch), (11.1, lambda: self.ui.set_status("idle", overlay.IDLE)), (11.6, self.listen), (13.7, lambda: self.work("Turning on dark mode…")), (15.0, lambda: self.done("Dark mode is on"))]

    def behind(self, _, box: dict):
        piece = self.scene.copy(QRect(box["left"], box["top"], box["width"], box["height"])).convertToFormat(QImage.Format_RGB888)
        rows, wide = bytes(piece.constBits()), piece.width() * 3
        return (piece.width(), piece.height()), b"".join(rows[y * piece.bytesPerLine() : y * piece.bytesPerLine() + wide] for y in range(piece.height()))

    def listen(self):
        self.ui.said = ""
        self.ear.active, self.ui.clicked = True, self.t + 100
        self.ui.set_status("listening", "Listening…")

    def work(self, text: str):
        if self.ear.active and self.ui.mini:
            self.ui.said = SECOND
        self.ear.active, self.ui.running = False, True
        self.ui.set_status("working", text)

    def done(self, text: str):
        self.ui.running = False
        self.ui.set_status("done", text)

    def picture(self, widget: QWidget) -> QImage:
        image = canvas(widget.width(), widget.height())
        widget.render(image, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
        return image

    def world(self, p: QPainter, look: dict, back: QImage):
        p.drawImage(QPointF(0, 0), back)
        spoken(p, self.t)
        if self.t < 5.0:
            return
        typed = round(sum(map(len, NOTE)) * min(1.0, max(0.0, (self.t - 6.1) / 2.0)))
        size = 0.9 + 0.1 * spring(self.t, 5.0)
        p.save()
        p.setOpacity(part(self.t, 5.0, 0.22))
        p.translate(PAD.center())
        p.scale(size, size)
        p.translate(-PAD.center())
        p.drawImage(QPointF(0, 0), notepad(look, typed, self.t))
        p.restore()

    def mouse(self) -> QPointF:
        spots = [(0, 760, 330), (4.7, 760, 330), (5.9, 470, 230), (8.6, 470, 230), (9.8, 820, 420), (LONG, 820, 420)]
        for (a, x, y), (b, u, v) in zip(spots, spots[1:]):
            if a <= self.t <= b:
                k = part(self.t, a, b - a)
                return QPointF(x + (u - x) * k, y + (v - y) * k - 26 * math.sin(math.pi * k))
        return QPointF(820, 420)

    def frame(self, t: float) -> QImage:
        self.t = t
        while self.cues and t >= self.cues[0][0]:
            self.cues.pop(0)[1]()
        self.scene = canvas()
        p = painter(self.scene)
        self.world(p, *self.looks[0])
        turn = part(t, 14.1, 1.1)
        if turn:
            at = QPointF(SPOT[0] + 32, SPOT[1] + 32)
            hole = QPainterPath()
            hole.addEllipse(at, turn * 960, turn * 960)
            p.save()
            p.setClipPath(hole)
            self.world(p, *self.looks[1])
            p.restore()
            if turn < 1:
                for wide, alpha in ((22, 22), (12, 40), (3, 150)):
                    p.setPen(QPen(QColor(150, 140, 255, round(alpha * (1 - turn))), wide))
                    p.setBrush(Qt.NoBrush)
                    p.drawEllipse(at, turn * 960, turn * 960)
        p.end()
        self.ear.hear(t, *((1.3, 3.1) if t < 8 else (11.9, 1.6)))
        self.ear.live.text = " ".join(SECOND.split()[: max(0, int((t - 11.9) / 0.3) + 1)]) if t >= 11.9 else ""
        if self.ui.flowing.isActive():
            self.ui.ripple()
        self.ui.refresh_glass()
        bar, spot = self.picture(self.ui), self.mouse()
        self.ui.glow.light += max(-0.09, min(0.09, float(self.ui.running) - self.ui.glow.light))
        p = painter(self.scene)
        if self.ui.glow.light > 0.01:
            p.drawImage(spot - QPointF(glow.SIZE / 2, glow.SIZE / 2), self.picture(self.ui.glow))
        arrow(p, spot)
        p.drawImage(QPointF(self.ui.pos()), bar)
        ending(p, t, self.logo)
        p.end()
        return self.scene


def main(out: str, *stills: str):
    app = QApplication([])
    for file in (ROOT / "pilot" / "fonts").glob("*.ttf"):
        QFontDatabase.addApplicationFont(str(file))
    film, wanted = Film(), {round(float(s) * FPS) for s in stills}
    pipe = None
    if not wanted:
        pipe = subprocess.Popen([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgra", "-s", f"{W * SCALE}x{H * SCALE}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p", "-movflags", "+faststart", out], stdin=subprocess.PIPE)
    for n in range(max(wanted) + 1 if wanted else round(LONG * FPS)):
        image = film.frame(n / FPS)
        if pipe:
            pipe.stdin.write(image.constBits())
        elif n in wanted:
            image.save(f"{out}{n / FPS:05.2f}.png")
    if pipe:
        pipe.stdin.close()
        sys.exit(pipe.wait())
    os._exit(0)


if __name__ == "__main__":
    main(*sys.argv[1:])
