"""Flat bars in planes and fills of 3D lines (matplotlib gallery, step 16)."""
from __future__ import annotations

import numpy as np
import pandas as pd
from matplotlib.figure import Figure
from mpl_toolkits.mplot3d.art3d import Poly3DCollection

from app.charts.surface import Line3DAxisRenderer
from app.plugin_api.charts.base import SeriesData
from dev.packs.charts_more.charts.bar3d import Bar3DAxisRenderer


def _ax():
    return Figure().add_subplot(projection="3d")


def _series(name: str, z: list[float], y: float = 0.0) -> SeriesData:
    frame = pd.DataFrame({"x": np.arange(len(z)), "y": y, "z": z})
    return SeriesData(name=name, df=frame, roles={}, style={})


def _fills(ax) -> int:
    return sum(isinstance(c, Poly3DCollection) for c in ax.collections)


def test_a_line_is_filled_under_each_curve_only_when_asked() -> None:
    series = [_series("a", [1, 2, 3]), _series("b", [2, 3, 1], y=1)]
    for fill, expected in (("none", 0), ("under", 2), ("between", 1)):
        ax = _ax()
        Line3DAxisRenderer().render_axis(ax, series, {"fill": fill})
        assert _fills(ax) == expected, fill
        assert len(ax.lines) == 2


def test_curves_of_different_length_are_not_filled_between() -> None:
    ax = _ax()
    Line3DAxisRenderer().render_axis(ax, [_series("a", [1, 2, 3]), _series("b", [1, 2])], {"fill": "between"})
    assert _fills(ax) == 0 and len(ax.lines) == 2


def test_flat_bars_stand_in_the_plane_of_each_y() -> None:
    frame = pd.DataFrame({"x": [0, 1, 0, 1], "y": [0, 0, 5, 5], "z": [1.0, 2.0, 3.0, 4.0]})
    ax = _ax()
    Bar3DAxisRenderer().render_axis(ax, [SeriesData(name="s", df=frame, roles={}, style={})], {"flat": True})
    assert len(ax.patches) == 4 and not _fills(ax)
    assert ax.patches[0].get_facecolor() != ax.patches[2].get_facecolor()
