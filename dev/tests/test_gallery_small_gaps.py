"""The small gaps of the matplotlib gallery: dev/plans/gallery_small_gaps_plan.txt."""
from __future__ import annotations

import numpy as np
import pandas as pd
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.colors import to_hex
from matplotlib.figure import Figure

from app.charts.bar import BarAxisRenderer
from app.plugin_api.charts.base import SeriesData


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
