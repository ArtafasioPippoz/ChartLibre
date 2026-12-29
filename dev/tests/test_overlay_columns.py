"""The Overlays page: one list of an axis' annotations, lines, measurements, paths and subplots, and under it the
properties of the ones chosen."""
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


def _keys(page) -> list[tuple[str, int]]:
    return [page.objects._key(row) for row in range(page.objects.view.count())]


def _detail(table):
    return table.row_detail


def test_one_list_holds_every_kind_and_the_properties_follow_it(qapp) -> None:
    page = _page(qapp)
    page._add_row(page._lines_table, _LINE_COLS, {"orientation": "horizontal", "value": 3.5})
    page._add_row(page._paths_table, _PATH_COLS, {"points": "0,0; 1,1"})
    assert page.objects.names() == ["peak", "dip", "Horizontal 3.5", "Path 1"]
    assert page.findChildren(SegmentedControl) == []
    page.objects.view.setCurrentRow(2)
    line, note = _detail(page._lines_table), _detail(page._annotations_table)
    assert line.isVisible() and not note.isVisible() and line.editors["value"].text() == "3.5"
    line.editors["value"].setText("7")
    line.editors["value"].editingFinished.emit()
    assert page._payload(page._lines_table, _LINE_COLS)[0]["value"] == 7.0
    assert page.objects.names()[2] == "Horizontal 7" and page.objects.selected() == [("lines", 0)]
    line.editors["value"].setText("abc")  # not a number: as it was
    line.editors["value"].editingFinished.emit()
    assert line.editors["value"].text() == "7"
    page.close()


def test_objects_of_several_kinds_are_deleted_together(qapp) -> None:
    page = _page(qapp)
    page._add_row(page._lines_table, _LINE_COLS, {"orientation": "vertical", "value": 1})
    page.objects.view.item(1).setSelected(True)
    page.objects.view.item(2).setSelected(True)
    assert page.objects.selected() == [("annotations", 1), ("lines", 0)]
    page.objects.delete_button.click()
    assert page.objects.names() == ["peak"] and page.objects.selected() == [("annotations", 0)]
    page.objects.delete_button.click()
    assert page.objects.names() == [] and not page.objects.delete_button.isEnabled()
    assert not any(detail.isVisible() for detail in page._details)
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
    assert not detail.isVisible()  # no line yet
    page.objects.add_actions["lines"].trigger()
    page.objects.add_actions["lines"].trigger()
    assert detail.isVisible() and table.currentRow() == 1
    assert set(detail.editors) == {"orientation", "value", "x", "slope", "color", "linestyle", "path_effects"}
    page.objects.delete_button.click()
    assert table.currentRow() == 0 and detail.isVisible()
    page.objects.delete_button.click()
    assert not detail.isVisible() and page._payload(table, _LINE_COLS) == []
    assert set(_detail(page._paths_table).editors) == {
        "points", "closed", "edgecolor", "facecolor", "path_effects"}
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
    page._annotations_table.selectRow(0)
    assert filter_page(page, "font") > 0
    detail = _detail(page._annotations_table)
    assert detail.isVisibleTo(page) and isinstance(detail, InspectorSection)
    filter_page(page, "")
    page.close()
    assert QApplication.instance() is not None


def test_a_subplot_s_rectangle_takes_its_look_from_the_list(qapp, tmp_path) -> None:
    from matplotlib.colors import to_hex

    from dev.tests.test_clone_figure import _rectangles, _window

    repo, window, panel, figure = _window(qapp, tmp_path)
    try:
        page = window._overlay_widget
        axis = panel._figure.axes[0]._chartlibre_axis_id
        page.set_axis(axis)
        assert not any(kind == "subplots" for kind, _row in _keys(page))  # none yet
        panel._last_box = (axis, 1.0, 2.0, 4.0, 5.0)
        panel.create_subplot(axis)
        page.set_axis(axis)
        table, detail = page._subplots_table, _detail(page._subplots_table)
        assert _keys(page).count(("subplots", 0)) == 1 and table.rowCount() == 1
        page._choose([("subplots", 0)])
        assert not page.objects.delete_button.isEnabled()  # it goes with its chart
        assert detail.editors["axis"].text() == "X 1 – 2\nY 4 – 5"
        assert table.item(0, 1).text() == "X 1 – 2\nY 4 – 5" and not table.item(0, 1).flags() & Qt.ItemFlag.ItemIsEditable
        title = table.item(0, 0).text()
        page._emit_overlay_options_requested()
        assert "name" not in repo.get_axis_options(axis)["zoom_links"][0]  # the title is not a name of its own
        table.item(0, 0).setText("The peak")
        detail.editors["edgecolor"].set_current_hex("#0000ff")
        detail.editors["linestyle"].set_current_linestyle(":")
        detail.editors["linewidth"].setValue(3.0)
        assert detail.editors["facecolor"].set_current_hex("none")  # not filled
        page._emit_overlay_options_requested()
        window._flush_properties_chart_redraw()
        source = next(a for a in panel._figure.axes if a._chartlibre_axis_id == axis)
        rectangle, = _rectangles(source)
        assert to_hex(rectangle.get_edgecolor()) == "#0000ff" and rectangle.get_linewidth() == 3.0
        assert rectangle.get_linestyle() == ":" and rectangle.get_facecolor()[3] == 0
        link, = repo.get_axis_options(axis)["zoom_links"]
        assert link["name"] == "The peak" and link["kwargs"]["facecolor"] == "none" and link["kwargs"]["linewidth"] == 3.0
        found, = repo.zoom_rectangles(axis)
        assert found["x"] == (1.0, 2.0)  # where it is stays the subplot's
        page.set_axis(axis)  # read again: the same look
        assert detail.editors["linewidth"].value() == 3.0 and detail.editors["facecolor"].current_hex() == "none"
        assert table.item(0, 0).text() == "The peak"
        table.item(0, 0).setText("")  # emptied: the title again
        page._emit_overlay_options_requested()
        page.set_axis(axis)
        assert table.item(0, 0).text() == title
    finally:
        window.close()
        repo.close()


def test_a_click_on_a_subplot_s_border_opens_its_row(qapp, tmp_path) -> None:
    from types import SimpleNamespace

    from dev.tests.test_clone_figure import _rectangles, _window

    repo, window, panel, _figure = _window(qapp, tmp_path)
    try:
        axis = panel._figure.axes[0]._chartlibre_axis_id
        for box in ((1.0, 2.0, 4.0, 5.0), (2.5, 3.0, 5.5, 6.0)):
            panel._last_box = (axis, *box)
            panel.create_subplot(axis)
        second = repo.zoom_rectangles(axis)[1]
        source = next(a for a in panel._figure.axes if a._chartlibre_axis_id == axis)

        def event(x: float, y: float, shift: float = 0.0) -> SimpleNamespace:
            x_px, y_px = source.transData.transform((x, y))
            x_data, y_data = source.transData.inverted().transform((x_px + shift, y_px))
            return SimpleNamespace(inaxes=source, x=x_px + shift, y=y_px, xdata=x_data, ydata=y_data, button=1, key=None)

        hits: list[dict] = []
        panel.chart_object_clicked.connect(hits.append)
        press, release = event(2.5, 5.75), event(2.5, 5.75, shift=2.0)  # a click that trembles
        for handler in (panel._on_object_click_press, panel._on_zoom_rect_press):
            handler(press)
        panel._on_zoom_rect_motion(release)
        for handler in (panel._on_object_click_release, panel._on_zoom_rect_release):
            handler(release)
        page = window._overlay_widget
        assert hits[0]["subplot"] == second["axis"] and hits[0]["series"] is None
        shown = window._properties_control.currentWidget()
        assert shown is page or shown.widget() is page
        assert page.objects.selected() == [("subplots", 1)] and page._subplots_table.currentRow() == 1
        assert repo.zoom_rectangles(axis)[1]["x"] == second["x"]  # not moved
        assert _rectangles(source)[1].get_bbox().x0 == 2.5
        # Well inside the rectangle: the axis, as ever.
        inside = event(1.5, 4.5)
        panel._on_object_click_press(inside)
        panel._on_object_click_release(inside)
        assert hits[1]["subplot"] is None
        # The pointer says so beforehand, on the border only.
        for over, shape in ((press, Qt.CursorShape.PointingHandCursor), (inside, Qt.CursorShape.ArrowCursor)):
            panel._hover_event = over
            panel._update_hover_readout()
            assert panel._canvas.cursor().shape() == shape
    finally:
        window.close()
        repo.close()
