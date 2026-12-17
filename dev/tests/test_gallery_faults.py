"""The faults the matplotlib gallery project showed (dev/plans/matplotlib_gallery_missing_plan.txt, step 0)."""

import numpy as np
import pandas as pd
import pytest
from matplotlib import rc_context
from matplotlib.cm import ScalarMappable
from matplotlib.figure import Figure

from app.charts.area import FillBetweenAxisRenderer
from app.charts.bar import BarAxisRenderer, HorizontalBarAxisRenderer
from app.charts.box import BoxSummaryAxisRenderer
from app.charts.contour import ContourAxisRenderer
from app.charts.heatmap import HeatmapAxisRenderer
from app.charts.histogram import HistogramAxisRenderer
from app.charts.image_plot import ImagePlotAxisRenderer
from app.charts.joint import JointAxisRenderer
from app.charts.scatter import ScatterAxisRenderer
from app.charts.time_series import TimeSeriesAxisRenderer
from app.charts.shapes import ShapesAxisRenderer
from app.charts.pie import PieAxisRenderer
from app.charts.bar import BarAxisRenderer
from matplotlib.image import BboxImage
from app.charts.contour import ContourScatteredAxisRenderer
from app.charts.surface import Scatter3DAxisRenderer, SurfaceAxisRenderer, TriSurfaceAxisRenderer
from matplotlib.patches import Rectangle, Wedge
from app.data.chart_draft import default_axis_options
from matplotlib.backends.backend_agg import FigureCanvasAgg
from app.plugin_api.charts import scale_formula, watermark
from app.plugin_api.charts.base import SeriesData
from app.plugin_api.charts.path_effects import to_matplotlib
from app.plugin_api.charts.render_figure import _apply_axis_legend, _apply_scales, _drop_ticks_without_axis


def _series(columns: dict, name: str = "data") -> SeriesData:
    return SeriesData(name=name, df=pd.DataFrame(columns), style={})


def test_ticked_line_with_a_gap_draws() -> None:
    figure = Figure()
    y = [np.nan, 1.0, 2.0, np.nan, 3.0, np.nan, 1.0, 2.0]
    figure.add_subplot().plot(range(len(y)), y, path_effects=to_matplotlib("ticked(45, 1.4, 10)"))
    figure.canvas.draw()


def test_only_new_time_series_start_without_the_moving_average() -> None:
    assert default_axis_options("Time Series") == {"show_rolling": False}


def test_stacked_bars_start_where_the_ones_below_end() -> None:
    series = [_series({"X": ["a", "b"], "Y": [1, -2]}, "one"), _series({"X": ["a", "b"], "Y": [3, -4]}, "two"),
              _series({"X": ["a", "b"], "Y": [-5, 6]}, "three")]
    ax = Figure().add_subplot()
    BarAxisRenderer().render_axis(ax, series, {"stacked": True})
    # positive and negative values pile apart
    assert [p.get_y() for p in ax.patches] == [0, 0, 1, -2, 0, 0]
    assert len({p.get_x() for p in ax.patches}) == 2
    ax = Figure().add_subplot()
    HorizontalBarAxisRenderer().render_axis(ax, series[:2], {"stacked": True})
    assert [p.get_x() for p in ax.patches] == [0, 0, 1, -2]


def test_polar_bars_take_angles_or_spread_categories() -> None:
    angles = [0.0, np.pi / 2, np.pi, 3 * np.pi / 2]
    ax = Figure().add_subplot(projection="polar")
    BarAxisRenderer().render_axis(ax, [_series({"X": angles, "Y": [1, 2, 3, 4]})], {})
    assert np.allclose([p.get_x() + p.get_width() / 2 for p in ax.patches], angles)
    ax = Figure().add_subplot(projection="polar")
    BarAxisRenderer().render_axis(ax, [_series({"X": [1, 2, 3, 4], "Y": [1, 2, 3, 4]})], {})
    assert np.allclose([p.get_x() + p.get_width() / 2 for p in ax.patches], angles)
    assert [t.get_text() for t in ax.get_xticklabels()] == ["1", "2", "3", "4"]


def test_image_plot_writes_some_of_many_column_names() -> None:
    ax = Figure().add_subplot()
    ImagePlotAxisRenderer().render_axis(ax, [_series({f"c{i:02d}": [0.0, 1.0] for i in range(60)})],
                                        {"colorbar": False})
    assert [t.get_text() for t in ax.get_xticklabels()][:2] == ["c00", "c03"]
    assert len(ax.get_xticklabels()) == 20


def test_bar_values_are_written_on_the_bars() -> None:
    def written(options: dict) -> list[str]:
        ax = Figure().add_subplot()
        BarAxisRenderer().render_axis(ax, [_series({"X": ["a", "b", "c"], "Y": [1.0, 2.5, np.nan]})], options)
        return [text.get_text() for text in ax.texts]

    assert written({}) == []
    assert written({"value_labels": "end"}) == ["1", "2.5", ""]
    assert written({"value_labels": "center", "value_format": "{:.2f}"}) == ["1.00", "2.50", ""]
    assert written({"value_labels": "end", "value_format": "%z"}) == ["1", "2.5", ""]


def test_fill_between_fills_where_the_test_holds() -> None:
    def drawn(options: dict, **columns) -> "Figure":
        ax = Figure().add_subplot()
        data = {"x": [0.0, 1.0, 2.0, 3.0], "y": [1.0, 1.0, -1.0, -1.0], **columns}
        FillBetweenAxisRenderer().render_axis(ax, [_series(data)], {"edge_line": False, **options})
        return ax

    def extent(patch) -> tuple[float, float]:  # of the drawn outline: the data limits leave the crossings out
        xs = np.concatenate([path.vertices[:, 0] for path in patch.get_paths()])
        return round(float(xs.min()), 2), round(float(xs.max()), 2)

    assert [extent(p) for p in drawn({}).collections] == [(0, 3)]
    # "above" stops where the curve crosses the baseline, between two samples
    assert [extent(p) for p in drawn({"fill_where": "above"}).collections] == [(0, 1.5)]
    assert [extent(p) for p in drawn({"fill_where": "both"}).collections] == [(0, 1.5), (1.5, 3)]
    assert [extent(p) for p in drawn({}, condition=[0, 0, 1, 1]).collections] == [(2, 3)]
    assert len(drawn({"fill_where": "spans"}).collections) == 2
    vertices = drawn({"direction": "horizontal"}).collections[0].get_paths()[0].vertices
    assert (vertices[:, 0].min(), vertices[:, 0].max(), vertices[:, 1].min(), vertices[:, 1].max()) == (-1, 1, 0, 3)


def test_joint_margins_without_a_frame_have_no_ticks() -> None:
    def margins(options: dict) -> list:
        with rc_context({"xtick.top": True, "ytick.right": True, "xtick.minor.visible": True,
                         "ytick.minor.visible": True}):
            figure = Figure()
            ax = figure.add_subplot()
            values = np.linspace(0.0, 1.0, 20)
            JointAxisRenderer().render_axis(ax, [_series({"x": values, "y": values ** 2})], options)
            _drop_ticks_without_axis(figure)
            figure.canvas.draw()
            return ax.child_axes

    def marked(ax) -> set[str]:
        found = set()
        for axis, sides in ((ax.xaxis, ("bottom", "top")), (ax.yaxis, ("left", "right"))):
            for tick in (*axis.get_major_ticks(), *axis.get_minor_ticks()):
                found |= {side for side, line in zip(sides, (tick.tick1line, tick.tick2line)) if line.get_visible()}
        return found

    assert [marked(m) for m in margins({})] == [set(), set()]
    top, right = margins({"margin_ticks": True})
    assert marked(top) == {"left"} and top.spines["left"].get_visible()
    assert marked(right) == {"bottom"} and right.spines["bottom"].get_visible()


def test_no_axis_line_means_no_tick_marks() -> None:
    with rc_context({"xtick.top": True, "ytick.right": True, "xtick.minor.visible": True,
                     "ytick.minor.visible": True}):
        figure = Figure()
        ax = figure.add_subplot()
        inset = ax.inset_axes((0.0, 1.05, 1.0, 0.2))
        for side in ("top", "right", "left"):
            ax.spines[side].set_visible(False)
        for spine in inset.spines.values():
            spine.set_visible(False)
        colorbar = figure.colorbar(ScalarMappable(), ax=ax)
        _drop_ticks_without_axis(figure)
        figure.canvas.draw()

    def marked(one) -> set[str]:
        found = set()
        for axis, sides in ((one.xaxis, ("bottom", "top")), (one.yaxis, ("left", "right"))):
            for tick in (*axis.get_major_ticks(), *axis.get_minor_ticks()):
                found |= {side for side, line in zip(sides, (tick.tick1line, tick.tick2line)) if line.get_visible()}
        return found

    assert marked(ax) == {"bottom"}
    assert marked(inset) == set()
    assert "right" in marked(colorbar.ax)


@pytest.mark.parametrize("renderer", [ScatterAxisRenderer, TimeSeriesAxisRenderer])
def test_error_bars_limits_boxes_and_the_series_own_options(renderer) -> None:
    columns = {"x": [1.0, 2.0, 3.0], "y": [1.0, 2.0, 3.0], "xerr": [0.1] * 3, "yerr": [0.5] * 3}

    def drawn(style: dict, **extra):
        ax = Figure().add_subplot()
        sd = SeriesData(name="data", df=pd.DataFrame({**columns, **extra}), style=style)
        renderer().render_axis(ax, [sd], {"show_rolling": False})
        return ax

    def error_artists(ax):
        return ax.containers[0].lines

    assert error_artists(drawn({}))[1] == ()  # no caps, no arrows
    assert len(error_artists(drawn({"capsize": 4}))[1]) == 4  # the series' own capsize
    assert len(error_artists(drawn({"uplims": True}))[1]) >= 1  # the arrows
    assert len(error_artists(drawn({}, uplims=[0, 1, 0]))[1]) >= 1
    boxes = [c for c in drawn({"errorbox": True}).collections if type(c).__name__ == "PatchCollection"]
    assert len(boxes) == 1 and len(boxes[0].get_paths()) == 3


def test_histograms_mirrored_and_side_by_side() -> None:
    series = [_series({"value": [1.0, 1.0, 2.0]}, "one"), _series({"value": [2.0, 2.0, 2.0]}, "two")]

    def steps(arrangement: str, **options):
        ax = Figure().add_subplot()
        HistogramAxisRenderer().render_axis(ax, series, {"arrangement": arrangement, "bins": 2, **options})
        return ax, [patch.get_data() for patch in ax.patches]

    _ax, up_down = steps("mirrored")
    assert [list(data.values) for data in up_down] == [[2, 1], [0, -3]]
    _ax, dense = steps("mirrored", density=True)
    assert dense[1].values[1] < 0  # a density keeps the side it hangs on
    ax, apart = steps("side by side")
    assert [t.get_text() for t in ax.get_xticklabels()] == ["one", "two"]
    assert np.allclose(apart[0].values - apart[0].baseline, [2, 1])


def test_boxes_from_statistics() -> None:
    ax = Figure().add_subplot()
    BoxSummaryAxisRenderer().render_axis(ax, [_series({"group": ["a", "b"], "q1": [1.0, 2.0],
                                                       "median": [2.0, 3.0], "q3": [3.0, 5.0]})], {})
    assert len(ax.patches) == 2 and [t.get_text() for t in ax.get_xticklabels()] == ["a", "b"]
    assert ax.get_ylim()[0] < 1 and ax.get_ylim()[1] > 5


@pytest.mark.parametrize("scale, kind", [("log", "LogNorm"), ("symlog", "SymLogNorm"), ("power", "PowerNorm"),
                                         ("two-slope", "TwoSlopeNorm")])
def test_colour_scales_on_images_heatmaps_and_contours(scale: str, kind: str) -> None:
    x, y = np.meshgrid([0.0, 1.0, 2.0], [0.0, 1.0, 2.0])
    grid = {"x": x.ravel(), "y": y.ravel(), "z": np.linspace(-5.0, 100.0, 9)}
    for renderer, columns in ((ImagePlotAxisRenderer, {"a": [-5.0, 1.0], "b": [10.0, 100.0]}),
                              (HeatmapAxisRenderer, grid), (ContourAxisRenderer, grid)):
        figure = Figure()
        ax = figure.add_subplot()
        renderer().render_axis(ax, [_series(columns)], {"color_scale": scale, "colorbar": False})
        figure.canvas.draw()
        drawn = ax.images[0] if ax.images else ax.collections[0]
        assert type(drawn.norm).__name__ == kind, renderer.__name__


def test_contour_bands_take_hatches() -> None:
    x, y = np.meshgrid([0.0, 1.0, 2.0], [0.0, 1.0, 2.0])
    ax = Figure().add_subplot()
    ContourAxisRenderer().render_axis(ax, [_series({"x": x.ravel(), "y": y.ravel(), "z": (x + y).ravel()})],
                                      {"hatches": "/ x", "line_overlay": False})
    assert ax.collections[0].hatches == ["/", "x"]


def test_axis_scales_asinh_and_a_formula_of_ones_own() -> None:
    def scaled(options: dict) -> str:
        ax = Figure().add_subplot()
        ax.plot([1.0, 4.0, 9.0], [1.0, 4.0, 9.0])
        _apply_scales(ax, options)
        ax.figure.canvas.draw()
        return ax.get_yscale()

    assert scaled({"y_scale": "asinh", "y_linthresh": 2.0}) == "asinh"
    assert scaled({"y_scale": "function", "y_scale_formula": "sqrt(x); x^2"}) == "function"
    assert scaled({"y_scale": "function", "y_scale_formula": "sqrt(x)"}) == "linear"
    forward, inverse = scale_formula.parse("log(x) / log(2); 2^x")
    assert np.allclose(inverse(forward([1.0, 8.0])), [1.0, 8.0])
    # A project file cannot run code.
    for text in ("__import__('os').system('ls'); x", "x.real; x", "open('f'); x", "(lambda: 1)(); x", "y; x"):
        assert scale_formula.parse(text) is None, text


@pytest.mark.parametrize("shape", ["ellipse", "circle", "box", "wedge"])
def test_shapes_one_per_row(shape: str) -> None:
    figure = Figure()
    ax = figure.add_subplot()
    data = {"x": [0.0, 5.0, np.nan], "y": [0.0, 2.0, 1.0], "width": [2.0, 2.0, 1.0], "color": [1, 2, 3]}
    ShapesAxisRenderer().render_axis(ax, [_series(data)], {"shape": shape, "equal_aspect": False, "arrow": True})
    figure.canvas.draw()
    assert len(ax.collections[0].get_paths()) == 2  # the row without a place is left out
    low, high = ax.get_xlim()
    assert low <= 0 and high >= 5


def test_annotations_angle_slope_words_and_legend_entries() -> None:
    figure = Figure()
    ax = figure.add_subplot()
    ax.plot([0.0, 10.0], [0.0, 10.0], label="line")
    ax.legend()
    renderer = ShapesAxisRenderer()
    angle = renderer.apply_annotation(ax, {"type": "angle", "x": 0, "y": 0, "kwargs": {"start": 0, "end": 45}}, index=0)
    assert angle.get_text() == "45\u00b0" and len(ax.patches) == 1
    along = renderer.apply_annotation(ax, {"x": 5, "y": 5, "text": "a", "kwargs": {"slope": 1.0}})
    assert along.get_rotation_mode() == "anchor"
    first = renderer.apply_annotation(ax, {"x": 1, "y": 8, "text": "one two", "kwargs": {"colors": "red, blue"}})
    assert first.get_text() == "one" and ax.texts[-1].get_color() == "blue"
    _apply_axis_legend(ax, {"legend_extra": "Cold, blue, -; Hot, red; bad, nocolour; Dot, green, o"})
    assert [text.get_text() for text in ax.get_legend().get_texts()] == ["line", "Cold", "Hot", "Dot"]
    figure.canvas.draw()


def test_figure_watermark_text_and_picture(tmp_path) -> None:
    from PIL import Image

    Image.new("RGB", (40, 20), "red").save(tmp_path / "logo.png")
    figure = Figure(figsize=(4.0, 4.0), dpi=100)
    watermark.apply_watermark(figure, {"watermark_text": "DRAFT", "watermark_image": watermark.encode_picture(tmp_path / "logo.png"),
                                       "watermark_place": "lower right", "watermark_scale": 50, "watermark_alpha": 1.0})
    assert [text.get_text() for text in figure.texts] == ["DRAFT"]
    figure.canvas.draw()
    FigureCanvasAgg(figure).draw()
    pixels = np.asarray(figure.canvas.buffer_rgba())
    assert tuple(pixels[300, 200][:3]) == (255, 0, 0)  # twice as wide as tall, in the lower right
    broken = Figure()
    watermark.apply_watermark(broken, {"watermark_image": "not a picture"})
    watermark.apply_watermark(broken, {})
    assert not broken.artists and not broken.texts


@pytest.mark.parametrize("spy, precision, filled", [("dots", 0.0, 3), ("dots", 0.1, 2), ("squares", 0.1, 2)])
def test_image_plot_spy(spy: str, precision: float, filled: int) -> None:
    ax = Figure().add_subplot()
    data = {"a": [1.0, 0.0, np.nan], "b": [0.0, -2.0, 0.05]}
    ImagePlotAxisRenderer().render_axis(ax, [_series(data)], {"spy": spy, "spy_precision": precision})
    drawn = len(ax.lines[0].get_xdata()) if spy == "dots" else int(ax.images[0].get_array().sum())
    assert drawn == filled and len(ax.figure.axes) == 1  # no colorbar


@pytest.mark.parametrize("bar_of, wedges, bars", [("", 5, 0), ("a", 2, 2), ("zz", 5, 0)])
def test_pie_of_two_levels(bar_of: str, wedges: int, bars: int) -> None:
    figure = Figure()
    ax = figure.add_subplot()
    data = {"group": ["a", "a", "b", "b"], "label": ["p", "q", "r", "s"], "value": [1.0, 2.0, 3.0, 0.0]}
    PieAxisRenderer().render_axis(ax, [_series(data)], {"bar_of": bar_of})
    figure.canvas.draw()
    assert len([p for p in ax.patches if isinstance(p, Wedge)]) == wedges and len([p for p in ax.patches if isinstance(p, Rectangle)]) == bars


def test_pie_reads_the_options_of_its_series() -> None:
    series = _series({"value": [1.0, 3.0]})
    series.style.update({"autopct": "%d pct", "startangle": 0})
    ax = Figure().add_subplot()
    PieAxisRenderer().render_axis(ax, [series], {})
    assert "25 pct" in [text.get_text() for text in ax.texts] and ax.patches[0].theta1 == 0


@pytest.mark.parametrize("renderer, options", [
    (SurfaceAxisRenderer, {"draw": "wireframe", "cstride": 0}), (SurfaceAxisRenderer, {"draw": "contour", "extend3d": True}),
    (SurfaceAxisRenderer, {"draw": "filled contour", "walls": "contour"}), (TriSurfaceAxisRenderer, {"draw": "contour"}),
    (TriSurfaceAxisRenderer, {"walls": "filled contour"}), (Scatter3DAxisRenderer, {"stem": "z"}),
])
def test_3d_contours_wireframe_stems_and_errors(renderer, options: dict) -> None:
    figure = Figure()
    ax = figure.add_subplot(projection="3d")
    x, y = [a.ravel() for a in np.meshgrid(np.arange(4.0), np.arange(4.0))]
    data = {"x": x, "y": y, "z": x * y, "zerr": np.ones_like(x)}
    renderer().render_axis(ax, [_series(data)], options)
    figure.canvas.draw()
    assert ax.collections
    if renderer is Scatter3DAxisRenderer:
        assert ax.get_zlim()[1] >= 10  # the error bars are inside the box


@pytest.mark.parametrize("options", [{}, {"refine": 2}, {"refine": 2, "interpolation": "linear", "flat_ratio": 0.02},
                                     {"gradient": True, "show_points": True}])
def test_triangular_contours_refined(options: dict) -> None:
    figure = Figure()
    ax = figure.add_subplot()
    x, y = np.random.default_rng(0).random((2, 40))
    ContourScatteredAxisRenderer().render_axis(ax, [_series({"x": x, "y": y, "z": x * y})], {**options, "colorbar": False})
    figure.canvas.draw()
    assert ax.collections
    if options.get("show_points"):
        assert len(ax.lines[0].get_xdata()) == 40  # the measured points, not the interpolated ones


@pytest.mark.parametrize("options", [{"rotate": 90.0}, {"shear": 20.0, "annotate": True}, {"clip": "circle"},
                                     {"clip": "rounded", "rotate": 45.0}])
def test_image_plot_turned_and_clipped(options: dict) -> None:
    figure = Figure()
    ax = figure.add_subplot()
    ImagePlotAxisRenderer().render_axis(ax, [_series({"a": [1.0, 2.0], "b": [3.0, 4.0], "c": [5.0, 6.0]})], options)
    figure.canvas.draw()
    assert (ax.images[0].get_clip_path() is not None) == ("clip" in options)
    if options.get("rotate") == 90.0:  # three columns by two rows, turned on its side
        assert np.ptp(ax.get_ylim()) == pytest.approx(3.0) and np.ptp(ax.get_xlim()) == pytest.approx(2.0)


def test_hat_graph_and_gradient_bars() -> None:
    figure = Figure()
    ax = figure.add_subplot()
    before = _series({"X": ["a", "b"], "Y": [2.0, 5.0]})
    after = _series({"X": ["a", "b"], "Y": [3.0, 4.0]})
    BarAxisRenderer().render_axis(ax, [before, after], {"hat": True, "gradient": True})
    figure.canvas.draw()
    brim, hats = ax.containers
    assert [bar.get_height() for bar in brim] == [0.0, 0.0]
    assert [(bar.get_y(), bar.get_height()) for bar in hats] == [(2.0, 1.0), (5.0, -1.0)]
    assert len([artist for artist in ax.artists if isinstance(artist, BboxImage)]) == 2
    assert ax.get_ylim()[0] == 0


@pytest.mark.parametrize("options", [{"checker": "gold, blue"}, {"hillshade": True}, {"checker": "nonsense"},
                                     {"proj_type": "ortho", "annotations": [{"x": 1, "y": 1, "type": "arrow", "text": "t",
                                                                              "kwargs": {"z": 2}}]}])
def test_3d_faces_projection_and_text(options: dict) -> None:
    figure = Figure()
    ax = figure.add_subplot(projection="3d")
    x, y = [a.ravel() for a in np.meshgrid(np.arange(4.0), np.arange(4.0))]
    SurfaceAxisRenderer().render_axis(ax, [_series({"x": x, "y": y, "z": x * y})], options)
    figure.canvas.draw()
    assert ax.collections
    if "annotations" in options:
        assert ax.texts[-1].get_position_3d()[2] == 2 and ax.get_proj() is not None
