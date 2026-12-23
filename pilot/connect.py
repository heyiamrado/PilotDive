import ctypes
import threading

import mss
from PySide6.QtCore import QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QPainter, QPainterPath
from PySide6.QtWidgets import QApplication, QButtonGroup, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from . import account
from .account import Choice
from .glass import Glass, css, paint_glass, paint_rim

WIDE = 440
PROTECT = "Protect this key"
SURE = "Yes, move it"
RADIUS = 22
HIDDEN = 0x11
PAGES = {"claude": "https://platform.claude.com/settings/keys", "openai": "https://platform.openai.com/api-keys"}
SAVERS = [("Haiku + Sonnet", "haiku"), ("Sonnet", "sonnet"), ("Opus", "opus")]
PRICES = {
    "haiku": "Cheapest and fastest. Haiku does the easy steps, and Sonnet helps with hard ones.",
    "sonnet": "Sonnet for every step. Stronger, but about 20 times the price of Haiku.",
    "opus": "Opus for every step. The strongest and slowest, about 40 times the price of Haiku.",
}
ABOUT = {
    "claude": "Tested most, and the best choice for Pilot. A claude.ai plan is separate from an API key.",
    "openai": "New: not tested with a real OpenAI account yet. Costs and the daily limit are not counted.",
    "open": "Any OpenAI-compatible service, or a model on your PC. It must support tools. Costs are not counted.",
}
STYLE = """
QWidget {{ color: {ink}; font: 500 10pt Poppins, "Khmer UI"; background: transparent; }}
QLabel#title {{ font-size: 14pt; font-weight: 600; }}
QLabel#soft, QLabel#name {{ color: {soft}; font-size: 9pt; }}
QLineEdit {{ background: {field}; border: 1px solid {line}; border-radius: 11px; padding: 8px 12px; selection-background-color: #308cff; selection-color: white; }}
QLineEdit:focus {{ border: 1px solid #308cff; }}
QPushButton {{ background: {field}; border: 1px solid {line}; border-radius: 11px; padding: 8px 14px; min-height: 19px; }}
QPushButton:hover {{ background: {touch}; }}
QPushButton:checked {{ background: #308cff; border-color: #308cff; color: white; }}
QPushButton#main {{ background: #308cff; border-color: #308cff; color: white; font-weight: 600; }}
QPushButton#main:disabled {{ background: {touch}; border-color: {line}; color: {soft}; }}
QPushButton#link {{ background: transparent; border: none; padding: 2px; font-size: 9pt; text-decoration: underline; }}
"""


class Connect(QWidget):
    tested = Signal(object, str)

    def __init__(self, saved):
        super().__init__(None, Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle("PilotDive: choose your AI")
        self.setFixedWidth(WIDE)
        self.saved = saved
        self.glass = Glass(least=0.45, most=0.86, blur=10)
        self.grabber = mss.mss()
        self.dark = None
        self.tested.connect(self.finish)
        self.build()
        self.panes = QTimer(self, timeout=self.refresh, interval=60)

    def build(self):
        rows = QVBoxLayout(self)
        rows.setContentsMargins(26, 22, 26, 22)
        rows.setSpacing(10)
        rows.addWidget(self.text("Choose your AI", "title"))
        self.tabs = self.choices([(name, key) for key, name in account.NAMES.items()], rows, self.turn)
        self.about = self.text("", "soft", rows)
        self.form = QGridLayout()
        self.form.setVerticalSpacing(6)
        rows.addLayout(self.form)
        self.url = self.field("Address", "http://localhost:11434/v1")
        self.model = self.field("Model name", "")
        self.key = self.field("API key", "")
        self.key[1].setEchoMode(QLineEdit.Password)
        self.saver = self.choices(SAVERS, rows, self.explain)
        self.price = self.text("", "soft", rows)
        self.savers = [self.price, *self.saver.buttons()]
        links = QHBoxLayout()
        self.page = self.button("Get a key", "link", self.browse, links)
        self.drop = self.button("Forget the saved key", "link", self.forget, links)
        self.move_in = self.button(PROTECT, "link", self.protect, links)
        links.addStretch()
        rows.addLayout(links)
        self.note = self.text("", "", rows)
        ends = QHBoxLayout()
        ends.addStretch()
        self.button("Cancel", "", self.close, ends)
        self.go = self.button("Test and save", "main", self.check, ends)
        rows.addLayout(ends)

    def text(self, words: str, name: str, rows=None) -> QLabel:
        made = QLabel(words, objectName=name, wordWrap=True)
        made.setTextFormat(Qt.PlainText)
        if rows is not None:
            rows.addWidget(made)
        return made

    def button(self, words: str, name: str, run, row) -> QPushButton:
        made = QPushButton(words, objectName=name, cursor=Qt.PointingHandCursor, autoDefault=False)
        made.clicked.connect(lambda: run())
        row.addWidget(made)
        return made

    def choices(self, items: list[tuple[str, str]], rows, pick) -> QButtonGroup:
        group, row = QButtonGroup(self), QHBoxLayout()
        row.setSpacing(8)
        for words, value in items:
            one = QPushButton(words, checkable=True, cursor=Qt.PointingHandCursor)
            one.setProperty("value", value)
            group.addButton(one)
            row.addWidget(one, 1)
        group.buttonClicked.connect(lambda one: pick(one.property("value")))
        rows.addLayout(row)
        return group

    def field(self, name: str, hint: str) -> tuple[QLabel, QLineEdit]:
        at = self.form.rowCount()
        box = QLineEdit(placeholderText=hint)
        box.returnPressed.connect(self.check)
        head = self.text(name, "name")
        self.form.addWidget(head, at, 0)
        self.form.addWidget(box, at + 1, 0)
        return head, box

    def select(self, group: QButtonGroup, value: str):
        for one in group.buttons():
            one.setChecked(one.property("value") == value)

    def open(self):
        now = account.choice()
        self.select(self.tabs, now.provider)
        self.turn(now.provider)
        self.show()
        self.activateWindow()
        self.key[1].setFocus()

    def turn(self, provider: str):
        now = account.choice(provider)
        self.provider = provider
        self.about.setText(ABOUT[provider])
        self.known = now
        self.select(self.saver, now.model)
        self.explain(now.model)
        for part, shown in ((self.url, provider == "open"), (self.model, provider != "claude"), (self.savers, provider == "claude")):
            [w.setVisible(shown) for w in part]
        self.url[1].setText(now.url)
        self.model[1].setText(now.model)
        self.key[1].clear()
        self.move_in.setText(PROTECT)
        self.hints()
        self.page.setVisible(provider in PAGES)
        self.note.setText("")
        self.fit()

    def hints(self):
        saved = bool(account.stored(self.provider).get("key"))
        self.known = account.choice(self.provider)
        self.move_in.setVisible(account.exposed(self.provider))
        usual = "Paste your key" if self.provider != "open" else "Leave empty if it needs none"
        self.key[1].setPlaceholderText("Saved. Leave empty to keep it" if saved else "Using the key from Windows" if self.known.key else usual)
        self.drop.setVisible(saved)

    def fit(self):
        self.layout().activate()
        self.setFixedHeight(self.layout().totalHeightForWidth(WIDE))

    def browse(self):
        QDesktopServices.openUrl(QUrl(PAGES[self.provider]))

    def explain(self, model: str):
        self.price.setText(PRICES.get(model, ""))
        self.fit()

    def protect(self):
        if self.move_in.text() != SURE:
            self.move_in.setText(SURE)
            self.say(f"This key is in plain text in your Windows settings ({account.KEYS[self.provider]}). Moving it hides it there, so other programs that use it will need their own key.")
            return
        done = account.protect(self.provider)
        self.move_in.setText(PROTECT)
        self.hints()
        self.say("Done. The key is now only in the protected store." if done else "That didn't work, so nothing was changed.")

    def forget(self):
        account.forget(self.provider)
        self.hints()
        self.say("The key is deleted from this PC. Pilot uses it until you close it.")

    def say(self, words: str):
        self.note.setText(words)
        self.fit()

    def picked(self) -> Choice:
        model = self.saver.checkedButton().property("value") if self.provider == "claude" else self.model[1].text().strip()
        url = self.url[1].text().strip().rstrip("/") if self.provider == "open" else ""
        same = self.provider != "open" or url == self.known.url
        return Choice(self.provider, model, url, self.key[1].text().strip() or (self.known.key if same else ""))

    def check(self):
        if not self.go.isEnabled():
            return
        self.go.setEnabled(False)
        self.say("Testing the connection. The first time can take a little longer…")
        new = self.picked()
        threading.Thread(target=self.probe, args=(new,), daemon=True).start()

    def probe(self, new: Choice):
        try:
            wrong = account.test(new)
        except Exception as e:
            print(f"connection test failed: {type(e).__name__}")
            wrong = "The test failed. Check what you typed and try again."
        self.tested.emit(new, wrong)

    def finish(self, new: Choice, wrong: str):
        self.go.setEnabled(True)
        if not self.isVisible():
            return
        if wrong:
            self.say(wrong)
            return
        try:
            account.save(new)
        except OSError:
            self.say("Windows didn't save the key. Please press the button again.")
            return
        self.key[1].clear()
        board = QApplication.clipboard()
        if new.key and board.text().strip() == new.key:
            board.clear()
        self.close()
        self.saved(new)

    def outline(self, inset: float) -> QPainterPath:
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()).adjusted(inset, inset, -inset, -inset), RADIUS - inset, RADIUS - inset)
        return path

    def refresh(self):
        ratio, g = self.devicePixelRatioF(), self.geometry()
        try:
            raw = self.grabber.grab({"left": round(g.x() * ratio), "top": round(g.y() * ratio), "width": round(g.width() * ratio), "height": round(g.height() * ratio)})
        except mss.ScreenShotError:
            return
        self.glass.show(tuple(raw.size), raw.rgb, RADIUS, ratio)
        if self.glass.dark != self.dark:
            self.dark, color = self.glass.dark, self.glass.color
            self.setStyleSheet(STYLE.format(ink=css(color(245)), soft=css(color(205)), field=css(color(26)), touch=css(color(52)), line=css(color(70))))
            self.fit()
        self.update()

    def showEvent(self, event):
        ctypes.windll.user32.SetWindowDisplayAffinity(int(self.winId()), HIDDEN)
        self.refresh()
        self.panes.start()
        super().showEvent(event)

    def closeEvent(self, event):
        self.panes.stop()
        self.key[1].clear()
        super().closeEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        paint_glass(p, self.glass, self.outline)
        paint_rim(p, self.outline)

    def mousePressEvent(self, event):
        self.windowHandle().startSystemMove()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.close()
