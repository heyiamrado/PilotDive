import json
import tempfile
import time
import unittest
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace as Box

import numpy as np

from pilot import plan
from pilot.hearing import marked, simple
from pilot.overlay import Overlay
from pilot.routines import Routines
from pilot.tools import UNCLEAR
from pilot.voice import Listener

STEPS = [{"label": "Chrome", "command": "start chrome"}]


class Simple(unittest.TestCase):
    def test_plain_commands_are_trusted(self):
        for text in ("Can you open a new tab?", "Open Paint apps.", "And we close the Notepad.", "Close the telegram also and notepad.", "Can you minimize all tasks for me, please?", "Open Chrome Rado"):
            self.assertTrue(simple(text, ["Rado"]), text)
            self.assertFalse(plan.needed(marked(text, -0.5, ["Rado"])), text)

    def test_anything_odd_or_risky_stays_unclear(self):
        for text in ("Open Capsule Editor.", "Go to suit mode.", "Don't close Chrome", "Do not open Paint", "Send it to Telegram", "Delete the folder", "Close the conflicts off", "Can you go to...", "And new please.", "Open a new one", "Chrome", "Create new folder called project1."):
            self.assertIn(UNCLEAR, marked(text, -0.5), text)

    def test_very_unsure_words_stay_unclear(self):
        self.assertIn(UNCLEAR, marked("Open Paint", -0.9))
        self.assertNotIn(UNCLEAR, marked("Go to suit mode", -0.35))


class Route(unittest.TestCase):
    def plan(self, **found):
        raw = json.dumps({"request": True, "goal": "Post my project", "way": [], "question": "", "words": []} | found)
        return plan.make("x", "", Box(think=lambda *a: raw), lambda q: "yes")

    def test_the_best_way_reaches_the_worker(self):
        text = self.plan(way=["Read the group rules first.", "Post it."]).text()
        self.assertIn("Post my project\nThe plan", text)
        self.assertIn("1. Read the group rules first.", text)

    def test_simple_work_gets_no_route(self):
        self.assertNotIn("The plan", self.plan().text())


class Names(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        file = Path(folder.name) / "r"
        file.write_text(json.dumps({"start work": STEPS, "crypto search": STEPS}), encoding="utf-8")
        self.routines = Routines(file)

    def test_one_misheard_word_still_finds_the_routine(self):
        for text, name in (("Start my book.", "start work"), ("Start walk", "start work"), ("Crypto church.", "crypto search")):
            self.assertEqual(self.routines.match(f"{text} {UNCLEAR}"), name, text)
            self.assertIsNone(self.routines.match(text), text)

    def test_other_requests_never_start_a_routine(self):
        for text in ("Don't start work", "Stop work", "Start notebook", "Start Word", "Start Chrome", "Start music", "Start a song", "Start over", "Start now", "Start page", "Start timer", "Search crypto", "Work"):
            self.assertIsNone(self.routines.match(f"{text} {UNCLEAR}"), text)
        self.assertIsNone(self.routines.match("Start Word"))
        self.assertEqual(self.routines.match("Please start work"), "start work")


class Hearing(unittest.TestCase):
    def listen(self, text, score):
        ear = Listener.__new__(Listener)
        model = Future()
        model.set_result(Box(transcribe=lambda *a, **k: ([Box(text=text, avg_logprob=score), Box(text="", avg_logprob=-0.1)], None)))
        seen = Future()
        seen.set_result([])
        ear.words, ear.learned, ear.language, ear.model, ear.ears = [], lambda: [], "en", model, ThreadPoolExecutor(1)
        ear.early, ear.last, ear.count, ear.frames, ear.seen = None, 0, 0, [np.zeros(9)], seen
        ear.heard, ear.woken, ear.stopped, got = True, False, time.monotonic(), []
        ear.on_text = got.append
        ear.transcribe()
        sent, shown = [], []
        bus = Box(status=Box(emit=lambda *a: shown.append(a[0])))
        bar = Box(confirming=False, question=None, woken=False, running=False, called=False, listener=ear, bus=bus, inbox=Box(put=sent.append), memory=Box(words=lambda: ["Rado"]), mistaken=lambda: None, idle=lambda: "idle")
        Overlay.heard(bar, got[0])
        return sent, shown

    def test_from_sound_to_request(self):
        self.assertEqual(self.listen("Open Paint.", -0.5)[0], ["Open Paint."])
        self.assertEqual(self.listen("Go to suit mode.", -0.5)[0], [f"Go to suit mode. {UNCLEAR}"])
        self.assertEqual(self.listen("Go to suit mode.", -0.35)[0], ["Go to suit mode."])
        self.assertEqual(self.listen("Thank you for watching.", -0.35), ([], ["idle"]))
        self.assertEqual(self.listen("Thank you.", -0.1)[0], ["Thank you."])


if __name__ == "__main__":
    unittest.main()
