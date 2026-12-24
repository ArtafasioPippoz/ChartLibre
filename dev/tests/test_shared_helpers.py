"""Helpers shared by several features: trusted fingerprints, a formula's names, a series split by its group."""
from __future__ import annotations

from types import SimpleNamespace

import numpy as np
from matplotlib import font_manager
from matplotlib.colors import BoundaryNorm
from matplotlib.figure import Figure

from app.data.series_frame import SeriesFrame
from app.functions import safe_formula
from app.plugin_api.charts import render_figure
from app.plugin_api.charts.base import BaseAxisRenderer, SeriesData
from app.utils import trust


def test_trust_adds_to_the_list_of_its_key_only_and_writes_when_something_is_new(monkeypatch) -> None:
    kept: dict[str, object] = {"broken": "not a list"}
    writes: list[str] = []
    monkeypatch.setattr(trust, "get_value", lambda key, default=None: kept.get(key, default))
    monkeypatch.setattr(trust, "set_value", lambda key, value: (writes.append(key), kept.update({key: value})))
    trust.trust("models", ["b", "a"])
    trust.trust("models", ["a"])
    assert trust.trusted("models") == {"a", "b"} and writes == ["models"]
    assert trust.trusted("packs") == set() and trust.trusted("broken") == set()


def test_expression_names_reads_a_formula_without_running_it() -> None:
    assert safe_formula.expression_names("a*x^2 + sin(y)") == {"a", "x", "sin", "y"}
    assert safe_formula.expression_names("a*(") == set()


def test_a_series_split_by_group_keeps_the_order_and_each_rows_id() -> None:
    frame = SeriesFrame({"x": np.arange(5.0), "y": np.arange(5.0) * 10, "group": np.array(["b", "a", "b", "a", "c"], object)})
    parts = BaseAxisRenderer.split_by_group([SeriesData(name="s", df=frame, style={}, ids=np.arange(100, 105))])
    assert [part.style["label"] for part in parts] == ["b", "a", "c"]
    assert [part.df["x"].tolist() for part in parts] == [[0, 2], [1, 3], [4]]
    assert [part.ids.tolist() for part in parts] == [[100, 102], [101, 103], [104]]
    assert BaseAxisRenderer.split_by_group([SeriesData(name="e", df=SeriesFrame({"group": np.array([], object)}), style={})]) == []


def test_a_font_file_is_told_to_matplotlib_once() -> None:
    figure = SimpleNamespace(options={"font_file": "DejaVuSerif.ttf"})
    assert render_figure._font_file_family(figure) == "DejaVu Serif"
    known = len(font_manager.fontManager.ttflist)
    assert render_figure._font_file_family(figure) == "DejaVu Serif"
    assert len(font_manager.fontManager.ttflist) == known


def test_one_colour_bar_in_levels_covers_every_chart() -> None:
    figure = Figure()
    for scale, ax in zip((1, 10), figure.subplots(1, 2)):
        ax.imshow(np.arange(4.0).reshape(2, 2) * scale, norm=BoundaryNorm(np.arange(4) * scale, 256))
    render_figure._apply_shared_colorbar(figure, SimpleNamespace(options={"shared_colorbar": True}))
    first, second = (ax.images[0].norm for ax in figure.axes[:2])
    assert first is second and first.boundaries[0] <= 0 and first.boundaries[-1] >= 30 and len(first.boundaries) > 2
