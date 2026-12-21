"""f(x, y): the operators of a surface - partial derivatives, Laplacian, Hessian, the divergence and the curl of a
field it is one component of - as formulas, and as values on a grid; and its critical points."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np
import sympy as sp

from app.analysis import symbolic_calculus as symbolic

DX, DY, DXX, DYY, DXY = "dx", "dy", "dxx", "dyy", "dxy"
GRADIENT, LAPLACIAN, HESSIAN, DIVERGENCE, CURL = "gradient", "laplacian", "hessian", "divergence", "curl"
#: The operators, and how each is written.
OPERATORS: dict[str, str] = {
    DX: "∂f/∂x", DY: "∂f/∂y", DXX: "∂²f/∂x²", DYY: "∂²f/∂y²", DXY: "∂²f/∂x∂y",
    GRADIENT: "|∇f|", LAPLACIAN: "∇²f", HESSIAN: "det H", DIVERGENCE: "∇·(f, v)", CURL: "∇×(f, v)",
}
#: Of a field (f, v): they need its other component.
FIELD_OPERATORS = (DIVERGENCE, CURL)
MAX_CRITICAL = 50


@dataclass(frozen=True, slots=True)
class CriticalPoint:
    x: float
    y: float
    z: float
    #: maximum, minimum, saddle, or undecided (det H = 0: the second derivatives do not tell).
    kind: str


def _apply(operator: str, f, v, d):  # noqa: ANN001, ANN202 - a formula or a grid, *d* its derivative
    if operator in (DX, DY):
        return d(f, operator[1])
    if operator in (DXX, DYY, DXY):
        return d(d(f, operator[1]), operator[2])
    if operator == GRADIENT:
        return (d(f, "x") ** 2 + d(f, "y") ** 2) ** (sp.S.Half if isinstance(f, sp.Basic) else 0.5)
    if operator == LAPLACIAN:
        return d(d(f, "x"), "x") + d(d(f, "y"), "y")
    if operator == HESSIAN:
        return d(d(f, "x"), "x") * d(d(f, "y"), "y") - d(d(f, "x"), "y") ** 2
    if operator == DIVERGENCE:
        return d(f, "x") + d(v, "y")
    if operator == CURL:  # the z component, the only one of a plane field
        return d(v, "x") - d(f, "y")
    raise ValueError(f"Unknown operator: {operator}")


def formula(operator: str, expression: str, parameters: Sequence[str], *, other: str = "", readable: bool = False,
            functions: symbolic.Functions | None = None) -> str:
    """*operator* of f(x, y) as text; *other* is v(x, y), for the divergence and the curl of (f, v).
    *readable*: without the library's numerical guards - to read, not to compute with."""
    def read(text: str) -> sp.Expr:
        return symbolic.real(symbolic.parse(
            symbolic.written(text, parameters, functions=functions) if readable else text, parameters, functions)[0])

    if operator in FIELD_OPERATORS and not other.strip():
        raise ValueError("The divergence and the curl need the field's other component, v(x, y).")
    result = _apply(operator, read(expression), read(other) if operator in FIELD_OPERATORS else None,
                    lambda expr, name: symbolic.differentiated(expr, sp.Symbol(name, real=True)))
    return symbolic.simpler(result)


def on_grid(operator: str, x_grid: np.ndarray, y_grid: np.ndarray, z_grid: np.ndarray,
            v_grid: np.ndarray | None = None) -> np.ndarray:
    """*operator* of the gridded surface, by central differences."""
    x_axis, y_axis = x_grid[0, :], y_grid[:, 0]
    if min(x_axis.size, y_axis.size) < 3:
        raise ValueError("The grid needs at least 3 x values and 3 y values.")

    def d(grid: np.ndarray, name: str) -> np.ndarray:
        with np.errstate(invalid="ignore"):
            return np.gradient(grid, x_axis if name == "x" else y_axis, axis=1 if name == "x" else 0, edge_order=2)

    return np.asarray(_apply(operator, z_grid, v_grid, d), dtype=float)


def critical_points(expression: str, parameters: Sequence[str], values: Mapping[str, float],
                    x_range: tuple[float, float], y_range: tuple[float, float], *,
                    functions: symbolic.Functions | None = None) -> tuple[tuple[CriticalPoint, ...], bool]:
    """Where the gradient of f(x, y) is zero in the rectangle - Newton's method from a grid of starts - and
    whether that is all: False for more than MAX_CRITICAL, as a ridge or a valley floor has."""
    from app.functions import library

    expr, _x, symbols = symbolic.parse(expression, parameters, functions)
    expr = symbolic.real(symbolic.with_values(expr, symbols, values))
    x, y = sp.symbols("x y", real=True)
    fx, fy = (symbolic.smooth(sp.diff(expr, s)) for s in (x, y))
    parts = [expr, fx, fy, *(symbolic.smooth(sp.diff(a, b)) for a, b in ((fx, x), (fx, y), (fy, y)))]
    numeric = sp.lambdify((x, y), [symbolic.exact(part) for part in parts], modules=library.NUMPY_MODULES)

    def at(px: np.ndarray, py: np.ndarray) -> list[np.ndarray]:
        with np.errstate(all="ignore"):
            return [np.broadcast_to(np.asarray(part, dtype=float), px.shape) for part in numeric(px, py)]

    wide, high = x_range[1] - x_range[0], y_range[1] - y_range[0]
    px, py = (grid.ravel() for grid in np.meshgrid(np.linspace(*x_range, 31), np.linspace(*y_range, 31)))
    _f, gx, gy, *_rest = at(px, py)
    steep = np.hypot(gx, gy)
    scale = float(np.nanmax(steep[np.isfinite(steep)], initial=0.0))
    if scale == 0.0:
        return (), True  # flat: no point stands out
    with np.errstate(all="ignore"):
        for _ in range(80):
            _f, gx, gy, xx, xy, yy = at(px, py)
            # H⁻¹g, by least squares: where H is singular - along a valley floor - the step across it only.
            size = xx ** 2 + yy ** 2 + 2 * xy ** 2
            a, b, c = xx ** 2 + xy ** 2 + 1e-12 * size, xy * (xx + yy), yy ** 2 + xy ** 2 + 1e-12 * size
            r, q, det = xx * gx + xy * gy, xy * gx + yy * gy, a * c - b ** 2
            moves = (c * r - b * q) / det, (a * q - b * r) / det
            # Not further than a tenth of the rectangle at once: Newton's method leaps near a flat point.
            length = np.maximum(1.0, 10.0 * np.maximum(np.abs(moves[0]) / wide, np.abs(moves[1]) / high))
            dx, dy = (np.where(np.isfinite(move / length), move / length, 0.0) for move in moves)
            px, py = px - dx, py - dy
        f, gx, gy, xx, xy, yy = at(px, py)
        inside = (np.abs(px - sum(x_range) / 2) <= wide * 0.5000001) & (np.abs(py - sum(y_range) / 2)
                                                                        <= high * 0.5000001)
        # Newton's last step tiny too: far out on a bell's tail the gradient is small, but no point is there.
        good = inside & (np.hypot(gx, gy) < 1e-9 * scale) & (np.abs(dx) < 1e-5 * wide) & (np.abs(dy) < 1e-5 * high)
    found: list[CriticalPoint] = []
    for index in np.flatnonzero(good):
        if any(abs(px[index] - point.x) < 1e-3 * wide and abs(py[index] - point.y) < 1e-3 * high for point in found):
            continue
        det, size = xx[index] * yy[index] - xy[index] ** 2, xx[index] ** 2 + yy[index] ** 2 + 2 * xy[index] ** 2
        kind = "undecided" if abs(det) <= 1e-6 * size or size == 0.0 else "saddle" if det < 0 else \
            "minimum" if xx[index] > 0 else "maximum"
        found.append(CriticalPoint(float(px[index]), float(py[index]), float(f[index]), kind))
        if len(found) > MAX_CRITICAL:
            return tuple(found[:MAX_CRITICAL]), False
    flat = [point for point in found if point.kind == "undecided"]
    if len(flat) >= 10:  # a line of them, met where the starts happened to lead: no point of its own
        return tuple(point for point in found if point.kind != "undecided"), False
    return tuple(sorted(found, key=lambda point: (round(point.x, 6), round(point.y, 6)))), True
