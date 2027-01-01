"""The algorithms of Settings > Charts for a large series, and "Fast" on the bar above the chart."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from matplotlib.figure import Figure

from app.data.decimation import decimated_rows
from app.data.sqlite_repo import SqliteRepo
from app.plugin_api.charts import render_figure as rf


@pytest.mark.parametrize("method", ["stride", "minmax", "lttb", "random"])
def test_the_rows_are_in_order_and_about_the_budget(method: str) -> None:
    x = np.arange(10_000.0)
    rows = decimated_rows(x, np.sin(x / 100), len(x), 500, method)
    assert 450 <= len(rows) <= 502
    assert np.all(np.diff(rows) > 0) and rows[-1] < len(x)


@pytest.mark.parametrize("method", ["minmax", "lttb"])
def test_a_single_peak_stays(method: str) -> None:
    y = np.zeros(10_000)
    y[4321] = 50.0
    assert 4321 in decimated_rows(np.arange(10_000.0), y, len(y), 200, method)


def test_without_numbers_every_nth_row() -> None:
    text = np.array(["a"] * 100, dtype=object)
    assert list(decimated_rows(None, text, 100, 10, "lttb")) == list(range(0, 100, 10))


def test_a_rare_colour_is_kept_whole(repo: SqliteRepo) -> None:
    x = np.arange(5000.0)
    colour = np.where(x % 997 == 0, "#d62728", None)
    repo.import_dataframe(pd.DataFrame({"x": x, "y": np.sin(x / 50), "c": colour}), table_name="big",
                          normalize_columns=False)
    frame = repo.downsampled_series_frame('SELECT x, y, c AS "color" FROM big ORDER BY x', threshold=500,
                                          method="lttb")
    assert set(range(0, 5000, 997)) <= set(np.asarray(frame["x"], dtype=int))
    assert len(frame) <= 520


def test_fast_off_draws_every_point(repo: SqliteRepo, monkeypatch) -> None:
    x = np.arange(5000.0)
    repo.import_dataframe(pd.DataFrame({"x": x, "y": x}), table_name="long", normalize_columns=False)
    figure_id = int(repo.create_figure_descriptor(name="Long"))
    axis_id = int(repo.create_axis_descriptor(figure_id=figure_id, axis_index=0, chart_type="Time Series",
                                              title="", x_label="x", y_label="y", options={}))
    repo.create_series_descriptor(axis_id=axis_id, series_index=0, name="long", style={},
                                  sql_query='SELECT x, y FROM "long"', roles={"x": "x", "y": "y"})
    monkeypatch.setattr(rf, "max_drawn_points", lambda: 200)
    monkeypatch.setattr(rf, "decimation_method", lambda: "minmax")
    for fast, most, least in ((True, 202, 100), (False, 5000, 5000)):
        monkeypatch.setattr(rf, "fast_charts", lambda fast=fast: fast)
        figure = Figure()
        rf.render_figure_from_descriptor(figure=figure, descriptor=repo.load_figure_descriptor(figure_id), repo=repo)
        assert least <= len(figure.axes[0].lines[0].get_xdata()) <= most
