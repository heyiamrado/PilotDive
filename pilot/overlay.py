import ctypes
import math
from pathlib import Path
import queue
import re
import threading
import time

import mss
import numpy as np
import uiautomation as auto
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtCore import QObject, QPoint, QPointF, QRect, QRectF, QSizeF, QTimer, QUrl, Qt, Signal
from PySide6.QtGui import QDesktopServices, QFontDatabase, QFontMetrics, QColor, QFont, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import QApplication, QWidget
from pynput import keyboard

from . import account, agent, hearing, menu, plan, routines, settings, teach, ui as windows, updates
from .captions import Captions
from .connect import Connect
from .desktop import Desktop
from .flow import Flow, ease
from .glass import Glass, paint_glass, paint_rim
from .glow import Glow
from .guard import agreed, Guard, plain
from .history import History
from .lesson import Lesson
from .memory import Memory
from .skills import Skills
from .stage import Stage
from .style import face, fit, label, rounded
from .mic import Microphone, names
from .plancard import PlanCard
from .progress import Progress
from .shortcut import Recorder, Shortcut, problem, shown
from .tools import UNCLEAR
from .voice import Listener
from .wake import Wake, strip_name

W, H = 504, 64
FADE = 0.45
SWING = 34
CALM = [QColor(110, 170, 255), QColor(150, 140, 255), QColor(200, 150, 255)]
DUST = [(math.cos(k * 2.4) * math.sqrt((k + 0.5) / 22), math.sin(k * 2.4) * math.sqrt((k + 0.5) / 22), 0.8 + k % 3 * 0.5) for k in range(22)]
ON = QColor(48, 140, 255)
MISNAMED = re.compile(r"^(what'?s that|what the|all ?right,? mister|hi,? lad|hey,? lad|by lot|mr)\b\s*[?.!,]+\s*(?=\w)", re.I)
NOISE = re.compile(r"((okay|ok|and|so|oh|that'?s (all|it))[ ,.]+)*(thank you( very much| so much)?( for (watching|listening))?|thanks( for watching)?|bye( bye)?|you|see you( next time| in the next (one|video))?|i hope you( all)? have a good (one|day)|(please )?subscribe( to (my|the) channel)?)[.!]*", re.I)
CALLS = {"pilot", "mister", "hey", "hi", "okay", "ok", "[unk]"}
IDLE = 'Say "Pilot" or "Mister"'
B = 170
SIDE, UP = 480, 220
CARD = 340
GAP = 12
ROW = 32
TAG = 27
SHORT = {"done": "Done", "confirm": "Allow this?", "asking": "Question", "setup": "Your voice"}
NAME = "pilot-bar"
NOACTIVATE = 0x08000000
EXSTYLE = -20


class Bus(QObject):
    status = Signal(str, str)
    mic = Signal()
    escape = Signal()
    wake = Signal(int, str, bool)
    ask = Signal(str)
    listen = Signal()
    keys = Signal(str)
    taught = Signal(str)
    learned = Signal(str)
    unset = Signal()
    leave = Signal()


class Overlay(QWidget):
    def __init__(self, connect, guard: Guard, desktop: Desktop, listener_args: dict, steps: int):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setMouseTracking(True)
        self.mini = settings.load().get("mini", True)
        self.said = ""
        self.hover = False
        self.knob = 0.0
        self.away = 0.0
        self.store = {}
        self.drawn = QRectF()
        self.painted = time.perf_counter()
        self.pressed = None
        self.landed = self.stirred = -10.0
        self.ticks = 0
        self.shift = 0.0
        self.flow = Flow(W, H)
        self.flowing = QTimer(self, timeout=self.ripple)
        self.flowing.setTimerType(Qt.PreciseTimer)
        self.settle(self.start_spot())

        self.connect, self.guard, self.desktop, self.steps = connect, guard, desktop, steps
        self.provider = None
        self.history = History()
        self.memory = desktop.memory = Memory()
        self.routines = desktop.routines = routines.Routines()
        self.skills = desktop.skills = Skills()
        self.popup = None
        self.lesson = self.wake = None
        self.bus = Bus()
        self.bus.taught.connect(self.lesson_over)
        self.bus.learned.connect(self.show_skill)
        self.chooser = Connect(self.reconnect)
        self.bus.unset.connect(self.chooser.open)
        desktop.learned = self.bus.learned.emit
        self.progress = Progress(lambda: desktop.jobs)
        self.progress.start()
        self.inbox = queue.Queue()
        self.state, self.text = "idle", "Getting ready…"
        self.running = False
        self.t0 = time.perf_counter()
        self.drag = None
        self.glass = Glass()
        self.card_glass = Glass(least=0.18, most=0.7, blur=4)
        self.grabber = mss.mss()
        self.stage = Stage()
        self.shown = np.zeros(28)
        self.speed = np.zeros(28)
        self.voice = 0.0
        self.clicked = -10.0

        self.bus.status.connect(self.set_status)
        self.bus.mic.connect(self.click)
        self.bus.escape.connect(self.discard)
        self.guard.escape = self.bus.escape.emit
        self.bus.ask.connect(lambda what: self.set_status("confirm", what))
        self.answer = None
        self.confirming = False
        self.question = None
        self.replies = queue.Queue()
        self.guard.ask = self.ask
        self.planning = False
        self.plan = desktop.board = PlanCard(self.zone, self.stage, self.ask_plan)
        self.plan.chosen.connect(lambda word: self.replies.put(word))
        self.guard.through = self.plan.let_through
        self.bus.listen.connect(self.listen)
        self.desktop.question = self.ask_user
        self.bus.keys.connect(self.recorded)
        self.muted = False
        self.use_shortcut(settings.load().get("shortcut", menu.SHORTCUTS[0]))
        self.mic = Microphone(settings.load().get("mic"), self.mic_changed)
        self.listener = Listener(self.heard, self.mic, screen=lambda: [*self.history.names(), *self.routines.items, *windows.names()], words=settings.load().get("words", []), **listener_args)
        self.desktop.talking = lambda: self.running and not self.confirming and self.question is None and (self.listener.active or self.listener.busy)
        self.listener.learned = self.memory.words
        self.woken = self.called = False
        self.bus.wake.connect(self.woke)
        self.desktop.notify = lambda what: self.bus.status.emit("working", what)

        threading.Thread(target=self.prepare, daemon=True).start()
        threading.Thread(target=self.work, daemon=True).start()
        self.glow = Glow(lambda: self.running, self.stage)
        self.frames = QTimer(self, timeout=self.tick, interval=16)
        self.frames.setTimerType(Qt.PreciseTimer)
        self.frames.start()
        self.panes = QTimer(self, timeout=self.refresh_glass, interval=50)
        self.panes.start()
        QTimer.singleShot(1500, lambda: menu.build(self).sizeHint())
        self.updates = updates.Updates()
        self.updating = False
        self.bus.leave.connect(QApplication.quit)
        self.news = QTimer(self, timeout=self.look, interval=60_000)
        self.news.start()

    def showEvent(self, event):
        hwnd = int(self.winId())
        self.stage.mark(self)
        style = ctypes.windll.user32.GetWindowLongW(hwnd, EXSTYLE)
        ctypes.windll.user32.SetWindowLongW(hwnd, EXSTYLE, style | NOACTIVATE)
        self.refresh_glass()

    def prepare(self):
        try:
            self.mic.start()
            self.wake = Wake(self.bus.wake.emit, lambda: self.listener.active or self.listener.busy or self.lesson is not None or self.muted, self.mic, self.listener.check)
            self.wake.start()
            self.listener.live = Captions(self.wake.model)
        except Exception as e:
            print(f"wake word off: {e!r}")
        self.listener.model.result()
        print(f"{time.strftime('%H:%M:%S')} ready")
        news = updates.outcome()
        if self.state == "idle" or news and self.state == "done":
            last = self.history.items[-1]["task"] if self.history.items else ""
            news = news or (f"Welcome back. Last: {last}" if last else "")
            self.bus.status.emit("done" if news else "idle", news or self.idle())

    def settings_menu(self):
        if self.running or self.listener.active or self.listener.busy or self.state == "setup":
            return
        self.popup = menu.build(self)
        corner = (QPointF(H, -14) if self.mini else self.gear_rect().topRight() - QPointF(0, 14)) + self.origin()
        menu.show(self.popup, self.mapToGlobal(corner.toPoint()))

    def look(self):
        threading.Thread(target=self.updates.check, daemon=True).start()
        version = self.updates.unseen()
        if version and self.state == "idle" and not self.running and not (self.popup and self.popup.isVisible()):
            settings.save(told=version)
            self.set_status("done", f"PilotDive {version} is out. Right-click me to get it")

    def ask_updates(self):
        self.set_status("working", "Checking for updates…")
        threading.Thread(target=lambda: self.bus.status.emit("done", self.updates.ask()), daemon=True).start()

    def upgrade(self):
        if not self.updating:
            self.updating, self.fetched = True, 0
            threading.Thread(target=self.renew, daemon=True).start()

    def renew(self):
        try:
            self.bus.status.emit("working", "Downloading the update…")
            version = updates.fetch(self.downloaded)
            while self.running or self.listener.active or self.listener.busy:
                time.sleep(0.5)
            self.bus.status.emit("working", f"Restarting with {version}…")
            updates.swap()
            self.bus.leave.emit()
        except updates.FullSetup:
            QDesktopServices.openUrl(QUrl(updates.PAGE))
            self.bus.status.emit("done", "This one needs the full setup. I opened its page")
        except Exception as e:
            print(f"update failed: {e!r}")
            self.bus.status.emit("done", "The update didn't work. Nothing changed")
        self.updating = False

    def downloaded(self, percent: int):
        if not self.running and percent // 20 > self.fetched // 20:
            self.bus.status.emit("working", f"Downloading the update… {percent}%")
        self.fetched = percent

    def show_off(self):
        self.stage.turn(self, self.glow, self.plan)
        self.set_status("done", "Recordings can see me now, until I close" if self.stage.open else "Hidden from recordings again")

    def choose_ai(self):
        self.chooser.open()

    def reconnect(self, new: account.Choice):
        try:
            self.provider = self.connect(new)
        except Exception as e:
            print(f"no AI: {e!r}")
            self.set_status("done", "That didn't work. Open AI model in the settings and try again")
            return
        self.set_status("done", f"Connected to {account.NAMES[new.provider]}")

    def teach(self, name: str):
        if self.wake is None:
            self.set_status("done", "Still getting ready. Try again in a moment.")
            return
        self.lesson = Lesson(name, self.mic, lambda text: self.bus.status.emit("setup", text), self.bus.taught.emit)
        self.lesson.start()

    def lesson_over(self, text: str):
        settings.save(strict=teach.LEVEL)
        self.wake.listen(teach.Ear.load())
        self.lesson = None
        self.set_status("done", text)

    def unlearn(self, name: str):
        teach.forget(name)
        if self.wake:
            settings.save(strict=teach.LEVEL)
            self.wake.listen(teach.Ear.load())
        self.set_status("done", f"I forgot how you say {name.title()}")

    def unknow(self, fact: str):
        self.set_status("done", self.memory.forget(fact))

    def show_skill(self, when: str):
        if self.state == "done" and not self.running:
            self.set_status("done", f"{self.text} · New skill: {when}")

    def unskill(self, when: str):
        self.skills.delete(when)
        self.set_status("done", f"Skill deleted: {when}")

    def pick_limit(self, value: float):
        settings.save(limit=value, raised={})
        self.set_status("done", f"Daily limit: {menu.price(value)}")

    def drop(self, name: str):
        self.routines.delete(name)
        self.set_status("done", f"Routine deleted: {name}")

    def pick_mic(self, name: str | None):
        settings.save(mic=name)
        self.mic.use(name)
        if self.mic.found:
            self.set_status("done", f"Microphone: {name or 'system default'}")

    def mic_changed(self, found: bool):
        text = f"{self.mic.name} is connected again" if found else f"{self.mic.name} is not connected. Using the default microphone, so stay close to the laptop."
        print(text)
        if not self.running and not self.listener.active:
            self.bus.status.emit("done", text)

    def idle(self) -> str:
        if self.muted:
            return "Mic is off. Click to talk"
        return IDLE if self.mic.found else "Your chosen mic is off"

    def forget(self):
        self.history.clear()
        self.set_status("done", "History cleared")

    def set_status(self, state: str, text: str):
        if self.popup and state in ("listening", "working"):
            self.popup.close()
        self.state, self.text, self.t0 = state, text.replace(UNCLEAR, "").strip(), time.perf_counter()
        print(f"{time.strftime('%H:%M:%S')} {state}: {text}")
        self.refresh_glass()

    def warm(self):
        if self.provider and not self.running:
            threading.Thread(target=self.provider.warm, daemon=True).start()

    def woke(self, since: int, said: str, ended: bool):
        if self.listener.active or self.listener.busy:
            return
        command = set(said.split()) - CALLS
        print(f"{time.strftime('%H:%M:%S')} heard the wake word: {said}")
        self.woken = True
        self.clicked = time.perf_counter()
        self.warm()
        if ended and command:
            self.set_status("working", "Got it…")
            self.listener.process(since)
        else:
            self.set_status("listening", "Listening…")
            self.listener.start(None if ended else since, bool(command))

    def heard(self, text: str):
        if self.confirming:
            answer = agreed(text) if agreed(text) is False or plain(text) else None
            if answer is None:
                self.bus.listen.emit()
            else:
                self.answer = answer
            return
        if self.question is not None:
            if self.planning and (not text or self.listener.score <= hearing.WEAK and plan.answer(text) is None):
                self.bus.status.emit("asking", "I didn't catch that. Press Start, or say it again" if text else self.question)
            elif text:
                self.replies.put(text if self.listener.sure or plain(text) or self.planning and plan.answer(text) is not None else f"{text} {UNCLEAR}")
            else:
                self.bus.listen.emit()
            return
        self.called = self.woken
        if self.woken:
            self.woken = False
            command = strip_name(text)
            text = MISNAMED.sub("", text) if command is None else command
        print(f"{time.strftime('%H:%M:%S')} speech to text took {time.monotonic() - self.listener.stopped:.1f}s, score {self.listener.score:.2f}")
        if not text:
            self.bus.status.emit("working" if self.running else "idle", "Didn't catch that" if not self.running else self.text)
            return
        if not self.listener.sure and NOISE.fullmatch(text.strip()):
            print(f"ignored noise: {text}")
            self.mistaken()
            if not self.running:
                self.bus.status.emit("idle", self.idle())
            return
        self.said = text
        self.inbox.put(hearing.marked(text, self.listener.score, self.memory.words()))
        if self.running:
            self.bus.status.emit("working", f"Got it: {text}")

    def mistaken(self):
        if self.called and self.wake:
            self.wake.wrong()
        self.called = False

    def work(self):
        try:
            if not account.ready():
                self.bus.unset.emit()
            self.provider = self.connect()
        except Exception as e:
            print(f"no AI yet: {e!r}")
        with auto.UIAutomationInitializerInThread():
            while True:
                task, provider = self.inbox.get(), self.provider
                if not provider:
                    self.bus.status.emit("done", "Choose your AI first")
                    self.bus.unset.emit()
                    continue
                self.running = True
                self.bus.status.emit("working", task)
                log = lambda line: print(f"{time.strftime('%H:%M:%S')} {line.strip()}") if line.startswith("step ") else self.bus.status.emit("working", line.strip())
                name = self.routines.match(task)
                if name:
                    result = routines.run(name, self.routines, provider, self.desktop, self.history, self.steps, self.inbox, log)
                else:
                    result = agent.run(task, provider, self.desktop, self.history, self.steps, self.inbox, log)
                self.running = False
                if result == plan.IGNORED and self.called:
                    self.mistaken()
                    self.bus.status.emit("idle", self.idle())
                else:
                    self.bus.status.emit("done", result or "Done")

    def ask(self, what: str) -> bool:
        self.answer = None
        self.confirming = True
        self.bus.ask.emit("Allow: " + what.replace("\n", " · "))
        self.bus.listen.emit()
        while self.answer is None and not self.guard.stopped:
            time.sleep(0.05)
        self.confirming = False
        self.listener.cancel()
        self.bus.status.emit("working", "Allowed" if self.answer else "Declined")
        return bool(self.answer)

    def ask_user(self, question: str) -> str:
        self.replies = queue.Queue()
        self.question = question
        self.bus.status.emit("asking", question)
        self.bus.listen.emit()
        end = time.perf_counter() + 90
        reply = None
        while reply is None and time.perf_counter() < end and not self.guard.stopped:
            try:
                reply = self.replies.get(timeout=0.1)
            except queue.Empty:
                pass
        self.question = None
        self.listener.cancel()
        self.bus.status.emit("working", f"You said: {reply}" if reply else "No answer")
        return reply or "the user did not answer"

    def ask_plan(self) -> str:
        self.replies = queue.Queue()
        self.question, self.planning = "Start this plan?", True
        self.bus.status.emit("asking", self.question)
        self.bus.listen.emit()
        reply = None
        while reply is None and not self.guard.stopped:
            try:
                reply = self.replies.get(timeout=0.1)
            except queue.Empty:
                pass
        self.question, self.planning = None, False
        self.listener.cancel()
        said = plan.answer(reply or "no")
        self.bus.status.emit("working", "Starting…" if said else "Changing the plan…" if said is None else "Okay, not started")
        return reply or "no"

    def listen(self):
        if self.muted or self.listener.active or self.listener.busy:
            return
        self.clicked = time.perf_counter()
        if not self.confirming:
            self.set_status("listening", "Listening…")
        self.warm()
        self.listener.start()

    def use_shortcut(self, name: str):
        self.keys = Shortcut(name, self.bus.mic.emit)

    def pick_shortcut(self, name: str):
        self.keys.stop()
        settings.save(shortcut=name)
        self.use_shortcut(name)
        self.set_status("done", f"Talk shortcut: {shown(name)}")

    def discard(self):
        if self.listener.active and not self.running:
            self.listener.cancel()
            self.set_status("idle", self.idle())

    def mute(self):
        self.muted = not self.muted
        if self.muted:
            self.listener.cancel()
        if not self.running:
            self.set_status("idle", self.idle())

    def record_shortcut(self):
        self.keys.stop()
        self.set_status("setup", "Press your shortcut…")
        self.recorder = Recorder(lambda name: self.bus.keys.emit(name or ""))

    def recorded(self, name: str):
        wrong = problem(name) if name else "Shortcut not changed"
        self.use_shortcut(self.keys.name)
        if wrong:
            self.set_status("done", wrong)
        else:
            self.pick_shortcut(name)

    def click(self):
        if self.lesson:
            return
        self.muted = False
        self.clicked = time.perf_counter()
        silent = self.listener.active and not self.listener.heard
        if silent and (self.listener.hasty or self.confirming or self.question):
            return
        if silent:
            self.listener.cancel()
            self.set_status(*(("working", "Working…") if self.running else ("idle", self.idle())))
            return
        if not self.listener.busy and not self.confirming:
            self.set_status(*(("working", "Got it…") if self.listener.active else ("listening", "Listening…")))
        self.listener.toggle()

    def stop(self):
        if self.lesson:
            self.lesson.cancelled = True
        elif self.listener.active:
            self.listener.cancel()
            self.set_status("idle", self.idle())
        elif self.running:
            self.guard.reason = "you pressed stop"
            self.set_status("working", "Stopping…")
        else:
            print(f"{time.strftime('%H:%M:%S')} closed with the X button")
            QApplication.quit()

    def mic_rect(self) -> QRectF:
        return QRectF(10, 10, H - 20, H - 20)

    def auto_rect(self) -> QRectF:
        return QRectF(W - 166, 16, 72, H - 32)

    def mini_rect(self) -> QRectF:
        return QRectF(W - 86, 16, H - 32, H - 32)

    def gear_rect(self) -> QRectF:
        return QRectF(W - 200, 17, 30, 30)

    def stop_rect(self) -> QRectF:
        return QRectF(W - H + 16, 16, H - 32, H - 32)

    def allow_rect(self) -> QRectF:
        if self.mini:
            card = self.caption_rect()
            return QRectF(card.right() - 90, card.bottom() - 44, 76, 32)
        return QRectF(W - 92, 15, 76, H - 30)

    def deny_rect(self) -> QRectF:
        if self.mini:
            return self.allow_rect().translated(-70, 0).adjusted(0, 0, -14, 0)
        return QRectF(W - 92 - 70, 15, 62, H - 30)

    def mousePressEvent(self, e):
        if self.flowing.isActive():
            return
        p = e.position() - self.origin()
        if e.button() == Qt.RightButton:
            self.settings_menu()
            return
        if self.state == "confirm" and self.allow_rect().contains(p):
            self.answer = True
        elif self.state == "confirm" and self.deny_rect().contains(p):
            self.answer = False
        elif self.mini:
            self.press_mini(p, e.globalPosition().toPoint())
        elif self.mic_rect().contains(p):
            self.click()
        elif self.state == "listening":
            self.drag = e.globalPosition().toPoint() - self.pos()
        elif self.mini_rect().contains(p):
            self.switch()
        elif self.auto_rect().contains(p):
            self.guard.auto = not self.guard.auto
            settings.save(auto=self.guard.auto)
            self.set_status("done", "Auto-approve on: it won't ask before sending" if self.guard.auto else "Auto-approve off: it will ask first")
        elif self.gear_rect().contains(p):
            self.settings_menu()
        elif self.stop_rect().contains(p):
            self.stop()
        else:
            self.drag = e.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, e):
        self.hover = self.orb_area().contains(e.position() - self.origin())
        if self.pressed is not None and (e.globalPosition().toPoint() - self.pressed).manhattanLength() > 6:
            self.drag, self.pressed = self.pressed - self.pos(), None
        if self.drag is not None:
            self.move(e.globalPosition().toPoint() - self.drag)
            self.refresh_glass()
        if self.mini:
            self.setCursor(Qt.ClosedHandCursor if self.drag is not None else Qt.OpenHandCursor)
        else:
            self.unsetCursor()

    def leaveEvent(self, e):
        self.hover = False

    def mouseReleaseEvent(self, e):
        if self.pressed is not None:
            self.pressed = None
            self.click()
        if self.drag is not None:
            self.drag = None
            self.remember()
            self.refresh_glass()
            if self.mini:
                self.setCursor(Qt.OpenHandCursor)

    def origin(self) -> QPointF:
        return QPointF(SIDE + (0 if self.mini else self.shift), UP)

    def start_spot(self) -> QPointF:
        room = QApplication.primaryScreen().availableGeometry()
        x, y = settings.load().get("spot", [room.center().x() - (H if self.mini else W) / 2, room.bottom() - H - 38])
        return QPointF(x, y)

    def settle(self, spot: QPointF):
        self.resize(2 * SIDE + H, 2 * UP + H)
        screen = QApplication.screenAt(spot.toPoint()) or QApplication.primaryScreen()
        room = screen.availableGeometry()
        x = min(max(spot.x(), room.left() + 6), room.right() - (H if self.mini else W) - 6)
        y = min(max(spot.y(), room.top() + 6), room.bottom() - H - 6)
        self.shift = min(0.0, room.right() - W - 6 - x)
        self.move((QPointF(x, y) - QPointF(SIDE, UP) - QPointF(0 if self.mini else self.shift, 0)).toPoint())

    def spot(self) -> QPointF:
        return QPointF(self.pos()) + self.origin()

    def zone(self) -> QRectF:
        bar = QRectF(self.spot(), QSizeF(H if self.mini else W, H))
        if not self.mini:
            return bar
        side = self.beside(CARD + 4, H).translated(self.spot())
        return bar.united(QRectF(side.left(), bar.top(), side.width(), H))

    def remember(self):
        self.settle(self.spot())
        settings.save(spot=[self.spot().x(), self.spot().y()])

    def switch(self):
        if self.flowing.isActive():
            return
        self.refresh_glass()
        self.card = self.picture(self.paint_caption if self.mini else self.paint_bubble)
        anchor = QPointF(self.pos()) + QPointF(SIDE, UP)
        self.mini = not self.mini
        settings.save(mini=self.mini)
        self.hover = False
        screen = QApplication.screenAt(anchor.toPoint()) or QApplication.primaryScreen()
        if not self.mini:
            self.shift = min(0.0, screen.availableGeometry().right() - W - 6 - anchor.x())
        self.orb_glass, self.bar_glass = Glass(), Glass()
        self.fill_glass(self.orb_glass, QRectF(SIDE - self.origin().x(), 0, H, H), H / 2)
        self.fill_glass(self.bar_glass, QRectF(SIDE + self.shift - self.origin().x(), 0, W, H), H / 2)
        self.glass = self.bar_glass
        mini, self.mini = self.mini, False
        self.tools = self.picture(self.paint_tools, QRectF(SIDE + self.shift, UP, W, H))
        self.mini = mini
        self.flow.start(not self.mini, self.shift)
        self.flowing.start(max(4, int(1000 / max(60, screen.refreshRate()))))

    def picture(self, draw, area: QRectF | None = None) -> QPixmap:
        ratio = self.devicePixelRatioF()
        area = area or QRectF(self.rect())
        image = QPixmap(round(area.width() * ratio), round(area.height() * ratio))
        image.setDevicePixelRatio(ratio)
        image.fill(Qt.transparent)
        p = QPainter(image)
        p.setRenderHint(QPainter.Antialiasing)
        p.translate(self.origin() - area.topLeft())
        draw(p)
        p.end()
        return image

    def ripple(self):
        if not self.flow.active:
            self.flowing.stop()
            self.glass = self.orb_glass if self.mini else self.bar_glass
            self.landed = time.perf_counter()
            self.refresh_glass()
            self.update()
        elif time.perf_counter() - self.flow.began < 0.3:
            self.update()
        else:
            self.update(QRectF(SIDE + self.shift - 24, UP - 24, W - self.shift + 60, H + 48).toAlignedRect())

    @property
    def lively(self) -> bool:
        recent = time.perf_counter() - max(self.stirred, self.landed) < 1
        return recent or self.hover or self.drag is not None or abs(self.guard.auto - self.knob) > 0.01

    def pace(self):
        moving = self.state == "listening" or self.away > 0
        rate = self.screen().refreshRate()
        frame = math.ceil(1000 / max(60, rate)) if moving else 16
        still = 400 if self.state == "listening" else 50 if self.state != "idle" or self.lively else 200
        if self.panes.interval() != still:
            self.panes.setInterval(still)
        if self.frames.interval() != frame:
            self.frames.setInterval(frame)

    def tick(self):
        self.ticks += 1
        self.pace()
        if self.state == "done" and time.perf_counter() - self.t0 > 6 + len(self.text) / 15:
            self.state, self.text, self.said = "idle", self.idle(), ""
        resting = self.state == "idle" and not self.away and not self.progress.items and time.perf_counter() - self.clicked > 1.5
        if self.state == "listening" and not self.mini and not self.question:
            self.update(QRectF(SIDE + self.shift - 30, UP - 30, W + 60, H + 60).toAlignedRect())
        elif self.state == "listening" and self.mini and not self.confirming:
            card = self.caption_rect().united(QRectF(-30, -30, H + 60, H + 60))
            if card != self.drawn:
                self.refresh_glass()
            self.update(card.united(self.drawn).translated(self.origin()).adjusted(-10, -10, 10, 10).toAlignedRect())
            self.drawn = card
        elif not resting or self.ticks % (4 if self.lively else 32) == 0:
            self.update()

    def orb_area(self) -> QRectF:
        return QRectF(-10, -10, H + 20, H + 20)

    def grow_rect(self) -> QRectF:
        return QRectF(H - 16, -6, 22, 22)

    def halt_rect(self) -> QRectF:
        return QRectF(H - 16, H - 16, 22, 22)

    def press_mini(self, p: QPointF, at: QPoint):
        listening = self.state == "listening"
        if self.hover and not listening and self.grow_rect().contains(p):
            self.switch()
        elif not listening and (self.running or self.lesson) and self.halt_rect().contains(p):
            self.stop()
        elif QRectF(0, 0, H, H).contains(p):
            self.pressed = at
        elif self.caption_rect().contains(p):
            self.drag = at - self.pos()

    def caption(self) -> tuple[str, str]:
        live = self.listener.live.text if self.listener.live else ""
        if self.woken:
            command = strip_name(live)
            live = live if command is None else command
        if self.question:
            waiting = "Press Start, or click me to talk" if self.planning and not self.listener.active else "Listening…"
            return self.question, f"{live}…" if self.listener.active and live else waiting
        if self.state == "listening" or self.listener.busy:
            return "", f"{live}…" if live else f"Listening…  {shown(self.keys.name)} to finish"
        if self.state == "idle":
            return "", ""
        said = f"You: {self.said}" if self.said and self.said not in self.text else ""
        return said, self.text

    def models(self) -> list[str]:
        if not self.provider:
            return []
        last = self.provider.used.path()
        return [self.provider.about(), *([f"Last task used: {last}"] if last else [])]

    def model(self) -> str:
        if not self.provider or self.state not in ("working", "done"):
            return ""
        used = self.provider.used
        if not self.mini:
            return used.now.split(" ")[0]
        return used.path() if self.state == "done" else used.now

    def tag_width(self) -> int:
        return QFontMetrics(label("Poppins", 8.5, QFont.DemiBold)).horizontalAdvance(self.model()) + 26 if self.model() else 0

    def paint_tag(self, p: QPainter, at: QRectF, glass: Glass):
        name = self.model()
        p.setPen(QPen(glass.color(90), 1))
        p.setBrush(glass.color(28))
        p.drawRoundedRect(at, at.height() / 2, at.height() / 2)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(80, 200, 255) if self.provider.used.now.startswith("Haiku") else QColor(190, 120, 255))
        p.drawEllipse(QPointF(at.left() + 10, at.center().y()), 3, 3)
        p.setFont(label("Poppins", 8.5, QFont.DemiBold))
        p.setPen(glass.color(235))
        p.drawText(at.adjusted(17, 0, 0, 0), Qt.AlignVCenter | Qt.AlignLeft, name)

    def caption_parts(self) -> tuple[list, float]:
        small, big = self.caption()
        parts, y = [], 0.0
        for text, size, weight, lines in ((small, 9.5, QFont.Medium, 3), (big, 11, QFont.DemiBold, 6)):
            if text:
                font = face(text, size, weight)
                shown, box = fit(text, font, CARD - 36, lines, self.state == "listening")
                parts.append((shown, font, y, box))
                y += box.height() + 5
        return parts, max(y - 5, 0)

    def caption_rect(self) -> QRectF:
        parts, tall = self.caption_parts()
        rows = self.progress.items[:2]
        if not parts and not rows:
            return QRectF()
        wide = max([box.width() for *_, box in parts] + [230] * bool(rows)) + 38
        tall += ROW * len(rows)
        if self.model():
            wide, tall = max(wide, self.tag_width() + 38), tall + TAG
        if self.state == "confirm":
            wide, tall = max(wide, 190), tall + 42
        return self.beside(wide, tall + 24)

    def beside(self, w: float, h: float) -> QRectF:
        spot = self.spot()
        screen = QApplication.screenAt(spot.toPoint()) or QApplication.primaryScreen()
        room = screen.availableGeometry()
        middle = spot.x() + H / 2
        if spot.y() - room.top() > UP and room.left() + CARD / 2 < middle < room.right() - CARD / 2:
            return QRectF(H / 2 - w / 2, -h - GAP, w, h)
        y = H / 2 - h / 2 if h <= H else H - h
        if spot.y() + y < room.top():
            y = 0
        return QRectF(-w - GAP if middle > room.center().x() else H + GAP, y, w, h)

    def refresh_glass(self):
        if self.flowing.isActive():
            return
        if self.mini:
            self.fill_glass(self.glass, QRectF(0, 0, H, H), H / 2)
            card = self.caption_rect()
            if not card.isEmpty():
                self.fill_glass(self.card_glass, whole(card), 20)
            return
        self.fill_glass(self.glass, QRectF(0, 0, W, H), H / 2)
        text = self.bubble_text()
        if text or self.progress.items:
            self.fill_glass(self.card_glass, self.card_rect(text), 20)

    def fill_glass(self, glass: Glass, area: QRectF, radius: float):
        ratio = self.devicePixelRatioF()
        g = self.geometry()
        box = {"left": round((g.x() + self.origin().x() + area.x()) * ratio), "top": round((g.y() + self.origin().y() + area.y()) * ratio), "width": round(area.width() * ratio), "height": round(area.height() * ratio)}
        try:
            size, rgb = self.stage.behind(self.grabber, box)
        except mss.ScreenShotError:
            return
        if glass.show(size, rgb, radius, ratio):
            self.stirred = time.perf_counter()

    def halo_colors(self) -> list[QColor]:
        t = time.perf_counter() * 0.9
        rich, bright = (0.8, 0.9) if self.glass.dark else (0.55, 1)
        live = [QColor.fromHsvF(0.73 + 0.17 * math.sin(t + k * 1.1), rich, bright) for k in range(3)]
        return [mix(a, b, ease(self.away)) for a, b in zip(CALM, live)]

    def glow_level(self) -> float:
        now = time.perf_counter()
        calm = 0.7 + 0.25 * math.sin(now * 3) if self.state in ("working", "confirm") else 0
        burst = 1.8 * math.exp(-(now - self.clicked) * 3.5) if self.state == "listening" else 0
        bloom = 1.6 * math.sin(math.pi * self.away)
        return calm + (1.1 + 2.4 * self.voice - calm) * ease(self.away) + burst + bloom

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        now = time.perf_counter()
        passed = min(now - self.painted, 0.05)
        self.painted = now
        self.sway(np.asarray(self.listener.bands, dtype=float), passed)
        step = passed / FADE
        self.away = min(1.0, self.away + step) if self.state == "listening" else max(0.0, self.away - step)
        if self.flowing.isActive():
            self.paint_flow(p)
            return
        p.translate(self.origin())
        p.setOpacity(ease((time.perf_counter() - self.landed) / 0.25))
        (self.paint_caption if self.mini else self.paint_bubble)(p)
        p.setOpacity(1)
        wide = H if self.mini else W
        outline = rounded(QRectF(0, 0, wide, H), H / 2)
        self.paint_pane(p, "bar", self.glass, outline)
        self.paint_halo(p, outline(0.5), 0, wide)
        self.paint_kept(p, "rim", outline, lambda q: paint_rim(q, outline))
        self.paint_mic(p, float(self.mini))
        if self.mini:
            self.paint_badges(p)
        else:
            self.paint_tools(p)

    def sway(self, bands: np.ndarray, passed: float):
        if len(bands) != len(self.shown):
            self.shown = self.speed = np.zeros(len(bands))
        goal = bands * 0.85
        goal[1:] += bands[:-1] * 0.18
        goal[:-1] += bands[1:] * 0.18
        goal[[0, -1]] += bands[[0, -1]] * 0.18
        fade = math.exp(-SWING * passed)
        off = self.shown - goal
        push = (self.speed + SWING * off) * passed
        self.speed = (self.speed - SWING * push) * fade
        self.shown = np.clip(goal + (off + push) * fade, 0, 1)
        self.voice += (float(np.mean(bands)) - self.voice) * (1 - math.exp(-passed / 0.1))

    def paint_tools(self, p: QPainter):
        if self.state == "confirm":
            self.paint_confirm(p)
            self.paint_text(p, QRectF(H + 4, 8, self.deny_rect().left() - H - 12, H - 16))
            return
        buttons = ((self.gear_rect(), self.paint_gear), (self.auto_rect(), self.paint_auto), (self.mini_rect(), self.paint_mini), (self.stop_rect(), self.paint_stop))
        for i, (area, draw) in enumerate(buttons):
            self.dissolve(p, area, draw, i)
        middle = QRectF(H + 4, 8, self.gear_rect().left() - H - 12, H - 16)
        if self.away:
            p.setOpacity(ease(self.away))
            self.paint_bars(p, middle.adjusted(0, 0, (W - 26 - middle.right()) * ease(self.away), 0))
        p.setOpacity(1 - ease(self.away * 2))
        if self.state != "listening":
            wide = self.tag_width()
            self.paint_text(p, middle.adjusted(0, 0, -wide - 6 if wide else 0, 0))
            if wide:
                self.paint_tag(p, QRectF(middle.right() - wide, middle.center().y() - 10, wide, 20), self.glass)
        p.setOpacity(1)

    def dissolve(self, p: QPainter, area: QRectF, draw, order: int):
        gone = min(1.0, max(0.0, self.away * 1.6 - order * 0.2))
        c = area.center()
        if gone < 1:
            p.save()
            p.setOpacity(max(0.0, 1 - 2 * gone))
            p.translate(c)
            p.scale(1 + 0.2 * gone, 1 + 0.2 * gone)
            p.translate(-c)
            draw(p)
            p.restore()
        if not 0 < gone < 1:
            return
        wide = H if self.mini else W
        p.save()
        p.setOpacity(min(1.0, 3 * math.sin(math.pi * gone)))
        p.setPen(Qt.NoPen)
        colors = self.halo_colors()
        for x, y, size in DUST:
            start = c + QPointF(x * area.width() / 2, y * area.height() / 2)
            go = float(ease(gone * 1.25 - 0.25 * abs(x)))
            end = rim(start.x() + 46 * x, y < 0, wide)
            swirl = QPointF(0, 9 * math.sin(math.pi * go) * (1 if x > 0 else -1))
            dot = size * (1.2 - 0.5 * go)
            at = start + (end - start) * go + swirl
            p.setBrush(tone(colors, at.x() / wide))
            p.drawEllipse(at, dot * (1 + 1.6 * go), dot)
        p.restore()

    def paint_flow(self, p: QPainter):
        open_, rush = self.flow.now()
        t = time.perf_counter() - self.flow.began
        p.setOpacity(1 - ease(t / 0.22))
        p.drawPixmap(0, 0, self.card)
        p.setOpacity(1)
        p.translate(SIDE, UP)
        outline = self.flow.outline(open_, rush, t)
        body = outline(0.5)
        box = body.boundingRect()
        paint_glass(p, self.bar_glass, outline, QPointF(self.shift, 0))
        small = 1 - ease(open_ * 12)
        self.glass = self.orb_glass if small > 0.5 else self.bar_glass
        if small and self.orb_glass.pixmap:
            p.save()
            p.setOpacity(small)
            p.setClipPath(body)
            p.drawPixmap(QPointF(self.flow.left(max(0, open_)), 0), self.orb_glass.pixmap)
            p.fillPath(body, self.orb_glass.cover())
            p.restore()
        self.paint_halo(p, body, box.left(), box.width())
        p.save()
        p.setClipPath(outline(2))
        p.drawPixmap(QPointF(self.shift, 0), self.reveal(self.flow.left(open_) + H - self.shift, box.right() - self.shift))
        p.restore()
        paint_rim(p, outline)
        p.translate(self.flow.left(open_), 0)
        self.paint_mic(p, 1 - ease(open_))

    def reveal(self, start: float, end: float) -> QPixmap:
        shown = QPixmap(self.tools)
        p = QPainter(shown)
        p.setCompositionMode(QPainter.CompositionMode_DestinationIn)
        solid, clear = QColor(0, 0, 0, 255), QColor(0, 0, 0, 0)
        for near, far in ((end - 110, end - 25) if end < W - 1 else (0, 0), (start + 40, start) if start > H + 1 else (0, 0)):
            if near != far:
                fade = QLinearGradient(near, 0, far, 0)
                fade.setColorAt(0, solid)
                fade.setColorAt(1, clear)
                p.fillRect(QRectF(0, 0, W, H), fade)
        p.end()
        return shown

    def halo(self) -> tuple[int, int]:
        return 2 * round(8 + 4 * self.away), 8 * round((60 + 35 * self.away) * self.glow_level() / 8)

    def halo_fill(self, left: float, wide: float) -> QLinearGradient:
        fill = QLinearGradient(left, 0, left + wide, 0)
        for at, c in zip((0, 0.5, 1), self.halo_colors()):
            fill.setColorAt(at, c)
        return fill

    def paint_halo(self, p: QPainter, body: QPainterPath, left: float, wide: float):
        depth, power = self.halo()
        if not power:
            return
        area = body.boundingRect().toAlignedRect()
        mask = glow_mask(body, depth, power, self.devicePixelRatioF()) if self.flowing.isActive() else self.kept(f"halo {depth} {power}", area, lambda: glow_mask(body, depth, power, self.devicePixelRatioF()))
        layer = QPixmap(mask)
        q = QPainter(layer)
        q.setCompositionMode(QPainter.CompositionMode_SourceIn)
        q.translate(-area.topLeft())
        q.fillRect(area, self.halo_fill(left, wide))
        q.end()
        p.drawPixmap(area.topLeft(), layer)

    def kept(self, name: str, key, make) -> QPixmap:
        if len(self.store) > 160:
            self.store.clear()
        if self.store.get(name, (None,))[0] != key:
            self.store[name] = key, make()
        return self.store[name][1]

    def paint_kept(self, p: QPainter, name: str, outline, draw, *state):
        area = outline(0).boundingRect().toAlignedRect().adjusted(-8, -8, 8, 8)
        ratio = self.devicePixelRatioF()
        p.drawPixmap(area.topLeft(), self.kept(name, (area, ratio, *state), lambda: canvas(area, ratio, draw)))

    def paint_pane(self, p: QPainter, name: str, glass: Glass, outline):
        look = glass.pixmap.cacheKey() if glass.pixmap else 0, glass.dark, round(255 * glass.veil)
        self.paint_kept(p, name, outline, lambda q: paint_glass(q, glass, outline), look)

    def paint_mic(self, p: QPainter, small: float):
        r = self.mic_rect()
        now = time.perf_counter()
        since = now - self.clicked
        squish = 1 - 0.2 * math.exp(-since * 9) * math.cos(since * 22)
        c = r.center()
        p.save()
        p.translate(c)
        p.scale(squish, squish)
        p.translate(-c)
        listening = self.listener.active
        if listening:
            p.setBrush(Qt.NoBrush)
            for k in range(3):
                phase = (now * 1.1 + k / 3) % 1
                grow = 2 + phase * (9 + 10 * self.voice)
                p.setPen(QPen(QColor(255, 130, 170, int(170 * (1 - phase))), 2))
                p.drawEllipse(r.adjusted(-grow, -grow, grow, grow))
        fill = QLinearGradient(r.topLeft(), r.bottomRight())
        if listening:
            fill.setColorAt(0, QColor(255, 110, 130))
            fill.setColorAt(1, QColor(214, 64, 120))
        else:
            fill.setColorAt(0, self.glass.color(round(38 * (1 - small))))
            fill.setColorAt(1, self.glass.color(round(16 * (1 - small))))
        if listening or small < 1:
            p.setPen(QPen(self.glass.color(90 if listening else round(90 * (1 - small))), 1))
            p.setBrush(fill)
            p.drawEllipse(r)
        p.translate(c)
        p.scale(1 + 0.25 * small, 1 + 0.25 * small)
        p.translate(-c)
        p.setPen(Qt.NoPen)
        icon = QColor(255, 255, 255) if listening else self.glass.color(240)
        p.setBrush(icon)
        p.drawRoundedRect(QRectF(c.x() - 4.5, c.y() - 11, 9, 15), 4.5, 4.5)
        p.setPen(QPen(icon, 2, Qt.SolidLine, Qt.RoundCap))
        p.setBrush(Qt.NoBrush)
        p.drawArc(QRectF(c.x() - 8, c.y() - 9, 16, 16), 200 * 16, 140 * 16)
        p.drawLine(QPointF(c.x(), c.y() + 7), QPointF(c.x(), c.y() + 11))
        if self.muted:
            p.setPen(QPen(QColor(255, 84, 104), 2.6, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(c + QPointF(-10, -11), c + QPointF(10, 11))
        if self.listener.busy or (self.mini and self.running):
            p.setPen(QPen(QColor(60, 130, 255), 2, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(r.adjusted(-1, -1, 1, 1) if self.mini else r.adjusted(-3, -3, 3, 3), int(-now * 360 * 16) % (360 * 16), 90 * 16)
        p.restore()
        if since < 0.6:
            t = since / 0.6
            grow = 3 + 19 * (1 - (1 - t) ** 3)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(255, 200, 230, int(230 * (1 - t))), 0.5 + 3 * (1 - t)))
            p.drawEllipse(r.adjusted(-grow, -grow, grow, grow))

    def paint_confirm(self, p: QPainter):
        glass = self.card_glass if self.mini else self.glass
        p.setFont(label("Poppins", 9.5, QFont.DemiBold))
        r = self.allow_rect()
        fill = QLinearGradient(r.topLeft(), r.bottomRight())
        fill.setColorAt(0, QColor(110, 231, 255, 230))
        fill.setColorAt(1, QColor(150, 130, 255, 230))
        p.setPen(QPen(glass.color(140), 1))
        p.setBrush(fill)
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        p.setPen(QColor(15, 20, 40))
        p.drawText(r, Qt.AlignCenter, "Allow")
        r = self.deny_rect()
        p.setPen(QPen(glass.color(110), 1))
        p.setBrush(glass.color(40))
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        p.setPen(glass.color(235))
        p.drawText(r, Qt.AlignCenter, "Deny")

    def paint_progress(self, p: QPainter, area: QRectF):
        for i, item in enumerate(self.progress.items[:2]):
            r = QRectF(area.left(), area.top() + i * ROW + 6, area.width(), 16)
            font = face(item.label, 9, QFont.DemiBold)
            p.setFont(font)
            p.setPen(self.card_glass.color(235))
            p.drawText(r, Qt.AlignVCenter | Qt.AlignRight, item.detail)
            room = int(r.width() - QFontMetrics(font).horizontalAdvance(item.detail) - 14)
            p.drawText(r, Qt.AlignVCenter | Qt.AlignLeft, QFontMetrics(font).elidedText(item.label, Qt.ElideRight, room))
            track = QRectF(r.left(), r.bottom() + 4, r.width(), 4)
            p.setPen(Qt.NoPen)
            p.setBrush(self.card_glass.color(55))
            p.drawRoundedRect(track, 2, 2)
            fill = QRectF(track)
            if item.part is None:
                slide = 0.5 - 0.5 * math.cos(time.perf_counter() * 2.2)
                fill.setWidth(track.width() * 0.3)
                fill.moveLeft(track.left() + slide * track.width() * 0.7)
            else:
                fill.setWidth(max(4, track.width() * item.part))
            p.setBrush(ON)
            p.drawRoundedRect(fill, 2, 2)

    def paint_icon(self, p: QPainter, r: QRectF, icon: str, size: float):
        p.setFont(label("Segoe MDL2 Assets", size, QFont.Normal))
        p.setPen(self.glass.color(220))
        p.drawText(r, Qt.AlignCenter, icon)

    def paint_badges(self, p: QPainter):
        badges = []
        if self.hover:
            badges.append((self.grow_rect(), "\ue740"))
        if self.running or self.lesson:
            badges.append((self.halt_rect(), "\ue71a" if self.running else "\ue711"))
        for i, (r, icon) in enumerate(badges):
            self.dissolve(p, r, lambda p, r=r, icon=icon: self.paint_badge(p, r, icon), i)

    def paint_badge(self, p: QPainter, r: QRectF, icon: str):
        p.setPen(QPen(self.glass.color(70), 1))
        p.setBrush(self.glass.shade(225))
        p.drawEllipse(r)
        self.paint_icon(p, r, icon, 7.5)

    def paint_caption(self, p: QPainter):
        card = self.caption_rect()
        if card.isEmpty():
            return
        card = whole(card)
        outline = rounded(card, 20)
        self.paint_pane(p, "card", self.card_glass, outline)
        self.paint_kept(p, "card rim", outline, lambda q: paint_rim(q, outline))
        parts, tall = self.caption_parts()
        self.paint_progress(p, card.adjusted(18, 12 + tall, -18, 0))
        for text, font, y, box in parts:
            p.setFont(font)
            p.setPen(self.card_glass.color(250 if text == parts[-1][0] else 205))
            p.drawText(QRectF(card.left() + 18, card.top() + 12 + y, card.width() - 34, box.height() + 2), Qt.TextWordWrap | Qt.AlignLeft | Qt.AlignTop, text)
        if self.model():
            self.paint_tag(p, QRectF(card.left() + 16, card.bottom() - 31, self.tag_width(), 20), self.card_glass)
        if self.state == "confirm":
            self.paint_confirm(p)

    def paint_gear(self, p: QPainter):
        p.setFont(label("Segoe MDL2 Assets", 12, QFont.Normal))
        p.setPen(self.glass.color(90 if self.running else 220))
        p.drawText(self.gear_rect(), Qt.AlignCenter, "\ue713")

    def paint_auto(self, p: QPainter):
        r = self.auto_rect()
        self.knob += 0.25 * (self.guard.auto - self.knob)
        p.setFont(label("Poppins", 9, QFont.DemiBold))
        p.setPen(self.glass.color(round(150 + 90 * self.knob)))
        p.drawText(r, Qt.AlignVCenter | Qt.AlignLeft, "Auto")
        track = QRectF(r.right() - 36, r.center().y() - 10, 34, 20)
        p.setPen(Qt.NoPen)
        p.setBrush(self.glass.color(90))
        p.drawRoundedRect(track, 10, 10)
        p.setBrush(QColor(ON.red(), ON.green(), ON.blue(), round(255 * self.knob)))
        p.drawRoundedRect(track, 10, 10)
        dot = QRectF(track.left() + 2 + 14 * self.knob, track.top() + 2, 16, 16)
        p.setBrush(QColor(0, 0, 0, 40))
        p.drawEllipse(dot.translated(0, 1))
        p.setBrush(QColor(255, 255, 255))
        p.drawEllipse(dot)

    def paint_mini(self, p: QPainter):
        r = self.mini_rect()
        p.setPen(QPen(self.glass.color(70), 1))
        p.setBrush(self.glass.color(30))
        p.drawEllipse(r)
        c = r.center()
        p.setPen(QPen(self.glass.color(220), 2, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(c.x() - 5, c.y()), QPointF(c.x() + 5, c.y()))

    def paint_stop(self, p: QPainter):
        r = self.stop_rect()
        p.setPen(QPen(self.glass.color(70), 1))
        p.setBrush(self.glass.color(30))
        p.drawEllipse(r)
        c = r.center()
        p.setPen(Qt.NoPen)
        p.setBrush(self.glass.color(220))
        if self.running:
            p.drawRoundedRect(QRectF(c.x() - 5, c.y() - 5, 10, 10), 2, 2)
        else:
            p.setPen(QPen(self.glass.color(200), 1.8, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(c.x() - 4.5, c.y() - 4.5), QPointF(c.x() + 4.5, c.y() + 4.5))
            p.drawLine(QPointF(c.x() + 4.5, c.y() - 4.5), QPointF(c.x() - 4.5, c.y() + 4.5))

    def paint_bars(self, p: QPainter, area: QRectF):
        rise = 1 - (1 - min(1.0, (time.perf_counter() - self.clicked) / 0.4)) ** 3
        gap = area.width() / len(self.shown)
        width = gap * 0.55
        cy = area.center().y()
        colors = self.halo_colors()
        p.setPen(Qt.NoPen)
        for i, v in enumerate((self.shown * rise).tolist()):
            color = tone(colors, (i + 0.5) / len(self.shown))
            tall = max(width, v * area.height())
            bar = QRectF(area.left() + (i + 0.5) * gap - width / 2, cy - tall / 2, width, tall)
            for spread, alpha in ((3, 30), (0, 255)):
                color.setAlpha(alpha)
                p.setBrush(color)
                p.drawRoundedRect(bar.adjusted(-spread, -spread, spread, spread), width / 2 + spread, width / 2 + spread)

    def bubble_text(self) -> str:
        if self.question:
            return self.question
        if self.state in ("done", "confirm", "asking", "setup"):
            khmer = any("\u1780" <= ch <= "\u17ff" for ch in self.text)
            font = label("Khmer UI" if khmer else "Poppins", 11.5, QFont.DemiBold)
            room = self.deny_rect().left() - H - 12 if self.state == "confirm" else self.gear_rect().left() - H - 12 - (self.tag_width() + 6 if self.tag_width() else 0)
            if QFontMetrics(font).horizontalAdvance(self.text) > room:
                return self.text
        return ""

    def paint_bubble(self, p: QPainter):
        text = self.bubble_text()
        if not text and not self.progress.items:
            return
        khmer = any("\u1780" <= ch <= "\u17ff" for ch in text)
        p.setFont(label("Khmer UI" if khmer else "Poppins", 10.5, QFont.Medium))
        card = self.card_rect(text)
        outline = rounded(card, 20)
        self.paint_pane(p, "card", self.card_glass, outline)
        self.paint_kept(p, "card rim", outline, lambda q: paint_rim(q, outline))
        p.setPen(self.card_glass.color(250))
        rows = ROW * len(self.progress.items[:2])
        self.paint_progress(p, card.adjusted(20, card.height() - 11 - rows, -20, 0))
        p.setPen(self.card_glass.color(250))
        p.setFont(face(text, 10.5, QFont.Medium))
        p.drawText(card.adjusted(20, 11, -20, -11 - rows), Qt.TextWordWrap | Qt.AlignLeft | Qt.AlignTop, text)

    def card_rect(self, text: str) -> QRectF:
        khmer = any("\u1780" <= ch <= "\u17ff" for ch in text)
        metrics = QFontMetrics(label("Khmer UI" if khmer else "Poppins", 10.5, QFont.Medium))
        rows = ROW * len(self.progress.items[:2])
        height = rows + (min(metrics.boundingRect(QRect(0, 0, W - 40, 2000), Qt.TextWordWrap, text).height(), B - 34 - rows) if text else 0)
        return QRectF(0, -height - 30, W, height + 22)

    def paint_text(self, p: QPainter, area: QRectF):
        now = time.perf_counter()
        if self.state == "working":
            for i in range(3):
                a = 0.5 + 0.5 * math.sin(now * 6 - i * 0.9)
                p.setPen(Qt.NoPen)
                p.setBrush(self.glass.color(int(80 + 175 * a)))
                p.drawEllipse(QPointF(area.left() + 6 + i * 10, area.center().y()), 3 + a, 3 + a)
            area = area.adjusted(36, 0, 0, 0)
        khmer = any("\u1780" <= ch <= "\u17ff" for ch in self.text)
        p.setFont(label("Khmer UI" if khmer else "Poppins", 11.5, QFont.DemiBold))
        shown = SHORT.get(self.state, self.text) if self.bubble_text() == self.text else self.text
        text = p.fontMetrics().elidedText(shown, Qt.ElideRight, int(area.width()))
        p.setPen(self.glass.shade(round(85 * self.glass.veil / self.glass.most)))
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1), (0, 1.8)):
            p.drawText(area.translated(dx, dy), Qt.AlignVCenter | Qt.AlignLeft, text)
        p.setPen(self.glass.color(225 if self.state == "idle" else 255))
        p.drawText(area, Qt.AlignVCenter | Qt.AlignLeft, text)


def mix(a: QColor, b: QColor, part: float) -> QColor:
    return QColor(*(round(x + (y - x) * part) for x, y in zip(a.getRgb(), b.getRgb())))


def tone(colors: list[QColor], part: float) -> QColor:
    part = min(1.999, max(0.0, part * 2))
    return mix(colors[int(part)], colors[int(part) + 1], part % 1)


def rim(x: float, top: bool, wide: float) -> QPointF:
    x = min(wide - 5.0, max(5.0, x))
    over = max(H / 2 - x, x - (wide - H / 2), 0)
    rise = math.sqrt(max(0, (H / 2 - 4) ** 2 - over**2))
    return QPointF(x, H / 2 - rise if top else H / 2 + rise)


def canvas(area: QRect, ratio: float, draw) -> QPixmap:
    image = QPixmap(round(area.width() * ratio), round(area.height() * ratio))
    image.setDevicePixelRatio(ratio)
    image.fill(Qt.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.Antialiasing)
    p.translate(-area.topLeft())
    draw(p)
    p.end()
    return image


def glow_mask(body: QPainterPath, depth: int, power: int, ratio: float) -> QPixmap:
    def strokes(p: QPainter):
        p.setClipPath(body)
        p.setBrush(Qt.NoBrush)
        for i in range(depth, 0, -2):
            p.setPen(QPen(QColor(255, 255, 255, min(255, int(power * (1 - i / (depth + 1)) ** 2))), i * 2))
            p.drawPath(body)

    return canvas(body.boundingRect().toAlignedRect(), ratio, strokes)


def whole(r: QRectF) -> QRectF:
    return QRectF(r.toAlignedRect())


def already_running() -> bool:
    socket = QLocalSocket()
    socket.connectToServer(NAME)
    if not socket.waitForConnected(300):
        return False
    socket.write(b"show")
    socket.waitForBytesWritten(300)
    return True


def serve(ui: Overlay) -> QLocalServer:
    server = QLocalServer(ui)
    QLocalServer.removeServer(NAME)
    server.listen(NAME)
    server.newConnection.connect(lambda: ui.running or ui.set_status("done", "Pilot is already open"))
    return server


def launch(connect, steps: int, listener_args: dict, auto: bool = False):
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    if already_running():
        return
    for font in (Path(__file__).parent / "fonts").glob("*.ttf"):
        QFontDatabase.addApplicationFont(str(font))
    guard = Guard()
    guard.auto = auto or settings.load().get("auto", False)
    guard.start()
    desktop = Desktop(guard)
    ui = Overlay(connect, guard, desktop, listener_args, steps)
    serve(ui)
    ui.show()
    app.applicationStateChanged.connect(lambda state: ui.popup and state != Qt.ApplicationActive and ui.popup.close())
    app.exec()
