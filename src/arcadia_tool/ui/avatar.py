"""The circle of a person: their initials on a colour of their team (the same team, the same colour), as in the list
of the tags («@») and beside the messages of a discussion."""
import zlib

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QWidget

AVATAR_COLORS = ("#2457A6", "#0F766E", "#7C3AED", "#B45309", "#BE185D", "#0369A1", "#4D7C0F", "#9F1239")
NO_ONE = "#98A2B3"  # an unknown author, a message deleted


def initials(name):
    """«Anna Bianchi» → «AB»; one word: its first letter; nothing: «?»."""
    name = (name or "").strip()
    words = [w for w in name.split() if w[:1].isalpha()]
    return ("".join(w[0] for w in words[:2]) or name[:1] or "?").upper()


def avatar_color(key):
    """The colour of a team (its ID or name): always the same."""
    return AVATAR_COLORS[zlib.crc32((key or "").encode("utf-8")) % len(AVATAR_COLORS)] if key else NO_ONE


def paint_avatar(painter, rect, name, color, font):
    """The circle with the initials, in `rect` (a square)."""
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(color))
    painter.drawEllipse(rect)
    font = QFont(font)
    font.setPixelSize(max(int(rect.height() * 0.38), 7))
    font.setBold(True)
    painter.setFont(font)
    painter.setPen(QColor("white"))
    painter.drawText(rect, Qt.AlignCenter, initials(name))
    painter.restore()


class Avatar(QWidget):
    """The circle of a person, `size` pixels wide; the tooltip says who it is."""

    def __init__(self, name, color_key="", size=34, color=None, parent=None):
        super().__init__(parent)
        self.name, self.color = name or "", color or avatar_color(color_key)
        self.setFixedSize(size, size)
        self.setToolTip(name or "")

    def text(self):
        return initials(self.name)

    def sizeHint(self):
        return QSize(self.width(), self.height())

    def paintEvent(self, _event):
        painter = QPainter(self)
        paint_avatar(painter, QRect(0, 0, self.width(), self.height()), self.name, self.color, self.font())
        painter.end()
