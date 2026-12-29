"""The chart builder window: role buttons for the selected columns, the axis written live, OK and Cancel."""
from __future__ import annotations

import pandas as pd
import pytest

from app.dialogs.chart_builder_window import ChartBuilderWindow
from app.plugin_api.charts import layout_edit as le


@pytest.fixture()
def figure(repo):
    """A table, and a chart the builder must leave alone: (its figure id, its axis id)."""
    repo.import_dataframe(pd.DataFrame({"a": [1.0, 2.0, 3.0], "b": [3.0, 4.0, 5.0], "c": [1.0, 0.0, 2.0]}),
                          table_name="t", normalize_columns=False)
    figure_id = int(repo.create_figure_descriptor(name="f", nrows=1, ncols=1))
    first = int(repo.create_axis_descriptor(figure_id=figure_id, axis_index=0, chart_type="Histogram", title="first",
                                            x_label="", y_label="", options={}))
    return figure_id, first


def _window(repo, **kwargs) -> ChartBuilderWindow:
    window = ChartBuilderWindow(repo, table="t", columns=["a"], **kwargs)
    assert window.select_chart_type("Scatter Plot")
    return window


def _axes(repo, figure_id) -> list[tuple[int, str]]:
    return [(axis.id, axis.name) for axis in repo.load_figure_descriptor(figure_id).axes]


def _kinds(repo, figure_id) -> list[str]:
    return [kind for _id, kind in _axes(repo, figure_id)]


def _figures(repo) -> list[int]:
    return [int(figure_id) for figure_id, _name in repo.load_figures_from_db()]


def test_a_role_lights_with_its_columns_and_a_second_press_takes_them_away(qapp, repo, figure) -> None:
    window = _window(repo)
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


def test_it_draws_in_a_new_figure_and_ok_keeps_it_as_one_undo_step(qapp, repo, figure) -> None:
    other, first = figure
    changed: list[int] = []
    window = _window(repo)
    window.chart_changed.connect(changed.append)
    new = window.figure_id
    assert new is not None and new != other and _figures(repo) == [other, new] and _axes(repo, new) == []
    window.press_role("x")
    assert not window._ok.isEnabled() and "needs y" in window._status.text()
    window.set_selection("t", ["b"])
    window.press_role("y")
    assert window._ok.isEnabled()
    window._redraw()
    assert changed == [new] and _kinds(repo, new) == ["Scatter Plot"]
    window._ok.click()
    assert _kinds(repo, new) == ["Scatter Plot"] and _axes(repo, other) == [(first, "Histogram")]
    assert repo.undo_entries()[0].label == "Chart builder"
    repo.undo_last()
    assert _figures(repo) == [other]  # the whole new chart, in one step


def test_add_axis_keeps_the_axis_and_places_the_next_beside_it(qapp, repo, figure) -> None:
    window = _window(repo)
    new = window.figure_id
    assert window._position.isHidden()  # one axis: nothing to put the next one beside
    window.press_role("x")
    window.set_selection("t", ["b"])
    window.press_role("y")
    window._redraw()
    window.add_axis()
    assert window.roles() == {} and window._ok.isEnabled() and not window._add_axis.isEnabled()
    assert not window._position.isHidden()
    window._side.setCurrentIndex(window._side.findData("right"))
    assert window.select_chart_type("Histogram")
    window.press_role("value")
    window._redraw()
    window.set_selection("t", ["c"])
    window.press_role("value")  # taken back: the grid as it was before it
    window._redraw()
    layout = le.FigureLayout.of(repo.load_figure_descriptor(new))
    assert (layout.nrows, layout.ncols) == (1, 1) and _kinds(repo, new) == ["Scatter Plot"]
    window.press_role("value")
    window._ok.click()
    layout = le.FigureLayout.of(repo.load_figure_descriptor(new))
    assert (layout.nrows, layout.ncols) == (1, 2) and _kinds(repo, new) == ["Scatter Plot", "Histogram"]
    assert sum(entry.label == "Chart builder" for entry in repo.undo_entries()) == 1


def test_cancel_takes_the_new_chart_away(qapp, repo, figure) -> None:
    other, first = figure
    entries = len(repo.undo_entries())
    window = _window(repo)
    window.press_role("x")
    window.set_selection("t", ["b"])
    window.press_role("y")
    window._redraw()
    window.add_axis()
    window.reject()
    assert _figures(repo) == [other] and _axes(repo, other) == [(first, "Histogram")]
    assert len(repo.undo_entries()) == entries  # nothing of the window's left in Undo


def test_the_tree_searches_by_name_and_category(qapp, repo, figure) -> None:
    window = _window(repo)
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
        figure_id = builder.figure_id
        assert window._current_chart_panel().figure_id == figure_id  # its own tab, shown
        builder.select_chart_type("Scatter Plot")
        builder.press_role("x")
        view.selectColumn(1)  # the Data page's selection followed
        qapp.processEvents()
        assert builder._columns == ["b"]
        builder.press_role("y")
        builder._ok.click()
        qapp.processEvents()
        assert [axis.name for axis in repo.load_figure_descriptor(figure_id).axes] == ["Scatter Plot"]
        assert window._chart_builder is None and window._current_chart_panel().figure_id == figure_id
        window.open_chart_builder()
        cancelled = window._chart_builder.figure_id
        window._chart_builder.reject()
        qapp.processEvents()
        assert window._tab_index_of_figure(cancelled) < 0 and window._tabs.count() == 1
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
    window = _window(repo, profile_of=_profile(repo))
    figure_id = window.figure_id
    try:
        window.press_role("x")  # Scatter Plot needs y too: one measure held, its histogram is the sketch
        assert not window._ok.isEnabled()
        assert window._status.text().startswith("Sketch: Histogram") and "Scatter Plot needs y" in window._status.text()
        window._redraw()
        assert _kinds(repo, figure_id) == ["Histogram"]
        window.set_selection("t", ["b"])
        window.press_role("y")
        window._redraw()  # the chosen chart replaces the sketch, in its place
        assert _kinds(repo, figure_id) == ["Scatter Plot"]
        assert window._ok.isEnabled() and window._status.text() == ""
        window.press_role("y")
        window._redraw()
        assert _kinds(repo, figure_id) == ["Histogram"]
    finally:
        window.reject()
    assert figure_id not in _figures(repo)  # a sketch is never kept


def test_with_no_idea_for_the_columns_nothing_is_drawn_and_the_line_names_the_roles(qapp, repo, figure) -> None:
    window = _window(repo, profile_of=lambda _table: None)
    try:
        window.press_role("x")
        assert window._status.text() == "Scatter Plot needs y."
        window._redraw()
        assert _axes(repo, window.figure_id) == []
    finally:
        window.reject()


def test_the_window_fits_a_1280_by_720_screen_whatever_the_chart_type(qapp, repo, figure) -> None:
    from app.data import chart_draft
    from app.scanners.axis_renderer_scanner import renderers

    most = max((str(r["value"]) for r in renderers),
               key=lambda name: len(chart_draft.role_names(chart_draft.renderer_class(name), "all")))
    window = _window(repo)
    try:
        assert window.select_chart_type(most)
        window.show()
        qapp.processEvents()
        # The title bar and the menu bar or task bar take some 80 px of the 720.
        assert window.width() <= 1280 and window.height() <= 620
        assert all(not a.geometry().intersects(b.geometry()) for a in window._role_buttons.values()
                   for b in window._role_buttons.values() if a is not b)  # no button over another
    finally:
        window.reject()


# Several series (Add series, the list, Remove) ------------------------------------------------------------------
def test_add_series_keeps_x_and_draws_each_series_on_the_axis(qapp, repo, figure) -> None:
    window = _window(repo)
    try:
        new = window.figure_id
        assert not window._add_series.isEnabled()  # nothing to add to yet
        window.press_role("x")
        window.set_selection("t", ["b"])
        window.press_role("y")
        assert window._add_series.isEnabled()
        window.add_series()
        assert window.series() == [{"x": ["a"], "y": ["b"]}, {"x": ["a"]}]
        assert window._series_list.count() == 2 and window._series_list.currentRow() == 1
        assert not window._ok.isEnabled() and window._status.text() == "Series 2: Scatter Plot needs y."
        window._redraw()  # the complete series drawn meanwhile, no sketch
        assert _kinds(repo, new) == ["Scatter Plot"]
        window.set_selection("t", ["c"])
        window.press_role("y")
        window._redraw()
        axes = repo.load_figure_descriptor(new).axes
        assert len(axes) == 1 and [s.name for s in axes[0].series] == ["b", "c"]  # what each measures
        assert axes[0].title == "b, c by a" and axes[0].options.get("grid") is True
        assert window._ok.isEnabled()
        window._series_list.setCurrentRow(0)  # the buttons show the first series again
        assert window.roles() == {"x": ["a"], "y": ["b"]}
        window.remove_series()
        assert window.series() == [{"x": ["a"], "y": ["c"]}] and window._series_list.count() == 1
        window._redraw()
        assert [s.name for s in repo.load_figure_descriptor(new).axes[0].series] == ["c"]
    finally:
        window.reject()


def test_a_chart_of_one_series_per_axis_offers_no_add_series(qapp, repo, figure) -> None:
    window = _window(repo)
    try:
        assert window.select_chart_type("Pie Chart")
        for role in [r for r, b in window._role_buttons.items() if b.property("required")]:
            window.press_role(role)
        assert window._ok.isEnabled() and not window._add_series.isEnabled()
    finally:
        window.reject()


# Group by -------------------------------------------------------------------------------------------------------
def test_group_by_draws_one_series_per_value(qapp, repo, figure, monkeypatch) -> None:
    repo.import_dataframe(pd.DataFrame({"length": [1.0, 2.0, 3.0, 4.0], "depth": [3.0, 4.0, 5.0, 6.0],
                                        "species": ["Adelie", "Gentoo", "Adelie", "Gentoo"]}),
                          table_name="p", normalize_columns=False)
    window = ChartBuilderWindow(repo, table="p", columns=["length"])
    try:
        assert window.select_chart_type("Scatter Plot")
        new = window.figure_id
        window.press_role("x")
        window.set_selection("p", ["depth"])
        window.press_role("y")
        window.set_selection("p", ["species", "depth"])
        window.press_role("group by")
        assert "group by" not in window.roles() and "one column" in window._status.text()
        window.set_selection("p", ["species"])
        window.press_role("group by")
        window._redraw()
        axis = repo.load_figure_descriptor(new).axes[0]
        assert [s.name for s in axis.series] == ["Adelie", "Gentoo"] and axis.title == "depth by length"
        assert list(repo.query_df(axis.series[1].sql_query)["x"]) == [2.0, 4.0]

        monkeypatch.setattr("app.data.chart_draft.MAX_GROUPS", 1)
        window._sync()
        assert not window._ok.isEnabled() and "too many to group by" in window._status.text()
        window.press_role("group by")
        assert window._ok.isEnabled()

        assert window.select_chart_type("Histogram")  # it has a group role of its own, or takes Group by
        assert ("group by" in window._role_buttons) != ("group" in {r.lower() for r in window._role_buttons})
    finally:
        window.reject()


def test_a_long_status_never_covers_the_roles(qapp, repo, figure) -> None:
    from app.dialogs.chart_builder_window import MAX_HEIGHT

    window = _window(repo)  # Scatter Plot: more roles than any other chart
    try:
        window.show()
        for _ in range(3):
            qapp.processEvents()
        window._status.setText("Select the columns in the Data page and then press one of the roles above. " * 3)
        window._fit_height()
        qapp.processEvents()
        view, status = window._roles_view.geometry(), window._status.geometry()
        assert view.bottom() < status.top()
        assert status.height() >= window._status.heightForWidth(status.width())
        assert window.height() <= MAX_HEIGHT + 40
        assert window._roles_view.widget().height() >= view.height()  # the rows left over scroll
    finally:
        window.reject()
