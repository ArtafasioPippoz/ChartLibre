"""Chart properties open at the right of the chart, on every system and under every style."""
from __future__ import annotations

import pytest

from app.data.sqlite_repo import SqliteRepo
from app.main_window.main_window import INSPECTOR_WIDTH, MainWindow


@pytest.fixture
def make_window(qapp, tmp_path, monkeypatch):
    windows = []

    def make(mac: bool, width: int) -> MainWindow:
        monkeypatch.setattr(MainWindow, "_mac_rail", classmethod(lambda cls: mac))
        repo = SqliteRepo(db_path=tmp_path / "p.dhub")
        window = MainWindow(repo=repo, db_path=repo.db_path)
        windows.append((window, repo))
        window.show()
        qapp.processEvents()  # the first show fits the window to the test's small screen
        window.resize(width, 720)
        window.set_inspector_shown(False)
        window._left_panel.select("tables")
        qapp.processEvents()
        return window

    yield make
    for window, repo in windows:
        window.hide()
        window.deleteLater()
        repo.close()


def test_a_wide_window_shows_both_panels(make_window, qapp):
    window = make_window(True, 1500)
    window.show_chart_properties()
    qapp.processEvents()
    assert window._properties_control.isVisible() and window._left_panel.panel_visible
    assert window._inspector_button.isChecked()
    assert window._properties_control.mapTo(window, window._properties_control.rect().topLeft()).x() \
        > window._chart_surface.geometry().right()


def test_a_laptop_window_shows_one_at_a_time(make_window, qapp):
    window = make_window(True, 1280)
    window.set_inspector_shown(True)
    qapp.processEvents()
    assert window.inspector_shown and not window._left_panel.panel_visible
    assert window.width() == 1280
    window.set_inspector_shown(False)
    assert window._left_panel.panel_visible  # back, as it had only made room
    window.set_inspector_shown(True)
    window._left_panel.select("tables")
    assert window._left_panel.panel_visible and not window.inspector_shown
    window.set_inspector_shown(True)
    qapp.processEvents()
    assert window._main_split.sizes()[2] == INSPECTOR_WIDTH


def test_the_house_in_the_sidebar_closes_the_panel_at_the_left(make_window):
    window = make_window(True, 1500)
    side = window._left_panel
    house = side.button("workspace")
    window.set_inspector_shown(True)
    house.click()
    assert not side.panel_visible and not side.isHidden() and window.inspector_shown
    assert house.isChecked() and not side.button("tables").isChecked()
    side.button("tables").click()
    assert side.panel_visible and side.button("tables").isChecked() and not house.isChecked()


def test_the_house_keeps_the_panel_closed_when_the_properties_close(make_window):
    window = make_window(True, 1500)
    window.set_inspector_shown(True)
    window._left_panel.button("workspace").click()
    window.set_inspector_shown(False)
    assert not window._left_panel.panel_visible


def test_they_are_there_without_the_macs_own_rows_too(make_window):
    window = make_window(False, 1500)
    window.show_chart_properties()
    assert window.inspector_shown and window._main_split.count() == 3
    assert window._left_panel.button("chart_properties") is None
