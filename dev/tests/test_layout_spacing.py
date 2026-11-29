"""dev/plans/axis_layout_map_plan.txt, step G: one place for the spacing - Automatic or Manual, handles on the
layout map for the margins and the gaps, the numbers in "Exact values"."""
from __future__ import annotations

import time

import pytest
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app.data.sqlite_repo import SqliteRepo
from app.main_window.main_window import MainWindow
from app.plugin_api.charts.layout_edit import FigureLayout
from app.plugin_api.charts.render_figure import drawn_spacing, render_figure_from_descriptor
from app.widgets.chart_properties.figure_properties import FigurePropertiesWidget
from app.widgets.layout_map import LayoutMap, Spacing


def _spin(qapp, seconds: float) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        qapp.processEvents()
        time.sleep(0.005)


def _repo(tmp_path, options: dict | None = None, shared: bool = False) -> tuple[SqliteRepo, int, list[int]]:
    """A 2 x 2 figure; with *shared*, the axes below share x with those above."""
    repo = SqliteRepo(db_path=tmp_path / "spacing.dhub")
    figure_id = repo.create_figure_descriptor(name="spacing")
    repo.set_figure_grid(figure_id, nrows=2, ncols=2)
    ids = [repo.create_axis_descriptor(figure_id=figure_id, axis_index=n, chart_type="Scatter Plot", title=f"t{n}",
                                       x_label="x", y_label="a long y label",
                                       options={"sharex": True} if shared and n else {}) for n in range(4)]
    if options:
        repo.set_figure_options(figure_id, options)
    return repo, figure_id, ids


def _draw(repo: SqliteRepo, figure_id: int) -> Figure:
    figure = Figure(figsize=(6.4, 4.8), dpi=100)
    FigureCanvasAgg(figure)
    descriptor = repo.load_figure_descriptor(figure_id)
    assert descriptor is not None
    render_figure_from_descriptor(figure=figure, descriptor=descriptor, repo=repo)
    figure.canvas.draw()
    return figure


def _boxes(figure: Figure) -> list[tuple[float, ...]]:
    return [tuple(ax.get_position(original=True).bounds) for ax in figure.axes]


@pytest.mark.parametrize("engine", ["tight", "constrained"])
def test_the_spacing_read_from_a_drawn_chart_draws_it_again_where_it_was(tmp_path, engine: str) -> None:
    repo, figure_id, _ids = _repo(tmp_path, {"layout_mode": engine})
    try:
        before = _draw(repo, figure_id)
        margins = drawn_spacing(before)
        assert set(margins) == {"left", "right", "bottom", "top", "wspace", "hspace"}
        repo.set_figure_options(figure_id, {"layout_mode": "none", "margins": margins})
        for old, new in zip(_boxes(before), _boxes(_draw(repo, figure_id))):
            assert new == pytest.approx(old, abs=0.015)
    finally:
        repo.close()


def test_a_chart_without_axes_has_no_spacing_to_read() -> None:
    assert drawn_spacing(Figure()) == {}
    assert drawn_spacing(None) == {}


# The panel --------------------------------------------------------------------------------------------------------
def test_manual_starts_from_what_is_drawn_once_and_automatic_keeps_its_engine(qapp, tmp_path) -> None:
    repo, figure_id, _ids = _repo(tmp_path, {"layout_mode": "constrained"})
    try:
        figure = _draw(repo, figure_id)
        panel = FigurePropertiesWidget(None)
        sent: list[dict] = []
        panel.figure_options_requested.connect(sent.append)
        panel.set_connected_figure(repo, figure_id, figure)
        mode = panel._spacing_mode
        assert mode.current_index() == 0 and panel._fig_layout_mode.currentData() == "constrained"
        assert panel._fig_layout_mode.findData("none") < 0
        assert not panel._margin_spins["left"].isEnabled() and panel._shared_vspace.isEnabled()

        mode.button(1).click()
        assert len(sent) == 1 and sent[-1]["layout_mode"] == "none" and sent[-1]["gesture"]
        assert sent[-1]["margins"]["left"] == pytest.approx(drawn_spacing(figure)["left"], abs=0.001)
        assert panel._margin_spins["left"].isEnabled() and not panel._fig_layout_mode.isEnabled()

        panel._margin_spins["left"].setValue(0.3)
        mode.button(1).click()  # pressed again: nothing is read over what was typed
        assert panel._margin_spins["left"].value() == 0.3

        mode.button(0).click()
        assert sent[-1]["layout_mode"] == "constrained"
        panel.close()
    finally:
        repo.close()


# The map ----------------------------------------------------------------------------------------------------------
GRID = FigureLayout(2, 2, tuple((n + 1, n, {}) for n in range(4)))
SHARED = FigureLayout(2, 2, tuple((n + 1, n, {"sharex": True} if n else {}) for n in range(4)))


def _map(qapp, figure: FigureLayout, spacing: Spacing) -> tuple[LayoutMap, list]:
    widget = LayoutMap(None)
    widget.resize(300, widget.height())
    widget.show_layout(figure, {}, 4 / 3, spacing)
    asked: list = []
    widget.spacing_changed.connect(asked.append)
    return widget, asked


def _mouse(widget: LayoutMap, kind: QEvent.Type, position: QPointF, held: bool = True) -> None:
    button = Qt.MouseButton.NoButton if kind == QEvent.Type.MouseMove else Qt.MouseButton.LeftButton
    buttons = Qt.MouseButton.LeftButton if held else Qt.MouseButton.NoButton
    QApplication.sendEvent(widget, QMouseEvent(kind, position, widget.mapToGlobal(position), button, buttons,
                                               Qt.KeyboardModifier.NoModifier))


def _drag(widget: LayoutMap, name: str, by: QPointF) -> None:
    start = widget.spacing_handles()[name].center()
    _mouse(widget, QEvent.Type.MouseButtonPress, start)
    _mouse(widget, QEvent.Type.MouseMove, start + by)
    _mouse(widget, QEvent.Type.MouseButtonRelease, start + by, held=False)


def test_manual_margins_and_gaps_are_drawn_to_scale(qapp) -> None:
    widget, _asked = _map(qapp, GRID, Spacing(manual=True, left=0.2, right=0.9, bottom=0.1, top=0.8,
                                              wspace=0.5, hspace=0.0))
    figure, first, second, third = widget.figure_rect(), *(widget.block_rect(n) for n in (1, 2, 3))
    assert (first.left() - figure.left()) / figure.width() == pytest.approx(0.2, abs=0.005)
    assert (first.top() - figure.top()) / figure.height() == pytest.approx(0.2, abs=0.005)
    assert (second.right() - figure.left()) / figure.width() == pytest.approx(0.9, abs=0.005)
    assert (second.left() - first.right()) / first.width() == pytest.approx(0.5, abs=0.01)
    assert third.top() == pytest.approx(first.bottom(), abs=0.01)


def test_axes_that_share_a_scale_are_drawn_attached(qapp) -> None:
    widget, _asked = _map(qapp, SHARED, Spacing())
    # Every axis below shares x with the first one only through the group: all four are in it, so rows attach.
    assert widget.block_rect(3).top() == pytest.approx(widget.block_rect(1).bottom(), abs=0.01)
    assert widget.block_rect(2).left() > widget.block_rect(1).right() + 1  # y is not shared: the columns stay apart
    assert set(widget.spacing_handles()) == {"shared_v"}  # automatic: only the gap between attached axes


def test_the_manual_handles_ask_for_one_value_at_the_release(qapp) -> None:
    widget, asked = _map(qapp, GRID, Spacing(manual=True, left=0.1, right=0.9, bottom=0.1, top=0.9))
    assert set(widget.spacing_handles()) == {"left", "right", "bottom", "top", "wspace", "hspace"}
    width, height = widget.figure_rect().width(), widget.figure_rect().height()
    _drag(widget, "left", QPointF(0.1 * width, 0))
    assert list(asked[-1]) == ["left"] and asked[-1]["left"] == pytest.approx(0.2, abs=0.01)
    _drag(widget, "top", QPointF(0, 0.1 * height))
    assert asked[-1]["top"] == pytest.approx(0.8, abs=0.01)
    _drag(widget, "bottom", QPointF(0, -0.1 * height))
    assert asked[-1]["bottom"] == pytest.approx(0.2, abs=0.01)
    _drag(widget, "right", QPointF(-2 * width, 0))  # never past the other edge
    assert asked[-1]["right"] == pytest.approx(0.3, abs=0.001)  # the left one is at 0.2 now
    widget.show_layout(GRID, {}, 4 / 3, Spacing(manual=True))  # room between the handles again
    _drag(widget, "wspace", QPointF(20, 0))
    assert asked[-1]["wspace"] > 0.08
    _drag(widget, "hspace", QPointF(0, -200))
    assert asked[-1]["hspace"] == 0.0
    assert len(asked) == 6


def test_a_handle_let_go_where_it_was_or_with_escape_asks_for_nothing(qapp) -> None:
    widget, asked = _map(qapp, GRID, Spacing(manual=True))
    _drag(widget, "left", QPointF(0, 0))
    start = widget.spacing_handles()["left"].center()
    before = widget.block_rect(1)
    _mouse(widget, QEvent.Type.MouseButtonPress, start)
    _mouse(widget, QEvent.Type.MouseMove, start + QPointF(40, 0))
    assert widget.block_rect(1).left() > before.left() + 20  # shown while dragging
    QTest.keyClick(widget, Qt.Key.Key_Escape)
    _mouse(widget, QEvent.Type.MouseButtonRelease, start + QPointF(40, 0), held=False)
    assert asked == [] and widget.block_rect(1) == before


def test_a_handle_dragged_in_the_window_is_one_undo_step_and_moves_the_chart(qapp, tmp_path) -> None:
    repo, figure_id, _ids = _repo(tmp_path, {"layout_mode": "none"})
    window = MainWindow(repo, tmp_path / "spacing.dhub")
    try:
        window.resize(1200, 700)
        window.show()
        window._left_panel.select("chart_properties")
        _spin(qapp, 0.8)
        window._properties_control.setCurrentIndex(0)
        layout_map = window._figure_widget._layout_map
        before = len(repo.undo_entries())
        width = layout_map.figure_rect().width()
        for _times in range(2):  # two gestures at once: two steps
            _drag(layout_map, "left", QPointF(0.1 * width, 0))
        _spin(qapp, 1.0)
        stored = repo.get_figure_options(figure_id)["margins"]["left"]
        assert stored == pytest.approx(0.24, abs=0.02)
        assert len(repo.undo_entries()) == before + 2
        figure = window._current_chart_panel()._canvas.figure
        assert min(ax.get_position().x0 for ax in figure.axes) == pytest.approx(stored, abs=0.005)
        repo.undo_last()
        repo.undo_last()
        assert repo.get_figure_options(figure_id).get("margins", {}).get("left", 0.04) == pytest.approx(0.04)
    finally:
        window.close()
        repo.close()
