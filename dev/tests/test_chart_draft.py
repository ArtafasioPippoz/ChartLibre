"""The chart builder's core: a draft's problems, an axis and its series written live, and taken back."""
from __future__ import annotations

import pandas as pd

from app.data import chart_draft
from app.data.chart_draft import ChartDraft, LiveEdit, SeriesDraft


def _table(repo) -> None:
    repo.import_dataframe(pd.DataFrame({"a": [1.0, 2.0, 3.0], "b": [3.0, 4.0, 5.0]}), table_name="t",
                          normalize_columns=False)


def test_problems_name_the_missing_roles(repo) -> None:
    _table(repo)
    draft = ChartDraft("Scatter Plot", "t", [SeriesDraft("s", "SELECT 1", {"y": "b"})])
    found = chart_draft.problems(draft)
    assert len(found) == 1 and "x" in found[0] and found[0].startswith("s:")
    draft.series[0].roles["x"] = "a"
    assert chart_draft.problems(draft) == []
    assert chart_draft.problems(ChartDraft("No such chart")) != []
    assert chart_draft.problems(ChartDraft("Scatter Plot", "t")) == ["No series yet"]


def test_series_sql_aliases_each_role(repo) -> None:
    _table(repo)
    sql = chart_draft.series_sql(repo.get_data_source("t"), {"x": "a", "y": "b", "z": None})
    assert sql.startswith('SELECT "a" AS "x", "b" AS "y" FROM')
    assert repo.query_df(sql).shape == (3, 2)


def test_a_draft_written_live_is_reverted_as_it_was(repo) -> None:
    _table(repo)
    figure_id = int(repo.create_figure_descriptor(name="f", nrows=1, ncols=1))
    before = repo.load_figure_descriptor(figure_id)
    assert not before.axes
    edit = LiveEdit(repo, "Chart builder")
    assert edit.begin() and edit.active
    series = SeriesDraft("b by a", chart_draft.series_sql(repo.get_data_source("t"), {"x": "a", "y": "b"}),
                         {"x": "a", "y": "b"})
    axis_ids = chart_draft.write_axes(repo, figure_id, "Scatter Plot", [[series]])
    assert chart_draft.write_series(repo, axis_ids, [[series]]) == 1
    written = repo.load_figure_descriptor(figure_id)
    assert len(written.axes) == 1 and written.axes[0].x_label == "a"
    assert edit.revert() and not edit.active
    assert not repo.load_figure_descriptor(figure_id).axes


def test_a_new_time_series_is_a_line_and_a_new_scatter_plot_is_points(repo) -> None:
    from app.plugin_api.data_operations import guided_plan

    _table(repo)
    figure_id = int(repo.create_figure_descriptor(name="f", nrows=1, ncols=2))
    for chart_type, style in (("Time Series", {"linestyle": "-"}), ("Scatter Plot", {})):
        series = SeriesDraft("b", chart_draft.series_sql(repo.get_data_source("t"), {"x": "a", "y": "b"}),
                             {"x": "a", "y": "b"})
        axis_ids = chart_draft.write_axes(repo, figure_id, chart_type, [[series]])
        chart_draft.write_series(repo, axis_ids, [[series]], chart_type)
        written = next(axis for axis in repo.load_figure_descriptor(figure_id).axes if axis.id == axis_ids[0])
        assert written.series[0].options == {"label": "b", **style}
        guided = guided_plan.make_chart(repo, "t", guided_plan.ChartIdea(chart_type, "b", {}, {"x": "a", "y": "b"}))
        assert (repo.load_figure_descriptor(guided).axes[0].series[0].options or {}) == style


def test_a_kept_edit_is_one_undo_step(repo) -> None:
    _table(repo)
    figure_id = int(repo.create_figure_descriptor(name="f", nrows=1, ncols=1))
    edit = LiveEdit(repo, "Chart builder")
    edit.begin()
    edit.begin()  # one snapshot per edit, however often asked
    axis_ids = chart_draft.write_axes(repo, figure_id, "Histogram", [[SeriesDraft("a", "SELECT 1", {"value": "a"})]])
    assert axis_ids
    edit.keep()
    assert not edit.revert()  # nothing left to revert once kept
    assert repo.undo_entries()[0].label == "Chart builder"
    repo.undo_last()
    assert not repo.load_figure_descriptor(figure_id).axes


# Position (step 3) ----------------------------------------------------------------------------------------------
from app.plugin_api.charts import layout_edit as le  # noqa: E402


def _cells(figure: le.FigureLayout) -> dict[int, tuple[int, int, int, int]]:
    return {b.axis_id: (b.row, b.col, b.row_span, b.col_span) for b in le.read_grid(figure).blocks}


def _placed(figure: le.FigureLayout, beside: int, side: str) -> tuple[tuple[int, int], dict]:
    after = figure.after(le.place_beside(figure, 99, beside, side))
    return (after.nrows, after.ncols), _cells(after)


def test_beside_one_axis_a_row_or_a_column_is_added() -> None:
    one = le.FigureLayout(1, 1, ((1, 0, {}), (99, 1, {})))
    assert _placed(one, 1, "below") == ((2, 1), {1: (0, 0, 1, 1), 99: (1, 0, 1, 1)})
    assert _placed(one, 1, "above") == ((2, 1), {99: (0, 0, 1, 1), 1: (1, 0, 1, 1)})
    assert _placed(one, 1, "right") == ((1, 2), {1: (0, 0, 1, 1), 99: (0, 1, 1, 1)})
    assert _placed(one, 1, "left") == ((1, 2), {99: (0, 0, 1, 1), 1: (0, 1, 1, 1)})


def test_a_free_cell_on_that_side_is_taken_without_a_new_row() -> None:
    two = le.FigureLayout(2, 2, ((1, 0, {}), (2, 1, {}), (99, 4, {})))
    assert _placed(two, 1, "below") == ((2, 2), {1: (0, 0, 1, 1), 2: (0, 1, 1, 1), 99: (1, 0, 1, 1)})
    # Above the first row there is none: one is added, both axes moved down.
    assert _placed(two, 2, "above") == ((3, 2), {99: (0, 1, 1, 1), 1: (1, 0, 1, 1), 2: (1, 1, 1, 1)})


def test_among_four_axes_the_rest_make_room_and_a_span_grows_across() -> None:
    four = le.FigureLayout(2, 2, ((1, 0, {}), (2, 1, {}), (3, 2, {}), (4, 3, {}), (99, 4, {})))
    size, cells = _placed(four, 1, "right")
    assert size == (2, 3) and cells[99] == (0, 1, 1, 1) and cells[2] == (0, 2, 1, 1) and cells[4] == (1, 2, 1, 1)
    assert cells[3] == (1, 0, 1, 1)
    tall = le.FigureLayout(2, 2, ((1, 0, {"row_span": 2}), (2, 1, {}), (3, 3, {}), (99, 4, {})))
    size, cells = _placed(tall, 2, "below")
    assert size == (3, 2) and cells[1] == (0, 0, 3, 1) and cells[99] == (1, 1, 1, 1) and cells[3] == (2, 1, 1, 1)


def test_placed_in_the_project_and_undone(repo) -> None:
    _table(repo)
    figure_id = int(repo.create_figure_descriptor(name="f", nrows=1, ncols=1))
    series = SeriesDraft("a", "SELECT 1", {"value": "a"})
    first = chart_draft.write_axes(repo, figure_id, "Histogram", [[series]])[0]
    edit = LiveEdit(repo, "Chart builder")
    edit.begin()
    new = chart_draft.write_axes(repo, figure_id, "Histogram", [[series]], grow=False)[0]
    chart_draft.place_new_axis(repo, figure_id, new, None, "left")  # None: beside the last axis
    figure = le.FigureLayout.of(repo.load_figure_descriptor(figure_id))
    assert (figure.nrows, figure.ncols) == (1, 2) and _cells(figure) == {new: (0, 0, 1, 1), first: (0, 1, 1, 1)}
    edit.revert()
    figure = le.FigureLayout.of(repo.load_figure_descriptor(figure_id))
    assert (figure.nrows, figure.ncols) == (1, 1) and _cells(figure) == {first: (0, 0, 1, 1)}


def test_alone_in_an_empty_figure_the_axis_takes_the_first_cell(repo) -> None:
    figure_id = int(repo.create_figure_descriptor(name="f", nrows=2, ncols=2))
    new = chart_draft.write_axes(repo, figure_id, "Histogram", [[SeriesDraft("a", "SELECT 1", {})]], grow=False)[0]
    chart_draft.place_new_axis(repo, figure_id, new, None, "below")
    figure = le.FigureLayout.of(repo.load_figure_descriptor(figure_id))
    assert (figure.nrows, figure.ncols) == (1, 1) and _cells(figure) == {new: (0, 0, 1, 1)}


def test_a_roles_tooltip_says_whether_it_is_required_and_what_it_does() -> None:
    histogram = chart_draft.renderer_class("Histogram")
    assert chart_draft.role_tooltip(histogram, "value") == "value: required. The values counted into the bins."
    assert chart_draft.role_tooltip(histogram, "color").startswith("color: optional. The colour")
    scatter = chart_draft.renderer_class("Scatter Plot")
    assert chart_draft.role_tooltip(scatter, "x") == "x: required. The horizontal position of each point."

    class Plugin:  # a plugin's renderer: its own words, matched without regard to case
        RequiredRoles = ["Signal"]
        OptionalRoles = ["odd"]
        RoleHelp = {"signal": "The trace drawn."}
    assert chart_draft.role_tooltip(Plugin, "Signal") == "Signal: required. The trace drawn."
    assert chart_draft.role_tooltip(Plugin, "odd") == "odd: optional"
