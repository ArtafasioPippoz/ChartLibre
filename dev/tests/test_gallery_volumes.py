"""Shapes and images on the planes of a 3D axis, volume slices and voxels (matplotlib gallery, step 16)."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from matplotlib.figure import Figure

from app.charts.image_plot import ImagePlotAxisRenderer
from app.charts.shapes import ShapesAxisRenderer
from app.charts.volume import VolumeSlicesAxisRenderer, VoxelsAxisRenderer
from app.plugin_api.charts.base import SeriesData


def _draw(renderer, frame: pd.DataFrame, **options):
    ax = Figure().add_subplot(projection="3d")
    renderer().render_axis(ax, [SeriesData(name="s", df=frame, roles={}, style={})], options)
    ax.figure.canvas.draw()
    return ax


def _volume() -> pd.DataFrame:
    x, y, z = [c.ravel() for c in np.meshgrid(np.arange(5.0), np.arange(4.0), np.arange(3.0), indexing="ij")]
    return pd.DataFrame({"x": x, "y": y, "z": z, "value": x + y + z})


def test_shapes_lie_on_the_chosen_plane() -> None:
    frame = pd.DataFrame({"x": [1.0, 3.0], "y": [1.0, 2.0], "width": [1.0, 0.5], "label": ["a", "b"]})
    ax = _draw(ShapesAxisRenderer, frame, plane="y", plane_at=2.0)
    assert len(ax.patches) == 2 and len(ax.texts) == 2
    assert ax.get_ylim3d()[0] <= 2.0 <= ax.get_ylim3d()[1]


@pytest.mark.parametrize("plane", ["x", "y", "z"])
def test_a_picture_is_painted_on_a_plane(plane: str) -> None:
    frame = pd.DataFrame({"a": [1.0, 2.0, 3.0], "b": [4.0, np.nan, 6.0]})
    ax = _draw(ImagePlotAxisRenderer, frame, plane=plane, colorbar=False)
    assert len(ax.collections) == 1 and not ax.images


@pytest.mark.parametrize(("show", "drawn"), [("slices", 12), ("faces", 3)])
def test_a_volume_is_read_on_slices_or_faces(show: str, drawn: int) -> None:
    ax = _draw(VolumeSlicesAxisRenderer, _volume(), show=show, colorbar=False)
    assert len(ax.collections) == drawn


def test_a_volume_with_a_hole_is_refused() -> None:
    ax = _draw(VolumeSlicesAxisRenderer, _volume().drop(index=7))
    assert not ax.collections


def test_voxels_keep_the_cells_they_skip_and_take_their_colours() -> None:
    frame = pd.DataFrame({"x": [0.0, 1.0, 3.0], "y": 0.0, "z": 0.0, "color": ["red", "#00ff00", "blue"]})
    ax = _draw(VoxelsAxisRenderer, frame)
    assert len(ax.collections) == 3
    assert ax.get_xlim3d()[0] <= -0.5 and ax.get_xlim3d()[1] >= 3.5
    assert tuple(VoxelsAxisRenderer._cells(np.array([0.0, 1.0, 3.0]))[0]) == (0, 1, 3)


def test_voxels_with_a_gap_and_in_cylindrical_coordinates_draw_the_same_blocks() -> None:
    frame = pd.DataFrame({"x": [1.0, 2.0], "y": [0.0, 0.5], "z": [0.0, 1.0]})
    for options in ({"gap": 0.2}, {"coordinates": "cylindrical"}):
        assert len(_draw(VoxelsAxisRenderer, frame, **options).collections) == 2
