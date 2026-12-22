import ctypes

import win32con
import win32gui
from PIL import Image, ImageFilter, ImageOps

HIDDEN = 0x11
PLAIN = (38, 60, 110)
FROST = 40


def wallpaper(size: tuple[int, int]) -> Image.Image:
    try:
        with Image.open(win32gui.SystemParametersInfo(win32con.SPI_GETDESKWALLPAPER)) as image:
            return ImageOps.fit(image.convert("RGB"), size).filter(ImageFilter.GaussianBlur(FROST))
    except (OSError, AttributeError, ValueError):
        return Image.new("RGB", size, PLAIN)


class Stage:
    def __init__(self):
        self.open = False
        self.wall = None

    def turn(self, *windows):
        self.open, self.wall = not self.open, None
        for window in windows:
            self.mark(window)

    def mark(self, window):
        ctypes.windll.user32.SetWindowDisplayAffinity(int(window.winId()), 0 if self.open else HIDDEN)

    def behind(self, grabber, box: dict) -> tuple[tuple[int, int], bytes]:
        if not self.open:
            raw = grabber.grab(box)
            return tuple(raw.size), raw.rgb
        room = grabber.monitors[0]
        self.wall = self.wall or wallpaper((room["width"], room["height"]))
        x, y = box["left"] - room["left"], box["top"] - room["top"]
        part = self.wall.crop((x, y, x + box["width"], y + box["height"]))
        return part.size, part.tobytes()
