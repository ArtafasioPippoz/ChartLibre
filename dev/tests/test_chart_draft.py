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
