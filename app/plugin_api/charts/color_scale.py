"""How values are spread over a colormap, the same choice for images, heatmaps and contours."""
from __future__ import annotations

from typing import Any

import numpy as np
from matplotlib import colors
from matplotlib.ticker import MaxNLocator
from matplotlib.ticker import LogLocator

from app.utils.logger import applogger

SCALES: tuple[str, ...] = ("linear", "log", "symlog", "power", "two-slope")

#: The options a renderer declares to offer the choice; none of them is a Matplotlib keyword.
COLOR_SCALE_OPTIONS: dict[str, Any] = {
    "color_scale": {
        "default": "linear", "type": list(SCALES), "group": "Colour scale",
        "description": (
            "How values are spread over the colormap. log: positive values by their order of magnitude; "
            "symlog: the same on both sides of zero; power: see Gamma; two-slope: each side of Centre uses "
            "half the colormap."
        ),
    },
    "color_levels": {
        "default": 0, "type": int, "min": 0, "max": 64, "group": "Colour scale",
        "description": "Linear scale: about this many bands of one colour each, at round values. 0: continuous.",
    },
    "color_gamma": {
        "default": 0.5, "type": float, "min": 0.05, "max": 10.0, "group": "Colour scale",
        "description": "power scale: below 1 spreads the low values apart, above 1 the high ones.",
    },
    "color_linthresh": {
        "default": 1.0, "type": float, "min": 0.0, "group": "Colour scale",
        "description": "symlog scale: values this close to zero stay linear.",
    },
    "color_center": {
        "default": 0.0, "type": float, "group": "Colour scale",
        "description": "two-slope scale: the value in the middle of the colormap.",
    },
}


def color_norm(values: Any, chosen: dict[str, Any], vmin: Any = None, vmax: Any = None) -> colors.Normalize | None:
    """The norm for *values* that *chosen* (the options above) asks for; None for the linear one, or when the
    data cannot take the scale asked for."""
    scale = str(chosen.get("color_scale") or "linear")
    levels = int(chosen.get("color_levels") or 0) if scale == "linear" else 0
    if scale == "linear" and levels < 2:
        return None
    data = np.asarray(values, dtype=float)
    data = data[np.isfinite(data)]
    if scale == "log":
        data = data[data > 0]
    if data.size == 0:
        applogger.warning("The %s colour scale has no value to work on; drawn linear.", scale)
        return None
    low = float(data.min() if vmin is None else vmin)
    high = float(data.max() if vmax is None else vmax)
    if levels:
        edges = MaxNLocator(levels).tick_values(low, high if high > low else low + 1.0)
        return colors.BoundaryNorm(edges, 256)
    try:
        if scale == "log":
            norm: colors.Normalize = colors.LogNorm(low, high)
        elif scale == "symlog":
            norm = colors.SymLogNorm(float(chosen.get("color_linthresh") or 1.0), vmin=low, vmax=high)
        elif scale == "power":
            norm = colors.PowerNorm(float(chosen.get("color_gamma") or 0.5), vmin=low, vmax=high)
        else:
            centre = float(chosen.get("color_center") or 0.0)
            norm = colors.TwoSlopeNorm(centre, min(low, centre - 1e-9), max(high, centre + 1e-9))
        norm(low)  # a bad range (log below zero, low above high) says so here, not while drawing
    except (ValueError, ZeroDivisionError) as error:
        applogger.warning("The %s colour scale cannot be used (%s); drawn linear.", scale, error)
        return None
    return norm


def levels_for(norm: colors.Normalize, count: int) -> np.ndarray:
    """About *count* contour bands under *norm*, with limits that read as numbers: 1 and 3 in each decade for the
    log scale, two figures for the others (the ends stay the data's own)."""
    if isinstance(norm, colors.LogNorm):
        return np.asarray(LogLocator(subs=(1.0, 3.0), numticks=max(2, count) + 1).tick_values(norm.vmin, norm.vmax))
    levels = np.asarray(norm.inverse(np.linspace(0.0, 1.0, max(1, count) + 1)), dtype=float)
    levels[1:-1] = [float(f"{value:.2g}") for value in levels[1:-1]]
    return np.unique(levels)
