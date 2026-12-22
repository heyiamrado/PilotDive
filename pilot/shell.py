import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import imageio_ffmpeg

from .account import KEYS

PRIVATE = {*KEYS.values()}
NO_WINDOW = 0x08000000
PYTHON = str(Path(sys.executable).with_name("python.exe"))
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
SETUP = f"[Console]::OutputEncoding = [Text.Encoding]::UTF8; Set-Alias ffmpeg '{FFMPEG}'; Set-Alias python '{PYTHON}'; $ProgressPreference = 'SilentlyContinue'; $PSDefaultParameterValues['Invoke-WebRequest:UseBasicParsing'] = $true; "
WAIT = "Invoke-Expression ([IO.StreamReader]::new([Console]::OpenStandardInput(), [Text.Encoding]::UTF8).ReadToEnd())"
FAILED = "\nif (-not $?) { exit 1 }"
POWERSHELL = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", SETUP + WAIT]


class Job:
    def __init__(self, args: list[str], folder: str | None = None, stdin=subprocess.DEVNULL):
        self.folder = folder
        self.title = "Working"
        self.text = None
        handle, name = tempfile.mkstemp(prefix="pilot-")
        self.file = Path(name)
        self.began = time.monotonic()
        self.process = subprocess.Popen(
            args, stdin=stdin, stdout=handle, stderr=subprocess.STDOUT,
            creationflags=NO_WINDOW, cwd=Path.home(), env={k: v for k, v in os.environ.items() if k not in PRIVATE} | {"FFMPEG": FFMPEG},
        )
        os.close(handle)

    @property
    def running(self) -> bool:
        return self.process.poll() is None

    def wait(self, seconds: float, interrupted=lambda: False) -> bool:
        end = time.monotonic() + seconds
        while self.running and time.monotonic() < end and not interrupted():
            time.sleep(0.03)
        if not self.running and self.folder:
            shutil.rmtree(self.folder, ignore_errors=True)
        return not self.running

    def ends(self) -> str:
        text = self.file.read_bytes().decode("utf-8", "replace") if self.text is None else self.text
        return text if len(text) < 8000 else f"{text[:4000]}\n{text[-4000:]}"

    def output(self) -> str:
        if self.text is None:
            ended = not self.running
            text = self.file.read_bytes().decode("utf-8", "replace").strip()[-3000:] or "(no output)"
            if not ended:
                return text
            self.text = text
            try:
                self.file.unlink()
            except PermissionError:
                pass
        return self.text

    def result(self) -> str:
        if self.running:
            return f"still running after {time.monotonic() - self.began:.0f}s, output so far:\n{self.output()}"
        return f"exit code {self.process.returncode}\n{self.output()}"

    def kill(self):
        subprocess.run(["taskkill", "/PID", str(self.process.pid), "/T", "/F"], capture_output=True, creationflags=NO_WINDOW)


    def send(self, command: str):
        self.began = time.monotonic()
        self.process.stdin.write((command + FAILED).encode())
        self.process.stdin.close()


class Spare:
    def __init__(self):
        self.job = None
        self.lock = threading.Lock()

    def prepare(self):
        with self.lock:
            if self.job is None or not self.job.running:
                self.job = Job(POWERSHELL, stdin=subprocess.PIPE)

    def take(self) -> Job:
        with self.lock:
            job, self.job = self.job, None
        return job if job and job.running else Job(POWERSHELL, stdin=subprocess.PIPE)


spare = Spare()


def powershell(command: str) -> Job:
    job = spare.take()
    job.send(command)
    threading.Thread(target=spare.prepare, daemon=True).start()
    return job


def python(code: str) -> Job:
    folder = tempfile.mkdtemp(prefix="pilot-")
    file = Path(folder) / "task.py"
    file.write_text(code, encoding="utf-8")
    return Job([PYTHON, "-X", "utf8", str(file)], folder)
