"""A stored function of x continued to the complex plane: its zeros, poles and residues, the other singularities.

Where a function can be singular is read from its formula - the zeros of what it divides by, of a logarithm's
argument, of the base of a root. What each of those points is, is read from the Laurent series around it,
computed from values on a circle: how far its negative powers go is the order of the pole, the coefficient of
1/(z - z0) the residue; powers that do not end are an essential singularity, none at all a removable one.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

import numpy as np
import sympy as sp

from app.analysis import symbolic_calculus as symbolic

#: What a formula may contain to be analytic where it is defined.
_ANALYTIC = (sp.exp, sp.log, sp.sin, sp.cos, sp.sinh, sp.cosh, sp.erf, sp.erfc, sp.gamma, sp.zeta, sp.besselj,
             sp.LambertW)
#: Those SciPy has no complex derivatives of.
_SPECIAL = (sp.gamma, sp.zeta, sp.besselj, sp.LambertW)
_NOT_ANALYTIC = (sp.Abs, sp.Max, sp.Min, sp.sign, sp.Heaviside, sp.Piecewise, sp.floor, sp.ceiling, sp.re, sp.im,
                 sp.conjugate, sp.arg)
#: As quotients of entire functions, and the inverse functions as logarithms: where they are singular shows then.
_QUOTIENTS: dict[type, Callable[[sp.Expr], sp.Expr]] = {
    sp.tan: lambda u: sp.sin(u) / sp.cos(u), sp.cot: lambda u: sp.cos(u) / sp.sin(u),
    sp.sec: lambda u: 1 / sp.cos(u), sp.csc: lambda u: 1 / sp.sin(u),
    sp.tanh: lambda u: sp.sinh(u) / sp.cosh(u), sp.coth: lambda u: sp.cosh(u) / sp.sinh(u),
    sp.sech: lambda u: 1 / sp.cosh(u), sp.csch: lambda u: 1 / sp.sinh(u),
}
_INVERSES = (sp.asin, sp.acos, sp.atan, sp.asinh, sp.acosh, sp.atanh)

MAX_LISTED = 40
_CIRCLE = 256
_POWERS = 24


@dataclass(frozen=True, slots=True)
class Singularity:
    at: complex
    #: pole, essential, removable or branch point.
    kind: str
    order: int = 0
    residue: complex | None = None


@dataclass(frozen=True, slots=True)
class ComplexStudy:
    #: (z, multiplicity).
    zeros: tuple[tuple[complex, int], ...] = ()
    singularities: tuple[Singularity, ...] = ()
    #: The rectangle searched (re min, re max, im min, im max); None: the whole plane (a fraction of polynomials).
    region: tuple[float, float, float, float] | None = None
    #: False when the count of the roots found does not match the one around the rectangle, or cannot be checked.
    complete: bool = True
    #: Why there is no study: "not analytic" or "not supported", and the function it is for; "" when there is one.
    refused: str = ""


def _callable(expr: sp.Expr, z: sp.Symbol) -> Callable[[np.ndarray], np.ndarray]:
    numeric = sp.lambdify(z, expr, modules=["scipy", "numpy"])

    def f(at: np.ndarray) -> np.ndarray:
        at = np.asarray(at, dtype=complex)
        with np.errstate(all="ignore"):
            return np.broadcast_to(np.asarray(numeric(at), dtype=complex), at.shape)

    return f


def _distinct(points: np.ndarray, near: float) -> list[complex]:
    kept: list[complex] = []
    for point in points:
        if all(abs(point - other) > near for other in kept):
            kept.append(complex(point))
    return kept


def _polynomial_roots(expr: sp.Expr, z: sp.Symbol) -> list[tuple[complex, int]]:
    """Every root with its multiplicity: square-free factors first, as a double root is badly conditioned."""
    _content, factors = sp.Poly(expr, z).sqf_list()
    return [(complex(root), int(times)) for factor, times in factors for root in factor.nroots(n=20, maxsteps=200)]


def _search(expr: sp.Expr, z: sp.Symbol, box: tuple[float, float, float, float]) -> list[complex]:
    """The zeros of *expr* in the rectangle, by Newton's method from a grid of starts (on f/f', whose zeros are
    all simple)."""
    size = max(box[1] - box[0], box[3] - box[2])
    f = _callable(expr, z)
    if expr.has(*_SPECIAL):
        step = 1e-4 * size

        def df(at: np.ndarray) -> np.ndarray:
            return (f(at + step) - f(at - step)) / (2 * step)

        def d2f(at: np.ndarray) -> np.ndarray:
            return (f(at + step) - 2 * f(at) + f(at - step)) / step ** 2
    else:
        first = sp.diff(expr, z)
        df, d2f = (_callable(part, z) for part in (first, sp.diff(first, z)))
    real, imaginary = np.meshgrid(np.linspace(box[0], box[1], 41), np.linspace(box[2], box[3], 41))
    at = (real + 1j * imaginary).ravel() + size * (1.1e-3 + 0.7e-3j)
    with np.errstate(all="ignore"):
        for _ in range(60):
            value, slope = f(at), df(at)
            move = value * slope / (slope ** 2 - value * d2f(at))
            move = np.where(np.isfinite(move), move, 0.0)
            at = at - move
        # Settled, and at a zero: the function is far smaller there than a little way off.
        off = size * 1e-4
        around = np.minimum(np.abs(f(at + off)), np.abs(f(at + 1j * off)))
        good = (np.abs(move) < 1e-7 * size) & (np.abs(f(at)) < 1e-6 * around)
    inside = (at.real >= box[0]) & (at.real <= box[1]) & (at.imag >= box[2]) & (at.imag <= box[3])
    # f goes round 0 when z goes round a zero - not where it only underflows to 0, as exp(1/z) left of 0 does.
    circle = off * np.exp(2j * np.pi * np.arange(64) / 64)

    def goes_round(root: complex) -> bool:
        values = f(root + circle)
        if not np.isfinite(values).all() or np.any(values == 0):
            return False
        with np.errstate(all="ignore"):
            steps = np.angle(np.roll(values, -1) / values)
        # Turning by more than this between two points, it is an essential singularity's storm, not a zero.
        return bool(np.abs(steps).max() < 1.5) and round(float(steps.sum()) / (2 * np.pi)) >= 1

    return [root for root in _distinct(at[good & inside], 1e-5 * size) if goes_round(root)]


def _laurent(f: Callable[[np.ndarray], np.ndarray], at: complex, radius: float) -> np.ndarray | None:
    """The size each power -_POWERS.._POWERS of (z - at) has on the circle, coefficient times radius**n."""
    turn = np.exp(2j * np.pi * np.arange(_CIRCLE) / _CIRCLE)
    values = f(at + radius * turn)
    if not np.isfinite(values).all():
        return None
    powers = np.fft.fft(values) / _CIRCLE
    return np.concatenate((powers[-_POWERS:], powers[:_POWERS + 1]))


def _winding(f: Callable[[np.ndarray], np.ndarray], box: tuple[float, float, float, float]) -> int | None:
    """Zeros minus poles in the rectangle, by the turns f makes around 0 along its border; None when unclear."""
    t = np.linspace(0.0, 1.0, 6000, endpoint=False)
    width, height = box[1] - box[0], box[3] - box[2]
    border = np.concatenate((box[0] + width * t + 1j * box[2], box[1] + 1j * (box[2] + height * t),
                             box[1] - width * t + 1j * box[3], box[0] + 1j * (box[3] - height * t)))
    values = f(border)
    if not np.isfinite(values).all() or np.any(values == 0):
        return None
    with np.errstate(all="ignore"):
        steps = np.angle(np.roll(values, -1) / values)
    if not np.isfinite(steps).all() or np.abs(steps).max() > 2.0:
        return None  # it turns too fast for these points
    return round(float(steps.sum()) / (2 * np.pi))


def study(expression: str, parameters: Sequence[str], values: Mapping[str, float], start: float, stop: float, *,
          imaginary: tuple[float, float] | None = None,
          functions: symbolic.Functions | None = None) -> ComplexStudy:
    """Zeros and singularities of the expression with x complex: all of them for a fraction of polynomials, else
    those with the real part in *start*..*stop* and the imaginary part in *imaginary* - within half the width of
    the axis when not given."""
    from app.functions import library

    low, high = imaginary or ((start - stop) / 2.0, (stop - start) / 2.0)
    size = max(stop - start, high - low)
    expr, x, symbols = symbolic.parse(expression, parameters, functions)
    z = sp.Symbol("z")
    expr = symbolic.with_values(expr, symbols, values).xreplace({x: z})
    # The guards against dividing by 0 and overflowing would hide the very points looked for.
    guards = tuple(library.GUARDS.values())
    expr = expr.replace(lambda part: isinstance(part, guards), lambda part: part.args[0])
    for kind, quotient in _QUOTIENTS.items():
        expr = expr.replace(kind, quotient)
    expr = expr.replace(lambda part: isinstance(part, _INVERSES), lambda part: part.rewrite(sp.log))
    expr = sp.nsimplify(expr, rational=True)
    for part in expr.atoms(sp.Function, sp.Max, sp.Min):
        if isinstance(part, _NOT_ANALYTIC):
            return ComplexStudy(refused=f"not analytic: {type(part).__name__}")
        whole_order = not isinstance(part, sp.besselj) or part.args[0].is_integer  # else it has a cut
        if not isinstance(part, _ANALYTIC) or len(part.args) > 1 and not isinstance(part, sp.besselj) or not whole_order:
            return ComplexStudy(refused=f"not supported: {type(part).__name__}")
    if not expr.has(z):
        return ComplexStudy()

    if expr.is_rational_function(z):
        numerator, denominator = sp.fraction(sp.cancel(sp.together(expr)))
        zeros = _polynomial_roots(numerator, z) if numerator.has(z) else []
        poles = _polynomial_roots(denominator, z) if denominator.has(z) else []
        # What cancels between the two is a removable singularity.
        written = sp.fraction(sp.together(expr))[1]
        removable = [root for root, _times in (_polynomial_roots(written, z) if written.has(z) else [])
                     if all(abs(root - pole) > 1e-9 * (1 + abs(root)) for pole, _order in poles)]
        region, branches, candidates, complete = None, [], [root for root, _ in poles] + removable, True
    else:
        edge = size * 0.0137  # so that a zero at the end of the interval is not on the border
        region = (start - edge, stop + edge, low - edge, high + edge)
        zeros, branches, candidates, complete = [], [], [], True
        bases, branch_bases = set(), set()
        for part in expr.atoms(sp.zeta):
            bases.add(part.args[0] - 1)
        for part in expr.atoms(sp.LambertW):
            branch_bases.add(part.args[0] * sp.E + 1)
        for part in expr.atoms(sp.gamma):  # a pole where the argument is 0, -1, -2...
            argument = _callable(part.args[0], z)
            candidates.extend(root for root in _search(sp.sin(sp.pi * part.args[0]), z, region)
                              if argument(np.array([root]))[0].real < 0.5)
        for part in sp.preorder_traversal(expr):
            if isinstance(part, sp.log):
                branch_bases.add(part.args[0])
            elif isinstance(part, sp.Pow) and part.base.has(z):
                if not part.exp.is_integer:
                    branch_bases.add(part.base)
                elif part.exp.is_negative:
                    bases.add(part.base)
        for group, found in ((branch_bases, branches), (bases, candidates)):
            for base in group:
                if base.is_polynomial(z):
                    found.extend(root for root, _times in _polynomial_roots(base, z)
                                 if region[0] <= root.real <= region[1] and region[2] <= root.imag <= region[3])
                    continue
                found.extend(_search(base, z, region))
        branches = _distinct(np.array(branches), 1e-5 * size)
        candidates = [point for point in _distinct(np.array(candidates), 1e-5 * size)
                      if all(abs(point - other) > 1e-5 * size for other in branches)]

    f = _callable(expr, z)
    singular: list[Singularity] = [Singularity(point, "branch point") for point in branches]
    found_zeros = [root for root, _times in zeros] if region is None else \
        [root for root in _search(expr, z, region) if all(abs(root - point) > 1e-5 * size
                                                          for point in (*candidates, *branches))]
    others = [*candidates, *branches]

    def radius_at(at: complex) -> float:
        """A circle with no other singularity in it: a zero does no harm."""
        return 0.4 * min([*(abs(at - other) for other in others if other != at),
                          1.0 if region is None else size / 4.0])

    for point in candidates:
        sizes = _laurent(f, point, radius_at(point))
        if sizes is None:
            complete = False
            continue
        negative = np.abs(sizes[:_POWERS][::-1])  # of 1/(z - z0), 1/(z - z0)**2...
        present = np.flatnonzero(negative > 1e-9 * np.abs(sizes).max())
        order = int(present[-1]) + 1 if present.size else 0
        residue = complex(sizes[_POWERS - 1]) * radius_at(point)
        if order == 0:
            singular.append(Singularity(point, "removable"))
        else:
            # A pole's highest power is there in full; those of an essential singularity fade out (1/n!).
            fades = order > 2 and negative[order - 1] < 1e-4 * negative.max()
            kind = "essential" if fades or order == _POWERS else "pole"
            singular.append(Singularity(point, kind, order if kind == "pole" else 0, residue))

    if region is not None:
        for root in found_zeros:
            sizes = _laurent(f, root, radius_at(root))
            if sizes is None:
                zeros.append((root, 1))
                complete = False
                continue
            positive = np.abs(sizes[_POWERS:])
            zeros.append((root, int(np.flatnonzero(positive > 1e-7 * positive.max())[0])))
        if branches or any(point.kind == "essential" for point in singular):
            complete = False  # nothing to count the turns against
        else:
            turns = _winding(f, region)
            counted = sum(times for _root, times in zeros) - sum(point.order for point in singular)
            complete = complete and turns is not None and turns == counted
    key = lambda at: (round(at.real, 9), round(at.imag, 9))  # noqa: E731
    zeros.sort(key=lambda pair: key(pair[0]))
    singular.sort(key=lambda point: key(point.at))
    if max(len(zeros), len(singular)) > MAX_LISTED:
        complete = False
    return ComplexStudy(tuple(zeros[:MAX_LISTED]), tuple(singular[:MAX_LISTED]), region, complete)
