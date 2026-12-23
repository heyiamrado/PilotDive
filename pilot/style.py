from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import QFont, QFontMetrics, QPainterPath


def rounded(box: QRectF, radius: float):
    def outline(inset: float) -> QPainterPath:
        path = QPainterPath()
        path.addRoundedRect(box.adjusted(inset, inset, -inset, -inset), radius - inset, radius - inset)
        return path

    return outline


def face(text: str, size: float, weight) -> QFont:
    return label("Khmer UI" if any("\u1780" <= ch <= "\u17ff" for ch in text) else "Poppins", size, weight)


def fit(text: str, font: QFont, width: int, lines: int, tail: bool) -> tuple[str, QRect]:
    metrics = QFontMetrics(font)
    measure = lambda t: metrics.boundingRect(QRect(0, 0, width, 5000), Qt.TextWordWrap, t)
    room = metrics.lineSpacing() * lines + 2
    words = text.split(" ")
    shown = text
    while measure(shown).height() > room and len(words) > 1:
        words = words[1:] if tail else words[:-1]
        shown = "…" + " ".join(words) if tail else " ".join(words) + "…"
    return shown, measure(shown)


def label(family: str, size: float, weight, spacing: float = 0) -> QFont:
    font = QFont(family)
    font.setPointSizeF(size)
    font.setWeight(weight)
    font.setHintingPreference(QFont.PreferNoHinting)
    font.setLetterSpacing(QFont.AbsoluteSpacing, spacing)
    return font
