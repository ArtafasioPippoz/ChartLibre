"""Kaplan-Meier's numbers at risk: published values, the table under the axis, and nothing changed when off."""
from __future__ import annotations

import io
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from statsmodels.duration.survfunc import SurvfuncRight

from app.charts.survival import KaplanMeierAxisRenderer
from app.data.series_frame import SeriesFrame
from app.data.sqlite_repo import SqliteRepo
from app.plugin_api.charts.base import SeriesData
from app.plugin_api.charts.render_figure import render_figure_from_descriptor
from dev.tests.test_analysis_diagnostics import PLACEBO_E, PLACEBO_T, TREATED_E, TREATED_T

ON = {"at_risk": True}


def _series(name: str, time: np.ndarray, event: np.ndarray) -> SeriesData:
    return SeriesData(name=name, df=SeriesFrame({"time": time, "event": event}), style={})


def _arms() -> list[SeriesData]:
    return [_series("6-MP", TREATED_T, TREATED_E), _series("placebo", PLACEBO_T, PLACEBO_E)]


def _rows(figure: Figure) -> list[Any]:
    return [text for ax in figure.axes for text in ax.texts if getattr(text, "is_at_risk_row", False)]


def _drawn(options: dict, series: list[SeriesData] | None = None) -> Figure:
    figure = Figure(figsize=(7, 4.5), dpi=100, layout="tight")
    FigureCanvasAgg(figure)
    KaplanMeierAxisRenderer().render_axis(figure.subplots(), series or _arms(), options)
    figure.savefig(io.BytesIO(), format="png")
    return figure


def test_the_counts_are_those_published_for_the_6mp_trial() -> None:
    """Klein & Moeschberger, Survival Analysis, table 4.1: subjects at risk at each relapse of the 6-MP arm."""
    _heading, treated, placebo = _rows(_drawn(ON))
    assert treated.counts(np.array([6, 7, 10, 13, 16, 22, 23.0])).tolist() == [21, 17, 15, 12, 11, 7, 6]
    assert placebo.counts(np.array([0, 5, 10, 15, 20.0])).tolist() == [21, 14, 8, 4, 2]


def test_the_counts_agree_with_statsmodels_at_every_event() -> None:
    _heading, treated, _placebo = _rows(_drawn(ON))
    reference = SurvfuncRight(TREATED_T, TREATED_E)
    assert treated.counts(reference.surv_times).tolist() == reference.n_risk.astype(int).tolist()


@pytest.mark.parametrize("options", [{}, {"at_risk": False}])
def test_off_draws_no_table(options: dict) -> None:
    assert _rows(_drawn(options)) == []


def test_the_table_follows_the_limits_and_stays_inside_the_figure() -> None:
    figure = _drawn(ON)
    ax = figure.axes[0]
    ax.set_xlim(10, 30)
    figure.savefig(io.BytesIO(), format="png")
    renderer = figure.canvas.get_renderer()
    for row in _rows(figure):
        box = row.get_window_extent(renderer)
        assert box.x0 >= 0 and box.y0 >= 0 and box.x1 <= figure.bbox.width + 1
        assert box.y1 <= ax.xaxis.label.get_window_extent(renderer).y0 + 1


@pytest.mark.parametrize("extension", ["png", "svg", "pdf"])
def test_it_exports(extension: str) -> None:
    _drawn(ON).savefig(io.BytesIO(), format=extension)


def test_twin_axes_share_one_table() -> None:
    figure = Figure(layout="constrained")
    FigureCanvasAgg(figure)
    ax = figure.subplots()
    KaplanMeierAxisRenderer().render_axis(ax, _arms()[:1], ON)
    KaplanMeierAxisRenderer().render_axis(ax.twinx(), _arms()[1:], ON)
    figure.savefig(io.BytesIO(), format="png")
    renderer = figure.canvas.get_renderer()
    assert [row.get_text() for row in _rows(figure)] == ["At risk", "6-MP", "placebo"]
    boxes = [row.get_window_extent(renderer) for row in _rows(figure)]
    assert all(above.y0 >= below.y1 - 1 for above, below in zip(boxes, boxes[1:]))


def _project(path: Path, options: dict, figure_options: dict) -> Figure:
    repo = SqliteRepo(path)
    repo.import_dataframe(pd.DataFrame({"time": TREATED_T, "event": TREATED_E}), table_name="trial",
                          normalize_columns=False)
    figure_id = int(repo.create_figure_descriptor(name="f", options=figure_options))
    axis_id = int(repo.create_axis_descriptor(figure_id=figure_id, axis_index=0, chart_type="Kaplan-Meier", title="",
                                              x_label="", y_label="", options=options))
    repo.create_series_descriptor(axis_id=axis_id, series_index=0, name="6-MP", style={},
                                  sql_query="SELECT time, event FROM trial",
                                  roles={"time": "time", "event": "event"})
    figure = Figure()
    render_figure_from_descriptor(figure=figure, descriptor=repo.load_figure_descriptor(figure_id), repo=repo)
    figure.savefig(io.BytesIO(), format="png")
    repo.close()
    return figure


def test_a_project_draws_it_and_the_font_scale_applies(tmp_path: Path) -> None:
    plain = _rows(_project(tmp_path / "a.dhub", ON, {}))
    large = _rows(_project(tmp_path / "b.dhub", ON, {"font_scale": 1.5}))
    assert [row.get_text() for row in plain] == ["At risk", "6-MP"]
    assert large[1].get_fontsize() == pytest.approx(1.5 * plain[1].get_fontsize())
