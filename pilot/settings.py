import json
import os
import threading
from pathlib import Path

FILE = Path.home() / ".pilot.json"
LOCK = threading.Lock()


def load() -> dict:
    try:
        found = json.loads(FILE.read_text(encoding="utf-8"))
        return found if isinstance(found, dict) else {}
    except (FileNotFoundError, ValueError):
        return {}


def save(**values):
    with LOCK:
        draft = FILE.with_suffix(".tmp")
        draft.write_text(json.dumps(load() | values), encoding="utf-8")
        os.replace(draft, FILE)
