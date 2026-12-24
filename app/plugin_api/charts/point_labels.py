"""The "label" role of the charts that draw one mark per row: the text of a column written at each mark.

A renderer adds "label" to its OptionalRoles and LABEL_OPTIONS (or LABEL_OPTIONS_FREE, where the x axis is no place
for them: 3D, ternary) to its Options, and calls draw() with the points it drew and texts() of the same rows.

The charts whose marks have a text of their own already (the bars, the lollipops: their value) write the label in
its place instead, and need only texts().
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

import matplotlib.dates as mdates
import numpy as np
from matplotlib.transforms import ScaledTranslation

from app.data.series_frame import SeriesFrame
from app.utils.logger import applogger

ROLE = "label"
_GROUP = "Point labels"
#: Points between a mark's centre and its label.
_GAP = 5.0
#: position: (x and y offset, horizontal and vertical alignment).
_PLACES: dict[str, tuple[float, float, str, str]] = {
    "above": (0.0, _GAP, "center", "bottom"),
    "below": (0.0, -_GAP, "center", "top"),
    "right": (_GAP, 0.0, "left", "center"),
    "left": (-_GAP, 0.0, "right", "center"),
    "center": (0.0, 0.0, "center", "center"),
}
X_AXIS = "x axis"


def _options(places: list[str], position_help: str) -> dict[str, dict[str, Any]]:
    return {
        "label_position": {"default": "above", "type": places, "group": _GROUP, "description": position_help},
        "label_rotation": {"default": None, "type": float, "min": -180.0, "max": 180.0, "group": _GROUP,
                           "description": "Angle of the point labels, in degrees. Empty: upright along the x axis, "
                                          "level elsewhere."},
        "label_fontsize": {"default": None, "type": float, "min": 1.0, "max": 72.0, "group": _GROUP,
                           "description": "Size of the point labels, in points. Empty: small, as the style has it."},
        "label_color": {"default": None, "type": str, "kind": "color", "group": _GROUP,
                        "description": "Colour of the point labels. Empty: the style's text colour."},
        "label_max": {"default": 300, "type": int, "min": 1, "max": 5000, "group": _GROUP,
                      "description": "At most this many labels per series, evenly spread over its rows."},
    }


#: The options in three dimensions and on a triangle: no x axis to write along, and Matplotlib does not turn a 3D text.
LABEL_OPTIONS_FREE = {
    name: spec for name, spec in _options(list(_PLACES), "Where each point's label is written, beside its point.").items()
    if name != "label_rotation"
}
#: The options on a plane.
LABEL_OPTIONS: dict[str, dict[str, Any]] = {
    **_options([*_PLACES, X_AXIS], "Where each point's label is written: beside its point, or at the point's x "
                                   "along the x axis."),
    "label_avoid_overlap": {
        "default": False, "type": bool, "group": _GROUP,
        "description": "Move overlapping labels apart, a thin line joining each to its point (needs adjustText; "
                       "not along the x axis)."},
}


def _text(value: Any) -> str:
    """A cell as its label: empty for a missing one, a whole number without its ".0"."""
    if value is None or value != value:  # None, NaN, NaT
        return ""
    if isinstance(value, (float, np.floating)):
        return f"{value:.0f}" if float(value).is_integer() and abs(value) < 1e15 else f"{value:g}"
    text = str(value).strip()
    return "" if text in ("<NA>", "nan", "NaT") else text


def texts(frame: SeriesFrame, keep: Any = None) -> np.ndarray | None:
    """The label of each row (of those *keep* is true for), "" for none; None when no column has the role."""
    if ROLE not in frame.columns:
        return None
    values = np.asarray(frame[ROLE], dtype=object)
    if keep is not None:
        values = values[np.asarray(keep, dtype=bool)]
    return np.array([_text(value) for value in values], dtype=object)


def _numbers(values: Any) -> np.ndarray:
    values = np.asarray(values)
    return np.asarray(mdates.date2num(values) if np.issubdtype(values.dtype, np.datetime64) else values, dtype=float)


def draw(ax: Any, points: Sequence[Any], labels: np.ndarray | None, opt: Callable[[str], Any], *,
         name: str = "") -> list[Any]:
    """Write *labels* at *points* - (x, y), or (x, y, z) on a 3D axes - and return the texts.

    *opt* gives an option's value by its name. Labels and points are the same rows in the same order.
    """
    if labels is None:
        return []
    columns = [_numbers(values) for values in points]
    if any(len(column) != len(labels) for column in columns):
        applogger.warning("Series '%s': the label column does not line up with the points, so it is ignored.", name)
        return []
    rows = np.flatnonzero(np.isfinite(np.column_stack(columns)).all(axis=1) & (labels != ""))
    most = max(int(opt("label_max") or 300), 1)
    if rows.size > most:
        applogger.info("Series '%s': %d of its %d point labels are written (Point labels: label max).",
                       name, most, rows.size)
        rows = rows[np.linspace(0, rows.size - 1, most).astype(int)]
    if not rows.size:
        return []

    position = str(opt("label_position") or "above")
    along_axis = position == X_AXIS and len(columns) == 2
    dx, dy, ha, va = (0.0, 3.0, "center", "bottom") if along_axis else _PLACES.get(position, _PLACES["above"])
    style: dict[str, Any] = {"fontsize": opt("label_fontsize") or "small", "zorder": 5}
    if len(columns) == 2:
        turn = opt("label_rotation")
        style["rotation"] = float(turn) if turn not in (None, "") else (90.0 if along_axis else 0.0)
    if opt("label_color"):
        style["color"] = opt("label_color")

    if len(columns) == 3:
        shift = ScaledTranslation(dx / 72.0, dy / 72.0, ax.figure.dpi_scale_trans)
        return [ax.text(*(column[row] for column in columns), labels[row], ha=ha, va=va,
                        transform=ax.transData + shift, **style) for row in rows]

    x, y = columns
    if not along_axis and opt("label_avoid_overlap"):
        spread = _spread(ax, x[rows], y[rows], labels[rows], style)
        if spread is not None:
            return spread
    drawn = []
    for row in rows:
        # annotation_clip: a label whose point is zoomed out of view goes with it.
        text = ax.annotate(labels[row], (x[row], 0.0 if along_axis else y[row]),
                           xycoords=ax.get_xaxis_transform() if along_axis else "data",
                           xytext=(dx, dy), textcoords="offset points", ha=ha, va=va,
                           clip_on=along_axis, annotation_clip=None if along_axis else True, **style)
        text._chartlibre_point_label = True
        drawn.append(text)
    return drawn


def _spread(ax: Any, x: np.ndarray, y: np.ndarray, labels: np.ndarray, style: dict[str, Any]) -> list[Any] | None:
    """The labels moved apart by adjustText, away from the series drawn before too; None when it is not there."""
    from app.charts.text import _adjust_text_function

    adjust_text = _adjust_text_function()
    if adjust_text is None:
        return None
    before = [text for text in ax.texts if getattr(text, "_chartlibre_point_label", False)]
    drawn = [ax.text(*place, label, ha="center", va="center", clip_on=True, **style)
             for *place, label in zip(x, y, labels)]
    for text in drawn:
        text._chartlibre_point_label = True
    try:
        adjust_text(drawn, x=x, y=y, ax=ax, objects=before or None, time_lim=1.0,
                    arrowprops={"arrowstyle": "-", "color": "#999999", "lw": 0.75})
    except Exception:
        applogger.exception("The point labels could not be moved apart; they stay on their points.")
    return drawn
