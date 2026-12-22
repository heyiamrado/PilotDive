import unittest
from types import SimpleNamespace
from unittest import mock

from PIL import Image

from pilot import stage

BOX = {"left": -90, "top": 10, "width": 40, "height": 20}


class Screen:
    monitors = [{"left": -100, "top": 0, "width": 300, "height": 200}]

    def grab(self, box):
        return SimpleNamespace(size=(box["width"], box["height"]), rgb=b"live")


class Recording(unittest.TestCase):
    def test_glass_shows_the_wallpaper_only_while_recordable(self):
        now = stage.Stage()
        self.assertEqual(now.behind(Screen(), BOX), ((40, 20), b"live"))
        with mock.patch.object(stage, "wallpaper", lambda size: Image.new("RGB", size, (1, 2, 3))):
            now.turn()
            self.assertEqual(now.behind(Screen(), BOX), ((40, 20), bytes((1, 2, 3)) * 800))
            now.turn()
        self.assertEqual(now.behind(Screen(), BOX)[1], b"live")

    def test_works_without_a_wallpaper(self):
        for path in ("", "C:/nothing/here.jpg"):
            with mock.patch.object(stage.win32gui, "SystemParametersInfo", lambda _: path):
                self.assertEqual(stage.wallpaper((30, 20)).getpixel((0, 0)), stage.PLAIN)


if __name__ == "__main__":
    unittest.main()
