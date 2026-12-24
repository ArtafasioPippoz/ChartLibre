"""A chart is drawn when what it shows changes, and not otherwise.

Each full draw re-runs every renderer and the layout engine - 50 to 150 ms
for an ordinary figure - so a stray one per mouse move made hovering lag,
worst on Windows. These pin the cases that used to draw for nothing.
"""
from __future__ import annotations

import time
from collections.abc import Iterator

import numpy as np
import pytest
from matplotlib.backends.backend_agg import FigureCanvasAgg
from PySide6.QtCore import QCoreApplication, QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication, QToolButton

from app.data.sqlite_repo import SqliteRepo
from app.widgets.chart_panel import ChartPanel
from dev.tests._figure_factory import create_renderer_showcase_db


@pytest.fixture(scope="module")
def showcase(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[SqliteRepo, dict[str, int]]]:
    path = tmp_path_factory.mktemp("redraws") / "showcase.dhub"
    ids = create_renderer_showcase_db(path, n_points=200)
    repo = SqliteRepo(db_path=path)
    yield repo, ids
    repo.close()


@pytest.fixture
def draws(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    counted: list[int] = []
    original = FigureCanvasAgg.draw

    def draw(self, *args, **kwargs):
        counted.append(id(self))
        return original(self, *args, **kwargs)

    monkeypatch.setattr(FigureCanvasAgg, "draw", draw)
    return counted


def _settle(seconds: float = 0.3) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.005)


@pytest.fixture
def panel(qapp, showcase) -> Iterator[ChartPanel]:
    repo, ids = showcase
    widget = ChartPanel(repo, ids["Scatter Plot"])
    widget.set_resize_mode("FIT", persist=False)
    widget.resize(800, 600)
    widget.show()
    _settle()
    yield widget
    widget.hide()  # not close(): that deletes the figure, and the next test would have an empty panel
    widget.deleteLater()


def test_hovering_never_redraws_the_figure(panel: ChartPanel, draws: list[int]) -> None:
    canvas = panel._canvas
    for step in range(30):
        point = QPointF(canvas.width() * (0.2 + 0.02 * step), canvas.height() * 0.5)
        event = QMouseEvent(QEvent.Type.MouseMove, point, point, Qt.MouseButton.NoButton,
                            Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(canvas, event)
        _settle(0.02)
    assert draws == []


def _hover(panel: ChartPanel, x: float, y: float) -> None:
    canvas = panel._canvas
    point = QPointF(canvas.width() * x, canvas.height() * y)
    QApplication.sendEvent(canvas, QMouseEvent(QEvent.Type.MouseMove, point, point, Qt.MouseButton.NoButton,
                                               Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))
    _settle(0.06)


def test_the_crosshair_follows_the_pointer_without_a_draw_and_leaves_no_trace(panel: ChartPanel,
                                                                             draws: list[int]) -> None:
    clean = np.asarray(panel._canvas.buffer_rgba()).copy()
    lines = [len(axes.lines) for axes in panel._figure.axes]
    assert lines
    panel._on_toggle_crosshair(True)
    for step in range(10):
        _hover(panel, 0.3 + 0.04 * step, 0.4)
    assert draws == [] and panel._crosshair_lines
    assert not np.array_equal(np.asarray(panel._canvas.buffer_rgba()), clean)
    assert [len(axes.lines) for axes in panel._figure.axes] == lines  # none of them is the chart's

    panel._canvas.draw()  # a draw in between puts the crosshair back, over clean pixels
    assert not np.array_equal(np.asarray(panel._canvas.buffer_rgba()), clean)
    panel._on_toggle_crosshair(False)
    panel._hide_hover_annotation()
    assert np.array_equal(np.asarray(panel._canvas.buffer_rgba()), clean)


def test_a_layout_request_checks_but_does_not_redraw(panel: ChartPanel, draws: list[int]) -> None:
    QCoreApplication.postEvent(panel, QEvent(QEvent.Type.LayoutRequest))
    _settle(0.2)
    assert draws == []


def test_a_real_resize_redraws_once(panel: ChartPanel, draws: list[int]) -> None:
    panel.resize(900, 650)
    _settle()
    assert draws == [id(panel._canvas)]
    width, height = panel._figure.get_size_inches() * panel._figure.dpi
    ratio = panel._canvas.device_pixel_ratio
    assert (round(width), round(height)) == (round(panel._canvas.width() * ratio), round(panel._canvas.height() * ratio))


@pytest.mark.parametrize("zoom", [100, 122])
def test_a_reload_redraws_and_a_hidden_panel_waits(qapp, showcase, draws: list[int], zoom: int) -> None:
    """At 122% too: a zoom that does not land on whole pixels used to draw
    every chart twice on being shown (Qt's resize rounds the canvas to a
    whole pixel, and the figure's inches moved by a millionth)."""
    from app.utils.config import get_section, set_section

    saved = get_section("chart_panel")
    set_section("chart_panel", {**saved, "initial_zoom_percent": zoom, "resize_mode": "FIXED"})
    repo, ids = showcase
    # A figure of its own per zoom: a figure remembers the zoom it was shown at.
    hidden = ChartPanel(repo, ids["Bar Chart" if zoom == 100 else "Histogram"])
    _settle()
    assert id(hidden._canvas) not in draws
    hidden.resize(700, 500)
    hidden.show()
    _settle()
    assert draws.count(id(hidden._canvas)) == 1
    hidden.reload()
    _settle()
    assert draws.count(id(hidden._canvas)) == 2
    hidden.hide()
    hidden.show()
    _settle()
    # Shown again unchanged: the canvas still holds the drawing.
    assert draws.count(id(hidden._canvas)) == 2
    hidden.close()
    set_section("chart_panel", saved)


def test_the_first_hover_after_a_redraw_needs_no_draw_of_its_own(panel: ChartPanel, draws: list[int]) -> None:
    assert panel._hover_background is not None
    panel.reload()
    _settle()
    assert panel._hover_background is not None
    assert draws == [id(panel._canvas)]


def test_fixed_mode_scrollbars_stay_visible(qapp, showcase) -> None:
    """On the Mac the native bars hide until you scroll, and the wheel zooms in
    FIXED mode: the bars must be drawn by the style sheet, so always there."""
    repo, ids = showcase
    widget = ChartPanel(repo, ids["Scatter Plot"])
    widget.resize(600, 400)
    widget.show()
    widget.set_resize_mode("FIXED", persist=False)
    widget.set_zoom_percent(300)
    _settle()
    area = widget._fixed_scroll_area
    assert "QScrollBar" in area.styleSheet()
    assert area.horizontalScrollBar().isVisible() and area.verticalScrollBar().isVisible()
    widget.close()


def test_zoom_to_fit_switch_follows_the_window_size(qapp, showcase) -> None:
    """Checked, "Zoom to fit" refits at every resize; a hand-set zoom unchecks it."""
    repo, ids = showcase
    widget = ChartPanel(repo, ids["Scatter Plot"])
    widget.resize(900, 650)
    widget.show()
    widget.set_resize_mode("FIXED", persist=False)
    _settle()
    button = widget._zoom_fit_button
    assert button.isCheckable() and not button.isChecked()
    button.click()
    _settle()
    assert button.isChecked()
    first = widget._zoom_percent
    widget.resize(500, 400)
    _settle(0.6)
    assert widget._zoom_percent < first
    widget._zoom_slider.setValue(widget._zoom_percent + 20)
    assert not button.isChecked()
    kept = widget._zoom_percent
    widget.resize(900, 650)
    _settle(0.6)
    assert widget._zoom_percent == kept
    widget.close()


def test_the_analysis_bar_says_what_is_under_it_and_opens_and_closes_it(panel: ChartPanel) -> None:
    bar = panel._notes_bar
    assert bar.isVisible() and not bar.isEnabled() and not panel._notes_view.isVisible()

    panel.set_notes_html("<h3>Descriptive statistics</h3><p>12</p>")
    _settle()
    assert bar.isEnabled() and panel._notes_view.isVisible()
    open_height = panel._notes_box.height()

    bar.click()
    _settle()
    assert not panel._notes_view.isVisible()
    assert panel._notes_box.height() == bar.height() and "Descriptive statistics" in bar.text()

    bar.click()
    _settle()
    assert panel._notes_view.isVisible() and abs(panel._notes_box.height() - open_height) <= 2

    # A divider dragged to the bottom closes the pane, and the bar stays.
    panel._content_split.moveSplitter(panel.height(), 1)
    _settle()
    assert bar.isVisible() and not panel._notes_view.isVisible()

    # New results open a closed pane.
    panel.set_notes_html("<p>more</p>", append=True)
    _settle()
    assert panel._notes_view.isVisible()

    panel.clear_notes()
    _settle()
    assert bar.isVisible() and not bar.isEnabled()


def test_crosshair_and_reload_are_on_the_toolbar(panel: ChartPanel) -> None:
    buttons = {button.property("chartAction"): button for button in panel.findChildren(QToolButton)
               if button.property("chartAction")}
    assert buttons["crosshair"].isCheckable() and not buttons["crosshair"].isChecked()
    buttons["crosshair"].click()
    assert panel._crosshair_enabled
    buttons["reload"].click()
    _settle()
    assert panel._crosshair_enabled and buttons["crosshair"].isChecked()
    buttons["crosshair"].click()
    assert not panel._crosshair_enabled
