import collections
import ctypes
import threading
import time

import numpy as np
import sounddevice as sd

RATE = 16000
BLOCK = 512
KEEP = 16 * RATE // BLOCK
API = "Windows DirectSound"


def names() -> list[str]:
    api = next(a for a in sd.query_hostapis() if a["name"] == API)
    devices = [sd.query_devices(i) for i in api["devices"]]
    return [d["name"] for d in devices if d["max_input_channels"] and not d["name"].startswith("Primary")]


def plugged() -> int:
    return ctypes.windll.winmm.waveInGetNumDevs()


class Microphone:
    def __init__(self, name: str | None, changed=lambda found: None):
        self.name = name
        self.changed = changed
        self.found = True
        self.stream = None
        self.count = 0
        self.past = collections.deque(maxlen=KEEP)
        self.users = []
        self.lock = threading.Lock()
        self.opening = threading.Lock()
        self.heard = time.monotonic()

    def start(self):
        self.open()
        threading.Thread(target=self.watch, daemon=True).start()

    def use(self, name: str | None):
        self.name = name
        self.found = True
        self.open()

    def open(self):
        with self.opening:
            if self.stream:
                self.stream.close()
                self.stream = None
            sd._terminate()
            sd._initialize()
            self.devices = plugged()
            self.heard = time.monotonic()
            found = self.name is None or self.connect(f"{self.name}, {API}")
            if not found or self.name is None:
                self.connect(None)
        if found != self.found:
            self.found = found
            self.changed(found)

    def connect(self, device: str | None) -> bool:
        try:
            self.stream = sd.InputStream(device=device, samplerate=RATE, channels=1, dtype="float32", blocksize=BLOCK, callback=self.hear)
            self.stream.start()
            return True
        except (ValueError, sd.PortAudioError) as e:
            print(f"can't open {device or 'the default microphone'}: {e}")
            return False

    def watch(self):
        while True:
            time.sleep(0.5)
            silent = time.monotonic() - self.heard > 1.5
            if silent or plugged() != self.devices:
                self.open()

    def hear(self, data, frames, at, status):
        block = data[:, 0].copy()
        self.heard = time.monotonic()
        with self.lock:
            self.past.append(block)
            self.count += 1
            users = [(u, self.count) for u in self.users]
        for user, count in users:
            user(block, count)

    def tap(self, user, since: int | None = None) -> list[np.ndarray]:
        with self.lock:
            self.users.append(user)
            back = min(self.count - since, len(self.past)) if since is not None else 0
            return list(self.past)[len(self.past) - back:]

    def untap(self, user) -> bool:
        with self.lock:
            if user not in self.users:
                return False
            self.users.remove(user)
            return True
