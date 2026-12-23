import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from pilot import agent, pace, settings
from pilot.history import History
from pilot.tools import Call, Turn
from tests.test_learning import AI, Desktop

BLOCKED = {"failed": [1, 2, 3], "verdict": "stuck", "blocker": "The site refuses the login.", "other": "Use the phone page."}
MOVING = {"failed": [], "verdict": "moving", "blocker": "", "other": ""}


class Busy(AI):
    def __init__(self, looks, steps=30, same=False):
        super().__init__(["done"] * 5)
        self.second = None
        self.looks, self.steps, self.same, self.made, self.boosts = list(looks), steps, same, 0, 0

    def step(self):
        time.sleep(0.01)
        self.made += 1
        if self.made > self.steps:
            return Turn("", [Call("2", "done", {"summary": "All finished", "left": []})])
        return Turn("", [Call("1", "act", {"actions": [{"type": "click", "x": 1 if self.same else self.made, "y": 1}], "left": []})])

    def small(self, guide, text, schema, image=None):
        if guide != pace.GUIDE:
            return super().small(guide, text, schema, image)
        found = self.looks.pop(0) if self.looks else MOVING
        if isinstance(found, Exception):
            raise found
        return json.dumps(found)

    def think(self, guide, text, schema):
        return json.dumps(self.second or BLOCKED)

    def boost(self):
        self.boosts += 1
        return False


class Going(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        for patch in (mock.patch.object(settings, "FILE", self.folder / "settings"), mock.patch.object(agent.shell.spare, "prepare"), mock.patch.object(agent.apps, "summary", lambda: ""), mock.patch.object(agent.apps, "profiles", lambda: "")):
            patch.start()
            self.addCleanup(patch.stop)

    def run_task(self, ai, limit=40):
        return agent.run("Sign me in", ai, Desktop(self.folder), History(self.folder / "h"), limit, log=lambda line: None)

    def test_changes_its_way_once_and_then_stops(self):
        ai = Busy([BLOCKED, BLOCKED])
        self.assertEqual(self.run_task(ai), "I stopped because I'm stuck: The site refuses the login. Tell me how to go on")
        self.assertEqual(sum("Another way: Use the phone page." in s for s in ai.sent), 1)
        self.assertLess(ai.made, 16)

    def test_long_work_that_moves_is_never_stopped(self):
        ai = Busy([])
        self.assertEqual(self.run_task(ai), "All finished")
        self.assertFalse(any("stuck" in s for s in ai.sent))

    def test_getting_past_it_gives_a_new_chance(self):
        ai = Busy([BLOCKED, MOVING, BLOCKED, MOVING])
        self.assertEqual(self.run_task(ai), "All finished")
        self.assertEqual(sum("Another way" in s for s in ai.sent), 2)

    def test_stops_at_once_when_only_the_user_can_help(self):
        ai = Busy([BLOCKED])
        ai.second = BLOCKED | {"other": ""}
        self.assertIn("I'm stuck", self.run_task(ai))

    def test_the_same_step_with_the_same_result_is_noticed_early(self):
        ai = Busy([BLOCKED, BLOCKED], same=True)
        self.assertIn("I'm stuck", self.run_task(ai))
        self.assertLess(ai.made, 10)

    def test_needs_three_failures_and_a_second_opinion(self):
        ai = Busy([BLOCKED | {"failed": [4, 4, 5]}] * 9)
        self.assertEqual(self.run_task(ai), "All finished")
        ai = Busy([BLOCKED] * 9)
        ai.second = MOVING
        self.assertEqual(self.run_task(ai), "All finished")
        self.assertFalse(any("stuck" in s for s in ai.sent))

    def test_a_failed_check_changes_nothing(self):
        self.assertEqual(self.run_task(Busy([OSError("offline")] * 9)), "All finished")

    def test_short_tasks_are_not_checked(self):
        ai = Busy([BLOCKED], steps=5)
        self.assertEqual(self.run_task(ai), "All finished")
        self.assertEqual(len(ai.looks), 1)

    def test_the_step_limit_says_how_to_go_on(self):
        self.assertIn("Say continue", self.run_task(Busy([]), 12))


if __name__ == "__main__":
    unittest.main()
