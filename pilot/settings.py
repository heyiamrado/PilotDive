import json
from pathlib import Path

FILE = Path.home() / ".pilot.json"


def load() -> dict:
    try:
        return json.loads(FILE.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save(**values):
    FILE.write_text(json.dumps(load() | values))
