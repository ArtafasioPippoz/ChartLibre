"""Markers turned by an angle: one for the series, or a column's value at each point (the "rotation" role) -
arrows following the wind, a field's heading, a ship's course.

A series' style says how the angles read:

    "marker_rotation"   one angle for every point, when no column is mapped
    "rotation_units"    "" degrees, "radians", or "scaled": the column's lowest to highest value over one turn
    "rotation_zero"     "" an angle of 0 to the right, counterclockwise; "up" to the top, clockwise (a compass)

A marker is turned from the way it is drawn. The arrow (markers.ARROW) is drawn pointing right, and with a compass
zero it points up at 0. A point whose angle is no number keeps the marker as drawn, and so does the legend.

matplotlib has one marker for all of a scatter's points, so the turned ones are given to the collection as a path
each, shared by the points whose angle rounds to the same degree: at most 360 paths, with the colours, sizes and
picking of a plain scatter.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import numpy as np
from matplotlib import rcParams
from matplotlib.collections import PathCollection
from matplotlib.legend import Legend
from matplotlib.legend_handler import HandlerPathCollection
from matplotlib.markers import MarkerStyle
from matplotlib.path import Path
from matplotlib.transforms import Affine2D

from app.plugin_api.charts.markers import ARROW
from app.utils.coercion import to_numbers

RADIANS, SCALED = "radians", "scaled"
UP = "up"


def turns(column: Any, style: Mapping[str, Any], count: int) -> np.ndarray | None:
    """The degrees, counterclockwise, to turn each of *count* markers; None when the series turns none.

    *column* is the rotation role's values for the points, or None when it is not mapped.
    """
    units = str(style.get("rotation_units") or "").strip().lower()
    up = str(style.get("rotation_zero") or "").strip().lower() == UP
    arrow = str(style.get("marker") or "").strip() == ARROW
    if column is None:
        try:
            constant = float(style["marker_rotation"])
        except (KeyError, TypeError, ValueError):
            if not (up and arrow):  # nothing asked: only the compass arrow has somewhere else to point at 0
                return None
            constant = 0.0
        values = np.full(count, constant, dtype=float)
    else:
        values = np.asarray(to_numbers(column), dtype=float)
    finite = np.isfinite(values)
    if column is not None and units == SCALED:
        low, high = (values[finite].min(), values[finite].max()) if finite.any() else (0.0, 0.0)
        degrees = (values - low) * (360.0 / (high - low) if high > low else 0.0)
    else:
        degrees = np.degrees(values) if units == RADIANS else values
    if up:
        degrees = (90.0 if arrow else 0.0) - degrees
    return np.where(finite, degrees, 0.0)


class TurnedPoints(PathCollection):
    """A scatter's points once each has been turned; *unrotated* is the marker the legend shows."""

    unrotated: Path


class _AsDrawn(HandlerPathCollection):
    def create_collection(self, orig_handle: Any, sizes: Any, offsets: Any, offset_transform: Any) -> Any:
        return PathCollection([orig_handle.unrotated], sizes=sizes, offsets=offsets,
                              offset_transform=offset_transform)


Legend.update_default_handler_map({TurnedPoints: _AsDrawn()})


def turn_points(collection: PathCollection, degrees: np.ndarray, marker: Any = None) -> None:
    """Turn each point of a scatter, drawn with *marker*, by its angle (degrees, counterclockwise): one angle for
    every position the scatter was given, those it draws nothing at too (no finite value) - it keeps their places."""
    style = MarkerStyle(rcParams["scatter.marker"] if marker is None else marker)
    path = style.get_path().transformed(style.get_transform())
    steps = np.rint(np.asarray(degrees, dtype=float)).astype(int) % 360
    if len(steps) != len(collection.get_offsets()) or not len(steps):
        return  # not an angle for each position: better unturned than turned by another point's angle
    turned = {step: path.transformed(Affine2D().rotate_deg(step)) for step in set(steps.tolist())}
    collection.__class__ = TurnedPoints
    collection.unrotated = path  # type: ignore[attr-defined]
    collection.set_paths([turned[step] for step in steps.tolist()])
