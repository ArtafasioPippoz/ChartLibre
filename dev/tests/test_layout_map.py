"""dev/plans/axis_layout_map_plan.txt, step D: the figure drawn small in the Layout section - one block an axis
where the renderer draws it - and a click selecting the axis, there and on the Axis page."""
from __future__ import annotations

import time

import pytest
from matplotlib.figure import Figure
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from app.data.sqlite_repo import SqliteRepo
from app.main_window.main_window import MainWindow
from app.plugin_api.charts import layout_presets
from app.plugin_api.charts.layout_edit import FigureLayout
from app.widgets.chart_properties.figure_properties import FigurePropertiesWidget
from app.widgets.layout_map import LayoutMap


def _spin(qapp, seconds: float) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        qapp.processEvents()
        time.sleep(0.005)


def _map(qapp, figure: FigureLayout, aspect: float = 4 / 3) -> tuple[LayoutMap, list[int], list[int]]:
    widget = LayoutMap(None)
    widget.resize(300, widget.height())
    widget.show_layout(figure, {axis_id: f"axis {axis_id}" for axis_id, _index, _options in figure.axes}, aspect)
    clicked: list[int] = []
    opened: list[int] = []
    widget.axis_clicked.connect(clicked.append)
    widget.axis_activated.connect(opened.append)
    return widget, clicked, opened


def _click(widget: LayoutMap, axis_id: int) -> None:
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=widget.block_rect(axis_id).center().toPoint())


#: Axis 1 across the top, 2 and 3 under it sharing x, 4 drawn over 3.
FIGURE = FigureLayout(2, 2, ((1, 0, {"col_span": 2}), (2, 2, {}), (3, 3, {"sharex": True}), (4, 4, {"twin_of": 3})))


def test_every_axis_is_a_block_where_the_renderer_draws_it(qapp) -> None:
    widget, _clicked, _opened = _map(qapp, FIGURE)
    top, left, right = (widget.block_rect(axis_id) for axis_id in (1, 2, 3))
    assert top.width() > 1.8 * left.width() and top.bottom() < left.top()
    assert left.right() < right.left() and left.top() == right.top()
    assert [widget.letter(axis_id) for axis_id in (1, 2, 3)] == ["A", "B", "C"]
    assert (widget.marks(1), widget.marks(2), widget.marks(3)) == ("x", "", "x")  # True: with the first axis
    assert right.contains(widget.block_rect(4))  # the twin: a badge on its target
    assert widget.letter(4) == "Y2"


def test_the_map_has_the_figure_s_proportions(qapp) -> None:
    wide, _c, _o = _map(qapp, FIGURE, aspect=3.0)
    tall, _c, _o = _map(qapp, FIGURE, aspect=0.5)
    assert wide.figure_rect().width() / wide.figure_rect().height() == pytest.approx(3.0, rel=0.02)
    assert tall.figure_rect().width() / tall.figure_rect().height() == pytest.approx(0.5, rel=0.02)
    assert wide.rect().contains(wide.figure_rect().toAlignedRect())


def test_a_click_selects_a_double_click_opens_and_a_badge_is_the_twin(qapp) -> None:
    widget, clicked, opened = _map(qapp, FIGURE)
    _click(widget, 2)
    assert clicked == [2] and widget.selected() == 2
    _click(widget, 4)
    assert clicked == [2, 4] and widget.selected() == 4
    QTest.mouseDClick(widget, Qt.MouseButton.LeftButton, pos=widget.block_rect(1).center().toPoint())
    assert opened == [1]
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=widget.rect().topLeft())  # outside the figure
    assert widget.selected() == 1


def test_space_goes_to_the_next_axis_and_return_opens_it(qapp) -> None:
    widget, clicked, opened = _map(qapp, FIGURE)
    assert widget.focusPolicy() & Qt.FocusPolicy.TabFocus
    for _press in range(5):
        QTest.keyClick(widget, Qt.Key.Key_Space)
    assert clicked == [1, 2, 3, 4, 1]
    QTest.keyClick(widget, Qt.Key.Key_Return)
    assert opened == [1]


def test_an_empty_map_takes_a_click_and_a_large_grid_draws(qapp) -> None:
    widget = LayoutMap(None)
    widget.resize(300, widget.height())
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=widget.rect().center())
    QTest.keyClick(widget, Qt.Key.Key_Space)
    widget.grab()
    assert widget.selected() is None
    many = FigureLayout(20, 20, tuple((n + 1, n, {}) for n in range(400)))
    widget.show_layout(many, {}, 1.0)
    widget.grab()
    assert widget.block_rect(400).width() > 0 and widget.letter(27) == "AA"


def test_the_panel_shows_the_connected_figure_and_empties_without_one(qapp, tmp_path) -> None:
    repo = SqliteRepo(db_path=tmp_path / "map.dhub")
    try:
        figure_id = repo.create_figure_descriptor(name="map")
        axis_id = repo.create_axis_descriptor(figure_id=figure_id, axis_index=0, chart_type="Scatter Plot",
                                              title="levels", x_label="", y_label="", options={})
        panel = FigurePropertiesWidget(None)
        panel.set_connected_figure(repo, figure_id, Figure())
        assert panel._layout_map.letter(axis_id) == "A" and panel._layout_map.isEnabled()
        panel.clear_connected_figure()
        assert panel._layout_map.axes() == [] and not panel._layout_map.isEnabled()
        panel.close()
    finally:
        repo.close()


def test_the_map_and_the_axis_page_select_the_same_axis(qapp, tmp_path) -> None:
    repo = SqliteRepo(db_path=tmp_path / "window.dhub")
    figure_id = repo.create_figure_descriptor(name="window")
    repo.set_figure_grid(figure_id, nrows=1, ncols=3)
    first, second, third = (repo.create_axis_descriptor(
        figure_id=figure_id, axis_index=n, chart_type="Scatter Plot", title=name, x_label="", y_label="",
        options={}) for n, name in enumerate(("one", "two", "three")))
    window = MainWindow(repo, tmp_path / "window.dhub")
    try:
        window.resize(1200, 700)
        window.show()
        window._left_panel.select("chart_properties")
        _spin(qapp, 0.6)
        control = window._properties_control
        control.setCurrentIndex(0)
        panel, axis_page = window._figure_widget, window._axis_widget
        layout_map = panel._layout_map
        assert layout_map.selected() == axis_page.current_axis_id() == first

        panel.axis_selected_on_map.emit(second)  # what a click on its block sends
        assert axis_page.current_axis_id() == second and control.currentIndex() == 0
        axis_page.select_axis(third)
        assert layout_map.selected() == third

        window._on_layout_preset_requested(layout_presets.MAIN_AND_SECONDARY)
        assert layout_map.block_rect(first).width() > 1.8 * layout_map.block_rect(second).width()
        assert layout_map.selected() == third
        window._on_axis_options_requested({"axis_id": third, "sharey": True})
        assert layout_map.marks(third) == "y"

        panel.axis_opened_on_map.emit(second)
        assert control.currentIndex() == 1 and axis_page.current_axis_id() == second
    finally:
        window.close()
        repo.close()
