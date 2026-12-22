import json
import os
import threading
import time
from pathlib import Path

from . import settings

FILE = Path.home() / ".pilot-cost.json"
LIMIT = 5
PRICES = {
    "haiku-5-5": (0.10, 0.125, 0.20, 0.01, 0.50),
    "sonnet-5": (2, 2.5, 4, 0.10, 10),
    "opus-5": (4, 5, 8, 0.20, 20),
}


def price(model: str, usage) -> float:
    rates = next((r for name, r in PRICES.items() if name in model), PRICES["opus-5"])
    made = usage.cache_creation
    hour = made.ephemeral_1h_input_tokens if made else 0
    short = (usage.cache_creation_input_tokens or 0) - hour
    counts = (usage.input_tokens, short, hour, usage.cache_read_input_tokens or 0, usage.output_tokens)
    return sum(n * rate for n, rate in zip(counts, rates)) / 1e6


def today() -> str:
    return time.strftime("%Y-%m-%d")


def limit() -> float:
    return settings.load().get("limit", LIMIT)


class Spend:
    def __init__(self, file: Path = FILE):
        self.file = file
        self.task = 0.0
        self.lock = threading.Lock()
        try:
            self.days = json.loads(file.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            self.days = {}

    def add(self, model: str, usage):
        cost = price(model, usage)
        with self.lock:
            self.task += cost
            self.days[today()] = self.spent + cost
            draft = self.file.with_suffix(".tmp")
            draft.write_text(json.dumps(self.days, indent=1), encoding="utf-8")
            os.replace(draft, self.file)

    @property
    def spent(self) -> float:
        return self.days.get(today(), 0)

    @property
    def full(self) -> bool:
        most = limit()
        return most > 0 and self.spent >= settings.load().get("raised", {}).get(today(), most)

    def extend(self):
        settings.save(raised={today(): self.spent + limit()})

    def summary(self) -> str:
        month = time.strftime("%Y-%m")
        total = sum(cost for day, cost in self.days.items() if day.startswith(month))
        return f"Cost: ${self.spent:.2f} today · ${total:.2f} this month"
