import collections
import difflib
import json
import re
import queue
import threading

import numpy as np
from faster_whisper.vad import get_vad_model
from vosk import KaldiRecognizer, Model, SetLogLevel

from .mic import BLOCK, RATE, Microphone
from . import settings
from .teach import LEVEL, STRICT, Ear

JOIN = 3
BACK = 11
HEARD = 45
SURE = 0.99
ALIKE = re.compile(r"\b(p[aeiy]+l\w{0,3}|pie?|by,? lot|(hi|hey|high),? l\w{1,3}|mister|mr|what'?s that|what the)\b", re.I)
NAME = "pilot"
TITLE = "mister"
GREET = {"hey", "hi", "hello", "ok", "okay"}
WORDS = """the a an and or but so to of in on at for with from by up down out off over can you i me my we our he she her him
it they them this that these those is are was were be been am do does did have has had will would could should please open
close send message play music video window tab browser chrome notepad youtube telegram facebook search type click go back next
stop start turn volume sound make get give take put let see look find show tell ask call say what where when why how who which
yes no okay ok hey hi hello thanks thank good great nice new old one two three some all more lot lots very really just now then
today later here there table market traffic people pass pillow pay polite plot pile pie light high island violet private pirate
pilates pilot mister miss missed mist misty master minister sister mystery monster""".split()
GRAMMAR = json.dumps(sorted(set(WORDS)) + ["[unk]"])
NOT_NAME = {"plot", "pilots'"}
TITLES = {"mister", "mr", "mista", "meester"}


TAILS = {"lot", "lots", "let", "lit", "late", "light"}


def near(word: str) -> bool:
    return word.startswith("p") and word not in NOT_NAME and difflib.SequenceMatcher(None, word, NAME).ratio() >= 0.72


def pair(first: str, second: str) -> bool:
    return first.startswith("p") and len(first) <= 3 and second in TAILS


def called(text: str) -> bool:
    words = text.split()
    first = next((w for w in words if w not in GREET), "")
    return NAME in words or first == TITLE


def strip_name(text: str) -> str | None:
    tokens = list(re.finditer(r"[A-Za-z']+", text))
    first = next((m for m in tokens if m.group().lower() not in GREET), None)
    if first and first.group().lower() in TITLES:
        return text[first.end():].lstrip(" ,.!?;:-")
    for i, m in enumerate(tokens):
        word = m.group().lower()
        nxt = tokens[i + 1] if i + 1 < len(tokens) else None
        single = near(word)
        if single or (nxt and pair(word, nxt.group().lower())):
            end = m.end() if single else nxt.end()
            if i <= 2:
                return text[end:].lstrip(" ,.!?;:-")
            return (text[:m.start()] + text[end:]).strip()
    return None


def voiced(blocks) -> bool:
    return bool(get_vad_model()(np.concatenate(blocks)).max() > 0.4)


class Wake:
    def __init__(self, on_wake, paused, mic: Microphone, check=lambda audio: NAME):
        self.check = check
        SetLogLevel(-1)
        self.model = Model(lang="en-us")
        self.on_wake = on_wake
        self.paused = paused
        self.mic = mic
        self.blocks = queue.Queue()
        self.since = 0
        self.recent = collections.deque(maxlen=HEARD)
        self.by_ear = 0.0
        self.listen(Ear.load())
        self.fresh()

    def listen(self, ear: Ear | None):
        if ear:
            ear.level = settings.load().get("strict", LEVEL)
        self.ear = ear

    def wrong(self):
        if self.ear and self.by_ear:
            self.ear.level = min(STRICT, max(self.ear.level, self.by_ear + 0.002))
            settings.save(strict=self.ear.level)
            print(f"false wake, voice level now {self.ear.level:.3f}")
        self.by_ear = 0.0

    def fresh(self):
        self.seen = 0
        self.recognizer = KaldiRecognizer(self.model, RATE, GRAMMAR)
        if self.ear:
            self.ear.fresh()

    def start(self):
        threading.Thread(target=self.run, daemon=True).start()
        self.mic.tap(lambda block, count: self.blocks.put((block, count)))

    def run(self):
        while True:
            parts = [self.blocks.get() for _ in range(JOIN)]
            count = parts[-1][1]
            if self.paused():
                self.fresh()
                self.since = count
                continue
            self.recent.extend(p[0] for p in parts)
            audio = (np.clip(np.concatenate([p[0] for p in parts]), -1, 1) * 32767).astype(np.int16)
            ear = self.ear
            name = ear.hears(audio) if ear else ""
            if name and not voiced(self.recent):
                continue
            if name:
                self.since = max(self.since, count - BACK)
                if ear.score < SURE and not self.confirmed(ear.score):
                    self.fresh()
                    continue
                self.fire(name, False, f"your voice {ear.score:.3f}")
                self.by_ear = ear.score
                self.since = count
                continue
            if self.recognizer.AcceptWaveform(audio.tobytes()):
                text = json.loads(self.recognizer.Result()).get("text", "")
                self.seen = 0
                if called(text):
                    self.fire(text, True)
                self.since = count
                continue
            text = json.loads(self.recognizer.PartialResult()).get("partial", "")
            self.seen = self.seen + 1 if called(text) else 0
            if self.seen >= 2:
                self.fire(text, False)
                self.since = count

    def confirmed(self, score: float) -> bool:
        try:
            text = self.check(np.concatenate(self.recent))
        except RuntimeError as e:
            print(f"wake check failed: {e}")
            return True
        good = strip_name(text) is not None or bool(ALIKE.search(text))
        print(f"voice {score:.3f} {'confirmed' if good else 'ignored'}: {text}")
        return good

    def fire(self, text: str, ended: bool, by: str = "general model"):
        print(f"wake candidate: {text} ({by})")
        self.by_ear = 0.0
        self.fresh()
        self.on_wake(self.since, text, ended)
