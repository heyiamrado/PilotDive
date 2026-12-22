import ctypes

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QAction, QActionGroup
from PySide6.QtWidgets import QMenu

user32 = ctypes.windll.user32
RECENT = 8
LIMITS = [0, 1, 2, 5, 10, 20]
SHORTCUTS = ["Ctrl+Shift+Space", "F9", "F10"]
STYLE = """
QMenu { background: #2a2668; border: 1px solid #8f93dd; border-radius: 12px; padding: 6px; color: white; font: 500 10pt Poppins, "Khmer UI"; }
QMenu::item { padding: 7px 26px 7px 12px; border-radius: 8px; }
QMenu::item:selected { background: #4d4fb0; }
QMenu::item:disabled { color: #a9abd8; }
QMenu::indicator { width: 8px; height: 8px; margin-left: 8px; border-radius: 4px; }
QMenu::indicator:checked { background: #7ad7f0; }
QMenu::separator { height: 1px; background: #565aa8; margin: 5px 8px; }
"""


def glassy(menu: QMenu) -> QMenu:
    menu.setWindowFlags(menu.windowFlags() | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
    menu.setAttribute(Qt.WA_TranslucentBackground)
    menu.setStyleSheet(STYLE)
    return menu


def short(text: str, size: int = 48) -> str:
    return (text if len(text) <= size else text[: size - 1] + "…").replace("&", "&&")


def price(limit: float) -> str:
    return f"${limit:g}" if limit else "Off"


def keyed(menu: QMenu, title: str, names: list[str], current: str, pick, record):
    keys = menu.addMenu(glassy(QMenu(title, menu))).menu()
    choices = QActionGroup(keys)
    for name in dict.fromkeys([*names, current]):
        action = QAction(name, choices, checkable=True, checked=name == current)
        action.triggered.connect(lambda _, name=name: pick(name))
        keys.addAction(action)
    keys.addSeparator()
    keys.addAction("Set your own…", record)


def build(mics: list[str], current: str | None, shortcut: str, items: list[dict], pick, pick_shortcut, record, clear, mini: bool, resize, leave, routines: dict, start, drop, taught: dict[str, bool], teach, unlearn, facts: list[dict], forget, cost: str, muted: bool, mute, models: list[str], skills: list[dict], unskill, limit: float, pick_limit) -> QMenu:
    menu = glassy(QMenu())
    menu.addAction("Show the full bar" if mini else "Show only the mic", resize)
    menu.addAction("Turn mic on" if muted else "Turn mic off", mute)
    menu.addSeparator()
    sound = menu.addMenu(glassy(QMenu("Microphone", menu))).menu()
    group = QActionGroup(sound)
    missing = [current] if current and current not in mics else []
    for name in [None, *mics, *missing]:
        action = QAction(short(name or "System default") + (" (not connected)" if name in missing else ""), group, checkable=True, checked=name == current)
        action.triggered.connect(lambda _, name=name: pick(name))
        sound.addAction(action)
    voice = menu.addMenu(glassy(QMenu("My voice", menu))).menu()
    for name, known in taught.items():
        voice.addAction(f'Teach "{name.title()}"' + (" again…" if known else "…"), lambda name=name: teach(name))
    voice.addSeparator()
    for name, known in taught.items():
        voice.addAction(f'Forget how I say "{name.title()}"', lambda name=name: unlearn(name)).setEnabled(known)
    keyed(menu, f"Talk shortcut, start and stop ({shortcut})", SHORTCUTS, shortcut, pick_shortcut, record)
    saved = menu.addMenu(glassy(QMenu(f"Routines ({len(routines)})", menu))).menu()
    for name, steps in routines.items():
        one = saved.addMenu(glassy(QMenu(short(name), saved))).menu()
        for step in steps:
            one.addAction(short(step["label"])).setEnabled(False)
        one.addSeparator()
        one.addAction("Run now", lambda name=name: start(name))
        one.addAction("Delete", lambda name=name: drop(name))
    saved.addAction('To add one, say: "When I say start work, open…"').setEnabled(False)
    known = menu.addMenu(glassy(QMenu(f"What I know ({len(facts)})", menu))).menu()
    for item in reversed(facts[-20:]):
        one = known.addMenu(glassy(QMenu(short(item["fact"], 60), known))).menu()
        one.addAction("Forget this", lambda fact=item["fact"]: forget(fact))
    known.addAction('To add one, say: "Remember that…"').setEnabled(False)
    able = menu.addMenu(glassy(QMenu(f"Learned skills ({len(skills)})", menu))).menu()
    for item in reversed(skills[-20:]):
        one = able.addMenu(glassy(QMenu(short(item["when"], 60), able))).menu()
        for line in item["how"]:
            one.addAction(short(line, 90)).setEnabled(False)
        one.addSeparator()
        one.addAction("Delete this skill", lambda when=item["when"]: unskill(when))
    able.addAction("Pilot adds one when it solves a hard task").setEnabled(False)
    past = menu.addMenu(glassy(QMenu(f"History ({len(items)})", menu))).menu()
    for item in reversed(items[-RECENT:]):
        past.addAction(f"{item['at'][5:]}  {short(item['task'])}").setEnabled(False)
    past.menuAction().setEnabled(bool(items))
    menu.addSeparator()
    menu.addAction("Clear history", clear).setEnabled(bool(items))
    most = menu.addMenu(glassy(QMenu(f"Daily limit ({price(limit)})", menu))).menu()
    prices = QActionGroup(most)
    for value in sorted({*LIMITS, limit}):
        action = QAction(price(value), prices, checkable=True, checked=value == limit)
        action.triggered.connect(lambda _, value=value: pick_limit(value))
        most.addAction(action)
    for line in [*models, cost]:
        menu.addAction(line).setEnabled(False)
    menu.addAction("Close Pilot", leave)
    return menu


def show(menu: QMenu, corner: QPoint):
    before = user32.GetForegroundWindow()
    menu.popup(corner - QPoint(menu.sizeHint().width(), menu.sizeHint().height()))
    window = int(menu.winId())
    user32.SetForegroundWindow(window)
    menu.aboutToHide.connect(lambda: user32.GetForegroundWindow() == window and user32.SetForegroundWindow(before))
