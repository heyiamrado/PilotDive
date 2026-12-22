import re
import time
import tomllib
from importlib import metadata
from pathlib import Path

import httpx2

from . import settings

API = "https://api.github.com/repos/heyiamrado/PilotDive/releases/latest"
PAGE = "https://github.com/heyiamrado/PilotDive/releases/latest"
PROJECT = Path(__file__).parent.parent / "pyproject.toml"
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


class Updates:
    def __init__(self):
        self.retry = 0.0

    def check(self):
        now, saved = time.time(), settings.load()
        if now < self.retry or not saved.get("updates", True) or abs(now - saved.get("checked", 0)) < DAY:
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
