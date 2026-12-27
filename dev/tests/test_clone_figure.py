"""Clone a figure: the whole descriptor tree, listed right after its source, one Undo step."""
from __future__ import annotations

import pandas as pd
import pytest

from app.data.sqlite_repo import SqliteRepo


def _figure(repo: SqliteRepo, name: str, *, axes: int = 2) -> int:
    figure = int(repo.create_figure_descriptor(name=name, nrows=1, ncols=axes, options={"mpl_style": "x"}))
    ids = []
    for index in range(axes):
        axis = int(repo.create_axis_descriptor(figure_id=figure, axis_index=index, chart_type="Scatter Plot",
                                               title=f"axis {index}", x_label="x", y_label="y", options={}))
        ids.append(axis)
        repo.create_series_descriptor(axis_id=axis, series_index=0, name="s",
                                      sql_query="SELECT x, y FROM data", roles={"x": "x", "y": "y"},
                                      style={"color": "red"})
    options = repo.get_figure_options(figure)
    options["axes_order"] = list(reversed(ids))
    repo.set_figure_options(figure, options)
    return figure


def _repo(tmp_db_path) -> SqliteRepo:
    repo = SqliteRepo(db_path=tmp_db_path)
    repo.import_dataframe(pd.DataFrame({"x": [1, 2, 3], "y": [4, 5, 6]}), table_name="data")
    return repo


def test_the_copy_has_the_same_axes_and_series_under_new_ids(tmp_db_path) -> None:
    repo = _repo(tmp_db_path)
    try:
        source = _figure(repo, "chart")
        copy = repo.clone_figure(source)
        assert copy and copy != source
        a, b = repo.load_figure_descriptor(source), repo.load_figure_descriptor(copy)
        assert b.name == "chart (copy)" and (b.nrows, b.ncols) == (a.nrows, a.ncols)
        assert [(x.name, x.title, x.index) for x in b.axes] == [(x.name, x.title, x.index) for x in a.axes]
        assert not {x.id for x in a.axes} & {x.id for x in b.axes}
        assert [[(s.name, s.sql_query, s.options) for s in x.series] for x in b.axes] == \
            [[(s.name, s.sql_query, s.options) for s in x.series] for x in a.axes]
        # The axis order is the copy's own ids, in the source's order.
        by_index = {x.index: x.id for x in b.axes}
        assert b.options["axes_order"] == [by_index[i] for i in (1, 0)]
        assert set(b.options["axes_order"]) == {x.id for x in b.axes}
    finally:
        repo.close()


def test_changing_the_copy_leaves_the_source_alone(tmp_db_path) -> None:
    repo = _repo(tmp_db_path)
    try:
        source = _figure(repo, "chart")
        copy = repo.clone_figure(source)
        repo.set_figure_options(copy, {"mpl_style": "changed"})
        axis = repo.load_figure_descriptor(copy).axes[0]
        repo.update_series_style(axis.series[0].id, {"color": "blue"})
        assert repo.get_figure_options(source)["mpl_style"] == "x"
        assert repo.load_figure_descriptor(source).axes[0].series[0].options == {"color": "red"}
    finally:
        repo.close()


def test_the_copy_is_listed_right_after_its_source(tmp_db_path) -> None:
    repo = _repo(tmp_db_path)
    try:
        first, second, third = (_figure(repo, name, axes=1) for name in "abc")
        copy = repo.clone_figure(first)
        assert repo.figure_ids_in_order() == [first, copy, second, third]
        assert [i for i, _name in repo.load_figures_from_db()] == [first, copy, second, third]
        again = repo.clone_figure(first)  # right after the source again, before the earlier copy
        assert repo.figure_ids_in_order() == [first, again, copy, second, third]
        last = repo.clone_figure(third)
        assert repo.figure_ids_in_order()[-1] == last
        assert repo.load_figure_descriptor(last).name == "c (copy)"
        assert repo.load_figure_descriptor(again).name == "a (copy 2)"
    finally:
        repo.close()


def test_a_clone_is_one_undo_step_and_an_unknown_figure_gives_none(tmp_db_path) -> None:
    repo = _repo(tmp_db_path)
    try:
        source = _figure(repo, "chart")
        assert repo.clone_figure(9999) is None
        repo.clone_figure(source)
        assert len(repo.figure_ids_in_order()) == 2
        repo.undo_last()
        assert repo.figure_ids_in_order() == [source]
    finally:
        repo.close()


def test_a_project_without_positions_lists_by_id(tmp_db_path) -> None:
    repo = _repo(tmp_db_path)
    try:
        ids = [_figure(repo, name, axes=1) for name in "abc"]
        assert repo.figure_ids_in_order() == ids
    finally:
        repo.close()


def test_clone_in_the_export_menu_adds_a_tab_right_after_the_chart(qapp, tmp_path) -> None:
    from app.main_window.main_window import MainWindow

    path = tmp_path / "c.dhub"
    repo = SqliteRepo(db_path=path)
    repo.import_dataframe(pd.DataFrame({"x": [1, 2, 3], "y": [4, 5, 6]}), table_name="data")
    first, second = _figure(repo, "first", axes=1), _figure(repo, "second", axes=1)
    window = MainWindow(repo, path)
    try:
        window._reload_tabs(select_figure_id=first)
        panel = window._current_chart_panel()
        menu = panel._export_button.menu()
        clone = next(action for action in menu.actions() if action.text() == "Clone figure")
        clone.trigger()
        names = [window._tabs.tabText(i) for i in range(window._tabs.count())]
        assert names == ["first", "first (copy)", "second"]
        assert window._tabs.tabText(window._tabs.currentIndex()) == "first (copy)"
        assert second in repo.figure_ids_in_order()
    finally:
        window.close()
        repo.close()


def _axis_ids(repo: SqliteRepo, figure: int) -> list[int]:
    """The axes' ids by their grid index (the figure's own listing follows axes_order)."""
    return [a.id for a in sorted(repo.load_figure_descriptor(figure).axes, key=lambda axis: axis.index)]


def test_clone_axis_to_this_figure_adds_an_axis_with_its_series(tmp_db_path) -> None:
    repo = _repo(tmp_db_path)
    try:
        figure = _figure(repo, "chart", axes=2)
        first = _axis_ids(repo, figure)[0]
        options = repo.get_axis_options(first)
        options.update({"sharex": True, "row_span": 1, "x_min": 1.0})
        repo.set_axis_options(first, options)
        target, new_axis = repo.clone_axis(first, to_figure=figure)
        assert target == figure and new_axis not in (first,)
        descriptor = repo.load_figure_descriptor(figure)
        assert len(descriptor.axes) == 3 and descriptor.nrows * descriptor.ncols >= 3
        copy = next(a for a in descriptor.axes if a.id == new_axis)
        assert (copy.title, copy.name) == ("axis 0", "Scatter Plot")
        original = next(a for a in descriptor.axes if a.id == first)
        assert copy.series[0].sql_query == original.series[0].sql_query and copy.series[0].options == {"color": "red"}
        assert copy.options.get("x_min") == 1.0 and "sharex" not in copy.options  # settings kept, ties to neighbours not
        assert new_axis in descriptor.options["axes_order"] and len(set(descriptor.options["axes_order"])) == 3
    finally:
        repo.close()


def test_clone_axis_to_a_new_figure_lists_it_after_the_source(tmp_db_path) -> None:
    repo = _repo(tmp_db_path)
    try:
        first, second = _figure(repo, "a", axes=2), _figure(repo, "b", axes=1)
        axis = _axis_ids(repo, first)[1]
        figure, new_axis = repo.clone_axis(axis)
        assert repo.figure_ids_in_order() == [first, figure, second]
        copy = repo.load_figure_descriptor(figure)
        assert (copy.nrows, copy.ncols, [a.id for a in copy.axes]) == (1, 1, [new_axis])
        assert copy.name == "a - axis 1" and copy.axes[0].index == 0
        assert len(repo.load_figure_descriptor(first).axes) == 2  # the source is as it was
        repo.undo_last()
        assert repo.figure_ids_in_order() == [first, second]
        assert repo.clone_axis(9999) is None
    finally:
        repo.close()


def copy_options(repo, figure_id) -> dict:
    options = repo.load_figure_descriptor(figure_id).options
    return {k: options[k] for k in ("figure_width_cm", "figure_height_cm", "figure_dpi") if k in options}


def test_a_subplot_is_a_zoomed_copy_with_a_rectangle_that_follows_its_limits(tmp_db_path) -> None:
    repo = _repo(tmp_db_path)
    try:
        figure = _figure(repo, "chart", axes=2)
        axis = _axis_ids(repo, figure)[1]
        sub_figure, sub_axis = repo.create_subplot(axis, (1.5, 2.5), (4.5, 5.5), in_new_figure=True)
        assert repo.axis_view(sub_axis) == ((1.5, 2.5), (4.5, 5.5))
        assert repo.axis_view(axis) is None  # the source keeps its automatic limits
        assert repo.zoom_rectangles(axis) == [{"figure": sub_figure, "axis": sub_axis, "x": (1.5, 2.5), "y": (4.5, 5.5), "name": "",
                                               "kwargs": {}}]
        # Smaller than its source: 60% of the default size (the source has none of its own), the dpi kept.
        assert copy_options(repo, sub_figure) == {"figure_width_cm": 9.75, "figure_height_cm": 7.32, "figure_dpi": 200.0}
        # Whole figure copied: both axes; only the clicked one is zoomed and linked.
        copy = repo.load_figure_descriptor(sub_figure)
        assert len(copy.axes) == 2 and repo.zoom_rectangles(copy.axes[0].id) == []
        # The rectangle follows the subplot's limits, both ways of writing them.
        repo.set_axis_view(sub_axis, (2.0, 3.0), (5.0, 6.0))
        assert repo.zoom_rectangles(axis)[0]["x"] == (2.0, 3.0)
        # A source with its own size is scaled, not reset.
        repo.set_figure_options(figure, {"figure_width_cm": 20.0, "figure_height_cm": 10.0, "figure_dpi": 300.0})
        second, _ = repo.create_subplot(axis, (1.0, 2.0), (4.0, 5.0), in_new_figure=True)
        assert copy_options(repo, second) == {"figure_width_cm": 12.0, "figure_height_cm": 6.0, "figure_dpi": 300.0}
        repo.delete_figure(second)
        # A copy of the source does not inherit the link; deleting the subplot takes its rectangle away.
        again = repo.clone_figure(figure)
        assert all(repo.zoom_rectangles(a.id) == [] for a in repo.load_figure_descriptor(again).axes)
        repo.delete_figure(sub_figure)
        assert repo.zoom_rectangles(axis) == []
        repo.undo_last()
        assert [r["figure"] for r in repo.zoom_rectangles(axis)] == [sub_figure]
    finally:
        repo.close()


def test_the_source_axis_draws_the_subplots_rectangle(tmp_db_path) -> None:
    from matplotlib.figure import Figure

    from app.plugin_api.charts.render_figure import render_figure_from_descriptor

    repo = _repo(tmp_db_path)
    try:
        figure = _figure(repo, "chart", axes=1)
        axis = _axis_ids(repo, figure)[0]
        sub_figure, sub_axis = repo.create_subplot(axis, (1.5, 2.5), (4.5, 5.5))
        drawn = Figure()
        render_figure_from_descriptor(figure=drawn, descriptor=repo.load_figure_descriptor(figure), repo=repo)
        found = [a for a in drawn.axes[0].get_children() if getattr(a, "_chartlibre_zoom_link", None)]
        assert len(found) == 1 and found[0]._chartlibre_zoom_link == {"figure": sub_figure, "axis": sub_axis}
        assert found[0].get_bbox().bounds == (1.5, 4.5, 1.0, 1.0)
        assert drawn.axes[0].get_xlim()[1] < 3.5  # the rectangle did not stretch the range
        # A second subplot of the same axis has a colour of its own.
        repo.create_subplot(axis, (2.0, 3.0), (5.0, 6.0))
        drawn = Figure()
        render_figure_from_descriptor(figure=drawn, descriptor=repo.load_figure_descriptor(figure), repo=repo)
        colours = [a.get_edgecolor() for a in drawn.axes[0].get_children() if getattr(a, "_chartlibre_zoom_link", None)]
        assert len(colours) == 2 and colours[0] != colours[1]
        repo.set_axis_view(sub_axis, (1.0, 3.0), (4.0, 6.0))
        drawn = Figure()
        render_figure_from_descriptor(figure=drawn, descriptor=repo.load_figure_descriptor(figure), repo=repo)
        assert [a for a in drawn.axes[0].get_children() if getattr(a, "_chartlibre_zoom_link", None)][0].get_bbox().bounds \
            == (1.0, 4.0, 2.0, 2.0)
        sub_drawn = Figure()
        render_figure_from_descriptor(figure=sub_drawn, descriptor=repo.load_figure_descriptor(sub_figure), repo=repo)
        zoomed = sub_drawn.axes[1]  # the first copy of the axis, one more in the same figure
        assert sub_figure == figure and len(sub_drawn.axes) == 3
        assert zoomed.get_xlim() == (1.0, 3.0) and not [a for a in zoomed.get_children() if getattr(a, "_chartlibre_zoom_link", None)]
    finally:
        repo.close()


def _flat(view) -> list[float]:
    return [value for pair in view for value in pair]


class _Event:
    """A mouse event of the canvas, as the panel's handlers read it."""

    def __init__(self, axes, xdata, ydata, button=1) -> None:
        self.inaxes, self.xdata, self.ydata, self.button = axes, xdata, ydata, button
        self.x, self.y = axes.transData.transform((xdata, ydata))


def _source_panel(window):
    """The first tab's panel: the tabs are rebuilt when a chart is cloned, so an earlier handle is gone."""
    panel = window._tabs.widget(0)
    panel.ensure_rendered()
    return panel


def _window(qapp, tmp_path):
    from app.main_window.main_window import MainWindow

    path = tmp_path / "c.dhub"
    repo = SqliteRepo(db_path=path)
    repo.import_dataframe(pd.DataFrame({"x": [1, 2, 3], "y": [4, 5, 6]}), table_name="data")
    figure = _figure(repo, "chart", axes=1)
    window = MainWindow(repo, path)
    window._reload_tabs(select_figure_id=figure)
    panel = window._current_chart_panel()
    panel.ensure_rendered()
    return repo, window, panel, figure


def test_clone_axis_here_and_to_a_new_figure_from_the_panel(qapp, tmp_path) -> None:
    repo, window, panel, figure = _window(qapp, tmp_path)
    try:
        axis = panel._figure.axes[0]._chartlibre_axis_id
        panel.clone_axis_here(axis)
        assert len(repo.load_figure_descriptor(figure).axes) == 2
        assert len([a for a in panel._figure.axes if hasattr(a, "_chartlibre_axis_id")]) == 2
        panel.clone_axis_to_new_figure(axis)
        names = [window._tabs.tabText(i) for i in range(window._tabs.count())]
        assert names == ["chart", "chart - axis 0"] and window._tabs.currentIndex() == 1
    finally:
        window.close()
        repo.close()


def test_the_toolbar_menu_clones_the_one_axis_at_once_and_lists_them_when_there_are_more(qapp, tmp_path) -> None:
    from PySide6.QtCore import QPoint

    repo, window, panel, figure = _window(qapp, tmp_path)
    try:
        menu = panel._export_button.menu()

        def item(text: str):
            return next(action for action in menu.actions() if action.text() == text)

        menu.aboutToShow.emit()
        assert item("Clone axis to this figure").menu() is None
        item("Clone axis to this figure").trigger()
        assert len(repo.load_figure_descriptor(figure).axes) == 2
        menu.aboutToShow.emit()
        choices = item("Clone axis to this figure").menu().actions()
        assert [action.text()[:3] for action in choices] == ["1. ", "2. "]
        choices[1].trigger()
        assert len(repo.load_figure_descriptor(figure).axes) == 3
        middle = QPoint(panel.canvas.width() // 2, panel.canvas.height() // 2)
        assert not any("Clone" in action.text() for action in panel.context_menu_for(middle).actions())
        item("Clone axis to a new figure").menu().actions()[0].trigger()
        assert window._tabs.count() == 2
    finally:
        window.close()
        repo.close()


def _axes_of(panel, axis_id):
    # A window never shown may leave the canvas at its smallest, where an edge is as near as its corner.
    panel._figure.set_size_inches(8, 6, forward=False)
    return next(a for a in panel._figure.axes if getattr(a, "_chartlibre_axis_id", None) == axis_id)


def _rectangles(axes):
    return [a for a in axes.get_children() if getattr(a, "_chartlibre_zoom_link", None)]


def test_create_subplot_from_a_box_then_drag_the_rectangle(qapp, tmp_path) -> None:
    repo, window, panel, figure = _window(qapp, tmp_path)
    try:
        axes = panel._figure.axes[0]
        axis = axes._chartlibre_axis_id
        panel._last_box = (axis, 1.5, 2.5, 4.5, 5.5)
        panel.create_subplot(axis)
        # The zoom is one more axis of the same figure: no new chart, the rectangle is on the source axis.
        assert [window._tabs.tabText(i) for i in range(window._tabs.count())] == ["chart"]
        panel = _source_panel(window)
        assert len(panel._figure.axes) == 2
        (link,) = repo.zoom_rectangles(axis)
        assert link["figure"] == figure
        assert len(_rectangles(_axes_of(panel, axis))) == 1

        # Move it by its left edge: the subplot's limits follow.
        axes = _axes_of(panel, axis)
        panel._on_zoom_rect_press(_Event(axes, 1.5, 5.0))
        panel._on_zoom_rect_motion(_Event(axes, 2.0, 5.0))
        panel._on_zoom_rect_release(_Event(axes, 2.0, 5.0))
        assert _flat(repo.axis_view(link["axis"])) == pytest.approx([2.0, 3.0, 4.5, 5.5])
        # Resize it by the top right corner.
        axes = _axes_of(panel, axis)
        panel._on_zoom_rect_press(_Event(axes, 3.0, 5.5))
        panel._on_zoom_rect_motion(_Event(axes, 3.5, 6.0))
        panel._on_zoom_rect_release(_Event(axes, 3.5, 6.0))
        assert _flat(repo.axis_view(link["axis"])) == pytest.approx([2.0, 3.5, 4.5, 6.0])
        # A press far from the border does nothing.
        panel._on_zoom_rect_press(_Event(_axes_of(panel, axis), 1.0, 4.0))
        assert panel._zoom_drag is None
    finally:
        window.close()
        repo.close()


def test_zooming_the_subplot_is_written_and_the_rectangle_follows(qapp, tmp_path) -> None:
    repo, window, panel, figure = _window(qapp, tmp_path)
    try:
        axis = panel._figure.axes[0]._chartlibre_axis_id
        panel._last_box = (axis, 1.5, 2.5, 4.5, 5.5)
        panel.create_subplot(axis)
        panel = _source_panel(window)
        sub_axis = repo.zoom_rectangles(axis)[0]["axis"]
        _axes_of(panel, sub_axis).set_xlim(1.0, 2.0)  # a zoom of the subplot's own axis
        panel._view_pending.add(sub_axis)
        panel._write_subplot_views()
        assert repo.axis_view(sub_axis)[0] == pytest.approx((1.0, 2.0))
        rect = _rectangles(_axes_of(panel, axis))[0]  # redrawn at once: both are in this figure
        assert rect.get_bbox().bounds[0] == pytest.approx(1.0) and rect.get_bbox().bounds[2] == pytest.approx(1.0)
        # Limits typed elsewhere (the properties) reach the subplot when its chart is shown again.
        repo.set_axis_view(sub_axis, (1.0, 3.0), (4.0, 6.0))
        assert panel.refresh_if_stale()
        assert _axes_of(panel, sub_axis).get_xlim() == pytest.approx((1.0, 3.0))
    finally:
        window.close()
        repo.close()
