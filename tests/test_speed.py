import subprocess
import sys
import time
import unittest
from unittest import mock

from pilot import desktop
from pilot.desktop import Desktop, alike
from pilot.glass import Glass
from pilot.guard import Guard
from pilot.ui import Element, Window


def page(count=60, clock=0, title="News - Google Chrome", shift=0):
    items = [Element("Button", f"item {i}", i * 10, 40 + shift) for i in range(count)]
    items[0] = Element("Text", f"12:00:{clock:02}", 5, 5)
    return Window(title, items)


class Waiting(unittest.TestCase):
    def calm(self, pages, limit=3, **more):
        shown = iter(pages)
        last = pages[-1]
        with mock.patch.object(desktop.ui, "snapshot", lambda: next(shown, last)):
            began = time.monotonic()
            seen = Desktop(Guard()).calm(limit, **more)
        return seen, time.monotonic() - began

    def test_a_ticking_clock_does_not_hold_it_up(self):
        seen, took = self.calm([page(clock=i) for i in range(60)])
        self.assertLess(took, 1)
        self.assertEqual(len(seen.items), 60)

    def test_a_page_that_still_fills_is_waited_for(self):
        seen, _ = self.calm([page(count=10 + 5 * i) for i in range(12)])
        self.assertEqual(len(seen.items), 65)

    def test_a_page_that_still_moves_is_waited_for(self):
        seen, _ = self.calm([page(shift=90 - 10 * i) for i in range(10)])
        self.assertEqual(seen.items[5].y, 40)

    def test_a_new_page_is_not_the_old_one(self):
        self.assertFalse(alike(page(), page(title="Issues - Google Chrome")))
        self.assertTrue(alike(page(title="⠐ Claude"), page(title="⠂ Claude")))
        self.assertFalse(alike(None, page()))

    def test_the_last_look_is_used_again(self):
        control = Desktop(Guard())
        with mock.patch.object(desktop.ui, "snapshot", mock.Mock(side_effect=page)) as read, mock.patch.object(desktop.apps, "summary", lambda: ""):
            control.observe(page(count=7))
            self.assertEqual((read.call_count, len(control.window.items)), (0, 7))
            control.observe(Window("(could not read)", []))
            self.assertEqual(read.call_count, 1)


class Resting(unittest.TestCase):
    def test_glass_says_when_nothing_changed(self):
        glass = Glass()
        with mock.patch("pilot.glass.QPixmap"):
            self.assertTrue(glass.show((40, 40), bytes(4800), 20, 1))
            self.assertFalse(glass.show((40, 40), bytes(4800), 20, 1))
            self.assertTrue(glass.show((40, 40), bytes([255]) * 4800, 20, 1))

    def test_the_training_library_stays_out_of_startup(self):
        code = "import sys, pilot.teach; print('sklearn' in sys.modules)"
        self.assertEqual(subprocess.run([sys.executable, "-c", code], capture_output=True, text=True).stdout.strip(), "False")


if __name__ == "__main__":
    unittest.main()
