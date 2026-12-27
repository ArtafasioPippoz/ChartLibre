"""What is behind the data of one axis: a colour, a gradient or a picture, and a hatch over it.

Kept in the axis' options (the picture as base64 PNG, as the watermark's, so the project carries it). Without
"backdrop_fill" the axis keeps the figure's "Data area" colour, or the style's.
"""
from __future__ import annotations

from typing import Any

import numpy as np
from matplotlib.artist import Artist
from matplotlib.colors import is_color_like, to_rgba
from matplotlib.figure import Figure
from matplotlib.image import BboxImage
from matplotlib.patches import Rectangle
from matplotlib.transforms import Bbox

from app.plugin_api.charts import watermark
from app.utils.logger import applogger

#: (value, label): what fills the axis; "" leaves it to the figure.
FILLS: tuple[tuple[str, str], ...] = (
    ("", "Default"), ("color", "Color"), ("gradient", "Gradient"), ("image", "Picture"), ("none", "Transparent"),
)
DIRECTIONS: tuple[tuple[str, str], ...] = (
    ("vertical", "Top to bottom"), ("horizontal", "Left to right"), ("diagonal", "Diagonal"),
    ("radial", "From the centre"),
)
FITS: tuple[tuple[str, str], ...] = (("cover", "Fill, cropped"), ("contain", "Whole"), ("stretch", "Stretched to fill"))
#: Behind everything the axis draws, its grid included, and in front of the axis' own background.
_ZORDER = -50.0
_STEPS = 256


class _BehindPatch(Artist):
    """A patch drawn as it is. Not added as a patch: a 3D axes projects its patches, and autoscaling reads them."""

    def __init__(self, patch: Rectangle) -> None:
        super().__init__()
        self._patch = patch
        self.set_zorder(_ZORDER)

    def draw(self, renderer: Any) -> None:
        if self.get_visible():
            self._patch.draw(renderer)


def _colour(options: dict[str, Any], key: str, fallback: str) -> str:
    chosen = str(options.get(key) or "")
    return chosen if chosen and is_color_like(chosen) else fallback


def _alpha(options: dict[str, Any]) -> float:
    try:
        return min(max(float(options.get("backdrop_alpha", 1.0)), 0.0), 1.0)
    except (TypeError, ValueError):
        return 1.0


def gradient(first: str, second: str, direction: str) -> np.ndarray:
    """The RGBA pixels from *first* to *second*, top row first."""
    step = np.linspace(0.0, 1.0, _STEPS)
    across, down = np.meshgrid(step, step)
    share = {"horizontal": across, "diagonal": (across + down) / 2,
             "radial": np.clip(np.hypot(across - 0.5, down - 0.5) * np.sqrt(2), 0.0, 1.0)}.get(direction, down)
    start, end = np.array(to_rgba(first)), np.array(to_rgba(second))
    return start + share[..., None] * (end - start)


def _picture_box(ax: Any, shape: tuple[int, ...], fit: str) -> Any:
    """Where the picture goes, measured at each draw: the axes is resized without being rendered again."""
    rows, columns = shape[:2]

    def box(_renderer: Any = None) -> Bbox:
        full = ax.bbox
        if fit == "stretch":
            return Bbox.from_bounds(*full.bounds)
        scales = (full.width / columns, full.height / rows)
        scale = max(scales) if fit == "cover" else min(scales)
        width, height = columns * scale, rows * scale
        return Bbox.from_bounds(full.x0 + (full.width - width) / 2, full.y0 + (full.height - height) / 2, width, height)

    return box


def apply(figure: Figure, ax: Any, options: dict[str, Any]) -> None:
    """Draw the background *options* give *ax*; nothing when they give none. An axis drawn over another has none:
    it would hide the one under it."""
    fill = str(options.get("backdrop_fill") or "")
    hatch = str(options.get("backdrop_hatch") or "").strip()
    if (not fill and not hatch) or not ax.patch.get_visible():
        return
    three_d = getattr(ax, "name", "") == "3d"

    def add(artist: Artist, step: float = 0.0) -> None:
        artist.set_gid("axis-background")
        artist.set_clip_path(ax.patch)
        if three_d:  # a 3D axes draws its panes and axes before its artists: behind the axes itself, then
            artist.set_zorder(ax.get_zorder() - 0.5 + step)
            figure.add_artist(artist)
        else:
            artist.set_zorder(_ZORDER + step)
            ax.add_artist(artist)
        artist.set_in_layout(False)

    def add_patch(step: float = 0.0, **looks: Any) -> None:
        patch = Rectangle((0, 0), 1, 1, transform=ax.transAxes, linewidth=0, **looks)
        patch.set_figure(figure)
        patch.set_clip_path(ax.patch)
        add(_BehindPatch(patch), step)

    alpha = _alpha(options)
    if fill or three_d:
        ax.set_facecolor("none")
    if fill == "color":
        add_patch(facecolor=to_rgba(_colour(options, "backdrop_color", "white"), alpha), edgecolor="none")
    elif fill == "gradient":
        pixels = gradient(_colour(options, "backdrop_color", "white"), _colour(options, "backdrop_color2", "lightsteelblue"),
                          str(options.get("backdrop_direction") or "vertical"))
        image = BboxImage(_picture_box(ax, pixels.shape, "stretch"), origin="upper", alpha=alpha,
                          interpolation="bilinear")
        image.set_data(pixels)
        add(image)
    elif fill == "image":
        pixels = watermark.decode_picture(str(options.get("backdrop_image") or ""))
        if pixels is not None:
            image = BboxImage(_picture_box(ax, pixels.shape, str(options.get("backdrop_fit") or "cover")),
                              origin="upper", alpha=alpha, interpolation="antialiased")
            image.set_data(pixels)
            add(image)
    if hatch:
        try:
            add_patch(0.1, facecolor="none", hatch=hatch,
                      edgecolor=_colour(options, "backdrop_hatch_color", "lightgray"))
        except ValueError:
            applogger.warning("%r is not a hatch pattern: the axis' background has none.", hatch)
