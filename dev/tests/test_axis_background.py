"""An axis' own background (Axis > Background): what it draws, and the form that stores it."""
from __future__ import annotations

import numpy as np
import pytest
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from PIL import Image

from app.plugin_api.charts import axis_background, watermark


def _drawn(options: dict, **axes) -> np.ndarray:
    figure = Figure(figsize=(3, 3), dpi=50)
    canvas = FigureCanvasAgg(figure)
    ax = figure.add_axes((0, 0, 1, 1), **axes)
    if axes.get("projection") != "3d":
        ax.set_axis_off()
    limits = ax.get_xlim(), ax.get_ylim()
    axis_background.apply(figure, ax, options)
    canvas.draw()
    assert (ax.get_xlim(), ax.get_ylim()) == limits
    return np.asarray(canvas.buffer_rgba())[..., :3].astype(int)


def test_the_fills(tmp_path) -> None:
    assert tuple(_drawn({"backdrop_fill": "color", "backdrop_color": "#ff0000"})[75, 75]) == (255, 0, 0)
    fade = _drawn({"backdrop_fill": "gradient", "backdrop_color": "#000000", "backdrop_color2": "#ffffff"})
    assert fade[5, 75, 0] < 20 and fade[145, 75, 0] > 235  # the first colour on top
    across = _drawn({"backdrop_fill": "gradient", "backdrop_color": "#000000", "backdrop_color2": "#ffffff",
                     "backdrop_direction": "horizontal"})
    assert across[75, 5, 0] < 20 and across[75, 145, 0] > 235
    Image.new("RGB", (40, 10), "#0000ff").save(tmp_path / "wide.png")
    picture = {"backdrop_fill": "image", "backdrop_image": watermark.encode_picture(tmp_path / "wide.png")}
    assert tuple(_drawn(picture)[5, 75]) == (0, 0, 255)  # cropped to fill
    whole = _drawn({**picture, "backdrop_fit": "contain"})
    assert tuple(whole[5, 75]) == (255, 255, 255) and tuple(whole[75, 75]) == (0, 0, 255)
    assert (_drawn({"backdrop_hatch": "//", "backdrop_hatch_color": "black"}) < 100).any()


@pytest.mark.parametrize("options", [{"backdrop_fill": "image", "backdrop_image": "no picture"}, {}])
def test_what_cannot_be_drawn_is_left_out(options) -> None:
    assert (_drawn(options) == 255).all()


@pytest.mark.parametrize("projection", ["3d", "polar"])
def test_other_projections(projection) -> None:
    drawn = _drawn({"backdrop_fill": "gradient", "backdrop_color": "#ff0000", "backdrop_color2": "#ff0000",
                    "backdrop_hatch": "x"}, projection=projection)
    assert (drawn == (255, 0, 0)).all(axis=-1).any()


def test_a_twin_keeps_the_axis_under_it_in_sight() -> None:
    figure = Figure()
    twin = figure.add_subplot().twinx()
    before = len(twin.get_children())
    axis_background.apply(figure, twin, {"backdrop_fill": "color"})
    assert len(twin.get_children()) == before


def test_the_form_gives_back_what_it_was_given(qapp) -> None:
    from app.widgets.chart_properties.axis_background_form import AxisBackgroundForm

    form = AxisBackgroundForm()
    assert all(value is None for value in form.values().values())  # Default stores nothing
    stored = {"backdrop_fill": "gradient", "backdrop_color": "#123456", "backdrop_color2": "#654321",
              "backdrop_direction": "radial", "backdrop_alpha": 0.4, "backdrop_hatch": "/",
              "backdrop_hatch_color": "#abcdef"}
    form.load(stored)
    assert {key: value for key, value in form.values().items() if value is not None} == stored
    assert not form.colour2.isHidden() and form.fit.isHidden()
    form.hatch.setCurrentIndex(form.hatch.findText("Diagonal /"))
    assert form.values()["backdrop_hatch"] == "/"  # the pattern, not the words of its entry
