import ctypes
import json
import os
import re
import time
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

import uiautomation as auto
import win32gui
import win32process

user32, kernel32, dwm = ctypes.windll.user32, ctypes.windll.kernel32, ctypes.windll.dwmapi
START = re.compile(r"^\s*(?:start-process|start|saps)\s+(?:-filepath\s+)?(?P<what>\"[^\"]+\"|'[^']+'|[^\s;]+)(?P<rest>[^;]*)(?:;\s*start-sleep[^;]*)?;?\s*$", re.I)
URL = re.compile(r"https?://[^\s\"']+", re.I)
FRESH = re.compile(r"\b(new window|another|second|new one|incognito|private window|separate)\b", re.I)
SAME = {"calc": "calculator", "vscode": "code", "visualstudiocode": "code", "googlechrome": "chrome", "edge": "msedge", "microsoftedge": "msedge", "word": "winword", "powerpoint": "powerpnt", "terminal": "windowsterminal", "wt": "windowsterminal", "teams": "msteams"}
BROWSERS = ("chrome", "msedge", "brave", "firefox")
PICKER = "Google Chrome"
HIDDEN = {"Program Manager", "Windows Input Experience"}
STATE = Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/User Data/Local State"


@dataclass
class Open:
    hwnd: int
    app: str
    title: str


def key(name: str) -> str:
    plain = re.sub(r"[^a-z0-9]", "", name.lower().split("\\")[-1].split("!")[0].removesuffix(".exe"))
    return SAME.get(plain, plain)


def program(hwnd: int) -> str:
    pid = win32process.GetWindowThreadProcessId(hwnd)[1]
    process = kernel32.OpenProcess(0x1000, False, pid)
    size, path = wintypes.DWORD(500), ctypes.create_unicode_buffer(500)
    kernel32.QueryFullProcessImageNameW(process, 0, path, ctypes.byref(size))
    kernel32.CloseHandle(process)
    return Path(path.value).stem


def windows() -> list[Open]:
    found = []

    def each(hwnd, _):
        title = win32gui.GetWindowText(hwnd)
        if not win32gui.IsWindowVisible(hwnd) or not title or title in HIDDEN or win32gui.GetWindow(hwnd, 4) or win32gui.GetWindowLong(hwnd, -20) & 0x80:
            return True
        cloaked = wintypes.DWORD()
        dwm.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), 4)
        if not cloaked.value:
            app = program(hwnd)
            found.append(Open(hwnd, title if app == "ApplicationFrameHost" else app, title))
        return True

    win32gui.EnumWindows(each, None)
    return found


def summary() -> str:
    rows = [f'{w.app}: "{w.title[:70]}"' for w in windows()[:12]]
    return "Open windows, front first: " + "; ".join(rows) if rows else ""


def find(name: str, loose: bool = True) -> Open | None:
    want, words = key(name), name.lower().strip()
    here = [w for w in windows() if w.title != PICKER]
    return (
        next((w for w in here if key(w.app) == want), None)
        or next((w for w in here if w.title.lower() == words), None)
        or next((w for w in here if loose and len(words) > 3 and (words in w.title.lower() or len(key(w.app)) > 3 and key(w.app) in want)), None)
    )


def switch(window: Open) -> bool:
    if win32gui.IsIconic(window.hwnd):
        win32gui.ShowWindow(window.hwnd, 9)
    for _ in range(5):
        if win32gui.GetForegroundWindow() == window.hwnd:
            return True
        user32.keybd_event(0x12, 0, 0, 0)
        user32.keybd_event(0x12, 0, 2, 0)
        user32.SwitchToThisWindow(window.hwnd, True)
        time.sleep(0.12)
    return win32gui.GetForegroundWindow() == window.hwnd


def tab(window: Open, site: str) -> bool:
    with auto.UIAutomationInitializerInThread():
        for item, _ in auto.WalkControl(auto.ControlFromHandle(window.hwnd), maxDepth=9):
            if item.ControlType == auto.ControlType.TabItemControl and item.ClassName.startswith("Tab") and re.search(rf"\b{re.escape(site)}\b", item.Name, re.I):
                item.GetSelectionItemPattern().Select()
                return True
    return False


def site(url: str) -> str | None:
    parts = urlparse(url)
    names = (parts.hostname or "").removeprefix("www.").split(".")
    return names[0] if len(names) == 2 and parts.path in ("", "/") and not parts.query and names[0] != "google" else None


def profiles() -> str:
    try:
        known = json.loads(STATE.read_text(encoding="utf-8"))["profile"]["info_cache"]
    except (OSError, ValueError, KeyError):
        return ""
    names = ", ".join(f"{p['name']} = {folder}" for folder, p in known.items())
    return f"Chrome profiles, name = FOLDER: {names}. Only to change profile, run: {opener('FOLDER')}\n\n"


def last_profile() -> str:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))["profile"]["last_used"]
    except (OSError, KeyError, json.JSONDecodeError):
        return "Default"


def quoted(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def chrome(url: str = "") -> str:
    return opener(last_profile(), url)


def opener(folder: str, url: str = "") -> str:
    return f"Start-Process chrome -ArgumentList {quoted(f'--profile-directory=\"{folder}\" {url}'.strip())}"


def plan(command: str, said: str = "") -> tuple[str, str]:
    m = START.match(command)
    if not m or FRESH.search(said):
        return "", command
    what, rest = m["what"].strip("\"'"), m["rest"].strip()
    url = URL.search(command)
    if url and (what == url[0] or key(what) in BROWSERS) and "--" not in rest:
        return web(url[0], None if what == url[0] else key(what), command)
    if rest or what.count(":") > 1 or re.search(r":.", what.removeprefix("shell:")):
        return "", command
    name = what.removeprefix("shell:").rstrip(":")
    window = find(name, loose=what.lower().startswith("shell:appsfolder"))
    if window and switch(window):
        return f'{window.app} was already open, so I switched to it: "{window.title}". Its content belongs to the user; make a new tab or document before writing something new.', command
    return "", chrome() if key(name) == "chrome" else command


def web(url: str, browser: str | None, command: str) -> tuple[str, str]:
    here = [w for w in windows() if key(w.app) in ([browser] if browser else BROWSERS) and w.title != PICKER]
    if not here:
        return "", chrome(url) if browser == "chrome" else command
    name = site(url)
    for w in here if name else []:
        if tab(w, name) and switch(w):
            return f"{name} was already open in a tab, so I switched to it.", command
    switch(here[0])
    return "", f"Start-Process {key(here[0].app)} -ArgumentList {quoted(url)}"
