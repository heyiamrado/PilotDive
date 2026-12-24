import sys
from pathlib import Path
from types import ModuleType

import numpy as np

UNUSED = ModuleType("openwakeword.custom_verifier_model")
UNUSED.train_custom_verifier = None
sys.modules.setdefault(UNUSED.__name__, UNUSED)
from openwakeword.utils import AudioFeatures, download_models

from .mic import RATE

FILES = {"pilot": Path.home() / ".pilot-voice.npz", "mister": Path.home() / ".pilot-voice-mister.npz"}
OTHERS = Path(__file__).parent / "others.npz"
SPAN = 4
STEP = 0.08
SEEN = 0.79
COPIES = 16
LEVEL = 0.97
STRICT = 0.985
WARM = 8
rng = np.random.default_rng(7)


def fetch():
    download_models(["features only"])


def ints(x: np.ndarray) -> np.ndarray:
    return (np.clip(x, -1, 1) * 32767).astype(np.int16)


def windows(features: np.ndarray) -> np.ndarray:
    return np.stack([features[i : i + SPAN].ravel() for i in range(len(features) - SPAN + 1)])


def spoken(x: np.ndarray) -> tuple[int, int]:
    size = RATE // 50
    loud = np.sqrt(np.mean(x[: len(x) // size * size].reshape(-1, size) ** 2, axis=1))
    on = np.flatnonzero(loud > max(loud.max() * 0.12, np.median(loud) * 1.5))
    return (on[0] * size, (on[-1] + 1) * size) if len(on) else (0, len(x))


def vary(x: np.ndarray) -> np.ndarray:
    speed = rng.uniform(0.9, 1.1)
    x = np.interp(np.arange(0, len(x) - 1, speed), np.arange(len(x)), x)
    if rng.random() < 0.5:
        room = rng.normal(size=RATE // 6) * np.exp(-np.arange(RATE // 6) / RATE * rng.uniform(25, 60))
        x = x + rng.uniform(0.05, 0.25) * np.convolve(x, room / np.sqrt(np.sum(room**2)))[: len(x)]
    x = x / (np.abs(x).max() + 1e-6) * rng.uniform(0.04, 0.9)
    return x + rng.normal(size=len(x)) * np.abs(x).max() * rng.uniform(0.001, 0.05)


def placed(word: np.ndarray) -> tuple[np.ndarray, float]:
    lead, tail = int(1.3 * RATE), int(0.5 * RATE)
    x = np.zeros(int(2.6 * RATE), np.float32)
    word = word[-(len(x) - lead - tail) :]
    x[lead : lead + len(word)] = word
    return x + rng.normal(size=len(x)) * np.abs(word).max() * rng.uniform(0.001, 0.03), (lead + len(word)) / RATE


class Trainer:
    def __init__(self):
        fetch()
        self.audio = AudioFeatures(inference_framework="onnx")

    def positives(self, takes: list[np.ndarray]) -> np.ndarray:
        clips, ends = [], []
        for take in takes:
            a, b = spoken(take)
            for _ in range(COPIES):
                clip, end = placed(vary(take[max(0, a - 400) : b + 400]))
                clips.append(ints(clip))
                ends.append(end)
        found = self.audio.embed_clips(np.stack(clips), batch_size=64)
        rows = []
        for features, end in zip(found, ends):
            first = round((end + 0.04 - SEEN) / STEP) - SPAN + 1
            rows += [features[i : i + SPAN].ravel() for i in range(first, first + 3) if 0 <= i <= len(features) - SPAN]
        return np.stack(rows)

    def negatives(self, speech: list[np.ndarray]) -> np.ndarray:
        rows = [windows(self.audio._get_embeddings(ints(version))) for x in speech if len(x) > 1.5 * RATE for version in (x, vary(x), vary(x))]
        return np.concatenate(rows)

    def train(self, takes: list[np.ndarray], speech: list[np.ndarray]) -> tuple[np.ndarray, float]:
        from sklearn.linear_model import LogisticRegression

        yes = self.positives(takes)
        no = np.concatenate([self.negatives(speech), np.load(OTHERS)["rows"].astype(np.float32)])
        x = np.concatenate([yes, no])
        middle, spread = x.mean(0), x.std(0) + 1e-6
        model = LogisticRegression(alpha=100, max_iter=300, class_weight="balanced")
        model.fit((x - middle) / spread, np.r_[np.ones(len(yes)), np.zeros(len(no))])
        weights = model.coef_[0] / spread
        return weights.astype(np.float32), float(model.intercept_[0] - middle @ weights)


def scores(rows: np.ndarray, weights: np.ndarray, bias: float) -> np.ndarray:
    return 1 / (1 + np.exp(-np.clip(rows @ weights + bias, -30, 30)))


def learn(name: str, takes: list[np.ndarray], speech: list[np.ndarray]):
    weights, bias = Trainer().train(takes, speech)
    np.savez(FILES[name], weights=weights, bias=bias)


def forget(name: str):
    FILES[name].unlink(missing_ok=True)


def taught() -> dict[str, bool]:
    return {name: file.exists() for name, file in FILES.items()}


class Ear:
    def __init__(self, voices: dict[str, tuple[np.ndarray, float]]):
        self.voices = voices
        self.audio = AudioFeatures(inference_framework="onnx")
        self.blocks = 0
        self.score = 0.0
        self.level = LEVEL

    @classmethod
    def load(cls) -> "Ear | None":
        saved = {name: np.load(FILES[name]) for name, known in taught().items() if known}
        return cls({name: (s["weights"], float(s["bias"])) for name, s in saved.items()}) if saved else None

    def fresh(self):
        self.blocks = 0

    def hears(self, sound: np.ndarray) -> str:
        self.audio(sound)
        self.blocks += 1
        if self.blocks < WARM:
            return ""
        rows = windows(self.audio.feature_buffer[-SPAN - 1 :])
        name, self.score = max(((name, float(scores(rows, *voice).min())) for name, voice in self.voices.items()), key=lambda found: found[1])
        return name if self.score > self.level else ""
