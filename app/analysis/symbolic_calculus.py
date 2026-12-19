"""Derivatives and integrals of a stored function's expression, exact - SymPy's, not a finite difference.

A series drawn from a stored function (app.data_operations.sympy_store) has a formula, not only points: its
derivative is a formula too, d/dx (a*x**2) = 2*a*x, with no window, no noise and no edge effect. The
expression is read with the parameters as symbols, so the result is a function of the same parameters -
stored beside the first one, it draws for any of their values.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.functions import safe_formula
from collections.abc import Mapping, Sequence

import numpy as np
import sympy as sp

#: The project's functions by name, for the calls in an expression (set by the caller for one calculation).
Functions = Mapping[str, Mapping]


def parse(expression: str, parameters: Sequence[str], functions: Functions | None = None,
           ) -> tuple[sp.Expr, sp.Symbol, list[sp.Symbol]]:
    from app.functions import library

    x = sp.Symbol("x")
    symbols = [sp.Symbol(name) for name in parameters]
    local = library.sympy_locals(list(parameters), code=str(expression), functions=functions)
    return safe_formula.sympify(str(expression).replace("^", "**"), locals=local), x, symbols


def exact(result: sp.Expr) -> sp.Expr:
    """*result*, when it is a formula; ValueError when part of it is not (a code function's derivative)."""
    if result.has(sp.Derivative) or any(isinstance(f, sp.core.function.AppliedUndef)
                                        for f in result.atoms(sp.Function)):
        raise ValueError("Part of the function is code, not a formula: no exact result.")
    return result


def derivative(expression: str, parameters: Sequence[str], order: int = 1, *,
               functions: Functions | None = None) -> str:
    """The *order*-th derivative of the expression in x, simplified, as text sympify reads back."""
    expr, x, _symbols = parse(expression, parameters, functions)
    return str(exact(sp.simplify(smooth(sp.diff(expr, x, int(order))))))


def smooth(expr: sp.Expr) -> sp.Expr:
    """*expr* without the Dirac deltas the derivative of a kink (Max, pos) leaves: zero everywhere but there."""
    return expr.replace(sp.DiracDelta, lambda *_args: sp.S.Zero)


def _number(expr: sp.Expr, x: sp.Symbol, point: float) -> float:
    """*expr* at *point*, computed as it is drawn (NumPy, the guards' own); nan where it is not a real number."""
    from app.functions import library

    with np.errstate(all="ignore"):
        value = np.asarray(sp.lambdify(x, expr, modules=library.NUMPY_MODULES)(np.float64(point)))
    if np.iscomplexobj(value):
        value = np.where(np.abs(value.imag) < 1e-12, value.real, np.nan)
    return float(value)


def _real_logs(primitive: sp.Expr, x: sp.Symbol, start: sp.Expr) -> sp.Expr:
    """1/(x - 1) integrates to log(x - 1), complex left of 1: log|x - 1| when *start* is there."""
    if not sp.N(primitive.subs(x, start)).has(sp.I):
        return primitive
    return primitive.replace(sp.log, lambda arg: sp.log(sp.Abs(arg)) if arg.has(x) else sp.log(arg))


def _is_tiny(expr: sp.Expr) -> bool:
    return bool(expr.is_Float) and 0 < float(expr) <= 1e-6


def _unguarded(expr: sp.Expr) -> sp.Expr:
    """*expr* without Max(1e-12, u), which keeps a log or a power off zero: u. A Max(0, u) is the formula's own."""
    def bare(*args: sp.Expr) -> sp.Expr:
        rest = [arg for arg in args if not _is_tiny(arg)]
        return rest[0] if len(rest) == 1 else sp.Max(*args)

    return expr.replace(sp.Max, bare)


def _whole_floats(expr: sp.Expr) -> sp.Expr:
    """1.0 as 1 and 0.5 as 1/2; any other decimal as it is."""
    return expr.xreplace({number: sp.Rational(int(number * 2), 2) for number in expr.atoms(sp.Float)
                          if float(number) * 2 == int(number * 2)})


def written(expression: str, parameters: Sequence[str], *, order: int = 0, integral_from: float | None = None,
            times: int = 1, functions: Functions | None = None) -> str:
    """The formula to read, not to compute with: f, its *order*-th derivative, or its integral from
    *integral_from* (*times* over) - without the guards, so d/dx K*x**(1/n) has no Heaviside and no Max."""
    from app.functions import library

    expr, x, symbols = parse(expression, parameters, functions)
    bare = _unguarded(expr)
    # What a guard keeps positive is taken as positive: SymPy then writes one case instead of several.
    guarded = {arg for part in expr.atoms(library.GUARDS["pos"]) for arg in part.args}
    if any(_is_tiny(arg) for part in expr.atoms(sp.Max) if x in part.args for arg in part.args):
        guarded.add(x)
    positive = {symbol: sp.Symbol(symbol.name, positive=True) for symbol in (x, *symbols) if symbol in guarded}
    bare = bare.replace(lambda part: isinstance(part, tuple(library.GUARDS.values())), lambda part: part.args[0])
    bare, x = _whole_floats(bare.xreplace(positive)), positive.get(x, x)
    if order:
        bare = sp.simplify(smooth(sp.diff(bare, x, int(order))))
    if integral_from is not None:
        start = _whole_floats(sp.Float(integral_from))
        for _ in range(max(1, int(times))):
            primitive = sp.integrate(bare, x)
            if primitive.has(sp.Integral):
                raise ValueError(f"No closed-form integral of {expression}.")
            primitive = _real_logs(primitive, x, start)
            at_start = primitive.subs(x, start)
            if at_start.has(sp.nan, sp.zoo, sp.oo, -sp.oo):
                at_start = sp.limit(primitive, x, start, "+")
            bare = sp.simplify(primitive - at_start)
    return str(exact(bare))


def _far(expr: sp.Expr, x: sp.Symbol, point: sp.Expr) -> sp.Expr:
    """*expr* as it is far towards *point* (±oo): each Max or Min is the argument that wins there - SymPy
    has no limit of a Max, and the library's formulas guard their domain with it."""
    far = sp.Float(1e9) if point == sp.oo else sp.Float(-1e9)

    def winner(choose):
        return lambda *args: choose(args, key=lambda arg: _number(arg, x, float(far)))

    return expr.replace(sp.Max, winner(max)).replace(sp.Min, winner(min))


def antiderivative(expression: str, parameters: Sequence[str], start: float, *, order: int = 1,
                   functions: Functions | None = None) -> str:
    """The integral from *start* to x, as text: F(x) - F(start) - *order* times over for the repeated integral.

    ValueError when SymPy finds no closed form.
    """
    expr, x, _symbols = parse(expression, parameters, functions)
    for _ in range(max(1, int(order))):
        primitive = exact(sp.integrate(expr, x))
        if primitive.has(sp.Integral):
            raise ValueError(f"No closed-form integral of {expression}.")
        primitive = _real_logs(primitive, x, sp.Float(start))
        expr = sp.simplify(primitive - primitive.subs(x, sp.Float(start)))
    return str(expr)


def definite(expression: str, parameters: Sequence[str], values: Mapping[str, float], start: float,
             stop: float, *, functions: Functions | None = None) -> tuple[float, str]:
    """The area from *start* to *stop* for these parameter values: (the number, the integral's exact form)."""
    expr, x, symbols = parse(expression, parameters, functions)
    integral = exact(sp.integrate(expr, (x, sp.Float(start), sp.Float(stop))))
    if integral.has(sp.Integral):
        raise ValueError(f"No closed-form integral of {expression}.")
    number = integral.subs({symbol: float(values.get(str(symbol), 1.0)) for symbol in symbols})
    return float(sp.N(number)), str(sp.simplify(sp.integrate(expr, (x, sp.Symbol("a_"), sp.Symbol("b_")))))


def evaluate(expression: str, parameters: Sequence[str], values: Mapping[str, float], x: np.ndarray, *,
             functions: Functions | None = None) -> np.ndarray:
    """The expression at each x, for these parameter values."""
    from app.functions import library

    expr, x_symbol, symbols = parse(expression, parameters, functions)
    numeric = sp.lambdify((x_symbol, *symbols), expr, modules=library.NUMPY_MODULES)
    result = numeric(np.asarray(x, dtype=float), *(float(values.get(str(s), 1.0)) for s in symbols))
    return np.broadcast_to(np.asarray(result, dtype=float), np.shape(x)).copy()


# --- f(x, y): the gradient and the double integral ------------------------------------------------------------

def partials(expression: str, parameters: Sequence[str], *, functions: Functions | None = None) -> tuple[str, str]:
    """df/dx and df/dy of f(x, y), simplified, as text."""
    expr, x, _symbols = parse(expression, parameters, functions)
    y = sp.Symbol("y")
    return (str(exact(sp.simplify(sp.diff(expr, x)))), str(exact(sp.simplify(sp.diff(expr, y)))))


def gradient_magnitude(expression: str, parameters: Sequence[str], *, functions: Functions | None = None) -> str:
    """|grad f| = sqrt(fx**2 + fy**2) of f(x, y), as text."""
    fx, fy = partials(expression, parameters, functions=functions)
    return str(sp.simplify(sp.sqrt(safe_formula.sympify(fx, locals={"x": sp.Symbol("x"), "y": sp.Symbol("y")}) ** 2
                                   + safe_formula.sympify(fy, locals={"x": sp.Symbol("x"), "y": sp.Symbol("y")}) ** 2)))


def double_definite(expression: str, parameters: Sequence[str], values: Mapping[str, float],
                    x_range: tuple[float, float], y_range: tuple[float, float], *,
                    functions: Functions | None = None) -> tuple[float, str]:
    """The volume under f(x, y) over the rectangle: (the number, the double integral's exact form)."""
    expr, x, symbols = parse(expression, parameters, functions)
    y = sp.Symbol("y")
    integral = exact(sp.integrate(expr, (x, sp.Float(x_range[0]), sp.Float(x_range[1])),
                                (y, sp.Float(y_range[0]), sp.Float(y_range[1]))))
    if integral.has(sp.Integral):
        raise ValueError(f"No closed-form integral of {expression}.")
    number = integral.subs({symbol: float(values.get(str(symbol), 1.0)) for symbol in symbols})
    general = sp.integrate(expr, (x, sp.Symbol("a_"), sp.Symbol("b_")), (y, sp.Symbol("c_"), sp.Symbol("d_")))
    return float(sp.N(number)), str(sp.simplify(general))


def evaluate2d(expression: str, parameters: Sequence[str], values: Mapping[str, float], x: np.ndarray,
               y: np.ndarray, *, functions: Functions | None = None) -> np.ndarray:
    """f(x, y) at each (x, y) pair, for these parameter values."""
    from app.functions import library

    expr, x_symbol, symbols = parse(expression, parameters, functions)
    numeric = sp.lambdify((x_symbol, sp.Symbol("y"), *symbols), expr, modules=library.NUMPY_MODULES)
    result = numeric(np.asarray(x, dtype=float), np.asarray(y, dtype=float),
                     *(float(values.get(str(s), 1.0)) for s in symbols))
    return np.broadcast_to(np.asarray(result, dtype=float), np.shape(x)).copy()


# --- Function study: domain, zeros, limits, extrema, inflections ----------------------------------------------

@dataclass(frozen=True, slots=True)
class Symmetry:
    """How f repeats itself, over all x and not only the interval; the axes and centres are the interval's."""

    #: "even", "odd", "both" (f = 0) or "" for neither.
    parity: str
    #: The period as SymPy writes it and its value; None: not periodic.
    period: tuple[str, float] | None
    #: f(x + T/2) = -f(x).
    half_wave: bool
    #: The c with f(c - t) = f(c + t).
    axes: tuple[float, ...]
    #: The (c, d) with f(c - t) + f(c + t) = 2d.
    centres: tuple[tuple[float, float], ...]


@dataclass(frozen=True, slots=True)
class Study:
    """What SymPy found about f on [start, stop]; each part says "not found" rather than fail the others."""

    domain: str
    #: (x, f(x), kind) - kind: zero, maximum, minimum, stationary (a flat inflection), inflection.
    points: tuple[tuple[float, float, str], ...]
    #: Label -> its value as text: "x -> +oo": "0", "x -> 2 (from the left)": "oo"...
    limits: dict[str, str]
    #: Said when the function oscillates too much to list every point.
    note: str = ""
    #: (kind - vertical, horizontal, oblique -, its equation, where: "x -> +oo", "x -> 2 (left)"...).
    asymptotes: tuple[tuple[str, str, str], ...] = ()
    #: False when SymPy could not be asked for every limit: no asymptote listed is then not "there is none".
    asymptotes_complete: bool = True
    symmetry: Symmetry | None = None


#: A periodic function has as many roots as periods: past this many, SymPy is not asked and the list is cut.
MANY_ROOTS = 40
MAX_POINTS_PER_KIND = 100
MAX_SINGULARITIES = 20


def _grid_roots(expr: sp.Expr, x: sp.Symbol, start: float, stop: float) -> list[float]:
    """The real roots of *expr* in [start, stop] from the sign changes of a fine grid (and its exact zeros)."""
    from scipy.optimize import brentq

    from app.functions import library

    numeric = sp.lambdify(x, expr, modules=library.NUMPY_MODULES)  # pos, nz, safe, finite: the guards' own
    grid = np.linspace(start, stop, 4001)
    with np.errstate(all="ignore"):
        values = np.broadcast_to(np.asarray(numeric(grid), dtype=float), grid.shape)
    roots = []
    for index, (left, right) in enumerate(zip(grid[:-1], grid[1:])):
        f_left, f_right = values[index], values[index + 1]
        if np.isfinite(f_left) and np.isfinite(f_right) and f_left * f_right < 0:
            roots.append(float(brentq(lambda t: float(numeric(t)), left, right)))
    # A zero the grid falls on - not a stretch of them (the flat part a Max leaves), which has no root to list.
    for index in np.flatnonzero(values == 0.0):
        near = values[max(0, index - 1):index + 2]
        if np.count_nonzero(near == 0.0) == 1:
            roots.append(float(grid[index]))
    return sorted(set(roots))


def _roots(expr: sp.Expr, x: sp.Symbol, start: float, stop: float) -> tuple[list[float], bool]:
    """The real roots of *expr* in [start, stop], and whether the list was cut: SymPy's solveset when there are
    few of them and the function is a polynomial or a fraction (it finds a double root too, which has
    no sign change), else the sign changes of a fine grid."""
    roots = _grid_roots(expr, x, start, stop)
    if len(roots) > MANY_ROOTS:
        return roots[:MAX_POINTS_PER_KIND], len(roots) > MAX_POINTS_PER_KIND
    if not (expr.is_polynomial(x) or expr.is_rational_function(x)):
        return roots, False  # solveset may never return on a sum of trigonometric terms: the grid is enough
    try:
        found = sp.solveset(expr, x, sp.Interval(sp.Float(start), sp.Float(stop)))
        if isinstance(found, sp.FiniteSet):
            numbers = [complex(sp.N(root)) for root in found if root.is_real is not False]
            return sorted({root.real for root in numbers if abs(root.imag) < 1e-12}), False
    except Exception:  # noqa: BLE001 - SymPy fails in many ways (NoConvergence...): the grid's roots then
        pass
    return roots, False


def _limit_text(value: sp.Basic) -> str:
    """A limit as the study says it: an oscillation is said so, not as SymPy's AccumBounds(-1, 1)."""
    if value.has(sp.I, sp.nan, sp.zoo):
        return "not defined"
    if isinstance(value, sp.AccumBounds):
        if value.min == -sp.oo and value.max == sp.oo:
            return "no limit (it oscillates without bound)"
        return f"no limit (it oscillates between {value.min} and {value.max})"
    return str(value)


def _end_asymptote(expr: sp.Expr, x: sp.Symbol, point: sp.Expr, value: sp.Expr) -> tuple[str, str] | None:
    """The horizontal or oblique asymptote towards *point* (±oo), where f tends to *value*: (kind, equation)."""
    if value.is_finite and value.is_real:
        return "horizontal", f"y = {float(value):.6g}"
    if value not in (sp.oo, -sp.oo):
        return None
    slope = sp.limit(expr / x, x, point)
    if not (slope.is_finite and slope.is_real) or abs(float(slope)) < 1e-12:
        return None  # faster than a line, or slower (a logarithm, a root)
    offset = sp.limit(sp.simplify(expr - slope * x), x, point)
    if not (offset.is_finite and offset.is_real):
        return None
    m, q = float(slope), float(offset)
    start = {1.0: "x", -1.0: "-x"}.get(m, f"{m:.6g}*x")
    return "oblique", f"y = {start}" + (f" {'+' if q > 0 else '-'} {abs(q):.6g}" if abs(q) > 1e-12 else "")


def _symmetry(expr: sp.Expr, x: sp.Symbol, start: float, stop: float, candidates: Sequence[float],
              is_line: bool) -> Symmetry:
    """Parity, period, axes and centres: each checked on f's values at many distances, near and far.

    By value, not by simplify(f(-x) - f(x)), which may not return. An axis or a centre can only be at a
    stationary point, an inflection, a zero or a singularity: those *candidates* are tried.
    """
    from app.functions import library

    numeric = sp.lambdify(x, expr, modules=library.NUMPY_MODULES)

    def f(at: np.ndarray) -> np.ndarray:
        with np.errstate(all="ignore"):
            value = np.broadcast_to(np.asarray(numeric(at)), at.shape)
        if np.iscomplexobj(value):
            value = np.where(np.abs(value.imag) < 1e-12, value.real, np.nan)
        return np.asarray(value, dtype=float)

    span = (stop - start) or 1.0
    # Irregular distances: none a multiple of a period, or of the spacing of a grid.
    distances = span * np.geomspace(1.2345e-3, 2.71828, 157)

    def same(left: np.ndarray, right: np.ndarray) -> bool:
        """left = right wherever either is a number - and defined at the same places."""
        good = np.isfinite(left) & np.isfinite(right)
        if np.count_nonzero(good) < 20 or not np.array_equal(np.isnan(left), np.isnan(right)):
            return False
        left, right = left[good], right[good]
        size = np.abs(left) + np.abs(right)
        return bool(np.all(np.abs(left - right) <= 1e-7 * size + 1e-8 * np.median(size)))

    right, left = f(distances), f(-distances)
    even, odd = same(left, right), same(left, -right)
    parity = "both" if even and odd else "even" if even else "odd" if odd else ""

    period, half_wave = None, False
    if expr.has(sp.functions.elementary.trigonometric.TrigonometricFunction):
        try:
            found = sp.periodicity(_whole_floats(expr), x)
        except Exception:  # noqa: BLE001 - SymPy fails in many ways: no period said
            found = None
        if found is not None and found.is_number and float(found) > 0:
            length = float(found)
            at = start + distances
            if same(f(at), f(at + length)):
                # SymPy's is a period, not always the shortest: 2*pi for sin(x)**2, which repeats every pi.
                parts = next((n for n in range(24, 1, -1) if same(f(at), f(at + length / n))), 1)
                found, length = sp.nsimplify(found) / parts, length / parts
                period, half_wave = (str(found), length), same(f(at), -f(at + length / 2.0))

    axes: list[float] = []
    centres: list[tuple[float, float]] = []
    values = f(np.linspace(start, stop, 101))
    flat = np.nanmax(values) == np.nanmin(values) if np.isfinite(values).any() else True
    for c in () if is_line or flat else sorted(candidates):
        if any(abs(c - other) < 1e-6 * span for other in (*axes, *(point[0] for point in centres))):
            continue
        before, after = f(c - distances), f(c + distances)
        if same(before, after):
            axes.append(float(c))
            continue
        half_sum = (before + after) / 2.0
        if np.isfinite(half_sum).any():
            middle = float(np.median(half_sum[np.isfinite(half_sum)]))
            if same(before - middle, middle - after):
                centres.append((float(c), middle))
    return Symmetry(parity, period, half_wave, tuple(axes), tuple(centres))


def with_values(expr: sp.Expr, symbols: Sequence[sp.Symbol], values: Mapping[str, float]) -> sp.Expr:
    """*expr* for these parameter values, without the numerical guards."""
    from app.functions import library

    expr = expr.subs({symbol: sp.Float(float(values.get(str(symbol), 1.0))) for symbol in symbols})
    # pos(2.0), a guard of a parameter's value: that number, or a limit keeps it unworked (oo**(1/pos(2))).
    guards = tuple(library.GUARDS.values())
    expr = expr.replace(lambda part: isinstance(part, guards) and part.is_number,
                        lambda part: sp.Float(_number(part, sp.Symbol("x"), 0.0)))
    return _unguarded(expr)


def study(expression: str, parameters: Sequence[str], values: Mapping[str, float], start: float, stop: float, *,
          functions: Functions | None = None) -> Study:
    """Domain, zeros, limits (at infinity and at the singularities), maxima, minima and inflections of the
    expression in x, for these parameter values, between *start* and *stop*."""
    expr, x_plain, symbols = parse(expression, parameters, functions)
    x = sp.Symbol("x", real=True)
    expr = exact(with_values(expr, symbols, values).subs(x_plain, x))
    interval = sp.Interval(sp.Float(start), sp.Float(stop))
    try:
        from sympy.calculus.util import continuous_domain

        domain = str(continuous_domain(expr, x, interval))
    except Exception:  # noqa: BLE001 - an optional part: SymPy fails in many ways
        domain = "not found"

    points: list[tuple[float, float, str]] = []
    step = (stop - start) * 1e-6 or 1e-6

    def sides(of: sp.Expr, root: float) -> tuple[float, float]:
        return _number(of, x, root - step), _number(of, x, root + step)

    first = exact(smooth(sp.diff(expr, x)))
    second = exact(smooth(sp.diff(expr, x, 2)))
    cut = False
    zeros, cut_zeros = _roots(expr, x, start, stop)
    stationary, cut_stationary = _roots(first, x, start, stop)
    bends, cut_bends = _roots(second, x, start, stop)
    cut = cut_zeros or cut_stationary or cut_bends
    for root in zeros:
        if sides(expr, root) != (0.0, 0.0):
            points.append((root, 0.0, "zero"))
    for root in stationary:
        before, after = sides(first, root)  # by the slope's sign on each side: a kink has no curvature
        if before < 0 < after:
            kind = "minimum"
        elif before > 0 > after:
            kind = "maximum"
        elif before * after > 0:
            kind = "stationary"
        else:
            continue  # flat on a side, or not defined there: no extremum to say
        points.append((root, _number(expr, x, root), kind))
    for root in bends:
        before, after = sides(second, root)
        if before * after < 0 and not any(kind == "stationary" and abs(root - other) < 1e-9 for other, _v, kind in points):
            points.append((root, _number(expr, x, root), "inflection"))

    limits: dict[str, str] = {}
    # SymPy does not return from the limit of an incomplete beta or gamma: not asked.
    hard = any(type(part).__name__ in ("betainc", "betainc_regularized", "lowergamma", "uppergamma")
               for part in sp.preorder_traversal(expr))
    asymptotes: list[tuple[str, str, str]] = []
    complete = not hard
    is_line = bool(expr.is_polynomial(x)) and sp.degree(expr, x) <= 1
    for label, point in () if hard else (("x -> -oo", -sp.oo), ("x -> +oo", sp.oo)):
        sign = 1.0 if point == sp.oo else -1.0
        if all(np.isnan(_number(expr, x, sign * far)) for far in (1e2, 1e3, 1e4)):
            limits[label] = "not defined"  # sqrt(x) has no values towards -oo, though SymPy gives it a limit
            continue
        try:
            far_expr = _far(expr, x, point)
            value = sp.limit(far_expr, x, point)
            limits[label] = _limit_text(value)
        except Exception:  # noqa: BLE001 - an optional part: SymPy fails in many ways
            limits[label] = "not found"
            complete = False
            continue
        if is_line:
            continue  # a straight line is no asymptote of itself
        try:
            line = _end_asymptote(far_expr, x, point, value)
        except Exception:  # noqa: BLE001 - as above
            complete = False
            continue
        if line is not None:
            asymptotes.append((*line, label))
    try:
        singular = sp.singularities(expr, x, interval)
        singular = [point for point in singular if point.is_real is not False] \
            if isinstance(singular, (set, sp.FiniteSet)) else []
        singular = sorted(singular, key=lambda point: float(sp.N(point)))
    except Exception:  # noqa: BLE001 - an optional part: SymPy fails in many ways
        singular, complete = [], False
    if len(singular) > MAX_SINGULARITIES:
        singular, complete = singular[:MAX_SINGULARITIES], False
    for point in singular:
        infinite = []
        for sign, side in (("-", "left"), ("+", "right")):
            label = f"x -> {float(point):.6g} ({side})"
            if np.isnan(_number(expr, x, float(point) + (step if sign == "+" else -step))):
                limits[label] = "not defined"  # log(x) left of 0
                continue
            try:
                value = sp.limit(expr, x, point, sign)
                limits[label] = _limit_text(value)
            except Exception:  # noqa: BLE001 - an optional part: SymPy fails in many ways
                limits[label], complete = "not found", False
                continue
            if value in (sp.oo, -sp.oo):
                infinite.append(side)
        if infinite:
            asymptotes.append(("vertical", f"x = {float(point):.6g}", " and ".join(infinite)))
    note = (f"it oscillates: only the first {MAX_POINTS_PER_KIND} points of each kind are listed" if cut else "")
    candidates = [0.0] if start <= 0.0 <= stop else []
    candidates += [point[0] for point in points] + [float(point) for point in singular]
    symmetry = _symmetry(expr, x, start, stop, candidates, is_line)
    return Study(domain, tuple(points), limits, note, tuple(asymptotes), complete, symmetry)
