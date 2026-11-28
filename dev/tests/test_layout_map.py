"""dev/plans/axis_layout_map_plan.txt, step D: the figure drawn small in the Layout section - one block an axis
where the renderer draws it - and a click selecting the axis, there and on the Axis page."""
from __future__ import annotations

import time

import pytest
from matplotlib.figure import Figure
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app.data.sqlite_repo import SqliteRepo
from app.main_window.main_window import MainWindow
from app.plugin_api.charts import layout_presets
from app.plugin_api.charts.layout_edit import FigureLayout, read_grid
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


def _mouse(widget: LayoutMap, kind: QEvent.Type, position: QPointF, held: bool = True) -> None:
    button = Qt.MouseButton.NoButton if kind == QEvent.Type.MouseMove else Qt.MouseButton.LeftButton
    buttons = Qt.MouseButton.LeftButton if held else Qt.MouseButton.NoButton
    QApplication.sendEvent(widget, QMouseEvent(kind, position, widget.mapToGlobal(position), button, buttons,
                                               Qt.KeyboardModifier.NoModifier))


def _drag(widget: LayoutMap, start: QPointF, end: QPointF, release: bool = True) -> None:
    _mouse(widget, QEvent.Type.MouseButtonPress, start)
    _mouse(widget, QEvent.Type.MouseMove, (start + end) / 2)
    _mouse(widget, QEvent.Type.MouseMove, end)
    if release:
        _mouse(widget, QEvent.Type.MouseButtonRelease, end, held=False)


def _editable(qapp, figure: FigureLayout) -> tuple[LayoutMap, list]:
    """A map whose requests are written back into it, as the window does, and kept in the list."""
    widget, _clicked, _opened = _map(qapp, figure)
    state = {"figure": figure}
    plans: list = []

    def write(plan) -> None:
        plans.append(plan)
        state["figure"] = state["figure"].after(plan)
        widget.show_layout(state["figure"], {}, 4 / 3)

    widget.layout_requested.connect(write)
    return widget, plans


def _blocks(widget: LayoutMap) -> dict[int, tuple[int, int, int, int]]:
    figure = widget.layout_shown()
    assert figure is not None
    return {b.axis_id: (b.row, b.col, b.row_span, b.col_span) for b in read_grid(figure).blocks}


def _shift(widget: LayoutMap, key: Qt.Key) -> None:
    """Shift and *key*, then a key without it: the application keeps the modifiers of the last key it saw, and a
    later test's selection would be made with Shift held."""
    QTest.keyClick(widget, key, Qt.KeyboardModifier.ShiftModifier)
    QTest.keyClick(widget, Qt.Key.Key_Control, Qt.KeyboardModifier.NoModifier)
    assert not QApplication.keyboardModifiers()


PLAIN = FigureLayout(2, 3, ((1, 0, {}), (2, 1, {}), (3, 3, {})))


def test_dragging_a_block_onto_another_swaps_them_with_one_request_at_the_release(qapp) -> None:
    widget, plans = _editable(qapp, PLAIN)
    first, third = widget.block_rect(1).center(), widget.block_rect(3).center()
    _drag(widget, first, third, release=False)
    assert not plans and widget.block_rect(1).center() == third  # shown while dragging, not yet asked for
    _mouse(widget, QEvent.Type.MouseButtonRelease, third, held=False)
    assert len(plans) == 1 and _blocks(widget)[1] == (1, 0, 1, 1) and _blocks(widget)[3] == (0, 0, 1, 1)


def test_a_block_dragged_to_an_empty_cell_moves_there(qapp) -> None:
    widget, plans = _editable(qapp, PLAIN)
    _drag(widget, widget.block_rect(2).center(), widget.cell_rect(1, 2).center())
    assert len(plans) == 1 and _blocks(widget)[2] == (1, 2, 1, 1)


def test_a_wide_block_keeps_the_cell_it_was_taken_by_under_the_pointer(qapp) -> None:
    widget, _plans = _editable(qapp, FigureLayout(2, 3, ((1, 0, {"col_span": 2}),)))
    _drag(widget, widget.cell_rect(0, 1).center(), widget.cell_rect(1, 2).center())  # taken by its second cell
    assert _blocks(widget)[1] == (1, 1, 1, 2)


def test_a_drag_back_to_the_start_or_ended_with_escape_asks_for_nothing(qapp) -> None:
    widget, plans = _editable(qapp, PLAIN)
    start = widget.block_rect(1).center()
    _mouse(widget, QEvent.Type.MouseButtonPress, start)
    _mouse(widget, QEvent.Type.MouseMove, widget.block_rect(3).center())
    _mouse(widget, QEvent.Type.MouseMove, start)
    _mouse(widget, QEvent.Type.MouseButtonRelease, start, held=False)
    assert not plans
    _drag(widget, start, widget.block_rect(3).center(), release=False)
    QTest.keyClick(widget, Qt.Key.Key_Escape)
    assert widget.block_rect(1).center() == start
    _mouse(widget, QEvent.Type.MouseButtonRelease, widget.block_rect(3).center(), held=False)
    assert not plans


def test_the_corner_handle_spans_the_cells_dragged_over(qapp) -> None:
    widget, plans = _editable(qapp, PLAIN)
    assert widget.handle_rect().isEmpty()  # nothing selected yet
    _click(widget, 1)
    _drag(widget, widget.handle_rect().center(), widget.cell_rect(1, 1).center())
    assert len(plans) == 1 and _blocks(widget)[1] == (0, 0, 2, 2)
    _drag(widget, widget.handle_rect().center(), widget.cell_rect(0, 0).center())
    assert _blocks(widget)[1] == (0, 0, 1, 1)


def test_the_arrows_move_the_selected_axis_and_shift_changes_its_span(qapp) -> None:
    widget, plans = _editable(qapp, PLAIN)
    _click(widget, 2)
    QTest.keyClick(widget, Qt.Key.Key_Right)
    assert _blocks(widget)[2] == (0, 2, 1, 1)
    QTest.keyClick(widget, Qt.Key.Key_Down)
    assert _blocks(widget)[2] == (1, 2, 1, 1)
    QTest.keyClick(widget, Qt.Key.Key_Right)  # at the edge: nothing
    _shift(widget, Qt.Key.Key_Left)  # one cell wide already: nothing
    assert len(plans) == 2
    QTest.keyClick(widget, Qt.Key.Key_Up)
    _shift(widget, Qt.Key.Key_Down)
    assert _blocks(widget)[2] == (0, 2, 2, 1) and widget.selected() == 2


def test_a_twin_is_not_dragged(qapp) -> None:
    widget, plans = _editable(qapp, FIGURE)
    _drag(widget, widget.block_rect(4).center(), widget.block_rect(1).center())
    assert not plans and widget.selected() == 4


def test_the_rows_and_columns_and_the_share_boxes_ask_for_their_changes(qapp, tmp_path) -> None:
    repo = SqliteRepo(db_path=tmp_path / "controls.dhub")
    try:
        figure_id = repo.create_figure_descriptor(name="controls")
        repo.set_figure_grid(figure_id, nrows=1, ncols=2)
        first, second = (repo.create_axis_descriptor(figure_id=figure_id, axis_index=n, chart_type="Scatter Plot",
                                                     title="", x_label="", y_label="", options={}) for n in range(2))
        panel = FigurePropertiesWidget(None)
        plans: list = []
        panel.layout_plan_requested.connect(plans.append)
        panel.set_connected_figure(repo, figure_id, Figure())
        rows, columns = panel._rows_stepper, panel._columns_stepper
        assert (rows.count(), columns.count()) == (1, 2)
        assert not rows.remove_button.isEnabled() and not columns.remove_button.isEnabled()  # no cell to spare
        rows.add_button.click()
        assert plans[-1].nrows == 2
        assert not panel._share_checks.x.isEnabled()  # no axis selected
        panel.set_selected_axis(second)
        panel._share_checks.x.click()
        assert {p.axis_id for p in plans[-1].axes if p.options.get("sharex") is True} == {first, second}
        panel.close()
    finally:
        repo.close()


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
        # The first axis shares too, though it stores nothing: both places show it ticked, and can untick it.
        axis_page.select_axis(first)
        assert axis_page._share_checks["y"].isChecked() and panel._share_checks.y.isChecked()
        panel._share_checks.y.click()
        _spin(qapp, 0.6)
        assert layout_map.marks(first) == layout_map.marks(third) == "" and not axis_page._share_checks["y"].isChecked()
        axis_page.select_axis(third)

        before = len(repo.undo_entries())
        _drag(layout_map, layout_map.block_rect(first).center(), layout_map.block_rect(second).center())
        _spin(qapp, 0.6)
        assert len(repo.undo_entries()) == before + 1 and layout_map.letter(second) == "A"
        assert layout_map.block_rect(second).width() > 1.8 * layout_map.block_rect(first).width()
        axis_page.select_axis(third)

        panel.axis_opened_on_map.emit(second)
        assert control.currentIndex() == 1 and axis_page.current_axis_id() == second
    finally:
        window.close()
        repo.close()
