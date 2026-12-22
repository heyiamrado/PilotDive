import base64
import io
import subprocess
from dataclasses import dataclass
from pathlib import Path

import imageio_ffmpeg
import mss
import numpy as np
from PIL import Image, ImageOps

VIDEO = {".mp4", ".mov", ".mkv", ".avi", ".webm", ".wmv", ".m4v"}


@dataclass
class Shot:
    data: str
    scale: float
    left: int
    top: int

    def to_screen(self, x: int, y: int) -> tuple[int, int]:
        return round(self.left + x / self.scale), round(self.top + y / self.scale)


def capture(max_edge: int = 1280) -> Shot:
    with mss.mss() as s:
        mon = s.monitors[1]
        raw = s.grab(mon)
    img = Image.frombytes("RGB", raw.size, raw.rgb)
    return pack(img, max_edge, mon["left"], mon["top"])


def glance() -> np.ndarray:
    with mss.MSS() as s:
        raw = s.grab(s.monitors[1])
    return np.asarray(Image.frombytes("RGB", raw.size, raw.rgb).convert("L").resize((480, 270)), dtype=np.int16)


def differs(before: np.ndarray, now: np.ndarray) -> bool:
    return float((abs(now - before) > 12).mean()) > 0.0006


def pack(img: Image.Image, max_edge: int, left: int = 0, top: int = 0) -> Shot:
    scale = min(1.0, max_edge / max(img.size))
    if scale < 1:
        img = img.resize((max(1, round(img.width * scale)), max(1, round(img.height * scale))))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=88)
    return Shot(base64.b64encode(buf.getvalue()).decode(), scale, left, top)


def file(path: str, max_edge: int = 1024) -> tuple[Shot, str]:
    if Path(path).suffix.lower() in VIDEO:
        img, about = frames(path)
    else:
        img = ImageOps.exif_transpose(Image.open(path))
        about = f"image {img.width}x{img.height}"
    return pack(img.convert("RGB"), max_edge), about


def frames(path: str) -> tuple[Image.Image, str]:
    video = imageio_ffmpeg.read_frames(path)
    info = next(video)
    video.close()
    seconds = info["duration"] or 1
    args = [imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-i", path, "-vf", f"fps=6/{seconds},scale=400:-2,tile=3x2", "-frames:v", "1", "-f", "image2pipe", "-c:v", "png", "-"]
    sheet = subprocess.run(args, capture_output=True, creationflags=0x08000000).stdout
    sound = info.get("audio_codec") or "no sound"
    return Image.open(io.BytesIO(sheet)), f"video {info['source_size'][0]}x{info['source_size'][1]}, {seconds}s, {info['fps']} fps, audio: {sound}; six frames in order, left to right"
