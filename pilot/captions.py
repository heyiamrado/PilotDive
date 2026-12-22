import json
import queue
import threading

import numpy as np
from vosk import KaldiRecognizer, Model

from .mic import RATE


class Captions:
    def __init__(self, model: Model):
        self.model = model
        self.blocks = queue.Queue()
        self.text = ""
        threading.Thread(target=self.run, daemon=True).start()

    def begin(self):
        self.text = ""
        self.blocks.put(None)

    def feed(self, audio: np.ndarray):
        self.blocks.put(audio)

    def run(self):
        recognizer, done = None, []
        while True:
            audio = self.blocks.get()
            if audio is None:
                recognizer, done = KaldiRecognizer(self.model, RATE), []
                continue
            sound = (np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes()
            if recognizer.AcceptWaveform(sound):
                done.append(json.loads(recognizer.Result()).get("text", ""))
                now = ""
            else:
                now = json.loads(recognizer.PartialResult()).get("partial", "")
            if self.blocks.empty() or self.blocks.queue[0] is not None:
                self.text = " ".join(filter(None, [*done, now]))
