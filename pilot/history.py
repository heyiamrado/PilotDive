import json
import os
import re
import time
from pathlib import Path

FILE = Path.home() / ".pilot-history.json"
LOG = Path("pilot.log")
KEEP = 100
RECALL = 12


class History:
    def __init__(self, file: Path = FILE):
        self.file = file
        try:
            self.items = json.loads(file.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            self.items = []

    def begin(self, task: str):
        item = {"at": time.strftime("%Y-%m-%d %H:%M"), "task": task, "result": "interrupted before it finished"}
        self.items = (self.items + [item])[-KEEP:]
        self.save()

    def meant(self, goal: str):
        self.items[-1]["goal"] = goal
        self.save()

    def names(self) -> list[str]:
        text = " ".join(f"{i.get('goal', '')} {i['result']}" for i in self.items[-6:])
        return list(dict.fromkeys(re.findall(r"(?<![.!?] )(?<!^)\b[A-Z][\w']+(?: [A-Z][\w']+)*", text)))[-15:]

    def end(self, result: str):
        self.items[-1]["result"] = result
        self.save()

    def save(self):
        draft = self.file.with_suffix(".tmp")
        draft.write_text(json.dumps(self.items, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(draft, self.file)

    def clear(self):
        self.items = []
        self.file.unlink(missing_ok=True)
        if LOG.exists():
            os.truncate(LOG, 0)

    def recap(self) -> str:
        if not self.items:
            return ""
        lines = [f"- {i['at']} Request: {i.get('goal') or i['task']}\n  Result: {i['result']}" for i in self.items[-RECALL:]]
        return (
            "Earlier requests, oldest first. Use them only to understand the new request; "
            "don't redo or resume one unless the user asks:\n" + "\n".join(lines) + "\n\nNew request:\n"
        )
