import hashlib
import os
import re
import shutil
import subprocess
import sys
import time
import tomllib
import zipfile
from importlib import metadata
from pathlib import Path

import httpx2

from . import settings

API = "https://api.github.com/repos/heyiamrado/PilotDive/releases/latest"
PAGE = "https://github.com/heyiamrado/PilotDive/releases/latest"
FILES = "https://github.com/heyiamrado/PilotDive/releases/download/"
PACK = "PilotDive-Update.zip"
ROOT = Path(__file__).parent.parent
PROJECT = ROOT / "pyproject.toml"
WORK = "update"
INSIDE = re.compile(r"(pilot/([\w-]+/)*[\w.-]+|pyproject\.toml|uv\.lock|README\.md|LICENSE|installer/setup\.ps1|assets/logo\.ico)", re.ASCII)
LARGEST = 100_000_000
HOUR = 3600
DAY = 24 * HOUR


def current() -> str:
    try:
        return tomllib.loads(PROJECT.read_text(encoding="utf-8"))["project"]["version"]
    except FileNotFoundError:
        return metadata.version("pilotdive")


def parts(version) -> tuple[int, ...]:
    found = re.fullmatch(r"v?(\d{1,4})\.(\d{1,4})\.(\d{1,4})", str(version), re.ASCII)
    return tuple(map(int, found.groups())) if found else ()


def newer() -> str:
    newest = settings.load().get("newest")
    return newest if parts(newest) > parts(current()) else ""


class FullSetup(Exception):
    pass


def libraries(folder: Path) -> tuple:
    project = tomllib.loads((folder / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    return project["requires-python"], sorted(project["dependencies"]), project.get("optional-dependencies", {})


def locked(folder: Path) -> list[dict]:
    lock = tomllib.loads((folder / "uv.lock").read_text(encoding="utf-8"))
    return [p for p in lock["package"] if p["name"] != "pilotdive"]


def same_libraries(new: Path, old: Path) -> bool:
    return libraries(new) == libraries(old) and (not (old / "uv.lock").exists() or locked(new) == locked(old))


def download(asset: dict, file: Path, show):
    size, digest = asset["size"], asset["digest"]
    if not asset["browser_download_url"].startswith(FILES) or not 0 < size <= LARGEST:
        raise ValueError("the update file is not where it should be")
    found, got = hashlib.sha256(), 0
    with httpx2.stream("GET", asset["browser_download_url"], follow_redirects=True, timeout=30) as reply, file.open("wb") as out:
        reply.raise_for_status()
        for block in reply.iter_bytes(65536):
            got += len(block)
            if got > size:
                break
            found.update(block)
            out.write(block)
            show(got * 100 // size)
    if got != size or digest != f"sha256:{found.hexdigest()}":
        raise ValueError("the update file is damaged")


def unpack(file: Path, folder: Path):
    with zipfile.ZipFile(file) as pack:
        items = pack.infolist()
        if any(not INSIDE.fullmatch(i.filename) for i in items) or sum(i.file_size for i in items) > LARGEST:
            raise ValueError("the update holds files that don't belong to it")
        pack.extractall(folder)


def fetch(show=lambda percent: None, root: Path = ROOT) -> str:
    if not (root / "pyproject.toml").exists() or (root / ".git").exists():
        raise FullSetup
    release = httpx2.get(API, timeout=10).raise_for_status().json()
    asset = next((a for a in release["assets"] if a["name"] == PACK), None)
    if not asset:
        raise FullSetup
    work = root / WORK
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir()
    download(asset, work / PACK, show)
    unpack(work / PACK, work / "new")
    version = tomllib.loads((work / "new" / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    if parts(version) != parts(release["tag_name"]) or parts(version) <= parts(current()):
        raise ValueError("the update has the wrong version")
    if not same_libraries(work / "new", root):
        raise FullSetup
    return version


def swap(root: Path = ROOT):
    helper = root / WORK / "swap.py"
    shutil.copy(Path(__file__).with_name("swap.py"), helper)
    subprocess.Popen([sys.executable, str(helper), str(os.getpid()), *sys.argv[1:]], cwd=root, creationflags=subprocess.DETACHED_PROCESS)


def outcome(root: Path = ROOT) -> str:
    try:
        text = (root / WORK / "result").read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""
    shutil.rmtree(root / WORK, ignore_errors=True)
    return text


class Updates:
    def __init__(self):
        self.retry = 0.0

    def ask(self) -> str:
        settings.save(checked=0)
        self.retry = 0.0
        self.check(True)
        if not settings.load().get("checked"):
            return "I couldn't check for updates. Try again later"
        version = newer()
        settings.save(told=version)
        return f"PilotDive {version} is out. Right-click me to get it" if version else f"You have the newest version, {current()}"

    def check(self, asked: bool = False):
        now, saved = time.time(), settings.load()
        if now < self.retry or not (asked or saved.get("updates", True)) or abs(now - saved.get("checked", 0)) < DAY:
            return
        self.retry = now + HOUR
        try:
            tag = httpx2.get(API, timeout=10).raise_for_status().json()["tag_name"]
        except (httpx2.HTTPError, ValueError, KeyError, TypeError) as e:
            print(f"no update check: {type(e).__name__}")
            return
        if parts(tag):
            settings.save(checked=now, newest=".".join(map(str, parts(tag))))

    def unseen(self) -> str:
        version = newer()
        return version if version != settings.load().get("told") else ""
