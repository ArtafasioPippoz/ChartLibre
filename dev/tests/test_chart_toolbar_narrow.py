"""On a narrow chart the toolbar scrolls and the zoom slider gives way: nothing overlaps."""
from __future__ import annotations

from collections.abc import Iterator

import pytest
from PySide6.QtWidgets import QApplication

from app.data.sqlite_repo import SqliteRepo
from app.widgets.chart_panel import ChartPanel
from dev.tests._figure_factory import create_renderer_showcase_db


@pytest.fixture
def panel(qapp, tmp_path) -> Iterator[ChartPanel]:
    path = tmp_path / "showcase.dhub"
    ids = create_renderer_showcase_db(path, n_points=50)
    repo = SqliteRepo(db_path=path)
    widget = ChartPanel(repo, ids["Scatter Plot"])
    widget.set_resize_mode("FIXED", persist=False)
    widget.show()
    yield widget
    widget.close()
    repo.close()


def _resize(panel: ChartPanel, width: int) -> None:
    panel.resize(width, 500)
    for _ in range(3):
        QApplication.processEvents()


def test_the_toolbar_scrolls_instead_of_overlapping(panel: ChartPanel) -> None:
    strip = panel._navigation_strip
    _resize(panel, 900)
    assert panel._zoom_slider.isVisible()
    assert not strip._forward.isVisible()

    _resize(panel, 260)
    assert not panel._zoom_slider.isVisible()
    assert strip._forward.isVisible() and strip._forward.isEnabled()
    assert strip.geometry().right() <= panel.zoom_controls.geometry().left()
    strip._forward.click()
    assert strip._back.isEnabled()

    _resize(panel, 900)
    assert panel._zoom_slider.isVisible()
    assert not strip._forward.isVisible()


def test_the_bar_over_the_chart_shows_the_zoom_of_the_chart_shown(qapp, panel: ChartPanel) -> None:
    from app.widgets.chart_jump_bar import ChartJumpBar

    bar = ChartJumpBar()
    bar.resize(800, 40)
    bar.show()
    bar.set_charts(["One"], 0)
    zoom = panel.zoom_controls
    bar.set_zoom(zoom)
    qapp.processEvents()
    assert zoom.window() is bar.window() and zoom.slider.isVisible()
    assert zoom.geometry().right() > bar.width() - 30
    bar.resize(bar.minimumSizeHint().width(), 40)
    qapp.processEvents()
    assert zoom.isVisible() and not zoom.slider.isVisible()
    panel.set_resize_mode("FIT", persist=False)  # no zoom of its own: the view's pop-up alone
    assert zoom.mode_button.isVisible() and not zoom.fit_button.isVisible() and not zoom.slider.isVisible()
    zoom._modes["FIXED"].trigger()
    assert panel.resize_mode == "FIXED" and zoom.fit_button.isVisible()
    bar.set_zoom(None)
    assert zoom.parentWidget() is panel and not zoom.isVisible()
    bar.close()


def test_held_the_whole_chart_stays_in_sight_until_a_zoom_by_hand(qapp, panel: ChartPanel) -> None:
    _resize(panel, 900)
    panel.set_zoom_percent(300)
    panel.hold_fit(True)
    fitting = panel._zoom_percent
    assert fitting < 300 and not panel._zoom_fit_button.isChecked()
    panel._zoom_slider.setValue(200)
    panel._sync_canvas_geometry(redraw=False)
    assert panel._zoom_percent == 200
