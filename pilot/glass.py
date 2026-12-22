import numpy as np
from PIL import Image, ImageEnhance, ImageFilter
from PySide6.QtGui import QColor, QImage, QPixmap

RIM = 17
BEND = 30
BLUR = 1.1
SPLIT = (0.9, 1.0, 1.1)
CONTRAST = 4.8
WHITE = (255, 255, 255)
NIGHT = (18, 20, 30)


def light(rgb) -> np.ndarray:
    c = np.asarray(rgb, dtype=np.float32) / 255
    c = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return c @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)


def contrast(a: float, b: float) -> float:
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


def lens(w: int, h: int, radius: float, ratio: float) -> list[np.ndarray]:
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    qx = abs(x - (w - 1) / 2) - (w / 2 - radius)
    qy = abs(y - (h - 1) / 2) - (h / 2 - radius)
    edge = np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0) - radius
    ny, nx = np.gradient(edge)
    pull = np.clip(1 + edge / (RIM * ratio), 0, 1) ** 2.2 * BEND * ratio
    maps = []
    for k in SPLIT:
        sx = np.clip(np.rint(x - nx * pull * k), 0, w - 1).astype(np.int32)
        sy = np.clip(np.rint(y - ny * pull * k), 0, h - 1).astype(np.int32)
        maps.append(sy * w + sx)
    return maps


class Glass:
    def __init__(self, least: float = 0.0, most: float = 0.14, blur: float = BLUR):
        self.least, self.most, self.blur = least, most, blur
        self.veil = self.goal = least
        self.dark = False
        self.shape = self.last = self.pixmap = None

    @property
    def ink(self) -> tuple[int, int, int]:
        return NIGHT if self.dark else WHITE

    def color(self, alpha: int) -> QColor:
        return QColor(*self.ink, alpha)

    def shade(self, alpha: int) -> QColor:
        return QColor(*(WHITE if self.dark else NIGHT), alpha)

    def cover(self) -> QColor:
        return self.shade(round(255 * self.veil))

    def show(self, size: tuple[int, int], rgb: bytes, radius: float, ratio: float):
        shape = (size, radius, ratio)
        self.veil += 0.4 * (self.goal - self.veil)
        if shape == self.shape and rgb == self.last:
            return
        fresh = shape != self.shape
        if fresh:
            self.maps = lens(*size, radius * ratio, ratio)
        self.shape, self.last = shape, rgb
        img = Image.frombytes("RGB", size, rgb).filter(ImageFilter.GaussianBlur(self.blur * ratio))
        flat = np.asarray(ImageEnhance.Color(img).enhance(1.25)).reshape(-1, 3)
        out = np.stack([flat[m, i] for i, m in enumerate(self.maps)], axis=-1)
        self.adapt(out[::4, ::4].reshape(-1, 3), fresh)
        q = QImage(out.tobytes(), size[0], size[1], size[0] * 3, QImage.Format_RGB888)
        self.pixmap = QPixmap.fromImage(q)
        self.pixmap.setDevicePixelRatio(ratio)

    def adapt(self, pixels: np.ndarray, fresh: bool):
        levels = light(pixels)
        middle = float(np.median(levels))
        self.dark = middle > (0.2 if self.dark and not fresh else 0.3)
        hard = pixels[np.argsort(levels)[int(len(levels) * (0.1 if self.dark else 0.9))]].astype(np.float32)
        over = np.array(WHITE if self.dark else NIGHT, dtype=np.float32)
        ink = float(light(self.ink))
        self.goal = next((a for a in np.arange(self.least, self.most, 0.03) if contrast(float(light(hard * (1 - a) + over * a)), ink) >= CONTRAST), self.most)
        if fresh:
            self.veil = self.goal
