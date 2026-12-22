"""The small gaps of the matplotlib gallery: dev/plans/gallery_small_gaps_plan.txt."""
from __future__ import annotations

import numpy as np
import pandas as pd
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.colors import to_hex
from matplotlib.figure import Figure

from app.charts.bar import BarAxisRenderer
from app.data.sqlite_repo import SqliteRepo
from app.plugin_api.charts.base import SeriesData
from app.plugin_api.charts.render_figure import render_figure_from_descriptor


def _figure() -> Figure:
    figure = Figure()
    FigureCanvasAgg(figure)
    return figure


def _series(data: dict, name: str = "s", **style) -> SeriesData:
    return SeriesData(name=name, df=pd.DataFrame(data), roles={}, style=style)


def test_bars_take_the_colour_names_of_their_column() -> None:
    ax = _figure().add_subplot()
    BarAxisRenderer().render_axis(ax, [_series({"X": list("abc"), "Y": [1, 2, 3], "color": ["red", "#00ff00", None]},
                                               color="black")], {})
    assert [to_hex(bar.get_facecolor()) for bar in ax.patches] == ["#ff0000", "#00ff00", "#000000"]


def _rendered(tmp_path, figure_options: dict, axis_options: dict, axes: int = 1) -> Figure:
    repo = SqliteRepo(db_path=tmp_path / "p.dhub")
    try:
        repo.import_dataframe(pd.DataFrame({"x": [1, 2, 3], "y": [1, 3, 2]}), table_name="t", normalize_columns=False)
        figure_id = repo.create_figure_descriptor(name="f", nrows=1, ncols=axes, options=figure_options)
        for index in range(axes):
            axis_id = repo.create_axis_descriptor(figure_id=figure_id, axis_index=index, chart_type="Scatter Plot",
                                                  title="A title", x_label="", y_label="",
                                                  options={"title": "A title", "legend_show": "show", **axis_options})
            repo.create_series_descriptor(axis_id=axis_id, series_index=0, name="same name",
                                          sql_query="SELECT x, y FROM t", roles={"x": "x", "y": "y"}, style={})
        figure = _figure()
        render_figure_from_descriptor(figure=figure, descriptor=repo.load_figure_descriptor(figure_id), repo=repo)
        figure.canvas.draw()
        return figure
    finally:
        repo.close()


def test_a_title_goes_left_at_a_distance(tmp_path) -> None:
    ax = _rendered(tmp_path, {}, {"title_loc": "left", "title_pad": 20}).axes[0]
    assert ax.get_title(loc="left") == "A title" and ax.get_title() == ""


def test_one_legend_for_the_figure_names_each_series_once(tmp_path) -> None:
    figure = _rendered(tmp_path, {"figure_legend": "lower center"}, {}, axes=2)
    assert [ax.get_legend() for ax in figure.axes] == [None, None]
    assert [text.get_text() for text in figure.legends[0].get_texts()] == ["same name"]
    legend = figure.legends[0].get_window_extent()
    assert all(legend.y1 <= ax.get_window_extent().y0 for ax in figure.axes)  # below them, not on them


def test_every_text_takes_the_font_of_the_file(tmp_path) -> None:
    figure = _rendered(tmp_path, {"font_file": "DejaVuSerif.ttf"}, {})
    ax = figure.axes[0]
    for text in [ax.title, ax.get_xticklabels()[0], ax.get_legend().get_texts()[0]]:
        assert text.get_fontfamily() == ["DejaVu Serif"]
