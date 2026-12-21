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
    assert strip.geometry().right() <= panel._zoom_fit_button.geometry().left()
    strip._forward.click()
    assert strip._back.isEnabled()

    _resize(panel, 900)
    assert panel._zoom_slider.isVisible()
    assert not strip._forward.isVisible()
