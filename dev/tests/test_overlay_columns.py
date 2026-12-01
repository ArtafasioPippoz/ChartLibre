"""The Overlays page: a table of values, and under it the look of the rows selected - one row of choices, never a
horizontal scroll bar (dev/plans/chart_properties_ui_plan.txt, step J)."""
from __future__ import annotations

import json

from PySide6.QtCore import QItemSelectionModel, Qt
from PySide6.QtWidgets import QApplication

from app.widgets.chart_properties.overlay_properties import (
    _ANNOTATION_COLS,
    _LINE_COLS,
    _PATH_COLS,
    OverlayPropertiesWidget,
)
from app.widgets.inspector import InspectorSection, SegmentedControl, filter_page


def _shown(table) -> list[str]:
    return [table.horizontalHeaderItem(i).text() for i in range(table.columnCount()) if not table.isColumnHidden(i)]


def _page(qapp, rows: list[dict] | None = None) -> OverlayPropertiesWidget:
    page = OverlayPropertiesWidget()
    page._current_axis_id = 1
    page._set_enabled_state(True)
    for row in rows or [{"x": 1.0, "y": 2.0, "text": "peak", "kwargs": {"color": "#d62728", "fontsize": 14}},
                        {"x": 3.0, "y": 4.0, "text": "dip"}]:
        page._add_row(page._annotations_table, _ANNOTATION_COLS, row)
    page.resize(320, 900)
    page.show()
    qapp.processEvents()
    return page


def _detail(table):
    return table.row_detail


def test_the_table_shows_the_values_and_there_is_one_row_of_choices(qapp) -> None:
    page = _page(qapp)
    table = page._annotations_table
    assert _shown(table) == ["X", "Y", "Type", "Text"]
    assert _shown(page._paths_table) == ["Points", "Closed"]
    assert table.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    assert page.findChildren(SegmentedControl) == [page._choice]  # the kind of overlay, and nothing under it
    assert sum(table.columnWidth(i) for i in range(table.columnCount()) if not table.isColumnHidden(i)) <= table.width()
    page.close()


def test_the_detail_shows_the_selected_row_and_writes_to_it(qapp) -> None:
    page = _page(qapp)
    table, detail = page._annotations_table, _detail(page._annotations_table)
    table.selectRow(0)
    assert detail.editors["color"].current_hex() == "#d62728" and detail.editors["fontsize"].value() == 14
    table.selectRow(1)
    assert detail.editors["color"].current_hex() == "" and detail.editors["fontsize"].value() == 0
    detail.editors["fontsize"].setValue(20)
    rows = page._payload(table, _ANNOTATION_COLS)
    assert rows[1]["kwargs"]["fontsize"] == 20 and rows[0]["kwargs"]["fontsize"] == 14
    page.close()


def test_selecting_a_row_writes_nothing(qapp) -> None:
    page = _page(qapp)
    table = page._annotations_table
    page._figure_id = 1  # connected, as far as the auto apply goes
    sent: list[dict] = []
    page.overlay_options_requested.connect(sent.append)
    before = page._payload(table, _ANNOTATION_COLS)
    table.selectRow(1)
    table.selectRow(0)
    assert not page._auto_apply_timer.isActive()
    assert page._payload(table, _ANNOTATION_COLS) == before and not sent
    page.close()


def test_a_change_applies_to_every_selected_row_and_only_that_value(qapp) -> None:
    page = _page(qapp)
    table, detail = page._annotations_table, _detail(page._annotations_table)
    table.selectRow(0)
    table.selectionModel().select(table.model().index(1, 0),
                                  QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows)
    assert detail.editors["color"].set_current_hex("#1f77b4")
    rows = page._payload(table, _ANNOTATION_COLS)
    assert [row["kwargs"]["color"] for row in rows] == ["#1f77b4", "#1f77b4"]
    assert rows[0]["kwargs"]["fontsize"] == 14 and "fontsize" not in rows[1]["kwargs"]
    page.close()


def test_the_other_keyword_arguments_are_typed_under_advanced(qapp) -> None:
    page = _page(qapp)
    table, detail = page._annotations_table, _detail(page._annotations_table)
    table.selectRow(1)
    detail.kwargs_edit.setText(json.dumps({"rotation": 45}))
    detail.kwargs_edit.editingFinished.emit()
    assert page._payload(table, _ANNOTATION_COLS)[1]["kwargs"] == {"rotation": 45}
    table.selectRow(0)
    assert detail.kwargs_edit.text() == ""
    page.close()


def test_the_detail_goes_with_the_rows_and_a_new_row_is_selected(qapp) -> None:
    page = _page(qapp)
    table, detail = page._lines_table, _detail(page._lines_table)
    page._choice.button(1).click()
    assert not detail.isVisible()  # no line yet
    page._btn_add_line.click()
    page._btn_add_line.click()
    assert detail.isVisible() and table.currentRow() == 1
    assert set(detail.editors) == {"color", "linestyle", "path_effects"}
    page._btn_delete_line.click()
    assert table.currentRow() == 0 and detail.isVisible()
    page._btn_delete_line.click()
    assert not detail.isVisible() and page._payload(table, _LINE_COLS) == []
    assert set(_detail(page._paths_table).editors) == {"edgecolor", "facecolor", "path_effects"}
    assert page._payload(page._paths_table, _PATH_COLS) == []
    page.close()


def test_a_reload_keeps_the_row_selected(qapp, tmp_path) -> None:
    from matplotlib.figure import Figure

    from app.data.sqlite_repo import SqliteRepo

    repo = SqliteRepo(db_path=tmp_path / "o.dhub")
    try:
        figure_id = repo.create_figure_descriptor(name="o")
        axis_id = repo.create_axis_descriptor(
            figure_id=figure_id, axis_index=0, chart_type="Scatter Plot", title="", x_label="", y_label="",
            options={"annotations": [{"x": n, "y": n, "text": str(n)} for n in range(3)]})
        page = OverlayPropertiesWidget()
        page.set_connected_figure(repo, figure_id, Figure())
        page.set_axis(axis_id)
        table = page._annotations_table
        assert table.currentRow() == 0
        table.selectRow(2)
        page.reload_controls()  # as after the apply of an edit
        assert table.currentRow() == 2 and [i.row() for i in table.selectionModel().selectedRows()] == [2]
        page.close()
    finally:
        repo.close()


def test_the_filter_finds_a_row_of_the_detail(qapp) -> None:
    page = _page(qapp)
    assert filter_page(page, "font") > 0
    detail = _detail(page._annotations_table)
    assert detail.isVisibleTo(page) and isinstance(detail, InspectorSection)
    filter_page(page, "")
    page.close()
    assert QApplication.instance() is not None
