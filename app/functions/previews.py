"""The small picture of a function: its values over the range worth seeing, for the function picker to draw.

Numbers only, no Qt: app.widgets.function_picker makes the pixmap, when its row is first seen.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import numpy as np

#: The values along x of a curve, and along each side of a surface.
CURVE_POINTS, SURFACE_POINTS = 120, 32
#: Where an entry says no range of its own.
_ANYWHERE = (-5.0, 5.0, -5.0, 5.0)
#: And for one with nothing to see at x < 0.
_POSITIVE = (0.02, 8.0)
#: The fit's functions whose shape is elsewhere: the range, and the values where the starting ones hide it.
_SHAPES: dict[str, tuple[tuple[float, float], tuple[float, ...] | None]] = {
    "Arrhenius Kelvin": ((300.0, 6000.0), None),
    "Beta PDF scaled": ((-0.2, 1.2), None),
    "Beta CDF scaled": ((-0.2, 1.2), None),
    "Dose response power": (_POSITIVE, (1.0, 0.0, 2.0, 0.0)),
    "Eckerle4 (NIST, higher difficulty)": ((450.0, 550.0), None),
    "Gauss3 (NIST, average difficulty)": ((0.0, 250.0), None),
    "Michaelis-Menten": (_POSITIVE, None),
    "Misra1a (NIST, lower difficulty)": ((0.0, 5000.0), None),
    "Poisson yield": ((0.0, 400.0), None),
    "Power law": (_POSITIVE, (1.0, 2.0, 0.0)),
}


def is_numerical(payload: Mapping[str, Any]) -> bool:
    """Whether the function's values come from a routine or Python code, not from a formula SymPy works on.

    *payload* is a catalogue's: the library's functions, the project's (_sympy_stored), the user's classes.
    """
    from app.functions import library

    if payload.get("_sympy_stored"):
        kind, code = str(payload.get("source_type", "")), str(payload.get("code_string", ""))
    else:
        entry = library.get(str(payload.get("name", ""))) or {}
        kind, code = str(entry.get("kind", "code")), str(entry.get("code", ""))
    return kind.lower() == "code" or any(name in library.ROUTINES for name in library.called_names(code))


def sample(payload: Mapping[str, Any]) -> np.ndarray | None:
    """The function at its starting values, or others that show its shape better.

    A row of numbers for a curve, a square of them for a surface.

    None where there is nothing to draw: Python code of the project or of the user, which is never run for a
    picture, and a formula that calls it.
    """
    from app.functions import library

    seen: tuple[float, ...] = _ANYWHERE
    if payload.get("_sympy_stored"):
        if str(payload.get("source_type", "")).lower() == "code":
            return None
        entry: Mapping[str, Any] = {
            "name": payload["name"], "kind": "expression", "code": str(payload["code_string"]).replace("^", "**"),
            "params": list(payload["params"]), "ndim": int(payload.get("ndim", 1))}
        values = payload["p0"]
    else:
        found = library.get(str(payload.get("name", "")))
        if found is None:
            return None
        entry = found
        seen, values = _shape(found)
    if len(seen) == 2:
        seen = (*seen, *seen)
    function, given = library.numeric(entry), np.asarray(values, dtype=float)
    with np.errstate(all="ignore"):
        if int(entry.get("ndim", 1)) == 1:
            drawn = np.asarray(function(np.linspace(seen[0], seen[1], CURVE_POINTS), given), dtype=float)
            if seen is _ANYWHERE and _is_flat(drawn[:CURVE_POINTS // 2], drawn):  # a function of x > 0
                drawn = np.asarray(function(np.linspace(*_POSITIVE, CURVE_POINTS), given), dtype=float)
        else:
            x, y = np.meshgrid(np.linspace(seen[0], seen[1], SURFACE_POINTS),
                               np.linspace(seen[2], seen[3], SURFACE_POINTS))
            drawn = np.asarray(function(x.ravel(), y.ravel(), given), dtype=float).reshape(x.shape)
    return drawn if np.isfinite(drawn).sum() > 1 else None


def _shape(entry: Mapping[str, Any]) -> tuple[tuple[float, ...], Any]:
    """The range a library function is pictured over, and its parameters' values."""
    if seen := entry.get("plane") or entry.get("range"):
        return tuple(seen), entry["values"]
    params = list(entry["params"])
    if len(params) > 2 and params == [f"c{power}" for power in range(len(params))]:
        # A polynomial starts as the line y = x: its Chebyshev one shows every turn the degree allows.
        return (-1.0, 1.0), np.polynomial.chebyshev.cheb2poly([0.0] * (len(params) - 1) + [1.0])
    over, values = _SHAPES.get(str(entry["name"]), (_ANYWHERE, None))
    return over, entry["values"] if values is None else values


def _is_flat(part: np.ndarray, whole: np.ndarray) -> bool:
    """Whether *part* of a curve hardly moves beside the whole of it, or is not there at all."""
    part, whole = part[np.isfinite(part)], whole[np.isfinite(whole)]
    return part.size < 2 or whole.size < 2 or bool(np.ptp(part) <= 0.01 * np.ptp(whole))


def scaled(values: np.ndarray) -> np.ndarray:
    """*values* from 0 to 1, a pole cut at what the rest of them reaches; NaN stays NaN."""
    finite = values[np.isfinite(values)]
    low, high = float(finite.min()), float(finite.max())
    inner_low, inner_high = (float(v) for v in np.percentile(finite, (4, 96)))
    room = 2 * (inner_high - inner_low)
    if room > 0:
        low, high = max(low, inner_low - room), min(high, inner_high + room)
    if high - low <= 1e-12 * max(abs(high), 1.0):
        return np.where(np.isfinite(values), 0.5, np.nan)
    return np.clip((values - low) / (high - low), 0.0, 1.0)
