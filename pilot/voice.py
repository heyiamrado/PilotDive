import collections
import importlib.util
import os
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from faster_whisper import WhisperModel
from faster_whisper.utils import download_model
from faster_whisper.vad import get_vad_model

from . import shrink
from .mic import RATE, Microphone

LEAD = 12
CHECK = 4
BANDS = 28
EDGES = np.unique(np.geomspace(3, 160, BANDS + 1).astype(int))
UNSURE = -0.3
FAR = 0.18
TAIL = 22
CALL = 62
HASTE = 2.5
GPU = ("large-v3", "cuda", "int8_float16")
CPU = ("small", "cpu", "int8")
WORDS = ["Pilot", "Claude", "claude.ai", "Claude Code", "ChatGPT", "Google", "VS Code", "Chrome", "Telegram", "Messenger", "Facebook", "YouTube", "Gmail", "GitHub", "repository", "Issues tab", "pull requests", "Notepad", "terminal"]


def fetch(size: str) -> Path:
    if os.path.isdir(size):
        return Path(size)
    try:
        return Path(download_model(size, local_files_only=True))
    except FileNotFoundError:
        return Path(download_model(size))


def quickest(source: Path, device: str, kind: str) -> WhisperModel:
    small = shrink.ready(source)
    if small:
        try:
            return WhisperModel(str(small), device=device, compute_type=kind)
        except (RuntimeError, ValueError, OSError) as e:
            print(f"the small speech file doesn't work, using the full one: {e}")
    model = WhisperModel(str(source), device=device, compute_type=kind)
    if small:
        shutil.rmtree(small, ignore_errors=True)
    if source.parent.name == "snapshots":
        shrink.later(source)
    return model


def open_model(size: str, device: str, kind: str) -> WhisperModel:
    model = quickest(fetch(size), device, kind)
    list(model.transcribe(np.zeros(RATE, np.float32), language="en")[0])
    return model


def load(size: str | None = None) -> WhisperModel:
    get_vad_model()
    blas = importlib.util.find_spec("nvidia.cublas") if importlib.util.find_spec("nvidia") else None
    if blas:
        os.environ["PATH"] = str(Path(blas.submodule_search_locations[0]) / "bin") + os.pathsep + os.environ["PATH"]
        try:
            return open_model(size or GPU[0], *GPU[1:])
        except (RuntimeError, ValueError, OSError) as e:
            print(f"speech runs on the CPU: {e}")
    return open_model(size or CPU[0], *CPU[1:])


class Listener:
    def __init__(self, on_text, mic: Microphone, size: str | None = None, language: str = "en", words: list[str] = (), screen=lambda: [], silence: float = 1.5, limit: float = 30):
        self.on_text = on_text
        self.mic = mic
        self.language = language
        self.words = [*WORDS, *words]
        self.learned = lambda: []
        self.screen = screen
        self.silence = silence
        self.limit = limit
        self.model = ThreadPoolExecutor(1).submit(load, size)
        self.eyes = ThreadPoolExecutor(1)
        self.ears = ThreadPoolExecutor(1)
        self.early = None
        self.seen = None
        self.score = 0.0
        self.live = None
        self.bands = np.zeros(len(EDGES) - 1)
        self.active = False
        self.busy = False
        self.stopped = time.monotonic()

    def toggle(self):
        if self.active:
            self.finish()
        elif not self.busy:
            self.start()

    @property
    def sure(self) -> bool:
        return self.score > UNSURE

    @property
    def hasty(self) -> bool:
        return self.active and not self.heard and time.monotonic() - self.began < HASTE

    def cancel(self):
        if self.mic.untap(self.record):
            self.active = False
            self.bands = np.zeros_like(self.bands)

    def start(self, since: int | None = None, said: bool = False):
        self.seen = self.eyes.submit(self.screen)
        self.recent = collections.deque(maxlen=CHECK * 4)
        self.count = 0
        self.heard = said
        self.woken = since is not None
        self.quiet = 0.0
        self.last = 0
        self.early = None
        self.peak = 0.0
        self.began = time.monotonic()
        self.frames = []
        self.active = True
        if self.live:
            self.live.begin()
        keep = LEAD if since is None else self.mic.count - since
        lead = self.mic.tap(self.record, self.mic.count - max(keep, CALL if self.woken else 0))
        if self.woken and lead:
            self.peak = max(self.peak, max(loudness(lead[i : i + CHECK]) for i in range(0, len(lead), CHECK)))
        lead = lead[-keep:] if keep > 0 else []
        self.frames[:0] = lead
        if self.live and lead:
            self.live.feed(np.concatenate(lead))

    def record(self, x: np.ndarray, count: int):
        self.frames.append(x)
        self.recent.append(x)
        self.count += 1
        if self.live:
            self.live.feed(x)
        self.bands = 0.55 * self.bands + 0.45 * spectrum(x)
        self.quiet += len(x) / RATE
        if self.count % CHECK == 0 and self.near():
            self.heard = True
            self.quiet = 0.0
            self.last = self.count
        if self.last and self.count == self.last + TAIL:
            self.early = self.last, self.ears.submit(self.text, np.concatenate(self.frames), self.seen)
        elapsed = time.monotonic() - self.began
        if (self.heard and self.quiet > self.silence) or elapsed > self.limit or (not self.heard and elapsed > (4 if self.woken else 8)):
            self.finish()

    def near(self) -> bool:
        level = loudness(list(self.recent)[-CHECK:])
        if level < FAR * self.peak or not speaking(self.recent):
            return False
        self.peak = max(self.peak, level)
        return True

    def process(self, since: int):
        self.start(since, True)
        self.finish()

    def finish(self):
        if not self.mic.untap(self.record):
            return
        self.stopped = time.monotonic()
        self.busy = True
        self.active = False
        self.bands = np.zeros_like(self.bands)
        threading.Thread(target=self.transcribe, daemon=True).start()

    def transcribe(self):
        text = ""
        try:
            if self.heard or self.woken:
                text, self.score = self.result()
        finally:
            self.busy = False
            self.on_text(text)

    def result(self) -> tuple[str, float]:
        if self.early and self.early[0] == self.last:
            return self.early[1].result()
        extra = self.count - self.last - TAIL if self.last else 0
        return self.ears.submit(self.text, np.concatenate(self.frames[: len(self.frames) - max(0, extra)]), self.seen).result()

    def check(self, audio: np.ndarray) -> str:
        return self.ears.submit(self.word, audio).result()

    def word(self, audio: np.ndarray) -> str:
        segments, _ = self.model.result().transcribe(audio, language="en", temperature=0.0, beam_size=5, condition_on_previous_text=False, without_timestamps=True, max_new_tokens=20)
        return " ".join(s.text.strip() for s in segments)

    def names(self, seen) -> list[str]:
        try:
            return seen.result(timeout=0.5)
        except Exception as e:
            print(f"no names from the screen: {e!r}")
            return []

    def text(self, audio: np.ndarray, seen) -> tuple[str, float]:
        prompt = [*self.names(seen), *self.words, *self.learned()]
        segments, _ = self.model.result().transcribe(
            audio, language=None if self.language == "auto" else self.language, vad_filter=True, temperature=0.0, beam_size=5,
            initial_prompt=", ".join(prompt) + ".", condition_on_previous_text=False, without_timestamps=True, max_new_tokens=200,
        )
        segments = list(segments)
        text = " ".join(s.text.strip() for s in segments).strip()
        if echo(text, prompt):
            print(f"ignored an echo of the screen: {text[:80]}")
            return "", -1.0
        return text, min((s.avg_logprob for s in segments), default=0.0)


def echo(text: str, prompt: list[str]) -> bool:
    parts = [p.strip(" .!?").lower() for p in text.split(",") if p.strip(" .!?")]
    known = {p.lower() for p in prompt}
    return len(parts) > 2 and sum(p in known for p in parts) > 0.6 * len(parts)


def speaking(blocks) -> bool:
    return bool(get_vad_model()(np.concatenate(blocks))[-CHECK:].max() > 0.5)


def loudness(blocks) -> float:
    return float(np.sqrt(np.mean(np.concatenate(blocks) ** 2)))


def spectrum(x: np.ndarray) -> np.ndarray:
    mags = np.abs(np.fft.rfft(x * np.hanning(len(x)))) / len(x)
    bands = np.array([mags[a:b].mean() for a, b in zip(EDGES[:-1], EDGES[1:])])
    return np.clip((20 * np.log10(bands + 1e-9) + 75) / 45, 0, 1)
