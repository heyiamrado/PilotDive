import ctypes

import mss
from PySide6.QtCore import QPoint, QRectF, Qt
from PySide6.QtGui import QAction, QActionGroup, QColor, QFont, QIcon, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QApplication, QMenu

from . import account, settings, teach, updates
from .glass import Glass, css, paint_glass, paint_rim
from .plancard import alone
from .mic import names
from .shortcut import shown
from .spend import Spend, limit

user32 = ctypes.windll.user32
RECENT = 8
LIMITS = [0, 1, 2, 5, 10, 20]
SHORTCUTS = ["Ctrl+Shift+Space", "F9", "F10"]
RADIUS = 16
ICON = 18
STYLE = """
QMenu {{ background: transparent; border: none; padding: 8px; color: {ink}; font: 500 10pt Poppins, "Khmer UI"; }}
QMenu::item {{ background: transparent; padding: 8px 28px 8px 12px; border-radius: 10px; }}
QMenu::item:selected {{ background: {touch}; }}
QMenu::item:disabled {{ color: {soft}; }}
QMenu::icon {{ padding-left: 10px; }}
QMenu::indicator {{ width: 8px; height: 8px; margin-left: 10px; border-radius: 4px; }}
QMenu::indicator:checked {{ background: #308cff; }}
QMenu::separator {{ height: 1px; background: {line}; margin: 6px 10px; }}
"""


def drawn(glyph: str, color: QColor, ratio: float) -> QIcon:
    image = QPixmap(round(ICON * ratio), round(ICON * ratio))
    image.setDevicePixelRatio(ratio)
    image.fill(Qt.transparent)
    p = QPainter(image)
    font = QFont("Segoe MDL2 Assets")
    font.setPixelSize(ICON - 2)
    p.setFont(font)
    p.setPen(color)
    p.drawText(QRectF(0, 0, ICON, ICON), Qt.AlignCenter, glyph)
    p.end()
    return QIcon(image)


class Pane(QMenu):
    def __init__(self, title: str = "", parent: QMenu | None = None):
        super().__init__(title, parent)
        self.setWindowFlags(self.windowFlags() | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.glass = Glass(least=0.3, most=0.82, blur=9)
        self.glyphs = {}
        self.dress()

    def dress(self):
        color = self.glass.color
        self.setStyleSheet(STYLE.format(ink=css(color(245)), soft=css(color(200)), touch=css(color(45)), line=css(color(50))))
        for action, glyph in self.glyphs.items():
            action.setIcon(drawn(glyph, color(230), self.devicePixelRatioF()))

    def mark(self, action: QAction, glyph: str) -> QAction:
        self.glyphs[action] = glyph
        action.setIconVisibleInMenu(True)
        action.setIcon(drawn(glyph, self.glass.color(230), self.devicePixelRatioF()))
        return action

    def pane(self, title: str, glyph: str = "") -> "Pane":
        inner = Pane(title, self)
        action = self.addMenu(inner)
        if glyph:
            self.mark(action, glyph)
        return inner

    def say(self, text: str):
        self.addAction(text).setEnabled(False)

    def outline(self, inset: float) -> QPainterPath:
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()).adjusted(inset, inset, -inset, -inset), RADIUS - inset, RADIUS - inset)
        return path

    def showEvent(self, event):
        ratio = self.devicePixelRatioF()
        g = self.geometry()
        box = {"left": round(g.x() * ratio), "top": round(g.y() * ratio), "width": round(g.width() * ratio), "height": round(g.height() * ratio)}
        try:
            with mss.mss() as grabber:
                raw = grabber.grab(box)
            self.glass.show(tuple(raw.size), raw.rgb, RADIUS, ratio)
        except mss.ScreenShotError as e:
            print(f"menu without glass: {e!r}")
            self.glass.veil = self.glass.most
        self.dress()
        super().showEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        paint_glass(p, self.glass, self.outline)
        paint_rim(p, self.outline)
        p.end()
        super().paintEvent(event)


def short(text: str, size: int = 48) -> str:
    return (text if len(text) <= size else text[: size - 1] + "…").replace("&", "&&")


def price(value: float) -> str:
    return f"${value:g}" if value else "Off"


def choose(menu: QMenu, choices: list[tuple], current, pick):
    group = QActionGroup(menu)
    for text, value in choices:
        action = QAction(text, group, checkable=True, checked=value == current)
        action.triggered.connect(lambda _, value=value: pick(value))
        menu.addAction(action)


def voice(menu: Pane, bar):
    mics = names()
    lost = [bar.mic.name] if bar.mic.name and bar.mic.name not in mics else []
    choices = [("System default", None), *((short(n), n) for n in mics), *((f"{short(n)} (not connected)", n) for n in lost)]
    choose(menu.pane("Microphone", "\ue720"), choices, bar.mic.name, bar.pick_mic)
    mine = menu.pane("My voice", "\ue77b")
    taught = teach.taught()
    for name, known in taught.items():
        mine.addAction(f'Teach "{name.title()}"' + (" again…" if known else "…"), lambda name=name: bar.teach(name))
    mine.addSeparator()
    for name, known in taught.items():
        mine.addAction(f'Forget how I say "{name.title()}"', lambda name=name: bar.unlearn(name)).setEnabled(known)
    keys = menu.pane(f"Talk shortcut ({shown(bar.keys.name)})", "\ue765")
    keys.say("Starts and stops listening")
    choose(keys, [(shown(n), n) for n in dict.fromkeys([*SHORTCUTS, bar.keys.name])], bar.keys.name, bar.pick_shortcut)
    keys.addSeparator()
    keys.addAction("Set your own…", bar.record_shortcut)


def memory(menu: Pane, bar):
    routines, skills, facts = bar.routines.items, bar.skills.items, bar.memory.items
    saved = menu.pane(f"Routines ({len(routines)})", "\ue768")
    for name, steps in routines.items():
        one = saved.pane(short(name))
        for step in steps:
            one.say(short(step["label"]))
        one.addSeparator()
        one.addAction("Run now", lambda name=name: bar.inbox.put(name))
        one.addAction("Delete", lambda name=name: bar.drop(name))
    saved.say('To add one, say: "When I say start work, open…"')
    able = menu.pane(f"Learned skills ({len(skills)})", "\ue82f")
    for item in reversed(skills[-20:]):
        one = able.pane(short(item["when"], 60))
        for line in item["how"]:
            one.say(short(line, 90))
        one.addSeparator()
        one.addAction("Delete this skill", lambda when=item["when"]: bar.unskill(when))
    able.say("Pilot adds one when it solves a hard task")
    known = menu.pane(f"What I know ({len(facts)})", "\ue946")
    for item in reversed(facts[-20:]):
        known.pane(short(item["fact"], 60)).addAction("Forget this", lambda fact=item["fact"]: bar.unknow(fact))
    known.say('To add one, say: "Remember that…"')


def history(menu: Pane, bar):
    items = bar.history.items
    for item in reversed(items[-RECENT:]):
        menu.say(f"{item['at'][5:]}  {short(item['task'])}")
    if not items:
        menu.say("Nothing yet")
        return
    menu.addSeparator()
    sure = menu.pane("Clear history")
    sure.say("This can't be undone")
    sure.addAction("Yes, clear it all", bar.forget)


def cost(menu: Pane, bar):
    spend, most = Spend(), limit()
    paid = hasattr(bar.provider, "spend")
    if not paid:
        return
    inner = menu.pane(f"Today ${spend.spent:.2f}" + (f" of ${most:g}" if most else ""), "\ue8c7")
    choose(inner.pane(f"Daily limit ({price(most)})"), [(price(v), v) for v in sorted({*LIMITS, most})], most, bar.pick_limit)
    inner.addSeparator()
    inner.say(f"This month: ${spend.month:.2f}")
    for line in bar.models():
        inner.say(line)


def build(bar) -> Pane:
    menu = Pane()
    version = updates.newer()
    if version:
        menu.mark(menu.addAction("Updating…" if bar.updating else f"Update to PilotDive {version}", bar.upgrade), "\ue896")
        menu.addSeparator()
    menu.mark(menu.addAction("Turn mic on" if bar.muted else "Turn mic off", bar.mute), "\ue720" if bar.muted else "\uf781")
    menu.mark(menu.addAction("Show the full bar" if bar.mini else "Show only the mic", bar.switch), "\ue740" if bar.mini else "\ue73f")
    menu.mark(menu.addAction("Hide from recordings" if bar.stage.open else "Show in recordings", bar.show_off), "\ue714")
    plans = menu.pane("Plans: start by myself" if alone() else "Plans: ask me first", "\ue9d5")
    choose(plans, [("Ask me first", "ask"), ("Start without asking", "auto")], "auto" if alone() else "ask", lambda value: settings.save(plans=value))
    plans.say("Sending, posting and deleting still follow Auto-approve")
    menu.addSeparator()
    voice(menu.pane("Voice", "\ue767"), bar)
    memory(menu.pane("Memory", "\ue8f1"), bar)
    history(menu.pane("History", "\ue81c"), bar)
    cost(menu, bar)
    menu.mark(menu.addAction(f"AI model ({account.NAMES[account.active()]})…", bar.choose_ai), "\ue99a")
    menu.addSeparator()
    menu.mark(menu.addAction(f"Version {updates.current()}, check for updates", bar.ask_updates), "\ue895")
    menu.mark(menu.addAction("Close Pilot", QApplication.quit), "\ue711")
    return menu


def show(menu: QMenu, corner: QPoint):
    before = user32.GetForegroundWindow()
    menu.popup(corner - QPoint(menu.sizeHint().width(), menu.sizeHint().height()))
    window = int(menu.winId())
    user32.SetForegroundWindow(window)
    menu.aboutToHide.connect(lambda: user32.GetForegroundWindow() == window and user32.SetForegroundWindow(before))
