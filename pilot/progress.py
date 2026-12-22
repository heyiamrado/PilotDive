import re
import threading
import time
from dataclasses import dataclass
from pathlib import Path

DOWNLOADS = Path.home() / "Downloads"
PARTIAL = {".crdownload", ".part", ".partial", ".opdownload"}
PERCENT = re.compile(r"(\d{1,3})(?:\.\d+)?\s?%")
SIZES = re.compile(r"([\d.]+)\s*([KMG]?)i?B\s*/\s*([\d.]+)\s*([KMG]?)i?B", re.I)
CLOCK = r"(\d+):(\d+):(\d+(?:\.\d+)?)"
UNIT = {"": 1, "K": 1e3, "M": 1e6, "G": 1e9}
PATIENCE = 4
SHOW_AFTER = 1.5


@dataclass
class Item:
    label: str
    detail: str
    part: float | None = None


def seconds(clock: tuple) -> float:
    h, m, s = map(float, clock)
    return h * 3600 + m * 60 + s


def part(text: str) -> float | None:
    length = re.findall(rf"Duration: {CLOCK}", text)
    now = re.findall(rf"time={CLOCK}", text)
    if length and now and len(length) == 1 and seconds(length[0]):
        return min(seconds(now[-1]) / seconds(length[0]), 1)
    recent = text[-400:]
    sizes = SIZES.findall(recent)
    if sizes:
        done, a, whole, b = sizes[-1]
        whole = float(whole) * UNIT[b.upper()]
        return min(float(done) * UNIT[a.upper()] / whole, 1) if whole else None
    found = [int(p) for p in PERCENT.findall(recent) if int(p) <= 100]
    return found[-1] / 100 if found else None


def size(n: float) -> str:
    return f"{n / 1e9:.1f} GB" if n >= 1e9 else f"{n / 1e6:.1f} MB" if n >= 1e6 else f"{n / 1e3:.0f} KB"


def clock(s: float) -> str:
    return f"{int(s)}s" if s < 60 else f"{int(s // 60)}m {int(s % 60):02}s"


class Progress:
    def __init__(self, jobs, folder: Path = DOWNLOADS):
        self.jobs, self.folder = jobs, folder
        self.items = []
        self.seen = {}

    def start(self):
        threading.Thread(target=self.watch, daemon=True).start()

    def watch(self):
        while True:
            try:
                self.items = self.downloads() + self.running()
            except OSError as e:
                print(f"progress: {e}")
            time.sleep(0.5)

    def downloads(self) -> list[Item]:
        now, items, here = time.monotonic(), [], {}
        for file in self.folder.iterdir() if self.folder.exists() else []:
            if file.suffix.lower() not in PARTIAL:
                continue
            try:
                got = file.stat().st_size
            except FileNotFoundError:
                continue
            old, grew, speed = self.seen.get(file, (got, 0, 0))
            if got > old:
                speed = 0.6 * speed + 0.4 * (got - old) / 0.5 if speed else (got - old) / 0.5
                grew = now
            here[file] = (got, grew, speed)
            if grew and now - grew < PATIENCE:
                name = "Downloading" if file.stem.startswith("Unconfirmed") else f"Downloading {file.stem}"
                items.append(Item(name, f"{size(got)} · {size(speed)}/s"))
        self.seen = here
        return items

    def running(self) -> list[Item]:
        items = []
        for job in self.jobs():
            took = time.monotonic() - job.began
            if job.running and took > SHOW_AFTER:
                done = part(job.ends())
                items.append(Item(job.title, f"{done:.0%}" if done is not None else clock(took), done))
        return items
