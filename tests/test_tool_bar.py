"""The toolbar at the top of the main window in a narrow window: the buttons always show their text; those that do not
fit the first row go on to the next one, each row taking as many as fit (as the words of a paragraph), with no
separator at the start or at the end of a row. No button is lost down to the narrow windows."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QApplication, QComboBox, QMainWindow, QWidgetAction

from arcadia_tool.storage.project import Project
from arcadia_tool.ui.theme import apply_theme, icon
from arcadia_tool.ui.tool_bar import ToolBarRows, separator, trimmed


@pytest.fixture(scope="module")
def app():
    app = QApplication.instance() or QApplication([])
    apply_theme(app)
    return app


def resized(app, window, width):
    window.resize(width, 600)
    app.processEvents()
    app.processEvents()


def hidden(rows):
    """The visible actions whose button a row could not place (they are in the menu of its «»»)."""
    return [a.text() for bar in rows.bars for a, b in bar.buttons().items() if not b.isVisible()]


def with_text(rows):
    return all(b.toolButtonStyle() == Qt.ToolButtonTextBesideIcon for bar in rows.bars
               for b in bar.buttons().values())


def one_row_width(rows):
    return rows.bars[0].needed_width()


@pytest.fixture
def toolbar(app):
    window = QMainWindow()
    items = []
    for group in range(3):
        if items:
            items.append(separator(window))
        items += [QAction(icon("mdi6.folder-open-outline"), f"Comando {group}.{i}", window) for i in range(4)]
    combo = QComboBox()
    combo.addItems(["Predefinito", "Revisione di fase"])
    widget = QWidgetAction(window)
    widget.setDefaultWidget(combo)
    items.insert(2, widget)
    rows = ToolBarRows(window, items)
    window.show()
    yield window, rows, items, combo
    window.close()


def test_one_row_while_all_fit(app, toolbar):
    window, rows, items, _combo = toolbar
    resized(app, window, 3000)
    assert len(rows.rows()) == 1
    assert hidden(rows) == [] and with_text(rows)


def test_each_row_takes_as_many_buttons_as_fit(app, toolbar):
    window, rows, items, _combo = toolbar
    resized(app, window, 3000)
    full = one_row_width(rows)
    resized(app, window, full - 10)  # only the last button goes on to the second row
    assert [len(r) for r in rows.rows()] == [12, 1]
    assert rows.rows()[1][0].text() == "Comando 2.3"
    resized(app, window, full // 2)
    assert len(rows.rows()) >= 2
    for bar in rows.bars:
        if bar.isVisible():
            assert bar.needed_width() <= window.width()  # every row fits…
    assert hidden(rows) == [] and with_text(rows)
    resized(app, window, 3000)  # wider again: one row
    assert len(rows.rows()) == 1 and not rows.bars[1].isVisible()
    assert [a for a in rows.bars[0].actions()] == items  # in their order


def test_no_separator_at_the_start_or_end_of_a_row(app, toolbar):
    window, rows, items, _combo = toolbar
    resized(app, window, 3000)
    full = one_row_width(rows)
    for width in range(full - 40, 300, -37):
        resized(app, window, width)
        for bar in rows.bars:
            shown = [a for a in bar.actions() if a.isVisible()]
            if shown:
                assert not shown[0].isSeparator() and not shown[-1].isSeparator(), width
                assert shown == trimmed(bar.actions())
        assert hidden(rows) == [], width


def test_the_widget_moves_with_its_row(app, toolbar):
    window, rows, items, combo = toolbar
    resized(app, window, 3000)
    resized(app, window, 250)  # the combo on a row after the first
    assert combo.isVisible()
    resized(app, window, 3000)
    assert combo.isVisible() and combo.parent() is rows.bars[0]


def test_renamed_action_lays_the_rows_again(app, toolbar):
    window, rows, items, _combo = toolbar
    resized(app, window, 3000)
    resized(app, window, one_row_width(rows) + 20)
    assert len(rows.rows()) == 1
    items[-1].setText("Comando con un testo molto più lungo di prima")
    app.processEvents()
    assert len(rows.rows()) == 2


def test_main_window_keeps_every_button_with_its_text(app, tmp_path):
    from arcadia_tool.ui.main_window import MainWindow
    window = MainWindow()
    window._set_project(Project.create(tmp_path / "p", "Prova"))
    window.show()
    rows = window.toolbar_rows
    for width in (1920, 1366, 1024, 800, 700):
        resized(app, window, width)
        assert hidden(rows) == [], width
        assert with_text(rows), width
    resized(app, window, 3000)
    assert len(rows.rows()) == 1
    full = one_row_width(rows)  # the widths depend on the font: measured, not written here
    resized(app, window, full - 10)  # the first row as full as it can be, the rest on the second one
    first, second = rows.rows()
    assert first[0] is window.new_action and second[-1] is window.notifications_action
    assert rows.actions().index(second[0]) > rows.actions().index(first[-1])  # in their order
    window.close()
