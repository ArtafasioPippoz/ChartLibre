"""A template never adds panels without asking, an empty axis is seen on the layout map and removed there, and a
row or column that cannot go says why."""
from __future__ import annotations

import time

import pytest
from matplotlib.figure import Figure
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from app.data import figure_templates
from app.data.sqlite_repo import SqliteRepo
from app.main_window import main_window as main_window_module
from app.main_window.main_window import MainWindow
from app.plugin_api.charts.layout_edit import FigureLayout, read_grid
from app.widgets.chart_properties.figure_properties import FigurePropertiesWidget
from app.widgets.layout_map import LayoutMap

STACK = {"version": 1, "name": "three stacked", "nrows": 3, "ncols": 1, "figure": {"panel_labels": "a"},
         "axes": [{"position": 0, "options": {}}, {"position": 1, "options": {"sharex": True}},
                  {"position": 2, "options": {"sharex": True}}]}


def _spin(qapp, seconds: float) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        qapp.processEvents()
        time.sleep(0.005)


def _figure(repo: SqliteRepo, with_series: int, empty: int = 0) -> tuple[int, list[int]]:
    """A figure of stacked axes: the first *with_series* have one, the *empty* after them none."""
    figure_id = repo.create_figure_descriptor(name="empty")
    repo.set_figure_grid(figure_id, nrows=with_series + empty, ncols=1)
    ids = []
    for n in range(with_series + empty):
        ids.append(repo.create_axis_descriptor(figure_id=figure_id, axis_index=n, chart_type="Scatter Plot",
                                               title="", x_label="", y_label="", options={}))
        if n < with_series:
            repo.create_series_descriptor(axis_id=ids[-1], series_index=0, name="d",
                                          sql_query="SELECT 1 AS x, 2 AS y", roles={"x": "x", "y": "y"})
    return figure_id, ids


def _axes(repo: SqliteRepo, figure_id: int) -> int:
    return len(repo.list_axes_for_figure(figure_id))


@pytest.fixture
def repo(tmp_path):
    repository = SqliteRepo(db_path=tmp_path / "empty.dhub")
    yield repository
    repository.close()


# Templates --------------------------------------------------------------------------------------------------------
def test_a_template_cut_to_the_figure_s_axes_leaves_no_empty_row() -> None:
    cut = figure_templates.first_axes(STACK, 2)
    assert (cut["nrows"], cut["ncols"], len(cut["axes"])) == (2, 1, 2)
    assert cut["axes"][1]["options"] == {"sharex": True} and len(STACK["axes"]) == 3  # the template is untouched
    grid = {"nrows": 2, "ncols": 2, "axes": [{"position": 0, "options": {}}, {"position": 2, "options": {}},
                                             {"position": 3, "options": {"twin_of": 2}}]}
    cut = figure_templates.first_axes(grid, 2)  # a column nobody is in goes, the positions follow
    assert (cut["nrows"], cut["ncols"]) == (2, 1) and [axis["position"] for axis in cut["axes"]] == [0, 1]
    spanned = {"nrows": 2, "ncols": 2, "axes": [{"position": 0, "options": {"col_span": 2}},
                                                {"position": 2, "options": {}}, {"position": 3, "options": {}}]}
    cut = figure_templates.first_axes(spanned, 1)
    assert (cut["nrows"], cut["ncols"]) == (1, 2)


@pytest.mark.parametrize("answer, axes, steps", [(True, 3, 1), (False, 2, 1), (None, 2, 0)])
def test_a_template_with_more_panels_asks_first(qapp, repo, tmp_path, monkeypatch, answer, axes, steps) -> None:
    figure_id, _ids = _figure(repo, 2)
    asked: list[dict] = []

    def choose(_parent, message_id, **fields):
        asked.append({"id": message_id, **fields})
        return answer

    monkeypatch.setattr(main_window_module, "ask_with_cancel", choose)
    path = figure_templates.save(STACK, tmp_path)
    window = MainWindow(repo, tmp_path / "empty.dhub")
    try:
        window._properties_figure_id = figure_id
        before = len(repo.undo_entries())
        window._on_template_requested(str(path))
        assert asked == [{"id": "figure.template_missing_panels", "panels": 3, "axes": 2, "missing": 1}]
        assert _axes(repo, figure_id) == axes and len(repo.undo_entries()) == before + steps
        descriptor = repo.load_figure_descriptor(figure_id)
        assert descriptor is not None
        assert descriptor.nrows == (axes if answer is not None else 2)
        assert bool(descriptor.options.get("panel_labels")) == (answer is not None)
        asked.clear()
        window._on_template_requested(str(path))  # nothing is missing now, or it was cancelled
        assert bool(asked) == (answer is not True)
    finally:
        window.close()


def test_the_question_is_in_the_catalogue(qapp) -> None:
    from app.utils.messages import message

    title, text = message("figure.template_missing_panels").translated(panels=3, axes=2, missing=1)
    assert title and "3" in text and "2" in text and "{" not in text


# The map ----------------------------------------------------------------------------------------------------------
THREE = FigureLayout(3, 1, ((1, 0, {}), (2, 1, {}), (3, 2, {})))


def test_only_an_empty_axis_is_asked_to_be_deleted_from_the_map(qapp) -> None:
    widget = LayoutMap(None)
    widget.resize(300, widget.height())
    widget.show_layout(THREE, {}, 4 / 3, empty={3})
    asked: list[int] = []
    widget.delete_requested.connect(asked.append)
    assert widget.is_empty(3) and not widget.is_empty(1)
    widget.grab()
    QTest.keyClick(widget, Qt.Key.Key_Delete)  # nothing selected
    widget.set_selected(1)
    QTest.keyClick(widget, Qt.Key.Key_Delete)  # it has data: the Axis page deletes that
    widget.set_selected(3)
    QTest.keyClick(widget, Qt.Key.Key_Delete)
    QTest.keyClick(widget, Qt.Key.Key_Backspace)  # the Mac's delete key
    assert asked == [3, 3]
    assert "Delete" in widget.tooltip_for(3) and "Delete" not in widget.tooltip_for(1)
    menu = widget.menu_for(3)
    assert menu is not None and widget.menu_for(1) is None
    menu.actions()[0].trigger()
    assert asked == [3, 3, 3]
    widget.show_layout(FigureLayout(1, 1, ((3, 0, {}),)), {}, 4 / 3, empty={3})
    widget.set_selected(3)
    QTest.keyClick(widget, Qt.Key.Key_Delete)  # the only axis stays
    assert asked == [3, 3, 3] and widget.menu_for(3) is None


def test_a_row_that_cannot_go_says_why(qapp, repo) -> None:
    figure_id, _ids = _figure(repo, 2, empty=1)
    panel = FigurePropertiesWidget(None)
    panel.set_connected_figure(repo, figure_id, Figure())
    rows, columns = panel._rows_stepper.remove_button, panel._columns_stepper.remove_button
    assert not rows.isEnabled() and "3" in rows.toolTip() and "dashed" in rows.toolTip()
    assert not columns.isEnabled() and "at least one" in columns.toolTip()
    full, _ids = _figure(repo, 2)
    panel.set_connected_figure(repo, full, Figure())
    assert "2" in rows.toolTip() and "dashed" not in rows.toolTip()
    repo.set_figure_grid(full, nrows=3, ncols=1)
    panel.refresh_layout_map()
    assert rows.isEnabled() and rows.toolTip() == rows.accessibleName()  # its own words again
    panel.close()


def test_delete_on_the_map_removes_the_empty_axis_in_one_step_and_frees_the_row(qapp, repo, tmp_path) -> None:
    figure_id, ids = _figure(repo, 2, empty=1)
    window = MainWindow(repo, tmp_path / "empty.dhub")
    try:
        window.resize(1200, 700)
        window.show()
        window._left_panel.select("chart_properties")
        _spin(qapp, 0.8)
        panel = window._figure_widget
        layout_map = panel._layout_map
        assert layout_map.is_empty(ids[2]) and not panel._rows_stepper.remove_button.isEnabled()
        layout_map.set_selected(ids[2])
        before = len(repo.undo_entries())
        QTest.keyClick(layout_map, Qt.Key.Key_Delete)
        _spin(qapp, 0.8)
        assert _axes(repo, figure_id) == 2 and len(repo.undo_entries()) == before + 1
        panel._rows_stepper.remove_button.click()
        _spin(qapp, 0.8)
        descriptor = repo.load_figure_descriptor(figure_id)
        assert descriptor is not None
        assert read_grid(FigureLayout.of(descriptor)).nrows == 2
        repo.undo_last()
        repo.undo_last()
        assert _axes(repo, figure_id) == 3
    finally:
        window.close()
