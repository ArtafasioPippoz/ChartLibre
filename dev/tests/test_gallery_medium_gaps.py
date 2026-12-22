"""The medium gaps of the matplotlib gallery: dev/plans/gallery_medium_gaps_plan.txt."""
from __future__ import annotations

import numpy as np
import pandas as pd
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from app.charts.scatter import ScatterAxisRenderer
from app.data.sqlite_repo import SqliteRepo
from app.plugin_api.charts.render_figure import render_figure_from_descriptor


def _project(tmp_path, axes: list[tuple[str, dict]], table: dict, roles: dict | None = None,
             figure_options: dict | None = None, cols: int = 1, style: dict | None = None) -> Figure:
    """A figure of *axes* (chart type, axis options), each on the whole *table*; one with "overlay" is drawn over the
    first axis, one with "twin" has its own Y scale there."""
    repo = SqliteRepo(db_path=tmp_path / "p.dhub")
    try:
        repo.import_dataframe(pd.DataFrame(table), table_name="t", normalize_columns=False)
        figure_id = repo.create_figure_descriptor(name="f", nrows=1, ncols=cols, options=figure_options or {})
        first = None
        for index, (kind, options) in enumerate(axes):
            if options.get("overlay") or options.get("twin"):
                options = {**options, "twin_of": first}
            axis_id = repo.create_axis_descriptor(figure_id=figure_id, axis_index=index, chart_type=kind, title="",
                                                  x_label="", y_label="", options=options)
            first = first or axis_id
            repo.create_series_descriptor(
                axis_id=axis_id, series_index=0, name=f"s{index}", sql_query="SELECT * FROM t",
                roles={c: c for c in table} if roles is None else roles, style=style or {})
        figure = Figure()
        FigureCanvasAgg(figure)
        render_figure_from_descriptor(figure=figure, descriptor=repo.load_figure_descriptor(figure_id), repo=repo)
        figure.canvas.draw()
        return figure
    finally:
        repo.close()


POINTS = {"x": [1.0, 2.0, 3.0], "y": [1.0, 3.0, 2.0]}


def test_an_axis_is_drawn_over_another_on_its_scales(tmp_path) -> None:
    figure = _project(tmp_path, [("Scatter Plot", {"title": "Under", "legend_show": "show"}),
                                 ("Scatter Plot", {"overlay": True, "title": "ignored"})], POINTS)
    assert len(figure.axes) == 1
    ax = figure.axes[0]
    assert ax.get_title() == "Under" and len(ax.collections) == 2
    assert [text.get_text() for text in ax.get_legend().get_texts()] == ["s0", "s1"]


def test_without_overlay_a_twin_still_has_its_own_y_scale(tmp_path) -> None:
    assert len(_project(tmp_path, [("Scatter Plot", {}), ("Scatter Plot", {"twin": True})], POINTS).axes) == 2


def test_an_image_lies_at_x_and_y_values(tmp_path) -> None:
    figure = _project(tmp_path, [("Image Plot", {"extent": "-3, 3, 0, 1", "colorbar": False})],
                      {"a": [1.0, 2.0], "b": [3.0, 4.0]}, roles={})
    assert tuple(figure.axes[0].images[0].get_extent()) == (-3.0, 3.0, 0.0, 1.0)


def test_what_is_drawn_over_an_axis_keeps_its_ticks(tmp_path) -> None:
    figure = _project(tmp_path, [("Scatter Plot", {}), ("Event Plot", {"overlay": True})], POINTS)
    assert "s1" not in [text.get_text() for text in figure.axes[0].get_yticklabels()]


def test_one_colour_bar_for_the_figure_puts_every_image_on_one_scale(tmp_path) -> None:
    figure = _project(tmp_path, [("Image Plot", {}), ("Image Plot", {})], {"a": [1.0, 2.0], "b": [3.0, 8.0]},
                      roles={}, figure_options={"shared_colorbar": True}, cols=2)
    charts = [ax for ax in figure.axes if ax.images]
    assert len(charts) == 2 and len(figure.axes) == 3  # two charts and one bar
    assert {ax.images[0].get_clim() for ax in charts} == {(1.0, 8.0)}


def test_a_colour_scale_in_levels_has_one_colour_a_band(tmp_path) -> None:
    figure = _project(tmp_path, [("Image Plot", {"color_levels": 4, "colorbar": False})],
                      {"a": [0.0, 3.0], "b": [7.0, 8.0]}, roles={})
    assert list(figure.axes[0].images[0].norm.boundaries) == [0.0, 2.0, 4.0, 6.0, 8.0]


def test_one_series_draws_a_line_for_each_value_of_its_group(tmp_path) -> None:
    table = {"x": [0.0, 1.0, 0.0, 1.0], "y": [0.0, 1.0, 2.0, 3.0], "group": ["a", "a", "b", "b"]}
    for kind in ("Scatter Plot", "Time Series"):
        figure = _project(tmp_path / kind, [(kind, {"legend_show": "show", "show_rolling": False})], table) \
            if (tmp_path / kind).mkdir() is None else None
        ax = figure.axes[0]
        assert [text.get_text() for text in ax.get_legend().get_texts()] == ["a", "b"], kind


def test_stems_start_at_their_base(tmp_path) -> None:
    figure = _project(tmp_path, [("Stem Plot", {})], {"x": [1.0, 2.0], "y": [3.0, 4.0], "base": [1.0, -1.0]})
    segments = figure.axes[0].collections[0].get_segments()
    assert [segment[:, 1].tolist() for segment in segments] == [[1.0, 3.0], [-1.0, 4.0]]


def test_a_series_is_a_closed_and_filled_shape(tmp_path) -> None:
    repo_figure = _project(tmp_path, [("Scatter Plot", {})], {"x": [0.0, 1.0, 1.0], "y": [0.0, 0.0, 1.0]},
                           style={"fill_shape": True})
    assert len(repo_figure.axes[0].patches) == 1


def test_a_hole_is_cut_out_of_the_path_above_it() -> None:
    figure = Figure()
    canvas = FigureCanvasAgg(figure)
    ax = figure.add_axes((0, 0, 1, 1))
    square = {"points": "1,1; 9,1; 9,9; 1,9", "closed": "yes", "kwargs": {"facecolor": "black"}}
    for hole in ("3,3; 7,3; 7,7; 3,7", "3,7; 7,7; 7,3; 3,3"):  # either way round
        ax.clear()
        ax.set_axis_off()
        ax.set_xlim(0, 10)
        ax.set_ylim(0, 10)
        ScatterAxisRenderer().apply_paths(ax, {"paths": [square, {"points": hole, "closed": "hole"}]})
        canvas.draw()
        pixels = np.asarray(canvas.buffer_rgba())
        height, width = pixels.shape[:2]
        assert len(ax.patches) == 1 and pixels[height // 2, width // 2, 0] == 255, hole
        assert pixels[height // 2, width // 5, 0] == 0, hole


def test_3d_bars_count_the_rows_without_a_z_column(tmp_path) -> None:
    figure = _project(tmp_path, [("3D Bar Chart", {"bins": 2, "projection": "3d"})],
                      {"x": [0.0, 0.1, 1.0], "y": [0.0, 0.1, 1.0]})
    ax = figure.axes[0]
    assert ax.name == "3d" and ax.get_zlim()[1] >= 2.0 and len(ax.collections) == 1
