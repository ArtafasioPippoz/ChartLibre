"""On macOS the empty parts of the panels' top strip move the window; what is there to click keeps its click."""
from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QIcon, QWindow
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel, QWidget

from app.data.sqlite_repo import SqliteRepo
from app.main_window import main_window as main_window_module
from app.widgets.nav_bar import DRAG_STRIP_HEIGHT, NavBarItem, NavigationBar, NavPanel


@pytest.fixture
def moves(monkeypatch) -> list:
    asked: list = []
    monkeypatch.setattr(QWindow, "startSystemMove", lambda self: asked.append(self) or True)
    return asked


@pytest.fixture
def window(qapp, tmp_path: Path):
    repo = SqliteRepo(db_path=tmp_path / "w.dhub")
    built = main_window_module.MainWindow(repo=repo, db_path=repo.db_path)
    built._left_panel.drag_window_by_top()  # on every platform here; the window asks for it on macOS only
    built.resize(1200, 700)
    built.show()
    qapp.processEvents()
    yield built
    built.close()
    repo.close()


def _press(widget: QWidget, at: QPoint) -> None:
    QTest.mousePress(widget, Qt.MouseButton.LeftButton, pos=at)
    QTest.mouseRelease(widget, Qt.MouseButton.LeftButton, pos=at)


def _empty_points(window) -> list[tuple[QWidget, QPoint]]:
    """The segments bar's margin on the properties pages: what a hand takes hold of."""
    window.show_chart_properties()
    bar = window.findChild(QWidget, "inspectorSegmentsBar")
    assert bar is not None and bar.isVisible()
    return [(bar, QPoint(3, 3)), (bar, QPoint(bar.width() - 3, bar.height() - 2)),
            (window._left_panel.panels, QPoint(20, 3))]


def test_the_empty_top_of_the_properties_panels_moves_the_window(qapp, window, moves) -> None:
    for widget, at in _empty_points(window):
        qapp.processEvents()
        before = len(moves)
        _press(widget, at)
        assert len(moves) == before + 1, (widget.objectName(), at)


def test_a_title_on_another_page_moves_it_too(qapp, window, moves) -> None:
    window._left_panel.select("tables")
    qapp.processEvents()
    panels = window._left_panel.panels
    if window._mac_rail():  # the table's capsule is at the top there: the room around it is the handle
        _press(panels, QPoint(3, 3))
        assert len(moves) == 1
        _press(window._rail_search.field, QPoint(40, 8))
        assert len(moves) == 1  # the field keeps its click
        return
    titles = [label for label in panels.findChildren(QLabel)
              if label.isVisible() and label.mapTo(panels, QPoint(2, 2)).y() < DRAG_STRIP_HEIGHT]
    assert titles
    _press(titles[0], QPoint(2, 2))
    assert len(moves) == 1


def test_a_segment_keeps_its_click(qapp, window, moves) -> None:
    window.show_chart_properties()
    qapp.processEvents()
    segments = [button for button in window.findChildren(QWidget, "segment") if button.isVisible()]
    assert len(segments) > 1
    segments[1].click()
    _press(segments[0], segments[0].rect().center())
    assert segments[0].isChecked() and not moves


def test_lower_down_nothing_moves(qapp, window, moves) -> None:
    window.show_chart_properties()
    panels = window._left_panel.panels
    _press(panels, QPoint(3, DRAG_STRIP_HEIGHT + 20))
    QTest.mousePress(panels, Qt.MouseButton.RightButton, pos=QPoint(3, 3))
    assert not moves


def test_a_double_click_on_the_strip_maximizes(qapp, window, moves) -> None:
    panels = window._left_panel.panels
    asked: list[str] = []
    window.showMaximized = lambda: asked.append("max")  # offscreen has no window manager to ask
    QTest.mouseDClick(panels, Qt.MouseButton.LeftButton, pos=QPoint(20, 3))
    assert asked == ["max"]


def test_a_bar_that_was_not_asked_moves_nothing(qapp, moves) -> None:
    bar = NavigationBar({"s": {"a": NavBarItem("A", QIcon(), NavPanel())}})
    bar.show()
    qapp.processEvents()
    _press(bar.panels, QPoint(3, 3))
    assert not moves
    bar.close()
