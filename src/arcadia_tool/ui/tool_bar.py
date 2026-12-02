"""The toolbar at the top of the main window, always with the text of its buttons: one row while the window is wide
enough for all of them, else the buttons that do not fit the first row go on to the next one, and so on (as the words
of a paragraph). Each row is a toolbar of the window, after a break. The button «»» Qt adds at the end of a row for
the buttons that do not fit is made visible (Qt's own is barely seen with the theme), should it ever be needed."""
from PySide6.QtCore import QEvent, QObject, QSize, Qt, QTimer
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QToolBar, QToolButton

from arcadia_tool.ui.theme import TEXT, icon

EXTENSION = "qt_toolbar_ext_button"  # the button Qt adds for the actions that do not fit
EXTENSION_WIDTH = 26  # Qt's own is 12 px wide, with an arrow the theme does not draw
EXTENSION_TIP = "Altri comandi"
ICON_SIZE = QSize(18, 18)


class ToolBar(QToolBar):
    """A row of the toolbar: text beside the icons, not movable; `changed` is called when the width its buttons
    need may have changed (a button shown, hidden, renamed: «Notifiche (3)»)."""

    def __init__(self, title, parent=None):
        super().__init__(title, parent)
        self.setMovable(False)
        self.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.setIconSize(ICON_SIZE)
        self.changed = None

    def buttons(self):
        """{action: its button}, of the visible actions shown as a button (not the separators and the widgets)."""
        found = {}
        for action in self.actions():
            button = self.widgetForAction(action)
            if action.isVisible() and isinstance(button, QToolButton):
                found[action] = button
        return found

    def needed_width(self):
        """The width its buttons need (the layout keeps the hint of its last layout otherwise)."""
        self.layout().invalidate()
        return self.layout().sizeHint().width()

    def style_extension(self):
        button = self.findChild(QToolButton, EXTENSION)
        if button is not None and button.toolTip() != EXTENSION_TIP:
            button.setIcon(icon("mdi6.chevron-double-right", TEXT))
            button.setIconSize(ICON_SIZE)
            button.setToolTip(EXTENSION_TIP)
            button.setMinimumWidth(EXTENSION_WIDTH)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.style_extension()

    def actionEvent(self, event):
        super().actionEvent(event)
        if self.changed and event.type() == QEvent.ActionChanged:
            self.changed()


def separator(parent):
    """A separator among the actions of the toolbar (hidden at the start and at the end of a row)."""
    action = QAction(parent)
    action.setSeparator(True)
    return action


class ToolBarRows(QObject):
    """The actions of the toolbar of `window`, in this order (separators made with `separator`, widgets as
    QWidgetAction), laid out in as few rows as the width of the window allows."""

    def __init__(self, window, items, title="Principale"):
        super().__init__(window)
        self.window = window
        self.items = list(items)
        self.title = title
        self.bars = []
        self._pending = False
        self._fitting = False
        self._bar(0).addActions(self.items)
        window.installEventFilter(self)

    def _bar(self, index):
        """The toolbar of the row (made when first needed, after a break)."""
        while len(self.bars) <= index:
            bar = ToolBar(self.title if not self.bars else f"{self.title} ({len(self.bars) + 1})", self.window)
            bar.changed = self.schedule
            if self.bars:
                self.window.addToolBarBreak()
            self.window.addToolBar(bar)
            self.bars.append(bar)
        return self.bars[index]

    def actions(self):
        """All the actions of the toolbar, in order (on whatever row)."""
        return list(self.items)

    def rows(self):
        """The visible actions (not the separators) of each row in use."""
        rows = [[a for a in bar.actions() if a.isVisible() and not a.isSeparator()] for bar in self.bars]
        return [row for row in rows if row]

    def eventFilter(self, watched, event):
        if watched is self.window and event.type() in (QEvent.Resize, QEvent.Show):
            self.schedule()
        return False

    def schedule(self):
        if not self._pending and not self._fitting:
            self._pending = True
            QTimer.singleShot(0, self.fit)

    def _widths(self):
        """{action: the width of its button or widget}, of the actions shown (all the separators)."""
        widths = {}
        for bar in self.bars:
            for action in bar.actions():
                widget = bar.widgetForAction(action)
                if widget is not None and (action.isSeparator() or action.isVisible()):
                    widths[action] = widget.sizeHint().width()
        return widths

    def _overhead(self, widths):
        """The width of a row besides its buttons (margins, padding), and the spacing between two buttons."""
        bar = self.bars[0]
        spacing = max(bar.layout().spacing(), 0)
        shown = [a for a in bar.actions() if a in widths and a.isVisible()]
        used = sum(widths[a] for a in shown) + spacing * max(len(shown) - 1, 0)
        return max(bar.needed_width() - used, 0), spacing

    def plan(self, available):
        """The actions of each row: each row takes all the actions that fit after those of the rows above."""
        widths = self._widths()
        overhead, spacing = self._overhead(widths)

        def width(row):
            shown = trimmed([a for a in row if a in widths])
            return overhead + sum(widths[a] for a in shown) + spacing * max(len(shown) - 1, 0)

        rows = [[]]
        for action in self.items:
            shown = action in widths and (action.isSeparator() or action.isVisible())
            if shown and not action.isSeparator() and trimmed(rows[-1]) and width(rows[-1] + [action]) > available:
                rows.append([])
            rows[-1].append(action)
        return rows

    def fit(self):
        self._pending = False
        self._fitting = True  # moving the actions and showing the separators: not a change to fit again
        try:
            rows = self.plan(self.window.width())
            for index, row in enumerate(rows):
                self._bar(index)
            if [bar.actions() for bar in self.bars[:len(rows)]] != rows:
                for bar in self.bars:  # removed first: a widget (the profile of checks) is in one toolbar only
                    for action in bar.actions():
                        bar.removeAction(action)
                for bar, row in zip(self.bars, rows):
                    bar.addActions(row)
            for index, bar in enumerate(self.bars):
                bar.setVisible(index < len(rows))
            for row in rows:
                kept = trimmed(row)
                for action in row:
                    if action.isSeparator():
                        action.setVisible(action in kept)
            for bar in self.bars:
                bar.style_extension()
        finally:
            self._fitting = False


def trimmed(row):
    """The actions of a row that are shown: the visible ones, without separators at its start, at its end, or after
    another separator."""
    shown = []
    for action in row:
        if action.isSeparator():
            if shown and not shown[-1].isSeparator():
                shown.append(action)
        elif action.isVisible():
            shown.append(action)
    while shown and shown[-1].isSeparator():
        shown.pop()
    return shown
