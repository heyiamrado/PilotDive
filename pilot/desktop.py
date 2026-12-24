import math
import os
import re
import time
from contextlib import contextmanager

import pyautogui
import pyperclip
import win32gui

from . import apps, screen, shell, ui
from .tools import ACTION
from .guard import BOX, PUBLIC, TRUST, dangerous, Guard, agreed
from .plan import Board
from .pointer import glide, move, press

pyautogui.PAUSE = 0.03

BROWSER = re.compile(r"(Google Chrome|Edge|Firefox|Brave|Opera)$")
OPENS = re.compile(r"\b(start-process|start(?!-)|explorer|invoke-item|ii)\b|^\s*wt(\.exe)?\b", re.I)
APPEAR = 3
TERMINALS = {"windowsterminal", "cmd", "powershell", "pwsh", "conhost", "openconsole", "ubuntu", "wsl", "mintty"}

GOES = {"enter", "f5", "ctrl+r", "alt+left", "alt+right"}
FOLDER = re.compile(r"%\w+%\\")
KINDS = {*ACTION["properties"]["type"]["enum"]}
LOOSE = [("triple", "triple_click"), ("double", "double_click"), ("right", "right_click"), ("drag", "drag"), ("click", "click"), ("type", "type"), ("key", "key"), ("press", "key"), ("scroll", "scroll"), ("wait", "wait")]
ADDRESS = {"ctrl+l", "ctrl+t", "alt+d", "f6"}
RELOAD = GOES - {"enter"}
SLEEP = re.compile(r"(start-sleep\s+(?:-s(?:econds)?\s+)?)(\d+)", re.I)
TAIL = re.compile(r";\s*start-sleep[^;|{}]*$", re.I)
BUTTONS = {"click": ("left", 1), "double_click": ("left", 2), "triple_click": ("left", 3), "right_click": ("right", 1)}


def shorten(command: str) -> str:
    if OPENS.search(command):
        command = TAIL.sub("", command)
    return SLEEP.sub(lambda m: m[1] + str(min(int(m[2]), 5)), command)


def known(a: dict) -> dict:
    kind = str(a.get("type", ""))
    if kind in KINDS:
        return a
    close = next((k for word, k in LOOSE if word in kind.lower()), kind)
    return a | {"type": close}


def moved_on(before: ui.Window, now: ui.Window) -> bool:
    if before.title != now.title:
        return True
    changed = {(e.kind, e.name) for e in before.items} ^ {(e.kind, e.name) for e in now.items}
    return len(changed) > (3 if BROWSER.search(now.title) else 0)


def alike(a: ui.Window | None, b: ui.Window) -> bool:
    if a is None or re.sub(r"\W", "", a.title) != re.sub(r"\W", "", b.title) or len(a.items) != len(b.items):
        return False
    return sum(x != y for x, y in zip(a.items, b.items)) <= max(2, len(b.items) // 20)


class Desktop:
    def __init__(self, guard: Guard, settle: float = 0.35):
        self.guard = guard
        self.settle = settle
        self.window = None
        self.shot = None
        self.notify = lambda what: None
        self.board = Board()
        self.learned = lambda when: None
        self.said = ""
        self.failed = False
        self.jobs = []
        self.spoke = lambda: False
        self.talking = lambda: False
        self.question = lambda q: "the user can't answer right now; decide safely yourself or stop"

    def observe(self, seen: ui.Window | None = None) -> str:
        self.window = seen if seen and seen.items else ui.snapshot()
        return f"{self.window.text()}\n{apps.summary()}"

    def look(self) -> screen.Shot:
        self.shot = screen.capture()
        return self.shot

    def name(self, a: dict) -> str:
        if "id" in a and self.window and 0 <= a["id"] < len(self.window.items):
            return self.window.items[a["id"]].name
        return ""

    def point(self, a: dict) -> tuple[int, int]:
        if "id" in a:
            e = self.window.items[a["id"]]
            same = [n for n in ui.snapshot().items if n.name and (n.kind, n.name) == (e.kind, e.name)]
            e = min(same, key=lambda n: math.dist((n.x, n.y), (e.x, e.y)), default=e)
            return e.x, e.y
        if self.shot is None:
            raise ValueError("x/y needs a screenshot first: call look")
        return self.shot.to_screen(a["x"], a["y"])

    def run(self, a: dict):
        with self.holding(a.get("hold")):
            self.do(a)

    @contextmanager
    def holding(self, keys: str | None):
        keys = keys.lower().split("+") if keys else []
        for k in keys:
            pyautogui.keyDown(k)
        try:
            yield
        finally:
            for k in reversed(keys):
                pyautogui.keyUp(k)

    def drag(self, start: tuple[int, int], end: tuple[int, int]):
        glide(*start)
        time.sleep(0.08)
        pyautogui.mouseDown()
        try:
            time.sleep(0.12)
            glide(*end, slow=1.6, move=move)
            time.sleep(0.12)
        finally:
            pyautogui.mouseUp()

    def do(self, a: dict):
        kind = a["type"]
        if kind == "drag":
            self.drag(self.point(a), self.point({k: a[f"to_{k}"] for k in ("id", "x", "y") if f"to_{k}" in a}))
        elif kind == "move":
            glide(*self.point(a))
        elif kind in BUTTONS:
            button, clicks = BUTTONS[kind]
            x, y = self.point(a)
            glide(x, y)
            press(x, y, button, clicks)
        elif kind == "type":
            if "id" in a or "x" in a:
                x, y = self.point(a)
                glide(x, y)
                press(x, y)
            text = os.path.expandvars(a["text"]) if FOLDER.match(a["text"]) else a["text"]
            if text.strip("\n"):
                pyperclip.copy(text.removesuffix("\n"))
                pyautogui.hotkey("ctrl", "v")
            if text.endswith("\n"):
                time.sleep(0.1)
                pyautogui.press("enter")
        elif kind == "key":
            pyautogui.hotkey(*a["keys"].lower().split("+"))
        elif kind == "scroll":
            if "id" in a or "x" in a:
                glide(*self.point(a))
            pyautogui.scroll(-a.get("amount", 3) * 120)
        elif kind == "switch":
            window = apps.find(a["text"])
            if not window or not apps.switch(window):
                raise ValueError(f"no open window for {a['text']}; open it with command")
        elif kind == "wait":
            if a.get("until") or a.get("gone") or a.get("still"):
                self.watch(a)
            else:
                self.calm(min(float(a.get("seconds", 1)), 5))
        else:
            raise ValueError(f"unknown action {kind}")

    def watch(self, a: dict):
        limit = min(float(a.get("seconds", 60)), 120)
        began = still = time.monotonic()
        last = None
        while time.monotonic() - began < limit and not self.guard.stopped and not self.spoke():
            time.sleep(0.2 if a.get("until") else 0.5)
            if a.get("still"):
                now = screen.glance()
                if last is not None and screen.differs(last, now):
                    still = time.monotonic()
                last = now
                if time.monotonic() - still > 4:
                    return
                continue
            text = ui.snapshot().text().lower()
            if a.get("until") and a["until"].lower() in text or a.get("gone") and a["gone"].lower() not in text:
                return

    def share(self) -> bool:
        waited = False
        while not self.guard.stopped and (self.talking() or self.guard.shared):
            if not waited:
                self.notify("Paused while you use the PC")
            waited = True
            time.sleep(0.1)
        return waited

    def publishes(self, a: dict) -> bool:
        keys = a.get("keys", "").lower()
        if a["type"] in BUTTONS:
            return bool(PUBLIC.fullmatch((self.name(a) or ui.label(self.point(a))).strip()))
        if a["type"] == "key" and keys == "ctrl+enter":
            return any(e.kind == "Button" and PUBLIC.fullmatch(e.name.strip()) for e in ui.snapshot().items)
        return a["type"] == "key" and keys in ("enter", "space") and bool(PUBLIC.fullmatch(ui.label().strip()))

    def sends(self, actions: list[dict]) -> bool:
        enters = any(a.get("text", "").endswith("\n") or a.get("keys", "").lower() in ("enter", "ctrl+enter") for a in actions)
        return enters and any(BOX.search(self.name(a)) for a in actions)

    def calm(self, limit: float, before: ui.Window | None = None, patience: float = 1) -> ui.Window | None:
        began = time.monotonic()
        last, same = None, 0
        while (spent := time.monotonic() - began) < limit:
            time.sleep(0.1)
            now = ui.snapshot()
            same = same + 1 if alike(last, now) else 0
            last = now
            moved = before is None or moved_on(before, now)
            if moved and same >= (4 if before and BROWSER.search(now.title) else 2):
                break
            if not moved and spent > patience:
                break
        return last

    def patience(self, actions: list[dict]) -> float:
        a = actions[-1]
        goes = a["type"] == "key" and a.get("keys", "").lower() in GOES or a["type"] == "type" and a.get("text", "").endswith("\n")
        if goes:
            address = any(x.get("keys", "").lower() in ADDRESS or "address" in self.name(x).lower() for x in actions)
            return 3 if address or a.get("keys", "").lower() in RELOAD else 1.5 if BROWSER.search(self.window.title) else 0.8
        if a["type"] == "key":
            return 0
        if a["type"] not in ("click", "double_click"):
            return 0
        link = "id" in a and self.window and a["id"] < len(self.window.items) and self.window.items[a["id"]].kind == "Hyperlink"
        return 3 if link else 0.6

    def describe(self, a: dict) -> str:
        detail = (a.get("text") if a["type"] == "type" else "") or self.name(a) or a.get("text") or a.get("keys") or ""
        return f'{a["type"]} "{detail}"' if detail else a["type"]

    def act(self, args: dict) -> str:
        actions = [known(a) for a in args.get("actions") or []]
        while args.get("finish") and actions and actions[-1].get("type") == "wait":
            actions = actions[:-1]
        if self.share():
            return self.report([], "the user was using the PC, so nothing was done yet. Look at the new screen and go on from here")
        if (args.get("risky") or self.guard.doubt and self.sends(actions)) and not self.guard.confirm("\n".join(map(self.describe, actions))):
            return self.report([], "the user declined this batch")
        before = self.window
        patience = self.patience(actions) if actions and before and not args.get("finish") else 0
        done = []
        for i, a in enumerate(actions):
            if self.guard.stopped:
                return self.report(done, f"stopped: {self.guard.reason}")
            if self.share():
                return self.report(done, "the user used the PC in between. Look at the new screen and go on from here")
            if not args.get("risky") and self.guard.risky(a, self.name(a)) and not self.guard.confirm(self.describe(a)):
                return self.report(done, f"the user declined: {self.describe(a)}")
            if self.publishes(a) and not self.guard.confirm("post this for everyone? Check it on the screen first", always=True):
                return self.report(done, "the user did not agree to post it. Don't post it in any other way. Ask what to change")
            if not self.trusted(a):
                return self.report(done, f"the user said no to: {self.describe(a)}")
            self.notify(self.describe(a))
            try:
                if a.get("type") == "wait":
                    self.run(a)
                else:
                    with self.guard.quiet():
                        self.run(a)
            except (KeyError, IndexError, ValueError, TypeError) as e:
                return self.report(done, f"action {i} failed: {e}")
            done.append(self.describe(a))
        if patience:
            return self.report(done, settle=0, seen=self.calm(5, before, patience))
        return self.report(done, settle=self.settle)

    def trusted(self, a: dict) -> bool:
        name = self.name(a)
        if a["type"] not in BUTTONS or not TRUST.search(name) or TRUST.search(self.said):
            return True
        reply = self.question(f'Click "{name}"?')
        self.said += " " + reply
        return bool(agreed(reply))

    def command(self, args: dict) -> str:
        if args.get("job"):
            return self.follow(int(args["job"]), args)
        cmd = args["command"]
        code = args.get("language") == "python"
        danger = dangerous(cmd, code)
        if (danger or args.get("risky")) and not self.guard.confirm(f"Run command:\n{cmd}", always=danger):
            return "the user declined this command"
        self.notify(f"command: {cmd[:60]}")
        self.guard.hands = False
        self.failed = False
        note, cmd = ("", cmd) if code else apps.plan(cmd, self.said)
        if note:
            print(note)
            return f"exit code 0\n{note}" if args.get("finish") else f"exit code 0\n{note}\n{self.observe()}"
        opens = not code and OPENS.search(cmd)
        before, scene = (ui.snapshot(), apps.windows()) if opens else (None, [])
        self.jobs.append(shell.python(cmd) if code else shell.powershell(shorten(cmd)))
        self.jobs[-1].title = args.get("title") or "Working"
        out = self.follow(len(self.jobs), args)
        if not opens or not out.startswith("exit code 0"):
            return out
        if args.get("finish"):
            self.failed = not self.changed(scene)
            return f"{out}\nNo window opened or changed yet.\n{self.observe()}" if self.failed else out
        return f"{out}\n{self.observe(self.calm(6, before, 2))}"

    def terminal(self) -> bool:
        front = win32gui.GetForegroundWindow()
        return bool(front) and apps.program(front).lower() in TERMINALS

    def changed(self, scene: list) -> bool:
        end = time.monotonic() + APPEAR
        while apps.windows() == scene:
            if time.monotonic() > end or self.guard.stopped:
                return False
            time.sleep(0.1)
        return True

    def follow(self, number: int, args: dict) -> str:
        if not 0 < number <= len(self.jobs):
            return f"there is no job {number}"
        job = self.jobs[number - 1]
        self.guard.hands = False
        done = job.wait(0 if args.get("stop") else min(float(args.get("timeout", 10)), 60), lambda: self.guard.stopped or self.spoke())
        if not done and (self.guard.stopped or args.get("stop")):
            job.kill()
            return f"job {number} was stopped"
        return job.result() if done else f"job {number} {job.result()}"

    def report(self, done: list[str], note: str = "", settle: float = 0.35, seen: ui.Window | None = None) -> str:
        self.failed = bool(note)
        time.sleep(settle)
        head = f"done: {', '.join(done) or 'nothing'}"
        return "\n".join(filter(None, [head, note, self.observe(seen)]))
