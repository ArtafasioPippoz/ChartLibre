"""A project with matplotlib's gallery examples, each as close as ChartLibre makes it today.

    python dev/tools/make_gallery_project.py                 # projects/Matplotlib examples.dhub, all in one (the demos: one per section)
    python dev/tools/make_gallery_project.py --pictures DIR  # also each figure as a .png, to look at

One figure per example of dev/plans/matplotlib_gallery_coverage.csv that is "covered" or "partly", named by
its section and the example's file name, over a small table like the example's data. What a figure cannot
show is in the CSV's last column. The data is made here: nothing is copied from the gallery.
"""
from __future__ import annotations

import argparse
import csv
import io
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pandas as pd

PROJECT = ROOT / "projects" / "Matplotlib examples.dhub"
COVERAGE = ROOT / "dev" / "plans" / "matplotlib_gallery_coverage.csv"
rng = np.random.default_rng(1)

#: example -> (its axes, rows, columns); an axis is (chart type, series, options), a series (name, data, style).
EXAMPLES: dict[str, tuple[list, int, int]] = {}
#: Pictures a figure's project holds, by example: {name: bytes}.
PICTURES: dict[str, dict[str, bytes]] = {}
#: example -> options of its figure (not of an axis).
FIGURES: dict[str, dict] = {}


def s(data: dict, name: str = "data", **style) -> tuple:
    """A series: *data*'s keys are the chart's roles (or, for a chart without roles, the columns)."""
    return name, data, style


def axis(kind: str, *series, **options) -> tuple:
    return kind, list(series), options


def ex(example: str, *axes, rows: int = 1, cols: int = 0) -> None:
    EXAMPLES[example] = (list(axes), rows, cols or (len(axes) + rows - 1) // rows)


def one(example: str, kind: str, *series, **options) -> None:
    ex(example, axis(kind, *series, **options))


def xy(x, y, **more) -> dict:
    return {"x": x, "y": y, **more}


def line(x, y, name: str = "data", **style) -> tuple:
    return s(xy(x, y), name, **style)


def bars(labels, values, name: str = "data", **style) -> tuple:
    return s({"X": labels, "Y": values}, name, **style)


def grid(n: int = 40, lo: float = -3.0, hi: float = 3.0):
    g = np.linspace(lo, hi, n)
    X, Y = np.meshgrid(g, g)
    return X, Y


def peaks(X, Y):
    return (1 - X / 2 + X**5 + Y**3) * np.exp(-X**2 - Y**2)


def xyz(X, Y, Z) -> dict:
    return {"x": X.ravel(), "y": Y.ravel(), "z": Z.ravel()}


def matrix(values) -> dict:
    return {f"c{i:02d}": values[:, i] for i in range(values.shape[1])}


def note(x, y, text, kind="text", **kwargs) -> dict:
    return {"type": kind, "x": x, "y": y, "text": text, "kwargs": kwargs}


t = np.linspace(0, 2, 201)
x10 = np.linspace(0, 10, 101)
fruit = ["apple", "blueberry", "cherry", "orange"]
counts = [40, 100, 30, 55]
months = ["Jan", "Feb", "Mar", "Apr", "May"]

# -- Lines, bars and markers ----------------------------------------------------------------------------------
one("simple_plot", "Time Series", line(t, 1 + np.sin(2 * np.pi * t)), grid=True, x_label="time (s)", y_label="voltage (mV)")
one("linestyles", "Time Series", *[line(x10, np.full(101, i), name, linestyle=ls, color="black") for i, (name, ls) in enumerate(
    [("solid", "-"), ("dotted", ":"), ("dashed", "--"), ("dash-dot", "-."), ("loosely dotted", "(0, (1, 10))"),
     ("densely dashed", "(0, (5, 1))"), ("densely dash-dot-dotted", "(0, (3, 1, 1, 1, 1, 1))")])])
one("line_demo_dash_control", "Time Series", line(x10, np.sin(x10), "custom dashes", linestyle="(0, (5, 2, 1, 2))", linewidth=2),
    line(x10, np.sin(x10) - 1, "round caps", linestyle="(0, (2, 3))", linewidth=4, line_cap="round"))
one("markevery_demo", "Time Series", line(x10, np.sin(x10), marker="o", markevery=8), line(x10, np.cos(x10), "cos", marker="s", markevery=(4, 15)))
one("joinstyle", "Time Series", *[line([i * 3, i * 3 + 1, i * 3 + 2], [0, 1, 0], j, linewidth=16, line_join=j) for i, j in enumerate(["miter", "round", "bevel"])])
one("capstyle", "Time Series", *[line([0, 1], [i, i], c, linewidth=16, line_cap=c) for i, c in enumerate(["butt", "round", "projecting"])])
one("marker_reference", "Scatter Plot", *[s(xy(np.arange(5), np.full(5, i)), m, marker=m, markersize=10) for i, m in enumerate("o v ^ s p * h D".split())])
one("axline", "Time Series", line(x10, 1 / (1 + np.exp(-(x10 - 5)))), lines=[{"orientation": "sloped", "x": 5.0, "value": 0.5, "slope": 0.25, "kwargs": {"color": "red"}},
    {"orientation": "horizontal", "value": 0.5, "kwargs": {"linestyle": "--", "color": "black"}},
    {"orientation": "vertical", "value": 5.0, "kwargs": {"linestyle": ":", "color": "grey"}}])
one("multicolored_line", "Time Series", s(xy(x10, np.sin(x10), color=(x10 // 2).astype(int))))
one("lines_with_ticks_demo", "Time Series", line(x10, np.sin(x10), "a", path_effects="ticked(135, 1.4, 10)"),
    line(x10, np.cos(x10) - 2, "b", path_effects="ticked(60, 1.0, 8)", color="red"))
penguins = ["Adelie", "Chinstrap", "Gentoo"]
one("barchart", "Bar Chart", bars(penguins, [18.4, 18.4, 15.0], "Bill depth"), bars(penguins, [38.8, 48.8, 47.5], "Bill length"),
    bars(penguins, [190, 196, 217], "Flipper length"), y_label="length (mm)", value_labels="end", value_fontsize="7")
one("bar_label_demo", "Bar Chart", s({"X": penguins, "Y": [73, 34, 61], "YError": [4, 3, 5]}), y_label="count", value_labels="end")
one("bar_stacked", "Bar Chart", bars(penguins, [73, 34, 58], "below"), bars(penguins, [73, 34, 61], "above"), stacked=True)
one("bar_colors", "Bar Chart", s({"X": fruit, "Y": counts, "color": ["red", "blue", "crimson", "orange"]}))
one("barh", "Horizontal Bar Chart", s({"X": ["Tom", "Dick", "Harry", "Slim", "Jim"], "Y": [5.2, 9.1, 7.4, 3.3, 6.8], "YError": [0.6, 0.9, 0.5, 0.4, 0.7]}))
survey = np.array([[10, 15, 17, 32, 26], [26, 22, 29, 10, 13], [35, 37, 7, 2, 19], [32, 11, 9, 15, 33]])
one("horizontal_barchart_distribution", "Horizontal Bar Chart", *[bars([f"Question {i}" for i in range(1, 5)], survey[:, k], name,
    color=colour) for k, (name, colour) in enumerate(zip(["strongly disagree", "disagree", "neither", "agree", "strongly agree"],
    ["#d7191c", "#fdae61", "#dddd99", "#a6d96a", "#1a9641"]))], stacked=True, value_labels="center")
one("broken_barh", "Broken Bar", s({"category": ["Jim"] * 2 + ["Susan"] * 3, "start": [110, 150, 10, 40, 100], "duration": [30, 10, 20, 30, 40]}))
one("scatter_demo2", "Scatter Plot", s(xy(rng.normal(0, 1, 60), rng.normal(0, 1, 60), color=rng.random(60), size=rng.uniform(20, 300, 60)), alpha=0.5))
one("multivariate_marker_plot", "Scatter Plot", s(xy(rng.random(25) * 10, rng.random(25) * 10, color=rng.random(25), size=rng.uniform(50, 300, 25),
    rotation=rng.random(25) * 360), marker="^"))
one("scatter_star_poly", "Scatter Plot", *[s(xy(rng.random(10) + i, rng.random(10)), m, marker=m, markersize=11) for i, m in enumerate(["*", "p", "h", "P", "X"])])
one("scatter_with_legend", "Scatter Plot", *[s(xy(rng.random(50), rng.random(50)), c, color=c, alpha=0.5) for c in ["tab:blue", "tab:orange", "tab:green"]])
ym = rng.random(50) * 30
one("scatter_masked", "Scatter Plot", s(xy(np.arange(50), np.where(ym > 15, ym, np.nan)), "above"), s(xy(np.arange(50), np.where(ym <= 15, ym, np.nan)), "below", marker="^"))
one("scatter_hist", "Joint Plot", s(xy(rng.normal(0, 1, 500), rng.normal(0, 1, 500)), alpha=0.6))
one("stairs_demo", "Stairs", s({"x": np.arange(11), "y": [2, 4, 7, 9, 8, 5, 3, 4, 6, 3, np.nan]}))
ex("step_demo", axis("Time Series", *[line(np.arange(1, 8), np.sin(np.arange(1, 8) / 2) + 2 * k, f"steps-{where}",
                                            drawstyle=f"steps-{where}", marker="o", markersize=4)
                                       for k, where in enumerate(("pre", "mid", "post"))], legend_show="show"))
koch = [(0, 0), (1, 0), (1.5, 0.87), (2, 0), (3, 0), (2.5, -0.87), (3, -1.73), (2, -1.73), (1.5, -2.6), (1, -1.73), (0, -1.73), (0.5, -0.87)]
one("fill", "Scatter Plot", s(xy([0, 3], [-2.6, 0.87]), "frame", color="white", markersize=1),
    paths=[{"points": "; ".join(f"{a},{b}" for a, b in koch), "closed": "yes", "kwargs": {"facecolor": "tab:blue", "edgecolor": "black"}}])
def shapes(columns: dict, **style):
    return s(columns, "shapes", **style)


n = 60
one("ellipse_demo", "Shapes", shapes({"x": rng.uniform(0, 10, n), "y": rng.uniform(0, 10, n), "width": rng.uniform(0.3, 1.4, n),
    "height": rng.uniform(0.3, 1.4, n), "angle": rng.uniform(0, 360, n), "color": rng.random(n)}), cmap="turbo")
gx, gy = np.meshgrid(np.arange(10.0), np.arange(8.0))
one("ellipse_collection", "Shapes", shapes({"x": gx.ravel(), "y": gy.ravel(), "width": 0.2 + 0.07 * gx.ravel(),
    "height": 0.2 + 0.07 * gy.ravel(), "angle": 12 * (gx + gy).ravel(), "color": (gx + gy).ravel()}), colorbar=True)
one("ellipse_arrow", "Shapes", shapes({"x": [0.0, 4.0], "y": [0.0, 1.0], "width": [3.0, 2.0], "height": [1.4, 1.0],
    "angle": [30.0, 110.0]}, arrow=True, facecolor="tab:blue", alpha=0.3))
one("fancybox_demo", "Shapes", *[s({"x": [2.5 * i], "y": [0.0], "width": [1.8], "height": [1.2], "label": [name]}, name,
    shape="box", box_style=name, facecolor="lightgrey", alpha=1.0) for i, name in enumerate(
    ["square", "round", "round4", "sawtooth", "roundtooth"])])
m = 9
one("patch_collection", "Shapes", s({"x": rng.random(m), "y": rng.random(m), "width": rng.uniform(0.1, 0.3, m), "color": rng.random(m)},
    "circles", shape="circle", alpha=0.45), s({"x": rng.random(m), "y": rng.random(m), "width": rng.uniform(0.2, 0.4, m),
    "angle": rng.uniform(0, 360, m), "sweep": rng.uniform(40, 270, m), "color": rng.random(m)}, "wedges", shape="wedge", alpha=0.45))
one("quad_bezier", "Scatter Plot", s(xy([-0.1, 1.1], [-0.1, 1.1]), "frame",
    color="white", markersize=1), paths=[{"points": "0,0,0.667,0; 1,1,1,1.667", "closed": "no", "kwargs": {"edgecolor": "tab:blue"}}])
def _stamp() -> str:
    """A made-up logo (a ringed disc), as the figure keeps a picture."""
    from PIL import Image, ImageDraw

    from app.plugin_api.charts.watermark import encode_picture

    picture = Image.new("RGBA", (400, 400), (0, 0, 0, 0))
    draw = ImageDraw.Draw(picture)
    draw.ellipse((10, 10, 390, 390), outline=(31, 119, 180, 255), width=40)
    draw.ellipse((120, 120, 280, 280), fill=(255, 127, 14, 255))
    buffer = io.BytesIO()
    picture.save(buffer, format="PNG")
    buffer.seek(0)
    return encode_picture(buffer)


one("watermark_text", "Time Series", line(x10, np.sin(x10) * x10))
FIGURES["watermark_text"] = {"watermark_text": "DRAFT", "watermark_angle": 30, "watermark_size": 90, "watermark_alpha": 0.3}
one("watermark_image", "Time Series", line(x10, np.cos(x10)))
FIGURES["watermark_image"] = {"watermark_image": _stamp(), "watermark_place": "lower right", "watermark_scale": 25,
                              "watermark_alpha": 0.6}
one("figimage_demo", "Time Series", line(x10, np.sqrt(x10)))
FIGURES["figimage_demo"] = {"watermark_image": _stamp(), "watermark_place": "upper left", "watermark_scale": 45,
                            "watermark_alpha": 0.8}
sparse = rng.random((50, 50))
sparse[sparse < 0.9] = 0.0
sparse[5, :] = 0.5
sparse[:, 30] = 0.05
ex("spy_demos", *[axis("Image Plot", s(matrix(sparse), "matrix"), spy=style, spy_precision=precision, spy_markersize=3, aspect="equal",
                       title=f"{style}, above {precision:g}")
                  for style, precision in (("dots", 0.0), ("dots", 0.1), ("squares", 0.0), ("squares", 0.1))], rows=2)
one("fill_between_alpha", "Fill Between", s(xy(x10, np.sin(x10) + 0.5, y2=np.sin(x10) - 0.5), "band 1", alpha=0.4),
    s(xy(x10, np.cos(x10) + 0.5, y2=np.cos(x10) - 0.5), "band 2", alpha=0.4))
one("fill_between_demo", "Fill Between", s(xy(x10, np.sin(x10), y2=0.8 * np.sin(2 * x10)), alpha=0.5), fill_where="both")
one("span_regions", "Fill Between", s(xy(x10, np.sin(2 * x10)), "sign", alpha=0.3, color="tab:green"), fill_where="spans")
one("fill_betweenx_demo", "Fill Between", s(xy(x10, np.sin(x10), y2=0.5 * np.sin(3 * x10)), alpha=0.5), direction="horizontal",
    fill_where="both")
years = np.arange(2000, 2011)
one("stackplot_demo", "Stack Plot", *[s(xy(years, rng.uniform(1, 4, 11)), name) for name in ["Africa", "Americas", "Asia"]], legend_show=True)
ev = np.concatenate([rng.normal(4, 1, 25), rng.normal(8, 0.5, 15)])
ex("eventcollection_demo", axis("Scatter Plot", s(xy(ev, np.sin(ev) + 2), "signal")),
   axis("Event Plot", s({"x": ev}, "events", linelengths=0.4, color="black"), overlay=True), cols=1)
one("eventplot_demo", "Event Plot", *[s({"x": rng.gamma(4, 1, 30) + k}, f"row {k}", linelengths=0.8) for k in range(5)])
one("timeline", "Timeline", s({"x": pd.date_range("2025-01-15", periods=8, freq="45D").astype(str), "label": [f"v3.{i}.0" for i in range(8)]}))
one("vline_hline_demo", "Stem Plot", s({"x": np.linspace(0, 5, 30), "y": np.exp(-np.linspace(0, 5, 30)) * np.cos(2 * np.pi * np.linspace(0, 5, 30)),
                                    "base": np.exp(-np.linspace(0, 5, 30)) * np.cos(2 * np.pi * np.linspace(0, 5, 30)) - 0.25}),
    lines=[{"orientation": "horizontal", "value": 0.0, "kwargs": {"color": "black"}}])
one("stem_plot", "Stem Plot", s(xy(np.linspace(0.1, 2 * np.pi, 41), np.exp(np.sin(np.linspace(0.1, 2 * np.pi, 41))))))
one("categorical_variables", "Bar Chart", bars(["apples", "oranges", "lemons", "limes"], [10, 15, 5, 20]))
one("masked_demo", "Time Series", line(x10, np.where(np.abs(np.sin(x10)) > 0.9, np.nan, np.sin(x10)), marker="o", markevery=4))
sig = np.sin(4 * np.pi * np.linspace(0, 10, 1000)) + rng.normal(0, 0.3, 1000)
spec = np.abs(np.fft.rfft(sig)) / 500
ex("spectrum_demo", axis("Time Series", line(np.linspace(0, 10, 1000), sig), title="Signal"),
   axis("Time Series", line(np.fft.rfftfreq(1000, 0.01), spec), title="Magnitude spectrum"), rows=2)

# -- Images, contours and fields ------------------------------------------------------------------------------
X, Y = grid(40)
Z = peaks(X, Y)
img = matrix(Z)
one("image_demo", "Image Plot", s(img), cmap="RdYlGn")
masked = np.where(Z > 0.8, np.nan, Z)
one("image_clip_path", "Image Plot", s(img), cmap="viridis", clip="circle", aspect="equal", colorbar=False)
one("affine_image", "Image Plot", s(img), cmap="viridis", rotate=30, shear=15, aspect="equal", interpolation="none")
one("image_masked", "Image Plot", s(matrix(masked), cmap="gray", vmin=-0.5, vmax=1.0),
    under_color="#2ca02c", over_color="#d62728", bad_color="#1f77b4")
ex("multi_image", *[axis("Image Plot", s(matrix(rng.random((10, 20)) * (i + 1)), colorbar=True)) for i in range(4)], rows=2)
ex("interpolation_methods", *[axis("Image Plot", s(matrix(rng.random((4, 4))), interpolation=m), title=m) for m in ["nearest", "bilinear", "bicubic"]])
ex("layer_images", axis("Image Plot", s(matrix(np.indices((8, 8)).sum(axis=0) % 2), cmap="gray"), colorbar=False,
                       extent="-3, 3, -3, 3"),
   axis("Image Plot", s(matrix(np.exp(-((grid(40)[0] ** 2 + grid(40)[1] ** 2) / 4))), cmap="viridis", alpha=0.6),
        overlay=True, extent="-3, 3, -3, 3", colorbar=False), cols=1)
gx, gy = grid(60)
relief = xyz(gx, gy, 10 * peaks(gx, gy))
one("shading_example", "Hillshade", s(relief))
px, py = grid(10)
one("pcolor_demo", "Heatmap", s(xyz(px, py, peaks(px, py)), cmap="RdBu_r", colorbar=True))
one("pcolormesh_levels", "Heatmap", s(xyz(X, Y, Z), cmap="PiYG", colorbar=True), color_levels=8)
ux = np.array([0, 0.3, 0.8, 1.5, 2.6, 4.0, 6.0])
NX, NY = np.meshgrid(ux, ux)
one("image_nonuniform", "Heatmap", s(xyz(NX, NY, np.hypot(NX, NY)), colorbar=True))
one("quadmesh_demo", "Heatmap", s(xyz(X, Y, np.sin(X * 2) * np.cos(Y * 2)), colorbar=True))
rad = np.sqrt(rng.random(120)) + 0.2
ang = rng.random(120) * 2 * np.pi
tx, ty = rad * np.cos(ang), rad * np.sin(ang)
tz = np.cos(3 * tx) * np.sin(3 * ty)
one("triplot_demo", "Triangular Mesh", s(xy(tx, ty), marker="o", markersize=3))
one("tripcolor_demo", "Triangular Color Mesh", s({"x": tx, "y": ty, "z": tz}, colorbar=True))
one("tricontour_demo", "Contour Plot (Scattered)", s({"x": tx, "y": ty, "z": tz}, filled=True, levels=14, colorbar=True, line_overlay=True))
one("irregulardatagrid", "Contour Plot (Scattered)", s({"x": tx, "y": ty, "z": tz}, filled=True, show_points=True, colorbar=True), aspect="equal")
tri_data = {"x": tx, "y": ty, "z": tz}
one("tricontour_smooth_user", "Contour Plot (Scattered)", s(tri_data, filled=True, refine=3, levels=14, colorbar=True, line_overlay=True))
one("tricontour_smooth_delaunay", "Contour Plot (Scattered)", s(tri_data, filled=True, refine=3, flat_ratio=0.02, levels=14,
    show_points=True, line_overlay=True))
one("trigradient_demo", "Contour Plot (Scattered)", s(tri_data, filled=False, refine=3, levels=14, gradient=True))
ex("triinterp_demo", *[axis("Contour Plot (Scattered)", s(tri_data, filled=True, levels=12, show_points=True, **how), title=title)
    for title, how in (("triangles", {}), ("linear", {"refine": 3, "interpolation": "linear"}), ("cubic", {"refine": 3}))])
one("contour_demo", "Contour Plot", s(xyz(X, Y, Z), filled=False, label_lines=True, levels=8))
one("contour_label_demo", "Contour Plot", s(xyz(X, Y, Z), filled=False, label_lines=True, label_format="%.1f", linestyles="dashed"))
one("contourf_demo", "Contour Plot", s(xyz(X, Y, Z), filled=True, line_overlay=True, colorbar=True, extend="both"))
wide = 10 ** (3 * Z)
one("contourf_log", "Contour Plot", s(xyz(X, Y, wide), color_scale="log", colorbar=True, line_overlay=False))
one("contourf_hatching", "Contour Plot", s(xyz(X, Y, Z), cmap="gray", hatches="/ \\ | - + x", line_overlay=False, colorbar=True))
one("power_norm", "Image Plot", s(matrix(rng.gamma(1.0, 1.0, (30, 40))), color_scale="power", color_gamma=0.4, colorbar=True))
bumps = np.exp(-((np.linspace(-3, 3, 10) - 1) ** 2)) - np.exp(-((np.linspace(-3, 3, 10) + 1) ** 2))
one("image_transparency_blend", "Image Plot", s(matrix(np.outer(np.linspace(0.4, 1, 12), bumps)), "picture", cmap="RdBu"),
    s(matrix(np.outer(np.exp(-np.linspace(-2, 2, 12) ** 2), np.ones(10))), "opacity"))
ex("contour_image", axis("Image Plot", s(matrix(Z), cmap="gray"), extent="-3, 3, -3, 3", origin="lower"),
   axis("Contour Plot", s(xyz(X, Y, Z), filled=False, line_color="red", cmap="autumn"), overlay=True), cols=1)
one("contours_in_optimization_demo", "Contour Plot", s(xyz(X, Y, (X - 1) ** 2 + (Y + 0.5) ** 2), filled=False, levels=12, label_lines=True, path_effects="ticked"))
qx, qy = grid(12, 0, 2 * np.pi)
field = {"x": qx.ravel(), "y": qy.ravel(), "u": np.cos(qx).ravel(), "v": np.sin(qy).ravel()}
one("quiver_simple_demo", "Quiver", s(field))
one("quiver_demo", "Quiver", s({**field, "color": np.hypot(field["u"], field["v"])}, pivot="mid"), key_length=1.0, key_label="1 m/s")
bx, by = grid(7, -5, 5)
one("barb_demo", "Wind Barbs", s({"x": bx.ravel(), "y": by.ravel(), "u": (12 * bx).ravel(), "v": (12 * by).ravel()}))
sx, sy = grid(30)
one("plot_streamplot", "Stream Plot", s({"x": sx.ravel(), "y": sy.ravel(), "u": (-1 - sx**2 + sy).ravel(), "v": (1 + sx - sy**2).ravel()}, density=1.4))
spread = rng.normal(0, 1, 400) ** 3 * 5
ex("colormap_normalizations",
   axis("Image Plot", s(matrix(np.abs(spread.reshape(20, 20)) ** 3 + 0.01), color_scale="log", colorbar=True)),
   axis("Heatmap", s(xyz(*np.meshgrid(np.arange(20), np.arange(20)), spread.reshape(20, 20)), color_scale="two-slope", cmap="RdBu_r",
                     colorbar=True)))
one("colormap_normalizations_symlognorm", "Image Plot", s(matrix(np.sinh(2 * np.clip(spread, -3, 3).reshape(20, 20))), color_scale="symlog",
    color_linthresh=1.0, cmap="RdBu_r", colorbar=True))
harvest = np.round(rng.uniform(0, 5, (6, 6)), 1)
hx, hy = np.meshgrid(np.arange(6), np.arange(6))
one("image_annotated_heatmap", "Heatmap", s(xyz(hx, hy, harvest), annotate=True, annotate_format="%.1f", colorbar=True))
one("matshow", "Image Plot", s(matrix(np.diag(np.arange(1.0, 16.0))), aspect="equal", colorbar=True))
tt = np.arange(0, 20, 1 / 200)
chirp = np.sin(2 * np.pi * 10 * tt) + np.where((tt > 10) & (tt < 12), 2 * np.sin(2 * np.pi * 50 * tt), 0) + rng.normal(0, 0.1, tt.size)
one("specgram_demo", "Spectrogram", s({"y": chirp, "x": tt}, sampling_rate=200, NFFT=256, noverlap=128, colorbar=True))
one("barcode_demo", "Image Plot", s(matrix(rng.integers(0, 2, (1, 60)).astype(float)), cmap="binary", interpolation="nearest", aspect="auto"),
    hide_axis=True, colorbar=False)

# -- Statistics -----------------------------------------------------------------------------------------------
ex_x = np.arange(0.1, 4, 0.5)
ex_y = np.exp(-ex_x)
one("errorbar", "Scatter Plot", s(xy(ex_x, ex_y, xerr=np.full(ex_x.size, 0.2), yerr=np.full(ex_x.size, 0.1))))
one("errorbar_features", "Scatter Plot", s(xy(ex_x, ex_y, yerr_low=0.1 + 0.1 * np.sqrt(ex_x), yerr_high=0.2 + 0.2 * np.sqrt(ex_x)), capsize=4))
one("errorbar_subsample", "Time Series", s(xy(x10, np.exp(-x10 / 4), yerr=0.02 + 0.02 * x10), errorevery=8))
up = np.arange(ex_x.size) % 3 == 0
one("errorbar_limits_simple", "Scatter Plot", s(xy(ex_x, ex_y, yerr=np.full(ex_x.size, 0.1), uplims=up.astype(int),
    lolims=(~up & (np.arange(ex_x.size) % 2 == 1)).astype(int))))
one("errorbar_limits", "Scatter Plot", s(xy(ex_x, ex_y, xerr=np.full(ex_x.size, 0.3), yerr=np.full(ex_x.size, 0.1)), "upper",
    uplims=True), s(xy(ex_x, ex_y + 0.6, xerr=np.full(ex_x.size, 0.3), yerr=np.full(ex_x.size, 0.1)), "lower x", xlolims=True),
    legend_show=True)
one("errorbars_and_boxes", "Scatter Plot", s(xy(ex_x, ex_y, xerr=np.full(ex_x.size, 0.2), yerr=0.05 + 0.1 * ex_y), errorbox=True,
    ecolor="tab:red"))
one("confidence_ellipse", "Scatter Plot", s(xy(*rng.multivariate_normal([0, 0], [[2, 1.5], [1.5, 2]], 400).T), confidence_ellipse=True, markersize=2))
band = np.sin(x10)
one("curve_error_band", "Fill Between", s(xy(x10, band + 0.1 + 0.05 * x10, y2=band - 0.1 - 0.05 * x10), "error", alpha=0.3))
sample = rng.normal(100, 15, 1000)
one("hist", "Histogram", s({"value": sample}), bins=30)
ex("histogram_histtypes", *[axis("Histogram", s({"value": sample}, histtype=h, bins=20), title=h) for h in ["bar", "step", "stepfilled"]])
one("histogram_normalization", "Histogram", s({"value": sample, "weight": np.full(sample.size, 100 / sample.size)}, bins=40),
    y_label="percent of the rows")
one("histogram_multihist", "Histogram", *[s({"value": rng.normal(m, 1, 300)}, f"set {m}", bins=10) for m in (0, 1, 2)])
one("multiple_histograms_side_by_side", "Histogram", *[s({"value": rng.normal(m, 1, 400)}, f"set {m}") for m in (0, 2, 4)],
    arrangement="side by side", bins=30)
one("histogram_bihistogram", "Histogram", s({"value": rng.normal(0, 1, 500)}, "first"), s({"value": rng.normal(1, 1.3, 500)}, "second"),
    arrangement="mirrored", bins=25, legend_show=True)
med = rng.uniform(4, 8, 4)
one("bxp", "Box Plot from Statistics", s({"group": list("ABCD"), "median": med, "q1": med - 1, "q3": med + 1.3,
    "whislo": med - 2.5, "whishi": med + 3, "mean": med + 0.2}))
one("histogram_cumulative", "Histogram", s({"value": sample}, cumulative=True, density=True, histtype="step", bins=50))
hx2 = rng.normal(0, 1, 5000)
one("hexbin_demo", "Hexbin", s(xy(hx2, 1.2 * hx2 + rng.normal(0, 1, 5000)), gridsize=30, colorbar=True, cmap="viridis"))
walk = np.cumsum(rng.normal(0, 0.3, (200, 60)), axis=1)
one("time_series_histogram", "2D Histogram", s(xy(np.tile(np.arange(60), 200), walk.ravel()), bins=60, cmap="plasma", cmin=1))
groups = np.repeat(["A", "B", "C", "D"], 60)
values = np.concatenate([rng.normal(0, k, 60) for k in (1, 2, 3, 4)])
boxdata = {"value": values, "group": groups}
one("boxplot_demo", "Box Plot", s(boxdata, notch=True, sym="+"))
one("boxplot", "Box Plot", s(boxdata, showmeans=True, meanline=True),
    median_line="red, 2.5", whisker_line="#1f77b4, --, 1.5", cap_line="black, 2.5", box_line="#1f77b4, 1.5")
one("boxplot_color", "Box Plot", s(boxdata, patch_artist=True, color="pink"))
ex("boxplot_vs_violin", axis("Violin Plot", s(boxdata, showmedians=True), title="Violin plot"), axis("Box Plot", s(boxdata), title="Box plot"))
one("violinplot", "Violin Plot", s(boxdata, showmeans=True))
one("customized_violin", "Violin Plot", s(boxdata, color="#D43F3A"),
    showextrema=False, showmedians=True, quantiles="0.25, 0.75")
noise = rng.normal(0, 1, 512)
lags = np.arange(-30, 31)
corr = np.array([np.mean(noise * np.roll(noise, k)) for k in lags])
one("xcorr_acorr_demo", "Stem Plot", s(xy(lags, corr / corr.max())), title="Autocorrelation")
freq = np.fft.rfftfreq(sig.size, 0.01)
one("psd_demo", "Time Series", line(freq, np.abs(np.fft.rfft(sig)) ** 2 / (100 * sig.size)), y_scale="log", x_label="frequency (Hz)")
one("csd_demo", "Time Series", line(freq, np.abs(np.fft.rfft(sig) * np.conj(np.fft.rfft(np.roll(sig, 5)))) / (100 * sig.size)),
    y_scale="log", x_label="frequency (Hz)", y_label="cross power")
one("asinh_demo", "Time Series", line(np.linspace(-20, 20, 200), np.linspace(-20, 20, 200) ** 3), y_scale="asinh", y_linthresh=10.0)
one("custom_scale", "Time Series", line(np.linspace(-1.4, 1.4, 200), np.linspace(-75, 75, 200)), y_scale="function",
    y_scale_formula="log(tan(radians(x) / 2 + pi / 4)); degrees(2 * atan(exp(x)) - pi / 2)", y_label="latitude (Mercator)")
one("cohere", "Time Series", line(freq[:200], np.clip(np.exp(-((freq[:200] - 2) / 0.6) ** 2) + rng.random(200) * 0.2, 0, 1)), y_label="coherence")

# -- Pie and polar; scales ------------------------------------------------------------------------------------
pie = {"label": ["Frogs", "Hogs", "Dogs", "Logs"], "value": [15, 30, 45, 10]}
one("pie_features", "Pie Chart", s({**pie, "explode": [0, 0.1, 0, 0]}, autopct="%1.1f%%", shadow=True, startangle=90))
one("pie_and_donut_labels", "Pie Chart", s(pie, wedge_width=0.5), leader_lines=True)
crops = {"group": ["Fruit"] * 3 + ["Vegetables"] * 3 + ["Grain"] * 2,
         "label": ["apple", "pear", "cherry", "carrot", "bean", "leek", "wheat", "rye"],
         "value": [30, 18, 12, 14, 9, 7, 22, 8]}
one("nested_pie", "Pie Chart", s(crops, autopct="%d%%"))
one("bar_of_pie", "Pie Chart", s(crops, bar_of="Fruit", autopct="%d%%"))
one("pie_label", "Pie Chart", s(pie, autopct="%1.1f%%", pctdistance=0.75, labeldistance=1.15))
theta = np.linspace(0, 4 * np.pi, 200)
one("polar_demo", "Time Series", line(theta, theta / (2 * np.pi)), polar=True)
one("polar_bar", "Bar Chart", s({"X": np.linspace(0, 2 * np.pi, 12, endpoint=False), "Y": rng.uniform(1, 10, 12)}, alpha=0.5), polar=True)
one("polar_error_caps", "Scatter Plot", s(xy(np.linspace(0, 6, 8), np.linspace(1, 3, 8), yerr=np.full(8, 0.2)), capsize=4), polar=True)
one("polar_legend", "Time Series", line(theta, theta / 6, "line 1"), line(theta, theta / 9, "line 2", linestyle="--"), polar=True, legend_show=True)
one("polar_scatter", "Scatter Plot", s(xy(rng.random(150) * 2 * np.pi, 2 * rng.random(150), color=rng.random(150), size=rng.uniform(20, 200, 150)),
    cmap="hsv", alpha=0.75), polar=True)
pos = np.linspace(0.01, 0.99, 100)
ex("scales", *[axis("Time Series", line(pos, pos - 0.5 if name == "symlog" else pos), y_scale=name, title=name, grid=True)
   for name in ["linear", "log", "symlog", "logit"]], rows=2)
decay = np.arange(0.1, 20, 0.1)
one("aspect_loglog", "Time Series", line(decay, decay**2), x_scale="log", y_scale="log", aspect="equal")
one("log_demo", "Time Series", line(decay, np.exp(-decay / 5)), y_scale="log", grid=True)
one("logit_demo", "Time Series", line(x10, 1 / (1 + np.exp(-(x10 - 5) * 1.5))), y_scale="logit", grid=True)
one("symlog_demo", "Time Series", line(np.linspace(-50, 50, 500), np.linspace(-50, 50, 500)), x_scale="symlog", grid=True)

# -- Text and annotations -------------------------------------------------------------------------------------
damped = line(t * 2.5, np.cos(2 * np.pi * t * 2.5) * np.exp(-t * 2.5 / 3))
one("text_commands", "Time Series", damped, x_label="xlabel", y_label="ylabel",
    annotations=[note(1, 0.7, "boxed italics text", "boxed text", style="italic"), note(3, 0.5, "an equation: $E = mc^2$", fontsize=14)])
one("text_alignment", "Scatter Plot", s(xy([0, 1], [0, 1]), color="white", markersize=1), annotations=[
    note(x, y, f"{ha} {va}", "boxed text", ha=ha, va=va) for x, ha in zip([0.1, 0.5, 0.9], ["left", "center", "right"])
    for y, va in zip([0.1, 0.5, 0.9], ["bottom", "center", "top"])])
one("multiline", "Time Series", damped, x_label="first line\nsecond line", annotations=[note(2, 0.5, "this is\na multiline\ntext", "boxed text")])
one("annotation_basic", "Time Series", damped, annotations=[note(2, 0.51, "local max", "arrow", xytext=(40, 30))])
one("annotation_demo", "Time Series", damped, annotations=[
    note(0, 1, "straight", "arrow", xytext=(60, 0), arrowprops={"arrowstyle": "->"}),
    note(1, -0.72, "curved", "arrow", xytext=(60, -20), arrowprops={"arrowstyle": "fancy", "connectionstyle": "arc3,rad=0.3"}),
    note(3, 0.37, "boxed", "arrow", xytext=(30, 40), bbox={"boxstyle": "sawtooth", "fc": "0.9"})])
one("annotation_polar", "Time Series", line(theta, theta / 6), polar=True, annotations=[note(2.5, 0.42, "a polar annotation", "arrow", xytext=(30, 30))])
one("fancyarrow_demo", "Scatter Plot", s(xy([0, 10], [0, 10]), color="white", markersize=1), annotations=[
    note(3, i + 1, style, "arrow", xytext=(90, 0), arrowprops={"arrowstyle": style}) for i, style in enumerate(["->", "-[", "|-|", "-|>", "<->", "fancy", "simple", "wedge"])])
one("fancytextbox_demo", "Scatter Plot", s(xy([0, 1], [0, 1]), color="white", markersize=1), annotations=[
    note(0.5, 0.15 + 0.14 * i, style, "boxed text", ha="center", bbox={"boxstyle": style, "fc": "0.9"}) for i, style in enumerate(["square", "round", "round4", "sawtooth", "larrow", "circle"])])
one("placing_text_boxes", "Histogram", s({"value": sample}, bins=40), annotations=[note(62, 105, "$\\mu=100$\n$\\sigma=15$", "boxed text")])
ex("label_subplots", *[axis("Time Series", line(x10, np.sin((i + 1) * x10))) for i in range(4)], rows=2)
one("demo_annotation_box", "Scatter Plot", s(xy([0.3, 0.6], [0.55, 0.45]), markersize=12), annotations=[
    note(0.3, 0.55, "Test 1", "arrow", xytext=(60, -40), bbox={"boxstyle": "round", "fc": "white"}),
    note(0.6, 0.45, "{image:star}", "arrow", xytext=(-70, 50))])
PICTURES["demo_annotation_box"] = {"star": b'<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64">'
                                          b'<path fill="#e6a100" d="M32 2l9 20 22 3-16 15 4 22-19-11-19 11 4-22'
                                          b'L1 25l22-3z"/></svg>'}
one("arrow_demo", "Quiver", s({"x": [0.1, 0.9, 0.9, 0.1], "y": [0.9, 0.9, 0.1, 0.1], "u": [0.8, 0.0, -0.8, 0.0],
                              "v": [0.0, -0.8, 0.0, 0.8], "width": [0.09, 0.05, 0.02, 0.035],
                              "color": [0.45, 0.25, 0.1, 0.2]}, cmap="viridis"), annotations=[
    note(x, y, letter, fontsize=22) for x, y, letter in ((0.0, 0.93, "A"), (0.95, 0.93, "T"), (0.95, 0.02, "G"),
                                                       (0.0, 0.02, "C"))])
blank = s(xy([0, 10], [0, 10]), color="white", markersize=1)
one("angle_annotation", "Scatter Plot", s(xy([0, 10, 0, 7], [0, 0, 0, 7]), "rays", color="white", markersize=1),
    lines=[{"orientation": "horizontal", "value": 0.0}], paths=[{"points": "0,0; 7,7", "closed": "no"}],
    annotations=[note(0, 0, "", "angle", start=0, end=45, radius=50), note(7, 7, "135\u00b0", "angle", start=225, end=360, radius=30)])
one("angles_on_bracket_arrows", "Scatter Plot", blank, annotations=[
    note(2 + 3 * i, 5, "", "angle", start=0, end=end, radius=40) for i, end in enumerate([60, 90, 135])] + [
    note(2 + 3 * i, 3, "", "arrow", xytext=(60, 0), arrowprops={"arrowstyle": f"]-[,angleA={a},angleB={-a}"}) for i, a in enumerate([30, 60, 90])])
one("text_rotation_relative_to_line", "Time Series", line(x10, x10 * 0.8), annotations=[
    note(4, 3.5, "along the line", slope=0.8, fontsize=14, va="bottom"), note(1, 5, "45 degrees on the screen", rotation=45)])
one("rainbow_text", "Scatter Plot", blank, annotations=[note(1, 5, "all the colours of the rainbow in one text",
    colors="red, orange, gold, green, blue, indigo, violet", fontsize=15)])
one("demo_text_path", "Scatter Plot", blank, annotations=[note(5, 5, "TEXT", fontsize=80, ha="center", va="center", color="white",
    path_effects="outline(5, black)")])
one("custom_legends", "Time Series", line(x10, np.sin(x10), "signal"),
    legend_extra="Cold, tab:blue, -; Hot, tab:red, --; Point, tab:green, o; Area, orange")
one("legend_demo", "Time Series", line(x10, np.exp(-x10 / 3), "Model length", linestyle="--"), line(x10, 1 - np.exp(-x10 / 3), "Data length", linestyle=":"),
    line(x10, np.full(101, 0.5), "Total message length"), legend_show=True, legend_loc="upper center", legend_title="Legend")
one("legend", "Time Series", line(x10, np.sin(x10), "Sine"), line(x10, np.cos(x10), "Cosine"), legend_show=True)
ex("figlegend_demo", *[axis("Time Series", line(x10, np.sin((i + 1) * x10), f"Line {i + 1}", color=f"C{i}"), legend_show=True) for i in range(2)])
one("accented_text", "Time Series", damped, x_label=r"$\hat{o}\ \acute{a}\ \bar{x}$  àéîõü", title=r"$\ddot{o}$ Zürich, perché, São Paulo")
one("dfrac_demo", "Scatter Plot", s(xy([0, 1], [0, 1]), color="white", markersize=1), annotations=[note(0.2, 0.6, r"$\frac{a}{b}$ frac", fontsize=20), note(0.6, 0.6, r"$\dfrac{a}{b}$ dfrac", fontsize=20)])
one("font_family_rc", "Scatter Plot", s(xy([0, 1], [0, 1]), color="white", markersize=1), annotations=[note(0.1, 0.2 + 0.2 * i, f"{f} font", family=f, fontsize=18) for i, f in enumerate(["serif", "sans-serif", "monospace", "cursive"])])
one("font_file", "Scatter Plot", s(xy([0, 1], [0, 1]), color="white", markersize=1), annotations=[note(0.2, 0.5, "the font of a .ttf file", fontsize=18)])
MATH = [r"$W^{3\beta}_{\delta_1 \rho_1 \sigma_2}$", r"$\alpha_i > \beta_i$", r"$\sum_{i=0}^\infty x_i$", r"$\sqrt{2}\ \ \sqrt[3]{x}$",
        r"$\frac{3}{4},\ \binom{3}{4}$", r"$\int_0^1 \sin(x)\,dx$", r"$\mathcal{R}\ \mathbb{N}\ \mathfrak{g}$", r"$\left(\frac{5 - \frac{1}{x}}{4}\right)$"]
formulae = [note(0.1, 0.05 + 0.115 * i, m, fontsize=15) for i, m in enumerate(MATH)]
for name in ("mathtext_demo", "mathtext_examples", "mathtext_fontfamily_example", "stix_fonts_demo", "tex_demo"):
    one(name, "Scatter Plot", s(xy([0, 1], [0, 1]), color="white", markersize=1), annotations=formulae)
one("unicode_minus", "Scatter Plot", s(xy(rng.normal(0, 3, 40), rng.normal(0, 3, 40))), title="negative ticks: −1, −2")
one("titles_demo", "Time Series", damped, title="Left title, 12 pt above", title_loc="left", title_pad=12)

# -- Shapes ---------------------------------------------------------------------------------------------------
frame = s(xy([0, 10], [0, 10]), "frame", color="white", markersize=1)
one("compound_path", "Scatter Plot", frame, paths=[{"points": "1,1; 1,6; 6,6; 6,1", "closed": "yes", "kwargs": {"facecolor": "yellow"}},
    {"points": "4,4; 4,9; 9,9; 9,4", "closed": "yes", "kwargs": {"facecolor": "tab:blue"}}])
one("path_patch", "Scatter Plot", frame, paths=[{"points": "1,5; 3,9; 6,8; 9,5; 6,1; 3,2", "closed": "yes", "kwargs": {"facecolor": "salmon", "edgecolor": "black"}}])
ex("hatch_demo", axis("Bar Chart", bars(months, [1, 2, 3, 4, 5], hatch="//", facecolor="white", edgecolor="black")),
   axis("Bar Chart", bars(months, [5, 4, 3, 2, 1], hatch="o", facecolor="tab:cyan")))
one("hatch_style_reference", "Bar Chart", *[bars([h], [1], h, hatch=h * 2, facecolor="white", edgecolor="black") for h in ["/", "\\", "|", "-", "+", "x", "o", "."]])
ages = ["I", "II", "III", "IV", "V"]
one("hat_graph", "Bar Chart", bars(ages, [20, 34, 30, 35, 27], "before", width=0.6), bars(ages, [25, 32, 34, 20, 25], "after"),
    hat=True, value_labels="end", show_legend=True)
one("gradient_bar", "Bar Chart", bars(months, [3, 5, 2, 6, 4], edgecolor="none"), gradient=True)
one("hatchcolor_demo", "Bar Chart", bars(months, [3, 5, 2, 6, 4], hatch="//", color="white", edgecolor="black", hatchcolor="crimson"))
one("line_collection", "Scatter Plot", s({"x": np.tile(x10, 12), "y": np.concatenate([i + np.sin(x10 + i / 3) for i in range(12)]),
                                      "group": np.repeat([f"l{i}" for i in range(12)], x10.size)},
                                     linestyle="-", marker=""), legend_show="hide")
one("scatter", "Scatter Plot", s(xy(rng.random(50), rng.random(50), color=rng.random(50), size=rng.uniform(10, 600, 50)), alpha=0.5))

# -- 3D -------------------------------------------------------------------------------------------------------
bx3, by3 = np.meshgrid(range(5), range(4))
one("3d_bars", "3D Bar Chart", s({"x": bx3.ravel(), "y": by3.ravel(), "z": (bx3 + by3 + 1).ravel()}, shade=True))
counts2d, _a, _b = np.histogram2d(rng.random(200) * 4, rng.random(200) * 4, bins=4)
hxx, hyy = np.meshgrid(range(4), range(4))
one("hist3d", "3D Bar Chart", s({"x": hxx.ravel(), "y": hyy.ravel(), "z": counts2d.ravel()}))
th = np.linspace(-4 * np.pi, 4 * np.pi, 200)
rr = np.linspace(-2, 2, 200) ** 2 + 1
helix = {"x": rr * np.sin(th), "y": rr * np.cos(th), "z": np.linspace(-2, 2, 200)}
px = np.linspace(0, 1, 60)
one("2dcollections3d", "3D Line Plot", s({"x": px, "y": np.sin(px * 2 * np.pi) / 2 + 0.5, "z": 0 * px}, "curve in (x,y)"),
    *[s({"x": rng.uniform(0, 1, 20), "y": np.zeros(20), "z": rng.uniform(0, 1, 20)}, f"points {c} in (x,z)", linestyle="none",
        marker="o", color=c) for c in ("red", "green", "blue", "black")], elev=20, azim=-35)
bpx, bpy = np.tile(np.arange(12), 4), np.repeat(np.arange(4), 12)
one("bars3d", "3D Bar Chart", s({"x": bpx, "y": bpy, "z": rng.uniform(0, 1, 48)}, flat=True, alpha=0.8))
fx = np.linspace(0, 10, 61)
one("polys3d", "3D Line Plot", *[s({"x": fx, "y": np.full(61, k), "z": rng.uniform(0.3, 1) * np.abs(np.sin(fx / 2 + k))},
    f"y = {k}", fill="under") for k in (1, 2, 3, 4)])
th = np.linspace(0, 2 * np.pi, 50)
one("fillunder3d", "3D Line Plot", s({"x": th, "y": np.zeros(50), "z": 2 + np.sin(3 * th)}, fill="under", fill_alpha=0.6))
one("fillbetween3d", "3D Line Plot", s({"x": np.cos(th), "y": np.sin(th), "z": np.full(50, 0.1)}, "below"),
    s({"x": np.cos(th), "y": np.sin(th), "z": 1 + 0.2 * np.sin(4 * th)}, "above", fill="between"))
shapes3d = {"x": [0.5, 0.2], "y": [0.5, 0.8], "width": [0.6, 0.25], "label": ["origin", "a note"]}
ex("pathpatch3d", axis("Shapes", s(shapes3d, shape="circle", plane="x"), projection="3d"),
   axis("Shapes", s(shapes3d, shape="box", plane="y", plane_at=1.0), projection="3d"))
picture = np.add.outer(np.sin(np.linspace(0, 6, 24)), np.cos(np.linspace(0, 6, 32)))
ex("imshow3d", *[axis("Image Plot", s(matrix(picture[:, :10]), plane=plane, plane_at=0.0, cmap=cmap, colorbar=False),
                      projection="3d", title=f"across {plane}") for plane, cmap in (("z", "viridis"), ("x", "plasma"), ("y", "magma"))])
vx, vy, vz = [c.ravel() for c in np.meshgrid(np.linspace(0, 99, 34), np.linspace(-99, 0, 34), np.linspace(-20, 0, 9), indexing="ij")]
field = {"x": vx, "y": vy, "z": vz, "value": (vx**2 + vy**2) / 1000 * (1 + vz / 40) + vz}
one("box3d", "Volume Slices", s(field, show="faces"), elev=30, azim=-40)
cx, cy, cz = [c.ravel() for c in np.meshgrid(*[np.linspace(-1, 1, 21)] * 3, indexing="ij")]
one("intersecting_planes", "Volume Slices", s({"x": cx, "y": cy, "z": cz, "value": np.sin(3 * cx) + cy**2 - cz}, cmap="coolwarm"))
ix, iy, iz = [c.ravel() for c in np.indices((8, 8, 8))]
low, high = (ix < 3) & (iy < 3) & (iz < 3), (ix >= 5) & (iy >= 5) & (iz >= 5)
link = np.abs(ix - iy) + np.abs(iy - iz) <= 2
used = low | high | link
one("voxels", "Voxels", s({"x": ix[used], "y": iy[used], "z": iz[used],
    "color": np.where(low, "blue", np.where(high, "green", "red"))[used]}, edgecolor="black"))
logo = np.zeros((4, 3, 4), dtype=bool)
logo[0], logo[-1], logo[1, 0, 2], logo[2, 0, 1] = True, True, True, True
lx, ly, lz = np.nonzero(logo)
one("voxels_numpy_logo", "Voxels", s({"x": lx, "y": ly, "z": lz, "color": np.where((lx == 1) | (lx == 2), "#FFD65D", "#7A88CC")},
    gap=0.1, edgecolor="#BFAB6E"))
mid = (np.arange(14) + 0.5) / 14
rr, gg, bb = [c.ravel() for c in np.meshgrid(mid, mid, mid, indexing="ij")]
ball = (rr - 0.5) ** 2 + (gg - 0.5) ** 2 + (bb - 0.5) ** 2 < 0.25
one("voxels_rgb", "Voxels", s({"x": rr[ball], "y": gg[ball], "z": bb[ball],
    "color": [f"#{int(255 * a):02x}{int(255 * b):02x}{int(255 * c):02x}" for a, b, c in zip(rr[ball], gg[ball], bb[ball])]},
    edgecolor="white", linewidth=0.3))
tr, tth, tz = [c.ravel() for c in np.meshgrid(np.linspace(0.03, 0.97, 16), np.linspace(0, 2 * np.pi, 41)[:-1],
                                              np.linspace(-0.47, 0.47, 16), indexing="ij")]
ring = (tr - 0.6) ** 2 + tz**2 < 0.2**2
one("voxels_torus", "Voxels", s({"x": tr[ring], "y": tth[ring], "z": tz[ring], "color": tth[ring]}, coordinates="cylindrical", cmap="hsv"))
wg = np.linspace(-3, 3, 30)
WX, WY = np.meshgrid(wg, wg)
waves = [{**xyz(WX, WY, np.sin(np.hypot(WX, WY) * 2 - phase)), "phase": np.full(WX.size, round(float(phase), 3))}
         for phase in np.linspace(0, 2 * np.pi, 16, endpoint=False)]
one("wire3d_animation", "Surface Plot", s({k: np.concatenate([w[k] for w in waves]) for k in ("x", "y", "z", "phase")},
    draw="wireframe", rstride=2, cstride=2))
FIGURES["wire3d_animation"] = {"animation": {"source": "column", "column": "phase", "fps": 10.0}}
one("lines3d", "3D Line Plot", s(helix, "parametric curve"))
state = np.array([0.0, 1.0, 1.05])
path = []
for _i in range(5000):
    a, b, c = state
    state = state + 0.01 * np.array([10 * (b - a), 28 * a - b - a * c, a * b - 2.667 * c])
    path.append(state)
lorenz = np.array(path)
one("lorenz_attractor", "3D Line Plot", s(dict(zip("xyz", lorenz.T)), linewidth=0.5))
ex("mixed_subplots", axis("Time Series", line(x10 / 2, np.cos(x10) * np.exp(-x10 / 4))), axis("Surface Plot", s(xyz(X, Y, np.sin(np.hypot(X, Y))))), rows=2)
SX, SY = grid(30, -5, 5)
wave = xyz(SX, SY, np.sin(np.hypot(SX, SY)))
ex("projections", *[axis("Surface Plot", s(wave, cmap="coolwarm", proj_type=kind), title=kind) for kind in ("persp", "ortho")])
q3 = [a.ravel() for a in np.meshgrid(np.linspace(-0.8, 1, 5), np.linspace(-0.8, 1, 5), np.linspace(-0.8, 1, 3))]
one("quiver3d", "Quiver 3D", s(dict(zip("xyzuvw", [*q3, np.sin(np.pi * q3[0]) * np.cos(np.pi * q3[1]), -np.cos(np.pi * q3[0]) * np.sin(np.pi * q3[1]),
    0.8 * np.cos(np.pi * q3[2])])), length=0.12, normalize=True))
cloud = {"x": rng.uniform(23, 32, 100), "y": rng.uniform(0, 100, 100), "z": rng.uniform(-50, -25, 100)}
one("scales3d", "Scatter Plot (3D)", s({"x": 10 ** rng.uniform(0, 3, 80), "y": 10 ** rng.uniform(0, 2, 80), "z": 10 ** rng.uniform(0, 3, 80)}), x_scale="log", y_scale="log", z_scale="log")
PX, PY = grid(40, -3, 3)
peaks = xyz(PX, PY, 3 * (1 - PX) ** 2 * np.exp(-PX**2 - (PY + 1) ** 2) - 10 * (PX / 5 - PX**3 - PY**5) * np.exp(-PX**2 - PY**2))
one("surface3d_3", "Surface Plot", s(peaks, checker="gold, royalblue"))
one("custom_shaded_3d_surface", "Surface Plot", s(peaks, hillshade=True, cmap="gist_earth", rstride=1, cstride=1, antialiased=False))
one("text3d", "Scatter Plot (3D)", s({"x": [0, 4], "y": [0, 4], "z": [0, 4]}, color="white"), annotations=[
    note(1, 1, "along x", z=1, zdir="x"), note(2, 2, "along y", z=2, zdir="y"), note(3, 3, "along z", z=3, zdir="z"),
    note(1, 3, "boxed", "boxed text", z=3, color="crimson")])
one("contour3d", "Surface Plot", s(peaks, draw="contour", cmap="coolwarm", levels=12))
one("contour3d_2", "Surface Plot", s(peaks, draw="contour", extend3d=True, cmap="coolwarm"))
one("contour3d_3", "Surface Plot", s(peaks, walls="contour", cmap="coolwarm", alpha=0.3, edgecolor="royalblue", linewidth=0.3, rstride=4, cstride=4))
one("contourf3d", "Surface Plot", s(peaks, draw="filled contour", cmap="coolwarm"))
one("contourf3d_2", "Surface Plot", s(peaks, walls="filled contour", cmap="coolwarm", alpha=0.3))
one("wire3d", "Surface Plot", s(peaks, draw="wireframe", rstride=3, cstride=3))
ex("wire3d_zero_stride", axis("Surface Plot", s(peaks, draw="wireframe", rstride=3, cstride=0), title="rows only"),
   axis("Surface Plot", s(peaks, draw="wireframe", rstride=0, cstride=3), title="columns only"))
ring_r, ring_p = np.meshgrid(np.linspace(0, 1.2, 25), np.linspace(0, 2 * np.pi, 40))
radial = xyz(ring_r * np.cos(ring_p), ring_r * np.sin(ring_p), np.sin(-3 * ring_r**2 * np.cos(ring_p) * np.sin(ring_p)))
one("tricontour3d", "Surface Plot (Scattered)", s(radial, draw="contour", cmap="viridis", levels=12))
one("tricontourf3d", "Surface Plot (Scattered)", s(radial, draw="filled contour", cmap="viridis"))
tt = np.linspace(0, 2 * np.pi, 20)
one("errorbar3d", "Scatter Plot (3D)", s({"x": np.cos(tt), "y": np.sin(tt), "z": tt, "xerr": 0.15 + 0 * tt, "yerr": 0.15 + 0 * tt, "zerr": 0.1 + tt / 20}))
one("stem3d_demo", "Scatter Plot (3D)", s({"x": np.sin(tt), "y": np.cos(tt), "z": tt / 3 + 0.3}, stem="z"))
one("scatter3d", "Scatter Plot (3D)", s(cloud, "low", marker="o"), s({**cloud, "z": cloud["z"] - 20}, "high", marker="^"))
ex("subplot3d", axis("Surface Plot", s(wave, cmap="coolwarm", colorbar=True)), axis("Surface Plot", s(xyz(X, Y, Z))))
one("surface3d", "Surface Plot", s(wave, cmap="coolwarm", linewidth=0, antialiased=False))
one("surface3d_2", "Surface Plot", s(wave, color="tab:blue"))
R, P = np.meshgrid(np.linspace(0, 1.25, 30), np.linspace(0, 2 * np.pi, 40))
one("surface3d_radial", "Surface Plot (Scattered)", s(xyz(R * np.cos(P), R * np.sin(P), (R**2 - 1) ** 2), cmap="YlGnBu_r"))
one("trisurf3d", "Surface Plot (Scattered)", s({"x": tx, "y": ty, "z": np.sin(-tx * ty)}, linewidth=0.2))
one("trisurf3d_2", "Surface Plot (Scattered)", s(xyz(R * np.cos(P), R * np.sin(P), np.sin(P) * R), cmap="Spectral", linewidth=0.2))
ex("view_planes_3d", *[axis("3D Line Plot", s(helix), elev=e, azim=a, title=f"elev {e}, azim {a}")
   for e, a in [(90, -90), (0, -90), (0, 0), (30, -60)]], rows=2)

# -- Specialty ------------------------------------------------------------------------------------------------
one("advanced_hillshading", "Hillshade", s(relief, cmap="gist_earth"))
one("topographic_hillshading", "Hillshade", s(relief, cmap="copper"))
ax_x = [10, 8, 13, 9, 11, 14, 6, 4, 12, 7, 5]
quartet = [(ax_x, [8.04, 6.95, 7.58, 8.81, 8.33, 9.96, 7.24, 4.26, 10.84, 4.82, 5.68]),
           (ax_x, [9.14, 8.14, 8.74, 8.77, 9.26, 8.10, 6.13, 3.10, 9.13, 7.26, 4.74]),
           (ax_x, [7.46, 6.77, 12.74, 7.11, 7.81, 8.84, 6.08, 5.39, 8.15, 6.42, 5.73]),
           ([8, 8, 8, 8, 8, 8, 8, 19, 8, 8, 8], [6.58, 5.76, 7.71, 8.84, 8.47, 7.04, 5.25, 12.50, 5.56, 7.91, 6.89])]
ex("anscombe", *[axis("Scatter Plot", s(xy(a, b), trend_degree=1), title=n) for n, (a, b) in zip(["I", "II", "III", "IV"], quartet)], rows=2)
wx, wy = np.meshgrid(range(20), range(12))
one("hinton_demo", "Hinton Diagram", s(xyz(wx, wy, rng.random((12, 20)) - 0.5)))
one("ishikawa_diagram", "Fishbone Diagram", s({"category": ["Method"] * 2 + ["Machine"] * 2 + ["Material"] * 2 + ["People"] * 2,
    "cause": ["time consumption", "cost", "wear", "speed", "supplier", "purity", "training", "shifts"]}, problem="Problem"))
one("leftventricle_bullseye", "Left Ventricle Bullseye", s({"value": np.arange(1, 18)}))
time = np.linspace(0, 10, 500)
ex("mri_with_eeg", axis("Image Plot", s(matrix(np.exp(-(X**2 + Y**2) / 3) + rng.random(X.shape) * 0.1), cmap="gray", aspect="equal")),
   axis("Stacked Traces", *[s(xy(time, np.sin(time * (k + 2)) + rng.normal(0, 0.3, 500)), name) for k, name in enumerate(["PG3", "PG5", "PG7", "PG9"])]), rows=2)
one("radar_chart", "Radar Chart", s({f"column_{i}": rng.uniform(0.2, 1, 6) for i in range(1, 7)}))
flows = {"source": ["Income", "Income", "Income", "Budget", "Budget"], "target": ["Budget", "Taxes", "Savings", "Rent", "Food"], "value": [60, 25, 15, 35, 25]}
for name in ("sankey_basics", "sankey_links", "sankey_rankine"):
    one(name, "Sankey Diagram", s(flows))
pressure = np.linspace(1000, 100, 30)
one("skewt", "Skew-T Log-P", s({"pressure": pressure, "temperature": 30 - (1000 - pressure) * 0.1, "dewpoint": 20 - (1000 - pressure) * 0.13}))


# -- The project ----------------------------------------------------------------------------------------------

def rows_of_coverage() -> list[dict[str, str]]:
    with COVERAGE.open(newline="", encoding="utf-8") as handle:
        return [row for row in csv.DictReader(handle) if row["status"] in ("covered", "partly")]

FIGURES["multi_image"] = {"shared_colorbar": True}
FIGURES["figlegend_demo"] = {"figure_legend": "lower center"}
FIGURES["font_file"] = {"font_file": "DejaVuSansMono.ttf"}


def build(path: Path = PROJECT, section: str = "") -> list[tuple[int, str]]:
    """Write the project - all the examples, or those of one gallery *section*; (figure id, example) for each figure."""
    from app.data.sqlite_repo import SqliteRepo
    from app.plugin_api.charts.render_figure import OPT_DOWNSAMPLE_THRESHOLD

    path = SqliteRepo.ensure_dhub_extension(Path(path))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    repo = SqliteRepo(db_path=path)
    made = []
    for row in rows_of_coverage():
        example = row["example"]
        if example not in EXAMPLES or (section and row["section"] != section):
            continue
        axes, nrows, ncols = EXAMPLES[example]
        figure_id = repo.create_figure_descriptor(name=example if section else f"{row['section'].split('_')[0]} · {example}", nrows=nrows, ncols=ncols,
                                                  options={"layout_mode": "constrained", OPT_DOWNSAMPLE_THRESHOLD: 0, **FIGURES.get(example, {})})
        first = None
        for index, (kind, series, options) in enumerate(axes):
            options = dict(options)
            if options.get("legend_show") is True:
                options["legend_show"] = "show"
            options.setdefault("legend_show", "auto" if len(series) > 1 and len(axes) == 1 else "hide")
            if kind == "Time Series":  # a plain line: the chart's moving average is off
                options.setdefault("show_rolling", False)
            if "3D" in kind or kind.startswith("Surface") or kind in ("Quiver 3D", "Volume Slices", "Voxels"):
                options.setdefault("projection", "3d")
            over = any(extra.get("overlay") for _kind, _series, extra in axes)
            title = options.pop("title", example if len(axes) == 1 or (over and index == 0) else "")
            axis_id = repo.create_axis_descriptor(figure_id=figure_id, axis_index=index, chart_type=kind, title=title,
                                                  x_label=options.pop("x_label", ""), y_label=options.pop("y_label", ""),
                                                  options={"title": title, **options,
                                                           **({"twin_of": first} if options.get("overlay") else {})})
            first = axis_id if index == 0 else first
            for k, (name, data, style) in enumerate(series):
                if kind == "Time Series":
                    style = {"linestyle": "-", **style}
                table = f"g_{example}" + (f"_{index}_{k}" if len(axes) > 1 or len(series) > 1 else "")
                repo.import_dataframe(pd.DataFrame(data), table_name=table, normalize_columns=False)
                # A chart without roles (an image, a radar) reads the columns as they are.
                roles = {} if all(c.startswith(("c0", "c1", "c2", "c3", "c4", "c5")) for c in data) else {c: c for c in data}
                columns = ", ".join(f'"{c}"' for c in data)
                repo.create_series_descriptor(axis_id=axis_id, series_index=k, name=name,
                                              sql_query=f'SELECT {columns} FROM "{table}"', roles=roles, style=style)
        for name, data in PICTURES.get(example, {}).items():
            repo.add_image(name, data)
        made.append((int(figure_id), example))
    repo.optimize_db()
    repo.close()
    return made


def draw(path: Path, made: list[tuple[int, str]], pictures: Path | None) -> dict[str, str]:
    """Draw every figure; example -> what went wrong, for the ones that did not draw."""
    import logging

    from matplotlib.figure import Figure

    from app.data.sqlite_repo import SqliteRepo
    from app.plugin_api.charts.render_figure import render_figure_from_descriptor
    from app.utils.logger import applogger

    class Catch(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            if record.levelno >= logging.WARNING:
                said.append(record.getMessage())

    said: list[str] = []
    handler = Catch()
    logger = getattr(applogger, "logger", None) or getattr(applogger, "_logger", None) or logging.getLogger("chartlibre")
    logger.addHandler(handler)
    repo = SqliteRepo(db_path=path)
    problems = {}
    try:
        for figure_id, example in made:
            said.clear()
            figure = Figure(figsize=(6.4, 4.8), dpi=80)
            try:
                render_figure_from_descriptor(figure=figure, descriptor=repo.load_figure_descriptor(figure_id), repo=repo)
                figure.canvas.draw()
                if pictures is not None:
                    figure.savefig(pictures / f"{example}.png")
                empty = [a for a in figure.axes if not (a.lines or a.patches or a.collections or a.images or a.texts or a.tables)]
                if empty:
                    said.append("an axis with nothing drawn")
            except Exception as error:  # the report: which example, and why
                said.append(f"{type(error).__name__}: {error}")
            if said:
                problems[example] = " | ".join(dict.fromkeys(said))[:300]
    finally:
        repo.close()
        logger.removeHandler(handler)
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--output", type=Path, default=PROJECT)
    parser.add_argument("--pictures", type=Path)
    args = parser.parse_args()
    if args.pictures:
        args.pictures.mkdir(parents=True, exist_ok=True)
    made = build(args.output)
    problems = draw(args.output, made, args.pictures)
    wanted = [row["example"] for row in rows_of_coverage()]
    print(f"{len(made)} figures of {len(wanted)} covered or partly; not written: {[e for e in wanted if e not in EXAMPLES]}")
    for example, why in problems.items():
        print(f"  {example}: {why}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
