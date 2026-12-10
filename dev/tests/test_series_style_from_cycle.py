"""A series on Default takes the line style and marker of the style's property cycle at its own place, as it takes
its colour (dev/plans/cycler_editor_plan.txt). Matplotlib's own cycle moved one place per line drawn, not per series:
a journal style's line styles fell out of step with its colours."""
from __future__ import annotations

import copy

import matplotlib as mpl
import pytest
from cycler import cycler
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.colors import to_hex
from matplotlib.figure import Figure

from app.data.sqlite_repo import SqliteRepo
from app.plugin_api.charts.base import BaseAxisRenderer
from app.plugin_api.charts.render_figure import render_figure_from_descriptor
from dev.tests._figure_factory import create_renderer_showcase_db

JOURNAL = {"axes.prop_cycle": cycler(color=["#000000", "#d62728", "#1f77b4"]) + cycler(linestyle=["-", "--", "-."])}
MARKED = {"axes.prop_cycle": cycler(color=["#000000", "#d62728", "#1f77b4"]) + cycler(marker=["o", "s", "^"])}


@pytest.fixture(scope="module")
def showcase(tmp_path_factory: pytest.TempPathFactory):
    path = tmp_path_factory.mktemp("cycle") / "cycle.dhub"
    figures = create_renderer_showcase_db(path, n_points=50)
    repo = SqliteRepo(db_path=path)
    yield repo, figures
    repo.close()


def _drawn(repo, figure_id: int, style: dict, rc: dict) -> list:
    descriptor = copy.deepcopy(repo.load_figure_descriptor(figure_id=figure_id))
    axis = descriptor.axes[0]
    axis.series = [copy.deepcopy(axis.series[0]) for _ in range(3)]
    for series in axis.series:
        options = {k: v for k, v in (series.options or {}).items() if k not in ("show_rolling", "rolling_window")}
        series.options = {**options, **style}
    with mpl.rc_context(rc):
        figure = Figure()
        FigureCanvasAgg(figure)
        render_figure_from_descriptor(figure=figure, descriptor=descriptor, repo=repo)
    return [line for ax in figure.axes for line in ax.get_lines() if "(rolling)" not in str(line.get_label())]


def test_a_line_chart_on_default_takes_the_cycles_line_styles_in_step_with_its_colours(qapp, showcase) -> None:
    repo, figures = showcase
    lines = _drawn(repo, figures["Time Series"], {"linestyle": "default", "marker": "default"}, JOURNAL)
    assert [(to_hex(line.get_color()), line.get_linestyle()) for line in lines] == [
        ("#000000", "-"), ("#d62728", "--"), ("#1f77b4", "-.")]


def test_a_line_style_of_its_own_is_kept(qapp, showcase) -> None:
    repo, figures = showcase
    lines = _drawn(repo, figures["Time Series"], {"linestyle": ":", "marker": "default"}, JOURNAL)
    assert {line.get_linestyle() for line in lines} == {":"}


def test_a_line_chart_on_default_takes_the_cycles_markers(qapp, showcase) -> None:
    repo, figures = showcase
    lines = _drawn(repo, figures["Time Series"], {"linestyle": "default", "marker": "default"}, MARKED)
    assert [line.get_marker() for line in lines] == ["o", "s", "^"]


def test_the_cycle_without_a_place_or_without_the_property_gives_none() -> None:
    with mpl.rc_context(JOURNAL):
        assert BaseAxisRenderer.cycle_value("linestyle", None) is None
        assert BaseAxisRenderer.cycle_value("marker", 0) is None
        assert BaseAxisRenderer.cycle_value("linestyle", 4) == "--"  # wraps


def test_an_axis_line_style_still_wins_over_the_cycle() -> None:
    renderer = BaseAxisRenderer.__new__(BaseAxisRenderer)
    with mpl.rc_context(JOURNAL):
        assert renderer.series_linestyle({"linestyle": "default"}, {"linestyle": ":"}, 1) == (":", True)
        assert renderer.series_linestyle({"linestyle": "default"}, {}, 1) == ("--", True)
