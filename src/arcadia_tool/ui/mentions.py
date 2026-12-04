"""Tags in a text box (see model.mentions): typing «@» opens the list of the Design Authority, the teams and their
members, filtered by what follows; the one chosen is written «@[Nome]». The button «@ Menziona…» does the same."""
import zlib

from PySide6.QtCore import QEvent, QObject, QRect, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QStandardItem, QStandardItemModel, QTextCursor
from PySide6.QtWidgets import (QCompleter, QFrame, QListView, QPlainTextEdit, QStyle,
                               QStyledItemDelegate, QTextEdit, QToolButton)

from arcadia_tool.model.mentions import candidates, tag
from arcadia_tool.ui.theme import ACCENT, ACCENT_SOFT, BORDER, MUTED, SURFACE, TEXT, icon

SEPARATOR = "  —  "  # between the name and its detail, in the text the list filters on
MAX_PREFIX = 40
POPUP_WIDTH = 380
ROW_HEIGHT = 44
KIND, LABEL, DETAIL = Qt.UserRole + 1, Qt.UserRole + 2, Qt.UserRole + 3
# The colour of the circle of a member, by their team (the same team, the same colour).
AVATAR_COLORS = ("#2457A6", "#0F766E", "#7C3AED", "#B45309", "#BE185D", "#0369A1", "#4D7C0F", "#9F1239")
KIND_GLYPHS = {"team": "mdi6.account-group", "da": "mdi6.shield-account"}


def _initials(name):
    words = [w for w in name.split() if w[:1].isalpha()]
    return ("".join(w[0] for w in words[:2]) or name[:1]).upper()


def _subtitle(kind, detail):
    if kind == "da":
        return f"Tutti i membri · team {detail}" if detail else "Tutti i membri"
    if kind == "team":
        return f"Team · {detail} · tutti i membri" if detail and detail != "Team" else "Team · tutti i membri"
    return f"Membro di {detail}" if detail else "Membro"


class MentionDelegate(QStyledItemDelegate):
    """A row of the list: a circle (the initials of a member, the icon of a team or of the DA), the name in bold with
    what was typed after «@» highlighted, what it is below."""

    def __init__(self, prefix, parent=None):
        super().__init__(parent)
        self.prefix = prefix  # () → what is typed after «@»

    def sizeHint(self, option, index):
        return QSize(POPUP_WIDTH - 12, ROW_HEIGHT)

    def paint(self, painter, option, index):
        kind, label, detail = index.data(KIND), index.data(LABEL) or "", index.data(DETAIL) or ""
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        rect = option.rect.adjusted(4, 2, -4, -2)
        selected = option.state & QStyle.State_Selected
        hovered = option.state & QStyle.State_MouseOver
        if selected or hovered:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(ACCENT_SOFT if selected else "#F3F6FA"))
            painter.drawRoundedRect(rect, 6, 6)
        # The circle.
        size = 28
        circle = QRect(rect.left() + 8, rect.center().y() - size // 2 + 1, size, size)
        if kind == "member":
            color = QColor(AVATAR_COLORS[zlib.crc32(detail.encode("utf-8")) % len(AVATAR_COLORS)])
            painter.setPen(Qt.NoPen)
            painter.setBrush(color)
            painter.drawEllipse(circle)
            font = QFont(option.font)
            font.setPointSizeF(max(font.pointSizeF() * 0.8, 7))
            font.setBold(True)
            painter.setFont(font)
            painter.setPen(QColor("white"))
            painter.drawText(circle, Qt.AlignCenter, _initials(label))
        else:
            color = QColor(ACCENT if kind == "da" else "#0F766E")
            soft = QColor(color)
            soft.setAlpha(30)
            painter.setPen(Qt.NoPen)
            painter.setBrush(soft)
            painter.drawEllipse(circle)
            icon(KIND_GLYPHS.get(kind, "mdi6.at"), color.name()).paint(painter, circle.adjusted(6, 6, -6, -6))
        # The name, with what was typed highlighted, and what it is.
        left = circle.right() + 10
        bold = QFont(option.font)
        bold.setBold(True)
        metrics = QFontMetrics(bold)
        name_rect = QRect(left, rect.top() + 4, rect.right() - left - 6, metrics.height())
        name = metrics.elidedText(label, Qt.ElideRight, name_rect.width())
        typed = (self.prefix() or "").strip()
        at = name.casefold().find(typed.casefold()) if typed else -1
        painter.setFont(bold)
        x = name_rect.left()
        for part, highlight in ((name[:at], False), (name[at:at + len(typed)], True), (name[at + len(typed):], False)) \
                if at >= 0 else ((name, False),):
            if not part:
                continue
            width = metrics.horizontalAdvance(part)
            if highlight:
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor("#FDE68A"))
                painter.drawRoundedRect(QRect(x - 1, name_rect.top(), width + 2, name_rect.height()), 3, 3)
            painter.setPen(QColor(TEXT))
            painter.drawText(QRect(x, name_rect.top(), width + 2, name_rect.height()), Qt.AlignLeft | Qt.AlignVCenter,
                             part)
            x += width
        small = QFont(option.font)
        small.setPointSizeF(max(small.pointSizeF() * 0.88, 7))
        painter.setFont(small)
        painter.setPen(QColor(MUTED))
        sub_metrics = QFontMetrics(small)
        sub_rect = QRect(left, name_rect.bottom() + 1, name_rect.width(), sub_metrics.height())
        painter.drawText(sub_rect, Qt.AlignLeft | Qt.AlignVCenter,
                         sub_metrics.elidedText(_subtitle(kind, detail), Qt.ElideRight, sub_rect.width()))
        painter.restore()


def _style(view):
    """The list of the completer (its own, which it deletes), with the look of ATLAS."""
    view.setObjectName("mentionPopup")
    view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    view.setUniformItemSizes(True)
    view.setMouseTracking(True)
    view.setFrameShape(QFrame.NoFrame)
    view.setStyleSheet(f"QListView#mentionPopup {{ background: {SURFACE}; border: 1px solid {BORDER}; "
                       "border-radius: 8px; outline: 0; }"
                       "QListView#mentionPopup::item { border: none; }")


class MentionCompleter(QObject):
    """Tags for `editor` (a QPlainTextEdit or a QTextEdit) among the people and the teams of `model`."""

    def __init__(self, editor, model):
        super().__init__(editor)
        self.editor = editor
        self.items = candidates(model)
        self.by_text = {self._shown(c): c for c in self.items}
        self.completer = QCompleter(editor)
        # The list has the completer as parent: without one, Python would delete it at once (an empty list).
        rows = QStandardItemModel(self.completer)
        for shown, candidate in self.by_text.items():
            item = QStandardItem(shown)  # what is filtered on: the name and its detail
            item.setData(candidate.kind, KIND)
            item.setData(candidate.label, LABEL)
            item.setData(candidate.detail, DETAIL)
            rows.appendRow(item)
        self.completer.setModel(rows)
        self.completer.setCaseSensitivity(Qt.CaseInsensitive)
        self.completer.setFilterMode(Qt.MatchContains)
        self.completer.setCompletionMode(QCompleter.PopupCompletion)
        self.completer.setMaxVisibleItems(8)
        self.completer.setWrapAround(False)  # down on the last one stays on it (not on «none»)
        self.completer.setWidget(editor)
        self._styled = False
        self.completer.activated[str].connect(self.insert)
        editor.textChanged.connect(self._typed)

    @staticmethod
    def _shown(candidate):
        return f"{candidate.label}{SEPARATOR}{candidate.detail}" if candidate.detail else candidate.label

    def _prefix(self):
        """What follows the «@» being typed, before the cursor, or None if the cursor is not after one."""
        cursor = self.editor.textCursor()
        block = cursor.block().text()[:cursor.positionInBlock()]
        at = block.rfind("@")
        if at < 0 or (at > 0 and not block[at - 1].isspace() and block[at - 1] not in "([,;"):
            return None
        prefix = block[at + 1:]
        if prefix.startswith("[") or "]" in prefix or len(prefix) > MAX_PREFIX or "  " in prefix:
            return None
        return prefix

    def _typed(self):
        prefix = self._prefix()
        if prefix is None:
            self.completer.popup().hide()
            return
        self.completer.setCompletionPrefix(prefix)
        if self.completer.completionCount() == 0:
            self.completer.popup().hide()
            return
        self._open()

    def _popup(self):
        """The list of the completer, with the look of ATLAS: made when it is first shown (only then created by
        the completer, which owns and deletes it)."""
        popup = self.completer.popup()
        if not self._styled:
            self._styled = True
            _style(popup)
            popup.setItemDelegate(MentionDelegate(lambda: self._prefix() or "", popup))
            # Installed after the one of the completer, it sees the keys first: Invio (or Tab) chooses the one
            # selected, and does not reach the text (the completer would close the list and start a new line).
            popup.installEventFilter(self)
        return popup

    def eventFilter(self, watched, event):
        if event.type() == QEvent.KeyPress and event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Tab) \
                and watched is self.completer.popup() and watched.isVisible():
            index = watched.currentIndex()
            if not index.isValid() and self.completer.completionCount():
                index = self.completer.completionModel().index(0, 0)
            if index.isValid():
                self.insert(index.data())
                return True
        return False

    def _open(self):
        self._popup()
        rect = self.editor.cursorRect()
        rect.setWidth(POPUP_WIDTH)
        self.completer.complete(rect)
        popup = self.completer.popup()
        if not popup.currentIndex().isValid():  # Invio chooses the first one
            popup.setCurrentIndex(self.completer.completionModel().index(0, 0))
        popup.viewport().update()  # the highlight follows what is typed

    def insert(self, shown):
        """The tag chosen replaces «@…» typed."""
        candidate = self.by_text.get(shown)
        if candidate is None:
            return
        prefix = self._prefix()
        cursor = self.editor.textCursor()
        if prefix is not None:
            cursor.movePosition(QTextCursor.Left, QTextCursor.KeepAnchor, len(prefix) + 1)
        cursor.insertText(tag(candidate.label) + " ")
        self.editor.setTextCursor(cursor)
        self.completer.popup().hide()

    def start(self):
        """«@ Menziona…»: an «@» written at the cursor, and the list opened."""
        cursor = self.editor.textCursor()
        before = cursor.block().text()[:cursor.positionInBlock()]
        cursor.insertText(("" if not before or before[-1].isspace() else " ") + "@")
        self.editor.setTextCursor(cursor)
        self.editor.setFocus()
        self._typed()
        if self._prefix() is not None:
            self.completer.setCompletionPrefix("")
            self._open()


def mention_button(completer, text="Menziona…"):
    button = QToolButton()
    button.setIcon(icon("mdi6.at"))
    button.setText(text)
    button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
    button.setToolTip("Menziona la Design Authority, un team o un suo membro: riceve una notifica. Si può anche "
                      "scrivere «@» nel testo.")
    button.setFocusPolicy(Qt.NoFocus)
    button.clicked.connect(lambda _c=False: completer.start())
    return button


def attach(editor, model):
    """A completer of tags for a text box (QPlainTextEdit, QTextEdit, or a RichTextEdit)."""
    target = getattr(editor, "editor", editor)
    if not isinstance(target, (QPlainTextEdit, QTextEdit)):
        return None
    return MentionCompleter(target, model)
