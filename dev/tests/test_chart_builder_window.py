"""The chart builder window: role buttons for the selected columns, the axis written live, OK and Cancel."""
from __future__ import annotations

import pandas as pd
import pytest

from app.dialogs.chart_builder_window import ChartBuilderWindow
from app.plugin_api.charts import layout_edit as le


@pytest.fixture()
def figure(repo):
    repo.import_dataframe(pd.DataFrame({"a": [1.0, 2.0, 3.0], "b": [3.0, 4.0, 5.0], "c": [1.0, 0.0, 2.0]}),
                          table_name="t", normalize_columns=False)
    figure_id = int(repo.create_figure_descriptor(name="f", nrows=1, ncols=1))
    first = int(repo.create_axis_descriptor(figure_id=figure_id, axis_index=0, chart_type="Histogram", title="first",
                                            x_label="", y_label="", options={}))
    return figure_id, first


def _window(repo, figure_id, **kwargs) -> ChartBuilderWindow:
    window = ChartBuilderWindow(repo, figure_id=figure_id, table="t", columns=["a"], **kwargs)
    assert window.select_chart_type("Scatter Plot")
    return window


def _axes(repo, figure_id) -> list[tuple[int, str]]:
    return [(axis.id, axis.name) for axis in repo.load_figure_descriptor(figure_id).axes]


def test_a_role_lights_with_its_columns_and_a_second_press_takes_them_away(qapp, repo, figure) -> None:
    figure_id, _first = figure
    window = _window(repo, figure_id)
    try:
        button = window._role_buttons["x"]
        assert button.property("required") and not button.property("assigned")
        window.press_role("x")
        assert window.roles() == {"x": ["a"]} and button.property("assigned")
        window.set_selection("t", ["b", "c"])
        window.press_role("y")
        assert window._role_buttons["y"].text() == "y (2)"  # a count when the role holds several
        assert len(window.drafts()) == 2 and window.drafts()[1].roles == {"x": "a", "y": "c"}
        window.press_role("x")
        assert "x" not in window.roles() and not button.property("assigned")
    finally:
        window.reject()


def test_ok_waits_for_the_required_roles_and_keeps_one_undo_step(qapp, repo, figure) -> None:
    figure_id, first = figure
    changed: list[int] = []
    window = _window(repo, figure_id, beside_axis_id=first)
    window.chart_changed.connect(changed.append)
    window.press_role("x")
    assert not window._ok.isEnabled() and "needs y" in window._status.text()
    window.set_selection("t", ["b"])
    window.press_role("y")
    assert window._ok.isEnabled()
    window._redraw()
    assert changed and [kind for _id, kind in _axes(repo, figure_id)] == ["Histogram", "Scatter Plot"]
    window._ok.click()
    assert [kind for _id, kind in _axes(repo, figure_id)] == ["Histogram", "Scatter Plot"]
    layout = le.FigureLayout.of(repo.load_figure_descriptor(figure_id))
    assert (layout.nrows, layout.ncols) == (2, 1)  # below the first, by default
    assert repo.undo_entries()[0].label == "Chart builder"
    repo.undo_last()
    assert _axes(repo, figure_id) == [(first, "Histogram")]


def test_cancel_puts_the_chart_back(qapp, repo, figure) -> None:
    figure_id, first = figure
    window = _window(repo, figure_id)
    window._side.setCurrentIndex(window._side.findData("right"))
    window.press_role("x")
    window.set_selection("t", ["b"])
    window.press_role("y")
    window._redraw()
    layout = le.FigureLayout.of(repo.load_figure_descriptor(figure_id))
    assert (layout.nrows, layout.ncols) == (1, 2)
    entries = len(repo.undo_entries())
    window.reject()
    assert _axes(repo, figure_id) == [(first, "Histogram")]
    layout = le.FigureLayout.of(repo.load_figure_descriptor(figure_id))
    assert (layout.nrows, layout.ncols) == (1, 1)
    assert len(repo.undo_entries()) == entries - 1  # nothing of the window's left in Undo


def test_without_a_figure_it_says_so_and_writes_nothing(qapp, repo, figure) -> None:
    window = ChartBuilderWindow(repo, figure_id=None, table="t", columns=["a"])
    try:
        window.press_role(next(iter(window._role_buttons)))
        assert not window._ok.isEnabled() and "Open a chart first" in window._status.text()
        window._redraw()
    finally:
        window.reject()


def test_the_tree_searches_by_name_and_category(qapp, repo, figure) -> None:
    window = _window(repo, figure[0])
    try:
        window._search.setText("histog")
        tree = window._tree
        shown = [tree.topLevelItem(i).child(j).data(0, 256)
                 for i in range(tree.topLevelItemCount()) for j in range(tree.topLevelItem(i).childCount())
                 if not tree.topLevelItem(i).child(j).isHidden()]
        assert "Histogram" in shown and "Scatter Plot" not in shown
    finally:
        window.reject()


def test_opened_from_the_data_page_on_the_selected_columns(qapp, tmp_path) -> None:
    from app.data.sqlite_repo import SqliteRepo
    from app.main_window import main_window as main_window_module

    repo = SqliteRepo(db_path=tmp_path / "w.dhub")
    repo.import_dataframe(pd.DataFrame({"a": [1.0, 2.0, 3.0], "b": [3.0, 4.0, 5.0]}), table_name="t",
                          normalize_columns=False)
    figure_id = int(repo.create_figure_descriptor(name="f", nrows=1, ncols=1))
    repo.create_axis_descriptor(figure_id=figure_id, axis_index=0, chart_type="Histogram", title="first",
                                x_label="", y_label="", options={})
    window = main_window_module.MainWindow(repo=repo, db_path=repo.db_path)
    try:
        window.show()
        qapp.processEvents()
        window._show_table("t")
        qapp.processEvents()
        tips = [button.toolTip() for button in window._data_page.findChildren(main_window_module.QToolButton)]
        assert any(tip.startswith("Chart builder") for tip in tips)
        view = window._preview.view
        view.selectColumn(0)
        qapp.processEvents()
        window.open_chart_builder()
        builder = window._chart_builder
        assert builder is not None and builder._table == "t" and builder._columns == ["a"]
        builder.select_chart_type("Scatter Plot")
        builder.press_role("x")
        view.selectColumn(1)  # the Data page's selection followed
        qapp.processEvents()
        assert builder._columns == ["b"]
        builder.press_role("y")
        builder._ok.click()
        qapp.processEvents()
        assert [axis.name for axis in repo.load_figure_descriptor(figure_id).axes] == ["Histogram", "Scatter Plot"]
        assert window._chart_builder is None
    finally:
        window.close()
        repo.close()


# The sketch (step 5) --------------------------------------------------------------------------------------------
def _profile(repo):
    from app.plugin_api.data_operations import table_profile

    def of(table: str):
        return table_profile.profile(table, repo.table_frame(table).drop(columns=["Hide"], errors="ignore"), {})
    return of


def test_until_the_required_roles_are_there_a_sketch_is_drawn_and_ok_waits(qapp, repo, figure) -> None:
    figure_id, first = figure
    window = _window(repo, figure_id, profile_of=_profile(repo))
    try:
        window.press_role("x")  # Scatter Plot needs y too: one measure held, its histogram is the sketch
        assert not window._ok.isEnabled()
        assert window._status.text().startswith("Sketch: Histogram") and "Scatter Plot needs y" in window._status.text()
        window._redraw()
        assert [kind for _id, kind in _axes(repo, figure_id)] == ["Histogram", "Histogram"]
        window.set_selection("t", ["b"])
        window.press_role("y")
        window._redraw()  # the chosen chart replaces the sketch, in its place
        assert [kind for _id, kind in _axes(repo, figure_id)] == ["Histogram", "Scatter Plot"]
        assert window._ok.isEnabled() and window._status.text() == ""
        window.press_role("y")
        window._redraw()
        assert [kind for _id, kind in _axes(repo, figure_id)] == ["Histogram", "Histogram"]
    finally:
        window.reject()
    assert _axes(repo, figure_id) == [(first, "Histogram")]  # a sketch is never kept


def test_with_no_idea_for_the_columns_nothing_is_drawn_and_the_line_names_the_roles(qapp, repo, figure) -> None:
    figure_id, first = figure
    window = _window(repo, figure_id, profile_of=lambda _table: None)
    try:
        window.press_role("x")
        assert window._status.text() == "Scatter Plot needs y."
        window._redraw()
        assert _axes(repo, figure_id) == [(first, "Histogram")]
    finally:
        window.reject()


def test_the_window_fits_a_1280_by_720_screen_whatever_the_chart_type(qapp, repo, figure) -> None:
    from app.data import chart_draft
    from app.scanners.axis_renderer_scanner import renderers

    most = max((str(r["value"]) for r in renderers),
               key=lambda name: len(chart_draft.role_names(chart_draft.renderer_class(name), "all")))
    window = _window(repo, figure[0])
    try:
        assert window.select_chart_type(most)
        window.show()
        qapp.processEvents()
        # The title bar and the menu bar or task bar take some 80 px of the 720.
        assert window.width() <= 1280 and window.sizeHint().height() <= 640
    finally:
        window.reject()
