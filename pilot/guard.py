import ctypes
import math
import re
import time
from contextlib import contextmanager

from pynput import keyboard, mouse

from .tools import UNCLEAR

RISKY = re.compile(r"\b(send|delete|remove|pay|purchase|buy|checkout|submit|post|publish|transfer|uninstall|format)\b", re.I)
REST = 2.0
BOX = re.compile(r"\b(write|message|reply|comment|post|share|status|mail)\b", re.I)
PUBLIC = re.compile(r"(re)?(post|publish|tweet)( (now|all|article|video|story|thread|update|to [\w ]+))?|share now", re.I)
RISKY_KEYS = {"delete", "shift+delete"}
CODE_DANGER = re.compile(r"os\.(remove|unlink|rmdir|removedirs|truncate)|\.unlink\(|rmtree|winreg|\beval\(|\bexec\(|os\.system|os\.popen|send2trash", re.I)
PYTHON_DEL = re.compile(r"^\s*del\s+\w[\w, ]*$", re.M)
TRUST = re.compile(r"\b(trust|allow|grant|permit|run anyway|keep anyway|always)\b", re.I)
YES = {"yes", "yeah", "yep", "ok", "okay", "sure", "allow", "go", "continue", "trust", "do", "fine", "approve"}
SURE = {"please", "send", "post", "delete", "it", "that", "this", "now", "thanks", "correct", "right", "exactly", "you", "can", "ahead"}
NO = {"no", "nope", "deny", "don't", "dont", "stop", "cancel", "not"}


def plain(text: str) -> bool:
    return agreed(text) is not None and set(re.findall(r"[a-z']+", text.lower())) <= YES | NO | SURE


def agreed(text: str) -> bool | None:
    words = set(text.lower().replace(",", " ").replace(".", " ").replace("!", " ").split())
    if words & NO:
        return False
    if words & YES:
        return True
    return None
DANGER = re.compile(
    r"remove-item|\brm\b|\bdel\b|\brd\b|rmdir|erase|\bformat(-volume)?\s+[a-z]:|clear-disk|reg\s+delete|remove-itemproperty|"
    r"set-executionpolicy|invoke-expression|\biex\b|uninstall|stop-computer|restart-computer|shutdown|bcdedit|diskpart|"
    r"_api_key|cmdkey|vaultcmd|passwordvault|cred(read|enumerate)|win32cred|keyring|pilotdive/|"
    r"takeown|icacls|net\s+user|set-mppreference|disable-|cipher\s+/w",
    re.I,
)


def dangerous(command: str, python: bool = False) -> bool:
    if python:
        return bool(CODE_DANGER.search(command) or DANGER.search(PYTHON_DEL.sub("", command)))
    return bool(DANGER.search(command))


class Guard:
    def __init__(self, double_tap: float = 0.6, slack: float = 80):
        self.through = lambda on: None
        self.double_tap = double_tap
        self.slack = slack
        self.reason = None
        self.last_esc = 0.0
        self.busy = 0
        self.asking = False
        self.anchor = None
        self.hands = False
        self.touched = 0.0
        self.doubt = False
        self.ask = self.dialog
        self.escape = lambda: None
        self.auto = False

    @property
    def stopped(self) -> bool:
        return self.reason is not None

    def start(self):
        keyboard.Listener(on_press=self.on_key).start()
        mouse.Listener(on_move=self.on_move).start()

    def reset(self):
        self.reason = None
        self.anchor = None
        self.hands = False
        self.touched = 0.0
        self.doubt = False

    def on_key(self, key, injected=False):
        if injected or self.busy or key != keyboard.Key.esc:
            return
        now = time.monotonic()
        if now - self.last_esc < self.double_tap:
            self.reason = "you pressed Esc twice"
            self.escape()
        self.last_esc = now

    def on_move(self, x, y, injected=False):
        if injected or self.busy or self.asking or not self.hands:
            self.anchor = None
        elif self.anchor is None:
            self.anchor = (x, y)
        elif math.dist(self.anchor, (x, y)) > self.slack:
            self.touched = time.monotonic()
            self.anchor = (x, y)

    @property
    def shared(self) -> bool:
        return time.monotonic() - self.touched < REST

    def heed(self, reply: str):
        clear = agreed(reply) and set(re.findall(r"[a-z']+", reply.lower())) <= YES | SURE
        self.doubt = not clear and (self.doubt or agreed(reply) is False or UNCLEAR in reply)

    @contextmanager
    def quiet(self):
        self.hands = True
        self.busy += 1
        self.through(True)
        try:
            yield
        finally:
            time.sleep(0.05)
            self.busy -= 1
            self.through(self.busy > 0)

    def risky(self, action: dict, name: str) -> bool:
        return bool(RISKY.search(name)) or action.get("keys", "").lower() in RISKY_KEYS

    def confirm(self, what: str, always: bool = False) -> bool:
        if self.auto and not always and not self.doubt:
            return not self.stopped
        self.asking = True
        try:
            ok = self.ask(what)
        finally:
            self.asking = False
            self.anchor = None
        self.doubt = self.doubt and not ok
        return ok and not self.stopped

    def dialog(self, what: str) -> bool:
        user32 = ctypes.windll.user32
        window = user32.GetForegroundWindow()
        ok = user32.MessageBoxW(0, f"Allow this action?\n\n{what}", "Pilot", 0x4 | 0x20 | 0x40000) == 6
        user32.SetForegroundWindow(window)
        return ok
