import os
import shutil
import struct
import subprocess
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).parent.parent
HOME = ROOT / "speech"
VERSION = 6
FLOAT32, INT8, FLOAT16 = 0, 1, 4
GENTLE = 0x08000000 | 0x00004000
ROOM = 6e9
job = None


def target(source: Path) -> Path:
    return HOME / f"{source.parent.parent.name.split('--')[-1]}-{source.name[:12]}"


def ready(source: Path) -> Path | None:
    made = target(source)
    return made if (made / "model.bin").exists() else None


def later(source: Path):
    global job
    if shutil.disk_usage(ROOT).free < ROOM:
        return
    python = Path(sys.executable).with_name("python.exe")
    job = subprocess.Popen([python, "-m", "pilot.shrink", str(source)], cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=GENTLE)


def label(text: str) -> bytes:
    raw = text.encode() + b"\0"
    return struct.pack("<H", len(raw)) + raw


def entry(name: str, shape: tuple[int, ...], kind: int, data: bytes) -> bytes:
    return label(name) + struct.pack(f"<B{len(shape)}IBI", len(shape), *shape, kind, len(data)) + data


def halve(rows: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    rows = rows.astype(np.float32)
    peak = np.abs(rows).max(axis=1)
    peak[peak == 0] = 127
    scale = 127 / peak
    return np.rint(rows * scale[:, None]).astype(np.int8), scale


def convert(old, new):
    def number(kind: str) -> int:
        return struct.unpack(f"<{kind}", old.read(struct.calcsize(kind)))[0]

    def name() -> str:
        return old.read(number("H"))[:-1].decode()

    version = number("I")
    if version != VERSION:
        raise ValueError(f"unknown speech file version {version}")
    new.write(struct.pack("<I", version) + label(name()) + struct.pack("<I", number("I")))
    count, place, scaled = number("I"), new.tell(), set()
    new.write(struct.pack("<I", count))
    for _ in range(count):
        title = name()
        shape = tuple(number("I") for _ in range(number("B")))
        kind, data = number("B"), old.read(number("I"))
        if kind == FLOAT16 and len(shape) == 2 and title.endswith("/weight"):
            rows, scale = halve(np.frombuffer(data, np.float16).reshape(shape))
            new.write(entry(title, shape, INT8, rows.tobytes()) + entry(f"{title}_scale", scale.shape, FLOAT32, scale.tobytes()))
            scaled.add(title)
        else:
            new.write(entry(title, shape, kind, data))
    links = [(name(), name()) for _ in range(number("I"))]
    links += [(f"{a}_scale", f"{b}_scale") for a, b in links if b in scaled]
    new.write(struct.pack("<I", len(links)) + b"".join(label(a) + label(b) for a, b in links))
    new.seek(place)
    new.write(struct.pack("<I", count + len(scaled)))


def make(source: Path) -> Path:
    made = target(source)
    if ready(source):
        return made
    draft = made.with_name(f"{made.name}-{os.getpid()}")
    draft.mkdir(parents=True)
    try:
        for file in source.iterdir():
            if file.name != "model.bin":
                shutil.copyfile(file, draft / file.name)
        with open(source / "model.bin", "rb") as old, open(draft / "model.bin", "wb") as new:
            convert(old, new)
        draft.rename(made)
    finally:
        shutil.rmtree(draft, ignore_errors=True)
    return made


def wait():
    if job:
        job.wait()


if __name__ == "__main__":
    make(Path(sys.argv[1]))
