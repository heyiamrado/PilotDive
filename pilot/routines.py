import difflib
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import agent, apps, shell
from .guard import dangerous
from .hearing import APPS
from .tools import UNCLEAR

FILE = Path.home() / ".pilot-routines.json"
FILLER = set("please can could you would i me my our us the a an to let lets now run do routine hey pilot ok okay just want".split())
CLOSE = 0.86
LOOSE = 0.76


def finish(job: shell.Job, desktop) -> str:
    return job.result() if job.wait(10, lambda: desktop.guard.stopped) else "exit code 0\nstill running"


def start(command: str, desktop) -> str:
    note, command = apps.plan(command)
    return f"exit code 0\n{note}" if note else finish(shell.powershell(command), desktop)


def core(text: str) -> str:
    words = re.sub(r"[^\w\s]", "", text.replace(UNCLEAR, "").lower()).split()
    return " ".join(w for w in words if w not in FILLER)


def other(said: str, name: str) -> bool:
    return bool((set(said.split()) - set(name.split())) & APPS)


def slip(said: str, name: str) -> bool:
    heard, real = said.split(), name.split()
    wrong = [(a, b) for a, b in zip(heard, real) if a != b]
    return len(heard) == len(real) > 1 and len(wrong) == 1 and all(a[0] == b[0] or a[-1] == b[-1] for a, b in wrong)


class Routines:
    def __init__(self, file: Path = FILE):
        self.file = file
        try:
            self.items = json.loads(file.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            self.items = {}

    def match(self, text: str) -> str | None:
        said = core(text)
        score = lambda name: difflib.SequenceMatcher(None, said, core(name)).ratio()
        best = max(self.items, key=score, default=None)
        if not best or other(said, core(best)):
            return None
        near = UNCLEAR in text and score(best) >= LOOSE and slip(said, core(best))
        return best if near or score(best) >= CLOSE else None

    def save(self, name: str, steps: list[dict]) -> str:
        if not core(name):
            return "not saved: the name needs a clear word"
        if not steps or any(not (s.get("command") or s.get("task")) for s in steps):
            return "not saved: every step needs a command or a task"
        self.items[self.match(name) or name.lower().strip()] = steps
        self.write()
        found = self.match(name)
        return f'Saved. Say "{found}" for: {", ".join(s["label"] for s in self.items[found])}'

    def delete(self, name: str) -> str:
        found = self.match(name)
        if not found:
            return f"no routine called {name}"
        del self.items[found]
        self.write()
        return f"deleted {found}"

    def write(self):
        draft = self.file.with_suffix(".tmp")
        draft.write_text(json.dumps(self.items, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(draft, self.file)

    def recap(self) -> str:
        if not self.items:
            return ""
        return f"Saved routines (information only): {json.dumps(self.items, ensure_ascii=False)}\n\n"

    def open(self, name: str, desktop) -> tuple[list[str], list[str]]:
        steps = self.items[name]
        commands = [s for s in steps if s.get("command")]
        with ThreadPoolExecutor(4) as pool:
            running = [(s, None if dangerous(s["command"]) else pool.submit(start, s["command"], desktop)) for s in commands]
            results = [(s, job.result() if job else desktop.command({"command": s["command"], "finish": "yes"})) for s, job in running]
        opened = [s["label"] for s, out in results if out.startswith("exit code 0")]
        todo = [s["task"] for s in steps if not s.get("command")]
        todo += [f"{s['label']} (this command failed: {s['command']}: {out[:200]})" for s, out in results if not out.startswith("exit code 0") and "declined" not in out and "stopped" not in out]
        return opened, todo


def run(name: str, routines: Routines, provider, desktop, history, max_steps: int, inbox, log) -> str:
    desktop.guard.reset()
    log(f"Routine: {name}")
    opened, todo = routines.open(name, desktop)
    ready = f"Ready: {', '.join(opened)}." if opened else ""
    if todo and not desktop.guard.stopped:
        rest = agent.run("Do these steps in order: " + "; ".join(todo), provider, desktop, history, max_steps, inbox, log, agreed=True)
        return f"{ready} {rest}".strip()
    history.begin(name)
    history.end(ready or "Nothing was opened.")
    return ready or "Nothing was opened."
