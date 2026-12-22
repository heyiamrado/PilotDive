import collections
import threading
import time

import numpy as np

from . import teach
from .mic import RATE
from .voice import CHECK, LEAD, speaking

TAKES = (
    ['Say "{}"'] * 5
    + ['Now a little quieter: "{}"'] * 3
    + ['Move back a bit and say "{}"'] * 3
    + ['Now quickly: "{}"'] * 3
)
READ = {
    "pilot": [
        "The private pirate was polite, and the class was quiet.",
        "Please buy a pile of pillows and a lot of pie by Friday.",
        "Can you open the browser and check my messages?",
    ],
    "mister": [
        "My sister missed the minister in the mist this morning.",
        "The master told us a mystery story on Easter Monday.",
        "Can you open the browser and check my messages?",
    ],
}
WORD = (0.2, 2.2)
QUIET = 0.5


class Cancelled(Exception):
    pass


class Lesson:
    def __init__(self, name: str, mic, show, finished):
        self.name = name
        self.mic, self.show, self.finished = mic, show, finished
        self.cancelled = False

    def start(self):
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        try:
            takes = [self.word(f"{text.format(self.name.title())}  ({i} of {len(TAKES)})") for i, text in enumerate(TAKES, 1)]
            speech = [self.hear(f'Read aloud: "{text}"', 1.2)[0] for text in READ[self.name]]
            self.show("Learning your voice…")
            teach.learn(self.name, takes, speech)
            self.finished(f"I know your voice now. Try saying {self.name.title()}.")
        except Cancelled:
            self.finished("Voice lesson stopped. Nothing changed.")
        except Exception as e:
            print(f"voice lesson failed: {e!r}")
            self.finished("The voice lesson didn't work. Nothing changed.")

    def word(self, text: str) -> np.ndarray:
        while True:
            audio, length = self.hear(text, QUIET)
            if WORD[0] <= length <= WORD[1]:
                return audio
            self.show(f"Just the word {self.name.title()}, please")
            time.sleep(1.2)

    def hear(self, text: str, silence: float) -> tuple[np.ndarray, float]:
        self.show(text)
        time.sleep(0.25)
        blocks, recent, state = [], collections.deque(maxlen=CHECK * 4), {"first": None, "last": 0}
        done = threading.Event()

        def record(x: np.ndarray, count: int):
            blocks.append(x)
            recent.append(x)
            if len(blocks) % CHECK == 0 and speaking(recent):
                state["last"] = len(blocks)
                state["first"] = state["first"] or max(len(blocks) - CHECK, 0)
            quiet = (len(blocks) - state["last"]) * len(x) / RATE
            if state["first"] is not None and quiet > silence:
                done.set()

        self.mic.tap(record)
        try:
            while not done.wait(0.05):
                if self.cancelled:
                    raise Cancelled
        finally:
            self.mic.untap(record)
        first, last = state["first"], state["last"]
        audio = np.concatenate(blocks[max(0, first - LEAD) : last + 4])
        return audio, (last - first) * len(blocks[0]) / RATE
