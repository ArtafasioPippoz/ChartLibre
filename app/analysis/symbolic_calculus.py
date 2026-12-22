"""Derivatives and integrals of a stored function's expression, exact - SymPy's, not a finite difference.

A series drawn from a stored function (app.data_operations.sympy_store) has a formula, not only points: its
derivative is a formula too, d/dx (a*x**2) = 2*a*x, with no window, no noise and no edge effect. The
expression is read with the parameters as symbols, so the result is a function of the same parameters -
stored beside the first one, it draws for any of their values.
"""
from __future__ import annotations

import ctypes
import json
import re
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, TypeVar

import numpy as np
import sympy as sp

from app.functions import safe_formula
from app.utils.logger import applogger

_T = TypeVar("_T")

#: The project's functions by name, for the calls in an expression (set by the caller for one calculation).
Functions = Mapping[str, Mapping]

#: How long SymPy may look for one integral.
SECONDS_PER_INTEGRAL = 12.0
#: ... and may simplify a result: past it, the result as it was found.
SECONDS_TO_SIMPLIFY = 2.0

#: The last integrals looked for, found or not: the study, its report and Apply after Preview ask again. A stored
#: function keeps its own in the project (integrals_of, remember_integrals).
_LOOKED_FOR: dict[tuple, str | ValueError] = {}


class NotInTime(ValueError):
    """SymPy was stopped: another time, or on another computer, it may find the integral."""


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


def real(expr: sp.Expr) -> sp.Expr:
    """*expr* with its symbols real: |x| has a derivative then, and SymPy picks the real branch of a root."""
    return expr.xreplace({symbol: sp.Symbol(symbol.name, real=True) for symbol in expr.free_symbols})


def derivative(expression: str, parameters: Sequence[str], order: int = 1, *, on_plane: bool = False,
               functions: Functions | None = None) -> str:
    """The *order*-th derivative of the expression in x, simplified, as text sympify reads back. *on_plane*: x is
    complex."""
    expr, x, _symbols = parse(expression, parameters, functions)
    if not on_plane:
        expr, x = real(expr), sp.Symbol("x", real=True)
    found = simpler(differentiated(expr, x, int(order)))
    return str(_flat(parse(found, parameters, functions)[0])) if "Heaviside" in found else found


def _flat(expr: sp.Expr) -> sp.Expr:
    """*expr* with 0 where a Heaviside makes a term 0: the rest of it is often not defined there (a Max(0, u) held
    at 0, that it divides by), and 0 times that is no number."""
    def step(part: sp.Expr) -> sp.Expr | None:
        """What *part*, a Heaviside or a power of one, is 0 below 0 of."""
        base, power = part.as_base_exp()
        return base.args[0] if isinstance(base, sp.Heaviside) and power.is_positive else None

    def term(*factors: sp.Expr) -> sp.Expr:
        steps = [step(factor) for factor in factors]
        if all(at is None for at in steps):
            return sp.Mul(*factors)
        rest = sp.Mul(*(factor for factor, at in zip(factors, steps) if at is None))
        return sp.Piecewise((rest, sp.And(*(sp.Gt(at, 0) for at in steps if at is not None))), (0, True))

    return expr.replace(sp.Mul, term)


def differentiated(expr: sp.Expr, *by: Any) -> sp.Expr:
    """sp.diff(expr, *by) without deltas, in a limited time; ValueError when part of it is not a formula."""
    return within_time(lambda: exact(smooth(sp.diff(expr, *by))), SECONDS_PER_INTEGRAL)


def simpler(expr: sp.Expr) -> str:
    """*expr* simplified, or as it is when that takes long: special functions of many parameters."""
    try:
        expr = within_time(lambda: sp.simplify(expr), SECONDS_TO_SIMPLIFY)
    except NotInTime:
        pass
    # |x**(3/2)| of a real x is |x|**(3/2), which is still a number left of 0 when the text is computed.
    return str(expr.replace(lambda part: isinstance(part, sp.Abs) and part.args[0].is_Pow
                            and part.args[0].exp.is_real and not part.args[0].exp.is_integer,
                            lambda part: sp.Abs(part.args[0].base) ** part.args[0].exp))


def smooth(expr: sp.Expr) -> sp.Expr:
    """*expr* without the Dirac deltas the derivative of a kink (Max, pos) leaves: zero everywhere but there."""
    return expr.replace(sp.DiracDelta, lambda *_args: sp.S.Zero)


def _real(value: Any) -> np.ndarray:
    """*value* as real numbers: nan where it is complex, as for a root of a negative one."""
    value = np.asarray(value)
    if np.iscomplexobj(value):
        value = np.where(np.abs(value.imag) < 1e-12, value.real, np.nan)
    return np.asarray(value, dtype=float)


@lru_cache(maxsize=256)
def _numeric(expr: sp.Expr, *variables: sp.Symbol) -> Callable[..., np.ndarray]:
    """*expr* as a NumPy function of *variables*, the guards' own included; compiled once, as the study asks for
    the same few at many points."""
    from app.functions import library

    # cse: the parts a high derivative repeats are written once, which is what makes it quick to compile.
    compiled = sp.lambdify(variables, expr, modules=library.NUMPY_MODULES, cse=True)

    def values(*at: Any) -> np.ndarray:
        with np.errstate(all="ignore"):
            return np.broadcast_to(_real(compiled(*at)), np.shape(at[0]))

    return values


def _number(expr: sp.Expr, x: sp.Symbol, point: float) -> float:
    """*expr* at *point*, computed as it is drawn; nan where it is not a real number."""
    return float(_numeric(expr, x)(np.float64(point)))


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


def written(expression: str, parameters: Sequence[str], *, order: int = 0, on_plane: bool = False,
            functions: Functions | None = None) -> str:
    """The formula to read, not to compute with: f, or its *order*-th derivative - without the guards, so
    d/dx K*x**(1/n) has no Heaviside and no Max."""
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
    if not order:
        return str(exact(bare))
    if not on_plane:  # but those taken as positive stay so
        unsigned = {symbol: sp.Symbol(symbol.name, real=True) for symbol in bare.free_symbols
                    if not symbol.is_positive}
        bare, x = bare.xreplace(unsigned), unsigned.get(x, x)
    return simpler(differentiated(bare, x, int(order)))


def _far(expr: sp.Expr, x: sp.Symbol, point: sp.Expr) -> sp.Expr:
    """*expr* as it is far towards *point* (±oo): each Max or Min is the argument that wins there - SymPy
    has no limit of a Max, and the library's formulas guard their domain with it."""
    far = sp.Float(1e9) if point == sp.oo else sp.Float(-1e9)

    def winner(choose):
        return lambda *args: choose(args, key=lambda arg: _number(arg, x, float(far)))

    return expr.replace(sp.Max, winner(max)).replace(sp.Min, winner(min))


class _TimeUp(BaseException):
    """Not an Exception: SymPy catches those and goes on."""


def within_time(work: Callable[[], _T], seconds: float) -> _T:
    """work(), or ValueError after *seconds*: SymPy can look for an integral for hours, and cannot be told to stop."""
    thread = ctypes.c_ulong(threading.get_ident())
    lock, over = threading.Lock(), threading.Event()

    def stop() -> None:
        wait = seconds
        while not over.wait(wait):
            with lock:
                if not over.is_set():
                    ctypes.pythonapi.PyThreadState_SetAsyncExc(thread, ctypes.py_object(_TimeUp))
            wait = 1.0  # again: Python drops one raised in a weakref's callback

    def finish() -> None:
        with lock:
            over.set()
            ctypes.pythonapi.PyThreadState_SetAsyncExc(thread, None)  # one sent, not yet raised

    try:
        threading.Thread(target=stop, daemon=True).start()
        try:
            return work()
        finally:
            finish()
    except _TimeUp:
        finish()
        raise NotInTime(f"No closed-form integral found in {seconds:g} seconds.") from None


def primitive(expression: str, parameters: Sequence[str], *, variables: Sequence[str] = ("x",),
              on_plane: bool = False, readable: bool = False, functions: Functions | None = None) -> str:
    """An antiderivative, its constant 0, as text: in x, or in each of *variables* in turn (("x", "y"): ∬ dx dy;
    ("x", "x"): twice in x). *on_plane*: x is complex, and log(x) stays the complex logarithm; for a real x it is
    log|x|, real on both sides of 0. *readable*: without the library's guards - to read, not to compute with.

    A library function's may be one written by hand (app.functions.antiderivatives).

    ValueError when SymPy finds no closed form, or not in SECONDS_PER_INTEGRAL.
    """
    from app.functions import antiderivatives

    if tuple(variables) == ("x",) and not on_plane and not readable:
        expr, _x, symbols = parse(expression, parameters, functions)
        by_hand = antiderivatives.known(expr, symbols)
        if by_hand is not None:
            return str(by_hand)
    if readable:  # the same question when there are no guards to leave out
        readable = written(expression, parameters, on_plane=on_plane, functions=functions) != str(
            parse(expression, parameters, functions)[0])
    key = (expression, ",".join(parameters), ",".join(variables), on_plane, readable, _called(expression, functions))
    found = _LOOKED_FOR.get(key)
    if found is None:
        try:
            found = _decimals(simpler(within_time(
                lambda: _primitive(expression, parameters, variables, on_plane, readable, functions),
                SECONDS_PER_INTEGRAL)))
        except ValueError as exc:
            found = exc
        while len(_LOOKED_FOR) >= 500:
            _LOOKED_FOR.pop(next(iter(_LOOKED_FOR)), None)  # the oldest
        _LOOKED_FOR[key] = found
    if isinstance(found, ValueError):
        raise type(found)(str(found))
    return found


def _called(expression: str, functions: Functions | None) -> str:
    """The code of the project's functions *expression* calls, and of those they call: what its integral is of."""
    from app.functions import library

    found: dict[str, str] = {}
    waiting = [expression]
    while waiting:
        for name in library.called_names(waiting.pop()):
            if functions and name in functions and name not in found:
                found[name] = str(functions[name].get("code_string", ""))
                waiting.append(found[name])
    return "\n".join(f"{name}: {found[name]}" for name in sorted(found))


def integrals_of(expression: str) -> str:
    """What is known of the integrals of *expression*, and of their own integrals, as JSON - to keep with the
    function. One that was not found in time is left out: it is worth another try."""
    kept, reached, waiting = [], {expression}, [expression]
    while waiting:
        text = waiting.pop()
        for key, found in list(_LOOKED_FOR.items()):
            if key[0] != text or isinstance(found, NotInTime):
                continue
            failed = isinstance(found, ValueError)
            kept.append([*key, "" if failed else found, str(found) if failed else ""])
            if not failed and found not in reached:
                reached.add(found)
                waiting.append(found)
    return json.dumps(kept) if kept else ""


def remember_integrals(text: str) -> None:
    """Read what integrals_of() wrote: they are not looked for again."""
    try:
        for *key, found, failure in json.loads(text) if text else ():
            if len(key) == 6:
                _LOOKED_FOR.setdefault(tuple(key), ValueError(failure) if failure else str(found))
    except (ValueError, TypeError):
        applogger.warning("The integrals kept with a function could not be read: they are looked for again.")


def _primitive(expression: str, parameters: Sequence[str], variables: Sequence[str], on_plane: bool, readable: bool,
               functions: Functions | None) -> sp.Expr:
    text = written(expression, parameters, on_plane=on_plane, functions=functions) if readable else expression
    expr = parse(text, parameters, functions)[0]
    # Real, unless x is complex: SymPy then integrates |x|, and picks the real branch of a root.
    symbols = {name: sp.Symbol(name, real=None if on_plane else True) for name in (*parameters, "x", "y")}
    expr = expr.xreplace({sp.Symbol(name): symbol for name, symbol in symbols.items()})
    for name in variables:
        integrand, expr = expr, _one_integral(expr, symbols[name])
        if on_plane:
            expr = _one_branch(expr, integrand, symbols[name])
        else:
            expr = expr.replace(sp.log, _log_modulus)
    return expr


def _one_branch(found: sp.Expr, integrand: sp.Expr, z: sp.Symbol) -> sp.Expr:
    """*found*, an antiderivative on the complex plane, without the cases SymPy tells apart by z > 1: there is no
    such order there, and the field would jump along Re z = 1. The case that is an antiderivative everywhere is
    kept; ValueError when none is."""
    def ordered(part: sp.Basic) -> bool:
        return isinstance(part, sp.Piecewise) and any(
            relation.has(z) and not isinstance(relation, (sp.Eq, sp.Ne))
            for _value, condition in part.args for relation in condition.atoms(sp.core.relational.Relational))

    cases = max((len(part.args) for part in found.atoms(sp.Piecewise) if ordered(part)), default=0)
    if not cases:
        return found
    others = sorted((integrand.free_symbols | found.free_symbols) - {z}, key=str)
    numbers = {symbol: sp.Float(1.3 + 0.17 * index) for index, symbol in enumerate(others)}
    # On every side of the axes, near and far.
    at = np.array([r * np.exp(1j * turn) for r in (0.4, 1.7, 4.3) for turn in np.arange(0.35, 6.2, 0.7)])
    f, step = _on_plane(integrand.subs(numbers), z), 1e-4
    for case in range(cases):
        one = found.replace(ordered, lambda part, case=case: part.args[min(case, len(part.args) - 1)][0])
        of = _on_plane(one.subs(numbers), z)
        if np.allclose((of(at + step) - of(at - step)) / (2 * step), f(at), rtol=1e-5, atol=1e-6):
            return one
    raise ValueError("No closed-form integral that holds over the whole complex plane.")


def _on_plane(expr: sp.Expr, z: sp.Symbol) -> Callable[[np.ndarray], np.ndarray]:
    from app.functions import library

    compiled = sp.lambdify(z, expr, modules=library.NUMPY_MODULES, cse=True)

    def values(at: np.ndarray) -> np.ndarray:
        with np.errstate(all="ignore"):
            return np.broadcast_to(np.asarray(compiled(at), dtype=complex), at.shape)

    return values


def _decimals(text: str) -> str:
    """*text* with a decimal again, where the fraction is not one anybody writes."""
    def decimal(match: re.Match) -> str:
        above, below = int(match.group(1)), int(match.group(2))
        return str(sp.Float(sp.Rational(above, below))) if below > 1000 or above > 10**6 else match.group()

    return re.sub(r"(?<![\w.)*])(\d+)/(\d+)(?![\w.])", decimal, text)


def _one_integral(expr: sp.Expr, variable: sp.Symbol) -> sp.Expr:
    """An antiderivative of *expr* in *variable*. ValueError when SymPy has none."""
    integrand, stands_for = _integrable(expr, variable)
    # exp(-(x**2 + y**2)) as a product: SymPy then sees the factor that does not depend on x.
    for form in dict.fromkeys((sp.expand_power_exp(integrand), integrand)):
        found = exact(sp.integrate(form, variable))
        if not found.has(sp.Integral):
            # The meaning of one may hold another.
            while any(found.has(symbol) for symbol in stands_for):
                found = found.xreplace(stands_for)
            return found
    raise ValueError(f"No closed-form integral of {expr}.")


def _integrable(expr: sp.Expr, variable: sp.Symbol) -> tuple[sp.Expr, dict[sp.Basic, sp.Basic]]:
    """*expr* as SymPy integrates it best - fractions for decimals, a symbol for each guard or Min without
    *variable*, and for each sum that is never negative (the y**2 + 1 of 1/(x**2 + y**2 + 1)) - and what those
    symbols stand for."""
    from app.functions import library

    stands_for: dict[sp.Basic, sp.Basic] = {}

    def constant(part: sp.Basic) -> sp.Basic:
        known = next((symbol for symbol, meaning in stands_for.items() if meaning == part), None)
        if known is None:
            positive = isinstance(part, library.GUARDS["pos"]) or part.is_nonnegative
            known = sp.Dummy("c", positive=True) if positive else sp.Dummy("c", real=True, nonzero=True)
            stands_for[known] = part
        return known

    def sum_(*terms: sp.Expr) -> sp.Expr:
        fixed = sp.Add(*(term for term in terms if not term.has(variable)))
        moving = [term for term in terms if term.has(variable)]
        if not moving or fixed.is_number or fixed.is_Symbol or not fixed.is_nonnegative:
            return sp.Add(*terms)
        return sp.Add(constant(fixed), *moving)

    expr = expr.xreplace({number: sp.Rational(str(number)) for number in expr.atoms(sp.Float)})
    # log|u| integrates as log(u) does; the modulus is put back after.
    expr = expr.replace(lambda part: isinstance(part, sp.log) and isinstance(part.args[0], sp.Abs),
                        lambda part: sp.log(part.args[0].args[0]))
    outer = [part for part in expr.atoms(sp.Max, sp.Min, *library.GUARDS.values()) if not part.has(variable)]
    outer = [part for part in outer if not any(part != other and other.has(part) for other in outer)]
    return expr.xreplace({part: constant(part) for part in outer}).replace(sp.Add, sum_), stands_for


def checked_primitive(expression: str, parameters: Sequence[str], values: Mapping[str, float],
                      interval: tuple[float, float], *, variables: Sequence[str] = ("x",),
                      across: tuple[float, float] | None = None, from_start: bool = False,
                      functions: Functions | None = None) -> str:
    """primitive(), that is one: after each of *variables* compared with the area under the function, piece by
    piece over *interval* (in y: over *across*, a surface's). SymPy's may have the wrong sign on one side, or
    jump where f does not. The formula is tried as it is computed, then without the library's guards, which
    often hide the integral. *from_start*: 0 at the start of *interval*, for a curve.

    ValueError when there is no closed form, or none that is the integral of f here.
    """
    text = expression
    for name in variables:
        found, failure = "", ValueError(f"No closed-form integral of {expression}.")
        for readable in (False, True):
            try:
                candidate = primitive(text, parameters, variables=(name,), readable=readable, functions=functions)
                if from_start:
                    expr, x, _symbols = parse(candidate, parameters, functions)
                    at_start = expr.subs(x, sp.Float(interval[0]))
                    if at_start.has(sp.zoo, sp.oo, -sp.oo) or not np.isfinite(
                            numeric(candidate, parameters, values, functions=functions)(np.float64(interval[0]))):
                        raise ValueError("The integral from the start of the interval is infinite, or not defined.")
                    candidate = simpler(expr - at_start)
                if _is_integral_of(candidate, text, parameters, values, interval, functions, name, across):
                    found = candidate
                    break
                failure = ValueError("The antiderivative SymPy finds is not the integral of the function over this "
                                     "interval.")
            except Exception as exc:  # noqa: BLE001 - SymPy fails in many ways: the other form may do
                if isinstance(exc, ValueError):
                    failure = exc
        if not found:
            raise failure
        text = found
    return text


def _is_integral_of(candidate: str, expression: str, parameters: Sequence[str], values: Mapping[str, float],
                    interval: tuple[float, float], functions: Functions | None = None, variable: str = "x",
                    across: tuple[float, float] | None = None) -> bool:
    """Whether F(b) - F(a) is the area under f on each piece of the interval - for a surface along some lines in
    *variable*, *across* the other one."""
    variables = ("x",) if across is None else ("x", "y")
    f, primitive_of_f = (numeric(text, parameters, values, variables=variables, functions=functions)
                         for text in (expression, candidate))
    if across is None:
        found = [_areas_agree(f, primitive_of_f, np.linspace(*interval, 401))]
    else:
        along, other = (interval, across) if variable == "x" else (across, interval)

        def on_line(of: Callable[..., np.ndarray], fixed: float) -> Callable[[np.ndarray], np.ndarray]:
            return (lambda at: of(at, np.full(np.shape(at), fixed))) if variable == "x" \
                else (lambda at: of(np.full(np.shape(at), fixed), at))

        # Not the middle or the ends: an axis of symmetry is where a formula is most often undefined.
        lines = [float(other[0] + share * (other[1] - other[0]))
                 for share in (0.037, 0.213, 0.391, 0.618, 0.787, 0.959)]
        found = [_areas_agree(on_line(f, fixed), on_line(primitive_of_f, fixed), np.linspace(*along, 101))
                 for fixed in lines]
    return False not in found and True in found


def _areas_agree(f: Callable[[np.ndarray], np.ndarray], primitive_of_f: Callable[[np.ndarray], np.ndarray],
                 edges: np.ndarray) -> bool | None:
    """Whether the areas under *f* are the differences of *primitive_of_f*: with few nodes, and with more where
    those say nothing, as of a curve that turns many times in every piece."""
    found = (_areas_agree_with(count, f, primitive_of_f, edges) for count in (5, 12, 48))
    return next((one for one in found if one is not None), None)


def _areas_agree_with(count: int, f: Callable[[np.ndarray], np.ndarray],
                      primitive_of_f: Callable[[np.ndarray], np.ndarray], edges: np.ndarray) -> bool | None:
    """Whether the areas under *f* between the *edges* are the differences of *primitive_of_f*. A piece with a pole,
    a corner or a gap, where the area cannot be computed well, says nothing; None when no piece says anything."""
    nodes, weights = np.polynomial.legendre.leggauss(count)
    half = np.diff(edges) / 2.0

    def areas(left: np.ndarray, width: np.ndarray) -> np.ndarray:
        return f(left[:, None] + width[:, None] * (nodes + 1.0)) @ weights * width

    with np.errstate(all="ignore"):
        # Each piece whole, then in two: the rule is trusted where they agree.
        whole = areas(edges[:-1], half)
        split = areas(edges[:-1], half / 2.0) + areas(edges[:-1] + half, half / 2.0)
        ends = primitive_of_f(edges)
        scale = float(np.nanmax(np.abs(np.where(np.isfinite(split), split, np.nan)), initial=0.0)) or 1e-300
        known = np.isfinite(split) & (np.abs(whole - split) <= 1e-8 * np.abs(split) + 1e-12 * scale)
        rounding = 1e-11 * np.nanmax(np.abs(np.where(np.isfinite(ends), ends, 0.0)))
        wrong = known & ~(np.abs(np.diff(ends) - split) <= 1e-5 * np.abs(split) + 1e-7 * scale + rounding)
    # One piece at each end may touch a point where F is not defined (log at 0).
    if wrong[1:-1].any():
        return False
    return True if known.any() else None


def _log_modulus(arg: sp.Expr) -> sp.Expr:
    """log|arg| for an *arg* that is real when its symbols are, and may be negative; log(arg) for any other."""
    real = arg.xreplace({symbol: sp.Symbol(symbol.name, real=True) for symbol in arg.free_symbols})
    return sp.log(sp.Abs(arg)) if arg.free_symbols and real.is_real and not real.is_nonnegative else sp.log(arg)


def definite(expression: str, parameters: Sequence[str], values: Mapping[str, float], start: float,
             stop: float, *, functions: Functions | None = None) -> tuple[float, str]:
    """The area from *start* to *stop* for these parameter values: (the number, the integral's exact form)."""
    return _definite(expression, parameters, values, [("x", start, stop, "a_", "b_")], functions)


def double_definite(expression: str, parameters: Sequence[str], values: Mapping[str, float],
                    x_range: tuple[float, float], y_range: tuple[float, float], *,
                    functions: Functions | None = None) -> tuple[float, str]:
    """The volume under f(x, y) over the rectangle: (the number, the double integral's exact form)."""
    return _definite(expression, parameters, values, [("x", *x_range, "a_", "b_"), ("y", *y_range, "c_", "d_")],
                     functions)


def _definite(expression: str, parameters: Sequence[str], values: Mapping[str, float],
              ranges: Sequence[tuple[str, float, float, str, str]], functions: Functions | None) -> tuple[float, str]:
    """Over *ranges* (variable, from, to, and the names of the two in the exact form). ValueError when there is no
    closed form, or none found in SECONDS_PER_INTEGRAL.

    SymPy's is compared with the area computed from f: it takes some of the guards' Max for a constant."""
    expr, _x, symbols = parse(expression, parameters, functions)
    expr = real(expr)

    def work() -> tuple[float, str]:
        integral = exact(sp.integrate(expr, *((sp.Symbol(name, real=True), sp.Float(low), sp.Float(high))
                                              for name, low, high, _a, _b in ranges)))
        if integral.has(sp.Integral):
            raise ValueError(f"No closed-form integral of {expression}.")
        number = integral.subs({real(symbol): float(values.get(str(symbol), 1.0)) for symbol in symbols})
        general = sp.integrate(expr, *(sp.symbols((name, a, b), real=True) for name, _low, _high, a, b in ranges))
        return float(sp.N(number)), str(sp.simplify(general))

    f = numeric(expression, parameters, values, variables=[name for name, *_ in ranges], functions=functions)
    area = _area_under(f, [(low, high) for _name, low, high, _a, _b in ranges])

    def agrees(number: float) -> bool:
        return bool(np.isfinite(number)) and (area is None or abs(number - area) <= 1e-5 * abs(area) + 1e-9)

    try:
        if len(ranges) == 1 and area is not None:  # F(b) - F(a): quicker, and F may be known already
            _name, low, high, a, b = ranges[0]
            text = checked_primitive(expression, parameters, values, (low, high), functions=functions)
            at = numeric(text, parameters, values, functions=functions)(np.array([low, high]))
            if agrees(float(at[1] - at[0])):
                found, x, _symbols = parse(text, parameters, functions)
                return float(at[1] - at[0]), str(found.subs(x, sp.Symbol(b)) - found.subs(x, sp.Symbol(a)))
    except NotInTime:
        raise
    except ValueError:
        pass  # SymPy may still have the area where it has no one formula for all x
    try:
        number, general = within_time(work, SECONDS_PER_INTEGRAL)
    except ValueError:
        raise
    except Exception as exc:  # noqa: BLE001 - SymPy fails in many ways (NotInvertible, a number it cannot make...)
        raise ValueError(f"No closed-form integral of {expression}: {exc}") from exc
    if not agrees(number):
        raise ValueError(f"The integral SymPy finds of {expression} is not the area under it.")
    return number, general


def _area_under(f: Callable[..., np.ndarray], ranges: Sequence[tuple[float, float]]) -> float | None:
    """The integral of *f* over *ranges* (one or two), by Gauss's rule piece by piece; None where that is not
    sure: a pole, or more detail than the pieces have."""
    nodes, weights = np.polynomial.legendre.leggauss(8)

    def total(pieces: int) -> float:
        points, sizes = [], []
        for low, high in ranges:
            edges = np.linspace(low, high, pieces + 1)
            half = np.diff(edges)[:, None] / 2.0
            points.append((edges[:-1, None] + half * (nodes + 1.0)).ravel())
            sizes.append((half * weights).ravel())
        grid = np.meshgrid(*points, indexing="ij")
        values = f(*(axis.ravel() for axis in grid)).reshape(grid[0].shape)
        for size in reversed(sizes):
            values = values @ size
        return float(values)

    pieces = 400 if len(ranges) == 1 else 40
    rough, fine = total(pieces), total(2 * pieces + 1)
    return fine if np.isfinite(fine) and abs(fine - rough) <= 1e-6 * abs(fine) + 1e-10 else None


def numeric(expression: str, parameters: Sequence[str], values: Mapping[str, float], *,
            variables: Sequence[str] = ("x",), functions: Functions | None = None) -> Callable[..., np.ndarray]:
    """The expression as a function of arrays, one for each of *variables*, for these parameter values."""
    expr, _x, symbols = parse(expression, parameters, functions)
    compiled = _numeric(expr, *(sp.Symbol(name) for name in variables), *symbols)
    numbers = [float(values.get(str(symbol), 1.0)) for symbol in symbols]
    return lambda *at: compiled(*(np.asarray(one, dtype=float) for one in at), *numbers)


def evaluate(expression: str, parameters: Sequence[str], values: Mapping[str, float], x: np.ndarray, *,
             functions: Functions | None = None) -> np.ndarray:
    """The expression at each x, for these parameter values; nan where it is not a real number."""
    return numeric(expression, parameters, values, functions=functions)(x).copy()


def evaluate2d(expression: str, parameters: Sequence[str], values: Mapping[str, float], x: np.ndarray,
               y: np.ndarray, *, functions: Functions | None = None) -> np.ndarray:
    """f(x, y) at each (x, y) pair, for these parameter values; nan where it is not a real number."""
    return numeric(expression, parameters, values, variables=("x", "y"), functions=functions)(x, y).copy()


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

    f = _numeric(expr, x)
    grid = np.linspace(start, stop, 4001)
    values = f(grid)
    roots = []
    for index, (left, right) in enumerate(zip(grid[:-1], grid[1:])):
        f_left, f_right = values[index], values[index + 1]
        if np.isfinite(f_left) and np.isfinite(f_right) and f_left * f_right < 0:
            roots.append(float(brentq(f, left, right)))
    # The grid falls where it is not defined, and the sign changes across it: the slope at the tip of sqrt(|x|).
    for index in np.flatnonzero(~np.isfinite(values[1:-1])) + 1:
        if np.sign(values[index - 1]) * np.sign(values[index + 1]) < 0:
            roots.append(float(grid[index]))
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
    f = _numeric(expr, x)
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


def with_values(expr: sp.Expr, symbols: Sequence[sp.Symbol], values: Mapping[str, float], *,
                guarded: bool = False) -> sp.Expr:
    """*expr* for these parameter values, without the numerical guards of x - with them when *guarded*."""
    from app.functions import library

    expr = expr.subs({symbol: sp.Float(float(values.get(str(symbol), 1.0))) for symbol in symbols})
    # pos(2.0), a guard of a parameter's value: that number, or a limit keeps it unworked (oo**(1/pos(2))).
    guards = tuple(library.GUARDS.values())
    expr = expr.replace(lambda part: isinstance(part, guards) and part.is_number,
                        lambda part: sp.Float(_number(part, sp.Symbol("x"), 0.0)))
    return expr if guarded else _unguarded(expr)


#: After a domain that could only be worked out on the interval studied (a periodic function's, one with endless holes).
IN_INTERVAL = " | interval"


def _domain(expr: sp.Expr, x: sp.Symbol, interval: sp.Interval) -> str:
    """Where *expr* is defined and continuous: on the whole real line, not only on the interval studied.

    SymPy writes a periodic function's holes as a set of integers, or gets them wrong (sqrt(sin x) comes out as
    [0, pi]): there the domain is the one within *interval*, marked IN_INTERVAL.
    """
    from sympy.calculus.util import continuous_domain

    try:
        whole = continuous_domain(expr, x, sp.S.Reals)
        repeats = whole != sp.S.Reals and sp.periodicity(expr, x) not in (None, 0)
        pieces = whole.args if isinstance(whole, sp.Union) else (whole,)
        if not repeats and all(piece == sp.S.Reals or isinstance(piece, (sp.Interval, sp.FiniteSet))
                               for piece in pieces):
            return _left_to_right(whole)
    except Exception:  # noqa: BLE001 - an optional part: SymPy fails in many ways
        pass
    try:
        found = _periodic_domain(expr, x, interval) or continuous_domain(expr, x, interval)
        return _left_to_right(found) + IN_INTERVAL
    except Exception:  # noqa: BLE001
        return "not found"


def _left_to_right(domain: sp.Set) -> str:
    """str(domain) with a union's intervals in order along the line: SymPy's own order is not."""
    if not isinstance(domain, sp.Union) or not all(isinstance(piece, sp.Interval) for piece in domain.args):
        return str(domain)
    return f"Union({', '.join(str(piece) for piece in sorted(domain.args, key=lambda piece: float(piece.start)))})"


def _periodic_domain(expr: sp.Expr, x: sp.Symbol, interval: sp.Interval) -> sp.Set | None:
    """A periodic function's domain in *interval*: that of one period, repeated; None for any other function.

    SymPy asked for the whole interval loses the periods left of zero.
    """
    from sympy.calculus.util import continuous_domain

    period = sp.periodicity(expr, x)
    if period in (None, 0):
        return None
    base = continuous_domain(expr, x, sp.Interval(0, period))
    pieces = base.args if isinstance(base, sp.Union) else (base,)
    first, last = int(sp.floor(interval.start / period)) - 1, int(sp.ceiling(interval.end / period)) + 1
    if not all(isinstance(piece, sp.Interval) for piece in pieces) or (last - first) * len(pieces) > 40:
        return None  # not intervals, or more of them than a report can list
    repeated = sp.Union(*(sp.Interval(piece.start + k * period, piece.end + k * period, piece.left_open,
                                      piece.right_open) for k in range(first, last) for piece in pieces))
    return repeated.intersect(interval)


def study(expression: str, parameters: Sequence[str], values: Mapping[str, float], start: float, stop: float, *,
          functions: Functions | None = None) -> Study:
    """Domain, zeros, limits (at infinity and at the singularities), maxima, minima and inflections of the
    expression in x, for these parameter values, between *start* and *stop*."""
    expr, x_plain, symbols = parse(expression, parameters, functions)
    x = sp.Symbol("x", real=True)
    expr = exact(with_values(expr, symbols, values).subs(x_plain, x))
    drawn = with_values(parse(expression, parameters, functions)[0], symbols, values, guarded=True).subs(x_plain, x)
    interval = sp.Interval(sp.Float(start), sp.Float(stop))
    domain = _domain(expr, x, interval)

    points: list[tuple[float, float, str]] = []
    step = (stop - start) * 1e-6 or 1e-6

    def sides(of: sp.Expr, root: float) -> tuple[float, float]:
        return _number(of, x, root - step), _number(of, x, root + step)

    first = exact(smooth(sp.diff(expr, x)))
    second = exact(smooth(sp.diff(expr, x, 2)))
    zeros, cut_zeros = _roots(expr, x, start, stop)
    stationary, cut_stationary = _roots(first, x, start, stop)
    bends, cut_bends = _roots(second, x, start, stop)
    cut = cut_zeros or cut_stationary or cut_bends

    def pole(of: sp.Expr, root: float) -> bool:
        """Whether *of* runs to infinity at *root*: larger and larger nearer to it."""
        near = np.nanmax(np.abs([_number(of, x, root + sign * step * 1e-2) for sign in (-1, 1)]), initial=0.0)
        return bool(near > 10.0 * np.nanmax(np.abs(sides(of, root)), initial=0.0))

    zeros = [root for root in zeros if not pole(expr, root)]
    stationary = [root for root in stationary if not pole(expr, root)]
    bends = [root for root in bends if not pole(expr, root)]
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
        if before * after < 0 and not any(kind == "stationary" and abs(root - other) < 1e-9
                                          for other, _value, kind in points):
            points.append((root, _number(expr, x, root), "inflection"))

    limits: dict[str, str] = {}
    # SymPy does not return from the limit of an incomplete beta or gamma: not asked.
    hard = any(type(part).__name__ in ("beta_cdf", "lowergamma", "uppergamma", "hyp2f1", "voigt_area")
               for part in sp.preorder_traversal(expr))
    asymptotes: list[tuple[str, str, str]] = []
    complete = not hard
    is_line = bool(expr.is_polynomial(x)) and sp.degree(expr, x) <= 1
    for label, point in () if hard else (("x -> -oo", -sp.oo), ("x -> +oo", sp.oo)):
        sign = 1.0 if point == sp.oo else -1.0
        far = sign * np.array([1e2, 1e3, 1e4])
        there = _numeric(expr, x)(far)
        if np.isnan(there).all() or not np.isclose(there, _numeric(drawn, x)(far), equal_nan=True).any():
            # sqrt(x) has no values towards -oo, though SymPy gives it a limit; and a guard may hold x at 0 there.
            limits[label] = "not defined"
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
    # log|x| goes to infinity too slowly for pole(): no point of the curve lies on a vertical asymptote.
    walls = [float(line.split("=")[1]) for of, line, _where in asymptotes if of == "vertical"]
    points = [point for point in points if not any(abs(point[0] - wall) < 10.0 * step for wall in walls)]
    note = (f"it oscillates: only the first {MAX_POINTS_PER_KIND} points of each kind are listed" if cut else "")
    candidates = [0.0] if start <= 0.0 <= stop else []
    candidates += [point[0] for point in points] + [float(point) for point in singular]
    symmetry = _symmetry(expr, x, start, stop, candidates, is_line)
    return Study(domain, tuple(points), limits, note, tuple(asymptotes), complete, symmetry)
