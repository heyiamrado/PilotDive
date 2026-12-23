import json
import queue
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as Box
from unittest import mock

from pilot import agent, plan, settings
from pilot.history import History
from pilot.overlay import Overlay
from pilot.plancard import alone
from pilot.tools import UNCLEAR, Call, Turn
from tests.test_learning import AI, Desktop

WAY = ["Read the rules", "Write the post", "Check it"]
TASK = "Please promote my project in one good and free place for me today"


class Board(plan.Board):
    def __init__(self, *replies):
        self.replies, self.seen, self.lefts, self.ends, self.free = list(replies), [], [], [], []

    def approve(self, goal, steps, agreed=False):
        self.seen.append(steps)
        self.free.append(agreed)
        return "yes" if agreed else self.replies.pop(0)

    def update_left(self, left):
        self.lefts.append(left)

    def close_plan(self, end):
        self.ends.append(end)


class Planner(AI):
    def __init__(self, turns, ways=(WAY,), verdicts=("done",)):
        super().__init__(verdicts)
        self.turns, self.ways, self.talks = list(turns), list(ways), []

    def think(self, guide, text, schema):
        self.talks.append(text)
        return json.dumps({"request": True, "goal": "Promote my project", "way": self.ways.pop(0), "question": "", "words": []})

    def step(self):
        name, left = self.turns.pop(0)
        args = {"summary": "Posted it"} if name == "done" else {"actions": [{"type": "wait"}]}
        return Turn("", [Call("1", name, args | {"left": left})])


FULL = [("act", ["2. Write the post", "3. Check it"]), ("act", ["Something else"]), ("act", ["3. Check it"]), ("act", []), ("done", [])]


class Planning(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        for patch in (mock.patch.object(settings, "FILE", self.folder / "settings"), mock.patch.object(agent.shell.spare, "prepare"), mock.patch.object(agent.apps, "summary", lambda: ""), mock.patch.object(agent.apps, "profiles", lambda: "")):
            patch.start()
            self.addCleanup(patch.stop)

    def run_task(self, ai, board, **more):
        desktop = Desktop(self.folder)
        desktop.board = board
        return agent.run(TASK, ai, desktop, History(self.folder / "h"), log=lambda line: None, **more)

    def test_yes_starts_and_the_steps_are_ticked(self):
        board, ai = Board("yes"), Planner(FULL)
        self.assertEqual(self.run_task(ai, board), "Posted it")
        self.assertEqual(board.lefts, [[2, 3], [3], [], []])
        self.assertEqual(board.ends, ["checked"])
        self.assertIn("2. Write the post", ai.sent[0])
        self.assertEqual(len(ai.talks), 1)

    def test_no_starts_nothing(self):
        board, ai = Board("no"), Planner(FULL)
        self.assertEqual(self.run_task(ai, board), plan.DECLINED)
        self.assertEqual((ai.sent, board.ends), ([], ["declined"]))

    def test_a_change_makes_a_new_plan_and_asks_again(self):
        board, ai = Board("no, use Telegram", "start"), Planner(FULL, [WAY, ["Open Telegram", "Post it"]])
        self.run_task(ai, board)
        self.assertEqual(board.seen, [WAY, ["Open Telegram", "Post it"]])
        self.assertIn("no, use Telegram", ai.talks[1])
        self.assertIn("1. Read the rules", ai.talks[1])

    def test_simple_work_shows_no_card(self):
        for way in ([], ["Open YouTube"]):
            board = Board()
            self.run_task(Planner([("done", [])], [way]), board)
            self.assertEqual(board.seen, [])

    def test_a_routine_is_already_agreed(self):
        board = Board()
        self.assertEqual(self.run_task(Planner(FULL), board, agreed=True), "Posted it")
        self.assertEqual(board.free, [True])

    def test_a_bad_result_is_shown_as_not_finished(self):
        board = Board("yes")
        self.run_task(Planner(FULL + [("done", [])] * 3, verdicts=["not_done"] * 3), board)
        self.assertEqual(board.ends, ["failed"])

    def test_answers(self):
        for text, said in (("Yes.", True), ("Yes please", True), ("Start.", True), ("Okay, start it", True), ("Start the plan", True), ("No.", False), ("Don't start", False), ("Cancel that", False), ("No, use Telegram", None), ("Yes but not on Reddit", None), ("Use the other account", None), ("", None), (f"Yes {UNCLEAR}", None)):
            self.assertIs(plan.answer(text), said, text)

    def test_default_is_to_ask(self):
        self.assertFalse(alone())
        settings.save(plans="auto")
        self.assertTrue(alone())


class Talking(unittest.TestCase):
    def heard(self, text, score):
        said = []
        bar = Box(confirming=False, question="Start this plan?", planning=True, replies=queue.Queue(), listener=Box(score=score, sure=score > -0.3), bus=Box(status=Box(emit=lambda *a: said.append(a)), listen=Box(emit=lambda: said.append("listen"))))
        Overlay.heard(bar, text)
        return list(bar.replies.queue), said

    def test_only_clear_words_count(self):
        self.assertEqual(self.heard("Start.", -0.6)[0], ["Start."])
        self.assertEqual(self.heard("Use Telegram instead", -0.1)[0], ["Use Telegram instead"])
        self.assertEqual(self.heard("Use the gram in bed", -0.7)[0], [])
        self.assertEqual(self.heard("", -1), ([], [("asking", "Start this plan?")]))


if __name__ == "__main__":
    unittest.main()
