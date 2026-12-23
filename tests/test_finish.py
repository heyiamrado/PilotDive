import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as Box
from unittest import mock

from pilot import agent, apps, desktop, settings
from pilot.history import History
from pilot.overlay import Overlay
from pilot.review import shell_window
from pilot.tools import Call, Turn
from pilot.voice import HASTE, Listener
from tests.test_learning import AI, Desktop

TERMINAL = "Start-Process wt -ArgumentList 'wsl -d Ubuntu -- bash -lic \"claude --resume\"'"


class Script(AI):
    def __init__(self, turns, verdicts=(), proof="exit code 1"):
        super().__init__(verdicts)
        self.turns, self.proof = list(turns), proof

    def step(self):
        name, args = self.turns.pop(0)
        return Turn("", [Call("1", name, {"left": []} | args)])


DONE = ("done", {"summary": "Resumed the session"})
LOOK = ("look", {})
WAIT = ("act", {"actions": [{"type": "wait"}]})


class Finish(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        for patch in (mock.patch.object(settings, "FILE", self.folder / "settings"), mock.patch.object(agent.shell.spare, "prepare"), mock.patch.object(agent.apps, "summary", lambda: ""), mock.patch.object(agent.apps, "profiles", lambda: "")):
            patch.start()
            self.addCleanup(patch.stop)
        self.desktop = Desktop(self.folder)
        self.desktop.command = lambda args: "exit code 0\n(no output)"

    def run_task(self, ai):
        return agent.run("Resume my session", ai, self.desktop, History(self.folder / "h"), log=lambda line: None)

    def test_a_terminal_must_be_seen_before_done(self):
        ai = Script([("command", {"command": TERMINAL, "finish": "Resumed it"}), DONE, LOOK, DONE], ["done"])
        self.assertEqual(self.run_task(ai), "Resumed the session")
        self.assertEqual(sum("text is not in the element list" in s for s in ai.sent), 1)
        self.assertEqual(ai.turns, [])

    def test_typing_in_a_terminal_counts_too(self):
        typing = ("act", {"actions": [{"type": "type", "text": "claude --resume"}, {"type": "key", "keys": "enter"}], "finish": "Resumed it"})
        for front, left in ((True, 0), (False, 3)):
            self.desktop.front = front
            ai = Script([typing, DONE, LOOK, DONE], ["done"])
            self.assertEqual(self.run_task(ai), "Resumed the session" if front else "Resumed it")
            self.assertEqual(len(ai.turns), left)

    def test_only_terminals_that_run_something_count(self):
        for command, seen in ((TERMINAL, True), ("wt.exe wsl -- bash -lic 'npm test'", True), ("start wt", False), ("start notepad", False), ("wsl -d Ubuntu -- bash -lic 'npm start'", False), ("Get-Process cmd", False)):
            self.assertEqual(shell_window(Call("1", "command", {"command": command})), seen, command)

    def test_same_complaint_is_not_repeated_after_a_fresh_look(self):
        ai = Script([WAIT] * 4 + [DONE, LOOK, DONE], ["not_done", "not_done"])
        self.assertEqual(self.run_task(ai), "Resumed the session")
        self.assertEqual((ai.turns, ai.verdicts), ([], []))

    def test_failure_is_still_reported_without_a_fresh_look(self):
        ai = Script([WAIT] * 4 + [DONE] * 3, ["not_done"] * 3)
        self.assertEqual(self.run_task(ai), "Not fully done: no wheels")

    def test_a_complaint_needs_proof(self):
        ai = Script([WAIT] * 4 + [DONE], ["not_done"], proof=" ")
        self.assertEqual(self.run_task(ai), "Resumed the session")


class Opening(unittest.TestCase):
    def test_waits_only_until_a_window_changes(self):
        pc = Box(guard=Box(stopped=False))
        scenes = iter([["a"], ["a"], ["a", "b"]])
        with mock.patch.object(apps, "windows", lambda: next(scenes)):
            self.assertTrue(desktop.Desktop.changed(pc, ["a"]))
        with mock.patch.object(apps, "windows", lambda: ["a"]), mock.patch.object(desktop, "APPEAR", 0.2):
            self.assertFalse(desktop.Desktop.changed(pc, ["a"]))


class Pressing(unittest.TestCase):
    def press(self, heard: bool, after: float, running=False, question=None):
        did = []
        ear = Listener.__new__(Listener)
        ear.active, ear.busy, ear.heard, ear.began = True, False, heard, time.monotonic() - after
        ear.finish, ear.cancel = lambda: did.append("finish"), lambda: did.append("cancel")
        bar = Box(lesson=None, muted=False, listener=ear, running=running, confirming=False, question=question, idle=lambda: "idle", set_status=lambda *a: did.append(a[0]))
        Overlay.click(bar)
        return did

    def test_second_press(self):
        self.assertEqual(self.press(False, 1), [])
        self.assertEqual(self.press(True, 1), ["working", "finish"])
        self.assertEqual(self.press(False, HASTE + 1), ["cancel", "idle"])
        self.assertEqual(self.press(False, HASTE + 1, running=True), ["cancel", "working"])
        self.assertEqual(self.press(False, HASTE + 1, question="Sure?"), [])


if __name__ == "__main__":
    unittest.main()
