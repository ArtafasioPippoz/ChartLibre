"""A template asks what to do when its panels and the figure's axes differ in number, an empty axis is seen on the layout map and removed there, and a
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
from app.main_window import properties as properties_module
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


MAIN = {"version": 1, "name": "main and one", "nrows": 2, "ncols": 2, "figure": {},
        "axes": [{"position": 0, "options": {"row_span": 2}}, {"position": 1, "options": {}}]}


@pytest.mark.parametrize("answer, axes, rows, steps", [(0, 2, 2, 1), (1, 3, 3, 1), (None, 2, 2, 0)])
def test_a_template_with_more_panels_than_axes_asks(qapp, repo, tmp_path, monkeypatch, answer, axes, rows,
                                                    steps) -> None:
    """Arrange only the figure's axes (0), add the empty panels (1), or cancel."""
    figure_id, _ids = _figure(repo, 2)
    asked: list[dict] = []

    def choose(_parent, message_id, choices, **fields):
        asked.append({"id": message_id, "choices": len(choices), **fields})
        return answer

    monkeypatch.setattr(properties_module, "choose", choose)
    path = figure_templates.save(STACK, tmp_path)
    window = MainWindow(repo, tmp_path / "empty.dhub")
    try:
        window._properties_figure_id = figure_id
        before = len(repo.undo_entries())
        window._on_template_requested(str(path))
        assert asked == [{"id": "figure.template_fewer_axes", "choices": 2, "panels": 3, "axes": 2, "missing": 1}]
        assert _axes(repo, figure_id) == axes and len(repo.undo_entries()) == before + steps
        descriptor = repo.load_figure_descriptor(figure_id)
        assert descriptor is not None and descriptor.nrows == rows
        assert bool(descriptor.options.get("panel_labels")) == (answer is not None)
        asked.clear()
        window._on_template_requested(str(path))  # three axes now match the three panels: nothing to ask
        assert bool(asked) == (axes != 3)
    finally:
        window.close()


@pytest.mark.parametrize("answer, axes, steps", [(0, 4, 1), (1, 2, 1), (None, 4, 0)])
def test_a_template_with_fewer_panels_than_axes_asks_what_to_do_with_the_others(
        qapp, repo, tmp_path, monkeypatch, answer, axes, steps) -> None:
    """Keep all the axes (0), delete the extra ones (1), or cancel."""
    figure_id, ids = _figure(repo, 3, empty=1)
    repo.update_axis_descriptor(axis_id=ids[2], title="the third", x_label="", y_label="", z_label="")
    asked: list[dict] = []

    def choose(_parent, message_id, choices, **fields):
        asked.append({"id": message_id, "choices": len(choices), **fields})
        return answer

    monkeypatch.setattr(properties_module, "choose", choose)
    path = figure_templates.save(MAIN, tmp_path)
    window = MainWindow(repo, tmp_path / "empty.dhub")
    try:
        window._properties_figure_id = figure_id
        before = len(repo.undo_entries())
        window._on_template_requested(str(path))
        question = asked[0]
        assert question["id"] == "figure.template_more_axes" and question["choices"] == 2
        assert (question["panels"], question["axes"], question["extra"], question["with_data"]) == (2, 4, 2, 1)
        assert question["names"] == "C (the third), D (Scatter Plot)"
        assert _axes(repo, figure_id) == axes and len(repo.undo_entries()) == before + steps
        descriptor = repo.load_figure_descriptor(figure_id)
        assert descriptor is not None
        if answer is not None:
            grid = read_grid(FigureLayout.of(descriptor))
            assert grid.valid and grid.block(ids[0]).row_span == 2  # the template's own layout, kept whole
        if answer == 1:
            assert [row[0] for row in repo.list_axes_for_figure(figure_id)] == ids[:2]
            assert not repo.get_series(ids[2])
            repo.undo_last()  # the deleted ones come back, with their series
            assert _axes(repo, figure_id) == 4 and repo.get_series(ids[2])
    finally:
        window.close()


def test_kept_extra_axes_take_the_free_cells_then_rows_below_one_cell_each(repo) -> None:
    figure_id, ids = _figure(repo, 5)
    repo.apply_axis_layout(figure_id=figure_id, nrows=5, ncols=2, placements=[
        (axis_id, n * 2, {"col_span": 2}) for n, axis_id in enumerate(ids)])  # each across two columns
    notes = figure_templates.apply_template(repo, figure_id, MAIN)
    descriptor = repo.load_figure_descriptor(figure_id)
    assert descriptor is not None and notes
    grid = read_grid(FigureLayout.of(descriptor))
    assert grid.valid and (grid.nrows, grid.ncols) == (3, 2)
    cells = {b.axis_id: (b.row, b.col, b.row_span, b.col_span) for b in grid.blocks}
    assert [cells[axis_id] for axis_id in ids] == [
        (0, 0, 2, 1), (0, 1, 1, 1), (1, 1, 1, 1), (2, 0, 1, 1), (2, 1, 1, 1)]


@pytest.mark.parametrize("fields, message_id", [
    ({"panels": 3, "axes": 2, "missing": 1}, "figure.template_fewer_axes"),
    ({"panels": 1, "axes": 4, "extra": 3, "with_data": 2, "names": "B, C, D"}, "figure.template_more_axes"),
])
def test_the_questions_are_in_the_catalogue(qapp, fields: dict, message_id: str) -> None:
    from app.utils.messages import message

    title, text = message(message_id).translated(**fields)
    assert title and "{" not in text and str(fields["axes"]) in text and str(fields["panels"]) in text


@pytest.mark.parametrize("pressed, answer", [("Keep", 0), ("Delete", 1), ("Cancel", None)])
def test_a_choice_returns_the_button_pressed(qapp, monkeypatch, pressed: str, answer: int | None) -> None:
    from PySide6.QtWidgets import QMessageBox

    from app.utils.messages import choose

    shown: dict = {}

    def press(box) -> int:
        shown["default"] = box.defaultButton().text()
        next(button for button in box.buttons() if pressed in button.text()).click()
        return 0

    monkeypatch.setattr(QMessageBox, "exec", press)
    assert choose(None, "figure.template_more_axes", ["Keep", "Delete"], panels=1, axes=2, extra=1, with_data=0,
                  names="B") == answer
    assert shown["default"] == "Keep"  # Return takes the answer that loses nothing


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
        window.show_chart_properties()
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
