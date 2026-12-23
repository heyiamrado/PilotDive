import ctypes
import shutil
import subprocess
import sys
import time
import tomllib
from pathlib import Path

WORK = Path(__file__).resolve().parent
ROOT = WORK.parent
NEW, OLD = WORK / "new", WORK / "old"
LOADS = "import pilot.__main__, pilot.agent, pilot.overlay"
WAIT = 30
kernel32 = ctypes.windll.kernel32
kernel32.OpenProcess.restype = ctypes.c_void_p


def closed(pid: int) -> bool:
    process = kernel32.OpenProcess(0x100000, False, pid)
    return not process or kernel32.WaitForSingleObject(ctypes.c_void_p(process), WAIT * 1000) == 0


def move(source: Path, target: Path):
    target.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(10):
        try:
            source.rename(target)
            return
        except PermissionError:
            if attempt == 9:
                raise
            time.sleep(0.5)


def parts() -> list[str]:
    files = [p.relative_to(NEW) for p in NEW.rglob("*") if p.is_file() and p.relative_to(NEW).parts[0] != "pilot"]
    return ["pilot", *map(str, files)]


def restore(names: list[str]):
    for name in names:
        if not (NEW / name).exists():
            move(ROOT / name, WORK / "failed" / name)
        if (OLD / name).exists():
            move(OLD / name, ROOT / name)


def loads() -> bool:
    test = subprocess.run([sys.executable, "-c", LOADS], cwd=ROOT, timeout=180, creationflags=subprocess.CREATE_NO_WINDOW)
    return test.returncode == 0


def replace() -> str:
    names = parts()
    version = tomllib.loads((NEW / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    try:
        for name in names:
            if (ROOT / name).exists():
                move(ROOT / name, OLD / name)
            move(NEW / name, ROOT / name)
        if loads():
            return f"Updated to PilotDive {version}"
    except (OSError, subprocess.SubprocessError) as e:
        (WORK / "error").write_text(repr(e), encoding="utf-8")
    restore(names)
    return "The update didn't work, so I went back to your old version"


if __name__ == "__main__":
    text = replace() if closed(int(sys.argv[1])) else "The update didn't work. Nothing changed"
    (WORK / "result").write_text(text, encoding="utf-8")
    subprocess.Popen([sys.executable, "-m", "pilot", *sys.argv[2:]], cwd=ROOT, creationflags=subprocess.DETACHED_PROCESS)
