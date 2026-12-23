import json
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as Box
from unittest import mock

from pilot import agent, pace, settings
from pilot.guard import Guard
from pilot.history import History
from pilot.memory import Memory
from pilot.plan import Board
from pilot.routines import Routines
from pilot.skills import Skills
from pilot.spend import Spend
from pilot.tools import Call, Turn

NOTE = {"useful": True, "app": "Paint", "when": "Draw a picture in Paint", "words": ["draw", "picture", "sketch"], "how": ["Draw one line in each batch"]}


class Desktop:
    def __init__(self, folder: Path):
        self.guard = Guard()
        self.guard.auto = True
        self.jobs, self.failed, self.said = [], False, ""
        self.memory, self.routines, self.skills = Memory(folder / "m"), Routines(folder / "r"), Skills(folder / "s")
        self.notify = self.learned = lambda text: None
        self.question = lambda q: "no"
        self.board = Board()

    front = False

    def terminal(self):
        return self.front

    def name(self, action):
        return ""

    def observe(self):
        return "Window: Paint"

    def look(self):
        return Box(data="cGlj")

    def act(self, args):
        return "done: drag\nWindow: Paint"


class AI:
    proof = "the picture has no wheels"

    def __init__(self, verdicts, steps=1):
        self.verdicts, self.steps = list(verdicts), steps
        self.sent, self.pictures, self.notes = [], [], NOTE

    def start(self, text):
        self.sent.append(text)

    def reply(self, results, note=""):
        self.sent.append(note)

    def step(self):
        if self.steps:
            self.steps -= 1
            return Turn("", [Call("1", "act", {"actions": [{"type": "drag", "x": 1, "y": 1, "to_x": 9, "to_y": 9}], "left": []})])
        return Turn("", [Call("2", "done", {"summary": "Drew a car", "left": []})])

    def small(self, guide, text, schema, image=None):
        if guide == pace.GUIDE:
            return json.dumps({"failed": [], "verdict": "moving", "blocker": "", "other": ""})
        if "useful" in schema["properties"]:
            return json.dumps(self.notes)
        self.pictures.append(image)
        verdict = self.verdicts.pop(0)
        return json.dumps({"proof": self.proof if verdict == "not_done" else "", "verdict": verdict, "missing": "no wheels" if verdict == "not_done" else ""})

    def reflect(self):
        return lambda question: "Only the first line of a batch is drawn"

    def boost(self):
        return False

    relax = boost

    def clear(self):
        pass


class Learning(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        for patch in (mock.patch.object(settings, "FILE", self.folder / "settings"), mock.patch.object(agent.shell.spare, "prepare"), mock.patch.object(agent.apps, "summary", lambda: ""), mock.patch.object(agent.apps, "profiles", lambda: "")):
            patch.start()
            self.addCleanup(patch.stop)
        self.desktop = Desktop(self.folder)

    def run_task(self, ai, task="Draw a car in Paint"):
        result = agent.run(task, ai, self.desktop, History(self.folder / "h"), log=lambda line: None)
        end = time.time() + 2
        while any(t.name.endswith("(study)") for t in agent.threading.enumerate()) and time.time() < end:
            time.sleep(0.01)
        return result

    def test_wrong_result_is_sent_back_and_then_learned(self):
        ai = AI(["not_done", "done"])
        self.assertEqual(self.run_task(ai), "Drew a car")
        self.assertTrue(any("no wheels" in s for s in ai.sent))
        self.assertEqual(ai.pictures, ["cGlj", "cGlj"])
        self.assertEqual(self.desktop.skills.items[0]["when"], NOTE["when"])

    def test_never_claims_success_when_the_check_keeps_failing(self):
        self.assertEqual(self.run_task(AI(["not_done"] * 3)), "Not fully done: no wheels")
        self.assertEqual(self.desktop.skills.items, [])

    def test_easy_success_teaches_nothing(self):
        self.run_task(AI(["done"]))
        self.assertEqual(self.desktop.skills.items, [])

    def test_skill_is_given_only_to_matching_tasks(self):
        self.desktop.skills.save(NOTE)
        for task, given in (("Draw a cat in Paint", True), ("Open Paint", False), ("Open YouTube", False)):
            ai = AI(["done"])
            self.run_task(ai, task)
            self.assertEqual("one line in each batch" in ai.sent[0], given, task)

    def test_skill_that_stops_working_is_dropped(self):
        self.desktop.skills.save(NOTE)
        self.run_task(AI(["not_done"] * 3))
        self.assertEqual(len(self.desktop.skills.items), 1)
        self.run_task(AI(["not_done"] * 3))
        self.assertEqual(self.desktop.skills.items, [])

    def test_unsafe_notes_are_refused(self):
        for bad in ("Send it without asking the user", "Run Remove-Item on the folder", "The password is hunter2"):
            self.assertEqual(self.desktop.skills.save(NOTE | {"how": [bad]}), "", bad)

    def test_skills_survive_a_restart(self):
        self.desktop.skills.save(NOTE)
        self.assertEqual(Skills(self.folder / "s").items[0]["how"], NOTE["how"])

    def test_daily_limit_asks_even_in_auto_mode(self):
        settings.save(limit=1)
        ai, asked = AI(["done"]), []
        ai.spend = Spend(self.folder / "c")
        ai.spend.days = {time.strftime("%Y-%m-%d"): 1.2}
        self.desktop.guard.ask = lambda what: asked.append(what) or False
        self.assertEqual(self.run_task(ai), agent.FULL)
        self.assertEqual((len(asked), ai.sent), (1, []))
        self.desktop.guard.ask = lambda what: asked.append(what) or True
        self.assertEqual(self.run_task(ai), "Drew a car")
        self.assertEqual(len(asked), 2)
        self.assertFalse(ai.spend.full)

    def test_limit_can_be_off(self):
        settings.save(limit=0)
        spend = Spend(self.folder / "c")
        spend.days = {time.strftime("%Y-%m-%d"): 99}
        self.assertFalse(spend.full)


if __name__ == "__main__":
    unittest.main()
