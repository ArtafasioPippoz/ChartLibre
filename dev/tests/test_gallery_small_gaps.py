"""The small gaps of the matplotlib gallery: dev/plans/gallery_small_gaps_plan.txt."""
from __future__ import annotations

import numpy as np
import pandas as pd
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.colors import to_hex
from matplotlib.figure import Figure

from app.charts.bar import BarAxisRenderer
from app.charts.box import BoxAxisRenderer
from app.analysis import spectral
from app.charts.image_plot import ImagePlotAxisRenderer
from app.charts.pie import PieAxisRenderer
from app.charts.scatter import ScatterAxisRenderer
from app.charts.vector_fields.vector_field import QuiverAxisRenderer
from app.data.sqlite_repo import SqliteRepo
from app.plugin_api.charts.base import SeriesData
from app.plugin_api.charts.picture_markers import pictures_from
from app.plugin_api.charts.render_figure import render_figure_from_descriptor
from app.widgets.chart_properties.series_style_editors import LineStyleEditor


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


def test_a_sloped_line_goes_through_its_point() -> None:
    ax = _figure().add_subplot()
    ScatterAxisRenderer().apply_reference_line(ax, {"orientation": "sloped", "x": 2.0, "value": 1.0, "slope": 3.0,
                                                    "kwargs": {"color": "red"}})
    line = ax.lines[0]
    assert line.get_slope() == 3.0 and tuple(line.get_xy1()) == (2.0, 1.0)


def test_a_series_line_is_drawn_in_steps() -> None:
    ax = _figure().add_subplot()
    ScatterAxisRenderer().render_axis(ax, [_series({"x": [1, 2, 3], "y": [1, 3, 2]}, linestyle="-",
                                                   drawstyle="steps-mid")], {})
    assert ax.lines[0].get_drawstyle() == "steps-mid"


def test_the_parts_of_a_box_take_their_own_lines() -> None:
    ax = _figure().add_subplot()
    BoxAxisRenderer().render_axis(ax, [_series({"value": [1, 2, 3, 4, 9]})],
                                  {"median_line": "red, 3", "whisker_line": "--, #0000ff", "box_line": "green"})
    colours = [to_hex(line.get_color()) for line in ax.lines]
    assert "#ff0000" in colours and colours.count("#0000ff") == 2
    assert [line.get_linestyle() for line in ax.lines].count("--") == 2
    assert to_hex(ax.patches[0].get_edgecolor()) == "#008000"


def test_the_hatch_has_a_colour_of_its_own() -> None:
    ax = _figure().add_subplot()
    BarAxisRenderer().render_axis(ax, [_series({"X": ["a"], "Y": [1]}, hatch="//", hatchcolor="red",
                                               edgecolor="black")], {})
    assert to_hex(ax.patches[0].get_hatchcolor()) == "#ff0000"


def test_values_off_the_scale_and_missing_ones_have_their_colours() -> None:
    ax = _figure().add_subplot()
    ImagePlotAxisRenderer().render_axis(ax, [_series({"a": [-5.0, 0.0], "b": [5.0, np.nan]}, vmin=0.0, vmax=1.0)],
                                        {"under_color": "green", "over_color": "red", "bad_color": "blue"})
    cmap = ax.images[0].get_cmap()
    assert [to_hex(c) for c in (cmap.get_under(), cmap.get_over(), cmap.get_bad())] == ["#008000", "#ff0000", "#0000ff"]
    assert ax.images[0].colorbar.extend == "both"


def test_a_quiver_has_a_key_arrow() -> None:
    ax = _figure().add_subplot()
    QuiverAxisRenderer().render_axis(ax, [_series({"x": [0, 1], "y": [0, 1], "u": [1, 0], "v": [0, 1]})],
                                     {"key_length": 1.0, "key_label": "1 m/s"})
    keys = [artist for artist in ax.get_children() if type(artist).__name__ == "QuiverKey"]
    assert [key.label for key in keys] == ["1 m/s"]


def test_pie_labels_stand_beside_the_pie_on_lines() -> None:
    ax = _figure().add_subplot()
    PieAxisRenderer().render_axis(ax, [_series({"value": [50, 45, 3, 2], "label": list("abcd")})],
                                  {"leader_lines": True})
    notes = [t for t in ax.texts if getattr(t, "arrow_patch", None) is not None]
    assert sorted(t.get_text() for t in notes) == list("abcd")
    assert all(abs(t.get_position()[0]) > 1.2 for t in notes)
    right = [t.get_position()[1] for t in notes if t.get_position()[0] > 0]
    assert all(a - b >= 0.15 for a, b in zip(sorted(right, reverse=True), sorted(right, reverse=True)[1:]))


def test_an_annotation_can_be_a_picture_of_the_project(tmp_path) -> None:
    svg = b'<svg xmlns="http://www.w3.org/2000/svg" width="8" height="8"><rect width="8" height="8"/></svg>'
    repo = SqliteRepo(db_path=tmp_path / "p.dhub")
    try:
        repo.add_image("square", svg)
        ax = _figure().add_subplot()
        with pictures_from(repo.get_image):
            artist = ScatterAxisRenderer().apply_annotation(
                ax, {"x": 1, "y": 2, "type": "arrow", "text": "{image:square}"}, index=0)
        assert artist in ax.get_children() and tuple(artist.xy) == (1.0, 2.0) and artist.arrow_patch is not None
    finally:
        repo.close()


def test_arrows_are_as_wide_as_their_value() -> None:
    ax = _figure().add_subplot()
    QuiverAxisRenderer().render_axis(ax, [_series({"x": [0, 0], "y": [0, 1], "u": [1, 1], "v": [0, 0],
                                                   "width": [0.1, 0.3]})], {})
    heights = [np.ptp(patch.get_xy()[:, 1]) for patch in ax.patches]
    assert len(heights) == 2 and heights[1] > 2 * heights[0]


def test_a_spectrum_can_be_padded_with_zeros() -> None:
    y = np.sin(np.arange(256) / 3.0)
    plain = spectral.estimate(spectral.METHOD_PSD, y, spectral.SpectralParams(nperseg=64))
    padded = spectral.estimate(spectral.METHOD_PSD, y, spectral.SpectralParams(nperseg=64, nfft=256))
    assert plain.x.size == 33 and padded.x.size == 129


def test_the_line_editor_keeps_the_steps(qapp) -> None:
    editor = LineStyleEditor()
    editor.load({"linestyle": "-", "drawstyle": "steps-mid"})
    assert editor.values()["drawstyle"] == "steps-mid"
