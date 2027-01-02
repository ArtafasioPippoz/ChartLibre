"""The function library as SymPy functions: the fit models, in the same form as a project's __sympy__ functions.

Each entry is what a __sympy__ row holds - a name, its kind ("expression", or "code" for what SymPy cannot
write), its parameters with their starting values, the formula - plus where it is shown (category,
description, keywords, goals), how many independent variables it has (ndim) and the estimator of its
starting values (guess, step 2 of dev/plans/sympy_library_plan.txt). The entries are generated from the
classes in app/functions by dev/tools/translate_function_library.py; dev/tests/test_function_library.py
checks that each gives the class's numbers.

The guards keep the formulas readable and the numbers the classes' own - functions of their own name,
computed by the classes' numpy helpers and differentiated as each says:
- pos(s): |s|, and EPS where it would be 0 - a width, a rate, a shape that must stay positive;
- nz(d): d, and EPS where it would be 0 - a denominator;
- safe(x): x, kept EPS away from 0 on its own side;
- finite(v): v, and 0 where it is not finite - a density's infinity at its edge.
"""
from __future__ import annotations

from app.functions import safe_formula, scipy_functions, special_numerics
from collections.abc import Callable, Mapping, Sequence
from typing import Any

import numpy as np
import sympy as sp

#: How close to zero a guard lets a value come.
EPS = 1e-12

class _Guard(sp.Function):
    """A guard: computed as the classes' numpy helper did (NUMPY_MODULES), differentiated as fdiff says."""


class pos(_Guard):
    """pos(s): |s|, and EPS where it would be 0 - a width, a rate, a shape that must stay positive."""

    def fdiff(self, argindex: int = 1) -> sp.Expr:
        del argindex
        return sp.sign(self.args[0])


class nz(_Guard):
    """nz(d): d, and EPS where it would be 0 - a denominator."""

    def fdiff(self, argindex: int = 1) -> sp.Expr:
        del argindex
        return sp.Integer(1)


class safe(_Guard):
    """safe(x): x, kept EPS away from 0 on its own side."""

    def fdiff(self, argindex: int = 1) -> sp.Expr:
        del argindex
        return sp.Integer(1)


class finite(_Guard):
    """finite(v): v, and 0 where it is not finite (numpy's nan_to_num) - a density's infinity at its edge."""

    def fdiff(self, argindex: int = 1) -> sp.Expr:
        del argindex
        return sp.Integer(1)


#: The guards by the names the expressions use.
GUARDS: dict[str, type[_Guard]] = {"pos": pos, "nz": nz, "safe": safe, "finite": finite}


class voigt(sp.Function):
    """voigt(u, sigma, gamma): the Voigt profile - a Gaussian of *sigma* convolved with a Lorentzian of half
    width *gamma*, at *u* from its centre, of area 1 - which SymPy has no form of: computed by scipy's
    voigt_profile, Re[wofz((u + i gamma) / (sigma sqrt 2))] / (sigma sqrt(2 pi))."""

    nargs = 3

    @classmethod
    def eval(cls, u: Any, sigma: Any, gamma: Any) -> sp.Expr | None:
        del sigma, gamma
        return sp.S.Zero if u.is_infinite else None

    def fdiff(self, argindex: int = 1) -> sp.Expr:
        return voigt_derivative(*self.args, 0, 0).fdiff(argindex)


class voigt_derivative(sp.Function):
    """voigt_derivative(u, sigma, gamma, n, m): the Voigt profile differentiated n times in u and m in gamma.

    Exact, from w' = -2 z w + 2 i / sqrt(pi) for the w = wofz(z) the profile is the real part of: the first in u is
    -(u V - gamma D) / sigma**2, V the profile and D the same with w's imaginary part. One in sigma is
    sigma d²/du², as for any convolution with a Gaussian, so that these are all there are."""

    nargs = 5

    @classmethod
    def eval(cls, u: Any, sigma: Any, gamma: Any, n: Any, m: Any) -> sp.Expr | None:
        del sigma, gamma, n, m
        return sp.S.Zero if u.is_infinite else None

    def fdiff(self, argindex: int = 1) -> sp.Expr:
        u, sigma, gamma, n, m = self.args
        if argindex == 1:
            return voigt_derivative(u, sigma, gamma, n + 1, m)
        if argindex == 2:
            return sigma * voigt_derivative(u, sigma, gamma, n + 2, m)
        if argindex == 3:
            return voigt_derivative(u, sigma, gamma, n, m + 1)
        raise sp.core.function.ArgumentIndexError(self, argindex)


class voigt_area(sp.Function):
    """voigt_area(u, sigma, gamma): the area under the Voigt profile from its centre to *u*."""

    nargs = 3

    def fdiff(self, argindex: int = 1) -> sp.Expr:
        if argindex != 1:
            raise sp.core.function.ArgumentIndexError(self, argindex)
        return voigt(*self.args)


class dawson(sp.Function):
    """dawson(x): exp(-x**2) times the integral of exp(t**2) from 0. SymPy's form, with erfi, overflows from 27 on."""

    nargs = 1

    def fdiff(self, argindex: int = 1) -> sp.Expr:
        del argindex
        return 1 - 2 * self.args[0] * dawson(self.args[0])


class _Elliptic(sp.Function):
    """A function of (u, m), differentiated in u."""

    nargs = 2

    def fdiff(self, argindex: int = 1) -> sp.Expr:
        if argindex != 1:
            raise sp.core.function.ArgumentIndexError(self, argindex)
        return self._slope(*self.args)


class jacobi_sn(_Elliptic):
    """jacobi_sn(u, m): Jacobi's sine, m = k**2; with jacobi_cn, jacobi_dn, and the amplitude jacobi_am."""

    def _slope(self, u: sp.Expr, m: sp.Expr) -> sp.Expr:
        return jacobi_cn(u, m) * jacobi_dn(u, m)


class jacobi_cn(_Elliptic):
    def _slope(self, u: sp.Expr, m: sp.Expr) -> sp.Expr:
        return -jacobi_sn(u, m) * jacobi_dn(u, m)


class jacobi_dn(_Elliptic):
    def _slope(self, u: sp.Expr, m: sp.Expr) -> sp.Expr:
        return -m * jacobi_sn(u, m) * jacobi_cn(u, m)


class jacobi_am(_Elliptic):
    def _slope(self, u: sp.Expr, m: sp.Expr) -> sp.Expr:
        return jacobi_dn(u, m)


class airyai_area(sp.Function):
    """airyai_area(x): the integral of Ai from 0."""

    nargs = 1

    def fdiff(self, argindex: int = 1) -> sp.Expr:
        del argindex
        return sp.airyai(self.args[0])


class airybi_area(sp.Function):
    """airybi_area(x): the integral of Bi from 0."""

    nargs = 1

    def fdiff(self, argindex: int = 1) -> sp.Expr:
        del argindex
        return sp.airybi(self.args[0])


class hyp2f1(sp.Function):
    """hyp2f1(a, b, c, z): Gauss' hypergeometric function, computed by scipy - which SymPy's own, hyper, is not."""

    nargs = 4

    def fdiff(self, argindex: int = 4) -> sp.Expr:
        a, b, c, z = self.args
        if argindex != 4:
            raise sp.core.function.ArgumentIndexError(self, argindex)
        return a * b / c * hyp2f1(a + 1, b + 1, c + 1, z)


class beta_cdf(sp.Function):
    """beta_cdf(t, a, b): the incomplete beta function, 1 at t = 1. As betainc_regularized(a, b, 0, t), which SymPy
    writes for NumPy as a difference without brackets: wrong when it is divided by something."""

    nargs = 3

    def fdiff(self, argindex: int = 1) -> sp.Expr:
        t, a, b = self.args
        if argindex != 1:
            raise sp.core.function.ArgumentIndexError(self, argindex)
        return t ** (a - 1) * (1 - t) ** (b - 1) * sp.gamma(a + b) / (sp.gamma(a) * sp.gamma(b))


def _betainc_regularized(a: Any, b: Any, start: Any, stop: Any) -> sp.Expr:
    """SymPy's of that name, as beta_cdf."""
    return beta_cdf(stop, a, b) - (0 if start == 0 else beta_cdf(start, a, b))


def _betainc(a: Any, b: Any, start: Any, stop: Any) -> sp.Expr:
    return sp.gamma(a) * sp.gamma(b) / sp.gamma(a + b) * _betainc_regularized(a, b, start, stop)


#: The functions of their own an expression may call besides SymPy's, by name: what SymPy has no form of.
SPECIAL: dict[str, type[sp.Function]] = {"voigt": voigt, "voigt_derivative": voigt_derivative,
                                         "voigt_area": voigt_area, "hyp2f1": hyp2f1, "beta_cdf": beta_cdf,
                                         "dawson": dawson, "jacobi_sn": jacobi_sn, "jacobi_cn": jacobi_cn,
                                         "jacobi_dn": jacobi_dn, "jacobi_am": jacobi_am,
                                         "airyai_area": airyai_area, "airybi_area": airybi_area, **scipy_functions.SPECIAL}


#: The functions of SPECIAL that are a routine's numbers: no formula SymPy could write in their place.
ROUTINES: tuple[str, ...] = ("voigt", "voigt_derivative", "dawson", "jacobi_sn", "jacobi_cn", "jacobi_dn", *scipy_functions.SPECIAL)


def _pos(value: Any) -> np.ndarray:
    arr = np.asarray(value, dtype=float)
    return np.where(np.abs(arr) < EPS, EPS, np.abs(arr))


def _nz(value: Any) -> np.ndarray:
    arr = np.asarray(value, dtype=float)
    return np.where(np.abs(arr) < EPS, EPS, arr)


def _safe(value: Any) -> np.ndarray:
    arr = np.asarray(value, dtype=float)
    return np.where(np.abs(arr) < EPS, np.sign(arr + EPS) * EPS, arr)


def _finite(value: Any) -> np.ndarray:
    return np.nan_to_num(np.asarray(value, dtype=float), nan=0.0, posinf=0.0, neginf=0.0)


def _voigt(u: Any, sigma: Any, gamma: Any) -> np.ndarray:
    from scipy.special import voigt_profile

    return voigt_profile(np.asarray(u, dtype=float), np.asarray(sigma, dtype=float), np.asarray(gamma, dtype=float))


def _voigt_derivative(u: Any, sigma: Any, gamma: Any, n: Any, m: Any) -> np.ndarray:
    """From w's derivatives: by their recurrence, and far out - where that loses the digits - term by term from
    w's series in 1/z."""
    from scipy.special import wofz

    u, sigma, gamma = np.broadcast_arrays(*(np.asarray(value, dtype=float) for value in (u, sigma, gamma)))
    order, width = int(n) + int(m), np.abs(sigma) * np.sqrt(2.0)
    z = (u + 1j * np.abs(gamma)) / width
    before, w = np.zeros_like(z), wofz(z)
    for k in range(order):
        before, w = w, -2.0 * z * w - 2.0 * k * before + (2j / np.sqrt(np.pi) if k == 0 else 0.0)
    far = np.abs(z) > 8.0
    if order and far.any():
        at = z[far]
        # i/sqrt(pi) * sum of (2k - 1)!!/2**k / z**(2k + 1), each differentiated *order* times.
        factor, total = 1j / np.sqrt(np.pi), np.zeros_like(at)
        for k in range(20):
            falling = np.prod(np.arange(2 * k + 1, 2 * k + 1 + order, dtype=float))
            total += factor * falling * (-1.0) ** order / at ** (2 * k + 1 + order)
            factor *= (2 * k + 1) / 2.0
        w = np.array(w)
        w[far] = total
    return np.real(1j ** int(m) * w) / (width ** (order + 1) * np.sqrt(np.pi))


def _voigt_area(u: Any, sigma: Any, gamma: Any) -> np.ndarray:
    """By Gauss' rule in t, u = s sinh(t): the profile is smooth at the scale s, and its tails are a power of u."""
    u, sigma, gamma = np.broadcast_arrays(*(np.asarray(value, dtype=float) for value in (u, sigma, gamma)))
    scale = np.maximum(np.abs(sigma), np.abs(gamma))
    end = np.arcsinh(u / scale)
    nodes, weights = np.polynomial.legendre.leggauss(16)
    total = np.zeros(u.shape)
    for piece in range(8):
        for node, weight in zip(nodes, weights, strict=True):
            t = end * (piece + (node + 1.0) / 2.0) / 8.0
            total += weight * _voigt(scale * np.sinh(t), sigma, gamma) * np.cosh(t)
    return total * scale * end / 16.0


def _beta_cdf(t: Any, a: Any, b: Any) -> np.ndarray:
    from scipy.special import betainc

    return betainc(a, b, np.asarray(t, dtype=float))


def _hyper(above: Any, below: Any, z: Any) -> np.ndarray:
    """The generalised hypergeometric series pFq, which SciPy lacks past 2F1: the integral of J0 is one."""
    z = np.asarray(z)
    z = z.astype(complex if np.iscomplexobj(z) else float)
    if len(above) == 2 and len(below) == 1:
        from scipy import special

        return special.hyp2f1(*above, *below, z)
    total, term = np.ones_like(z), np.ones_like(z)
    # Beyond this the terms are so much larger than their sum that its digits are lost.
    near = np.abs(z) <= (40.0 if len(above) < len(below) else 8.0 if len(above) == len(below) else 0.5)
    for n in range(200):
        factor = np.prod([a + n for a in above]) / (np.prod([b + n for b in below]) * (n + 1.0))
        term = np.where(near, term * factor * z, 0.0)
        total = total + term
        if not np.any(np.abs(term) > 1e-17 * np.abs(total)):
            break
    if not near.all():
        import mpmath

        def one(value: Any) -> complex:
            try:
                return complex(mpmath.hyper(above, below, value))
            except (ValueError, ZeroDivisionError, mpmath.libmp.NoConvergence):
                return complex(np.nan)

        far = np.array([one(value) if np.isfinite(value) else complex(np.nan) for value in z[~near]])
        total = np.array(total)
        total[~near] = far if np.iscomplexobj(z) else far.real
    return total


def _polygamma(order: Any, z: Any) -> np.ndarray:
    """scipy's, and for a complex *z*, which scipy's refuses past the first: z taken to the right by the
    recurrence, where the asymptotic series is good."""
    from math import factorial

    from scipy import special

    z, n = np.asarray(z), int(order)
    if n == 0:
        return special.digamma(z)
    if not np.iscomplexobj(z):
        return special.polygamma(n, z)
    finite = z.real[np.isfinite(z.real)]
    steps = int(np.clip(np.ceil(15.0 - finite.min(initial=15.0)), 0, 500))
    total = sum((factorial(n) / (z + k) ** (n + 1) for k in range(steps)), np.zeros(z.shape, dtype=complex))
    far = z + steps
    total = total + factorial(n - 1) / far ** n + factorial(n) / (2 * far ** (n + 1))
    for k, bernoulli in enumerate(special.bernoulli(20)[2::2], start=1):
        total = total + bernoulli * factorial(2 * k + n - 1) / factorial(2 * k) / far ** (2 * k + n)
    return total if n % 2 else -total


def _maximum(*values: Any) -> Any:
    result = values[0]
    for value in values[1:]:
        result = np.maximum(result, value)
    return result


def _minimum(*values: Any) -> Any:
    result = values[0]
    for value in values[1:]:
        result = np.minimum(result, value)
    return result


#: What lambdify reads the expressions with: the guards as the classes computed them, Max/Min element-wise.
NUMPY_MODULES: list[Any] = [{"pos": _pos, "nz": _nz, "safe": _safe, "finite": _finite, "Max": _maximum,
                             "Min": _minimum, "voigt": _voigt, "voigt_derivative": _voigt_derivative,
                             "voigt_area": _voigt_area, "beta_cdf": _beta_cdf, "polygamma": _polygamma,
                             "hyper": _hyper, **special_numerics.MODULES, **scipy_functions.MODULES}, "scipy", "numpy"]


def identifier(name: str) -> str:
    """The name an expression calls a library function by: "Gaussian peak" -> Gaussian_peak."""
    import re

    return re.sub(r"\W+", "_", str(name)).strip("_")


def called_names(code: str) -> list[str]:
    """The names *code* calls as functions - Gaussian_peak(x, A, mu, s) - in order, once each."""
    import re

    return list(dict.fromkeys(re.findall(r"\b([A-Za-z_]\w*)\s*\(", str(code))))


class CallError(ValueError):
    """A function that calls itself (through others), or one that cannot be called here."""


def _callable(name: str, params: list[str], ndim: int, code: str, kind: str, functions: Mapping[str, Mapping],
              chain: tuple[str, ...]) -> Any:
    """*name* as an expression calls it: a Lambda of its formula (exact through derivatives), or for code a
    numeric function (implemented_function: no exact derivative)."""
    variables = [sp.Symbol("x")] if ndim == 1 else [sp.Symbol("x"), sp.Symbol("y")]
    symbols = [sp.Symbol(param) for param in params]
    if kind == "expression":
        body = safe_formula.sympify(str(code).replace("^", "**"),
                          locals=sympy_locals(params, ndim, code=code, functions=functions, chain=chain))
        return sp.Lambda((*variables, *symbols), body)
    numeric_function = numeric({"name": name, "kind": "code", "code": code, "params": params, "ndim": ndim})
    implementation = (lambda x, *p: numeric_function(x, np.asarray(p, dtype=float))) if ndim == 1 else \
        (lambda x, y, *p: numeric_function(x, y, np.asarray(p, dtype=float)))
    from sympy.utilities.lambdify import implemented_function

    return implemented_function(sp.Function(name), implementation)


def _stored_code_callable(name: str, info: Mapping[str, Any], functions: Mapping[str, Mapping]) -> Any:
    """A project's code function as an expression calls it: numeric (no exact derivative), through the model
    the store makes of it."""
    from sympy.utilities.lambdify import implemented_function

    from app.data_operations import sympy_store

    model = sympy_store.make_model({**info, "name": name}, functions)
    if int(info["ndim"]) == 2:
        implementation = lambda x, y, *p: model(np.column_stack(np.broadcast_arrays(  # noqa: E731
            np.asarray(x, dtype=float), np.asarray(y, dtype=float))), np.asarray(p, dtype=float))
    else:
        implementation = lambda x, *p: model(np.asarray(x, dtype=float), np.asarray(p, dtype=float))  # noqa: E731
    return implemented_function(sp.Function(name), implementation)


def sympy_locals(parameters: list[str], ndim: int = 1, *, code: str = "",
                 functions: Mapping[str, Mapping] | None = None, chain: tuple[str, ...] = ()) -> dict[str, Any]:
    """The names an expression is read with: x (and y), its parameters, the guards - and the functions *code*
    calls: a project's own (*functions*, the __sympy__ rows by name: trusted, expression or code) or the
    library's. *chain* is who is calling, to refuse a function that calls itself."""
    names: dict[str, Any] = {"x": sp.Symbol("x"), "y": sp.Symbol("y"), "z": sp.Symbol("z")}
    for name in called_names(code):
        if name in GUARDS or name in SPECIAL or name in parameters or hasattr(sp, name):
            continue  # pos, a parameter, exp, sin...: not a function of the project or the library
        if name in chain:
            raise CallError(f"{' -> '.join((*chain, name))}: a function cannot call itself.")
        row = (functions or {}).get(name)
        if row is not None:
            from app.data_operations import sympy_store

            if not sympy_store.is_trusted(row):
                raise CallError(f"'{name}' is not trusted on this computer: it cannot be called.")
            info = sympy_store.payload(row)
            if str(info["source_type"]) == "code":  # a class or a def: run as Fit Curve runs it
                names[name] = _stored_code_callable(name, info, functions or {})
                continue
            names[name] = _callable(name, list(info["params"]), int(info["ndim"]), str(info["code_string"]),
                                    str(info["source_type"]), functions or {}, (*chain, name))
            continue
        entry = get(name) or next((item for item in ENTRIES if identifier(item["name"]) == name), None)
        if entry is not None:
            names[name] = _callable(name, list(entry["params"]), int(entry["ndim"]), str(entry["code"]),
                                    str(entry["kind"]), functions or {}, (*chain, name))
    names.update(GUARDS)
    names.update(SPECIAL)
    names.update(betainc=_betainc, betainc_regularized=_betainc_regularized)
    names.update({name: sp.Symbol(name) for name in parameters})
    del ndim
    return names


def expression(entry: Mapping[str, Any]) -> sp.Expr:
    """An "expression" entry's formula as SymPy, its guards as the functions pos, nz, safe and finite."""
    if entry.get("kind") != "expression":
        raise ValueError(f"'{entry.get('name')}' is a code function: it has no SymPy expression.")
    return safe_formula.sympify(str(entry["code"]), locals=sympy_locals(list(entry["params"]), int(entry.get("ndim", 1)),
                                                              code=str(entry["code"]), chain=(str(entry["name"]),)))


def numeric(entry: Mapping[str, Any]) -> Callable[..., np.ndarray]:
    """The entry as numpy: f(x, p) - or f(x, y, p) for a surface - p the parameters in order."""
    params = [sp.Symbol(name) for name in entry["params"]]
    ndim = int(entry.get("ndim", 1))
    variables = (sp.Symbol("x"),) if ndim == 1 else (sp.Symbol("x"), sp.Symbol("y"))
    if entry.get("kind") == "expression":
        formula = expression(entry)
        function = sp.lambdify((*variables, *params), formula, modules=NUMPY_MODULES)

        def evaluate(*args: Any) -> np.ndarray:
            *coordinates, p = args
            arrays = [np.asarray(value, dtype=float) for value in coordinates]
            value = function(*arrays, *np.asarray(p, dtype=float))
            return np.broadcast_to(np.asarray(value, dtype=float), np.broadcast(*arrays).shape).copy()
        evaluate.jacobian = analytic_jacobian(formula, variables, params)  # type: ignore[attr-defined]
        return evaluate
    return _code_function(entry)


def analytic_jacobian(formula: sp.Expr, variables: Sequence[sp.Symbol], params: Sequence[sp.Symbol],
                      ) -> Callable[..., np.ndarray | None]:
    """The derivatives of *formula* with respect to each parameter, as numpy: J(x, p) - J(x, y, p) for a surface.

    J gives one row per point and one column per parameter, or None where SymPy cannot differentiate the
    formula or numpy cannot evaluate the derivatives: the fit then takes finite
    differences, as for a code function. Differentiated and compiled on the first call, not with the model:
    a function only drawn never pays for it.
    """
    compiled: list[Any] = []

    def jacobian(*args: Any) -> np.ndarray | None:
        if not compiled:
            try:
                derivatives = [sp.diff(formula, symbol) for symbol in params]
                if any(term.has(sp.Derivative, sp.Subs) for term in derivatives):
                    compiled.append(None)
                else:
                    compiled.append(sp.lambdify((*variables, *params), derivatives, modules=NUMPY_MODULES))
            except Exception:
                compiled.append(None)
        if compiled[0] is None:
            return None
        *coordinates, p = args
        arrays = [np.asarray(value, dtype=float) for value in coordinates]
        shape = np.broadcast(*arrays).shape
        try:
            with np.errstate(all="ignore"):
                columns = compiled[0](*arrays, *np.asarray(p, dtype=float))
            matrix = np.empty((int(np.prod(shape)), len(params)), dtype=float)
            for index, column in enumerate(columns):
                matrix[:, index] = np.broadcast_to(np.asarray(column, dtype=float), shape).ravel()
        except Exception:
            return None
        return matrix if np.all(np.isfinite(matrix)) else None
    return jacobian


def _code_function(entry: Mapping[str, Any]) -> Callable[..., np.ndarray]:
    """A "code" entry (shipped with the application, so trusted): its body as the class's execute ran it."""
    import scipy.special as spsp

    from app.plugin_api.functions import base

    ndim = int(entry.get("ndim", 1))
    head = "def execute(x, p):\n" if ndim == 1 else "def execute(x, y, p):\n"
    body = "".join(f"    {line}\n" for line in str(entry["code"]).splitlines())
    namespace: dict[str, Any] = {"np": np, "spsp": spsp, **{name: getattr(base, name) for name in
                                                            ("_pos", "_eps", "_safe_x", "_positive_x")}}
    exec(compile(head + body, f"<library {entry['name']}>", "exec"), namespace)
    return namespace["execute"]


def _all() -> tuple[dict, ...]:
    """The fit models, the special functions and surfaces, the laws of physics, then the complex functions - drawn, never fitted."""
    from app.functions import complex_library, dlmf_library, physics_library, special_library

    return ENTRIES + special_library.ENTRIES + dlmf_library.ENTRIES + physics_library.ENTRIES + complex_library.ENTRIES


def entries(*, ndim: int | None = None) -> tuple[dict, ...]:
    """The library's functions; only the curves (1) or the surfaces (2) with *ndim*."""
    return tuple(entry for entry in _all() if ndim is None or int(entry["ndim"]) == ndim)


def get(name: str) -> dict | None:
    """The function called *name* (its name, or the class it was translated from)."""
    return next((entry for entry in _all() if name in (entry["name"], entry.get("class_name"))), None)


def function_class(name: str) -> type:
    """The function *name* as the fit asks a function class: name, params (the labels), p0, execute, initial_guess.

    initial_guess is its estimator (app.functions.estimators), when it has one.
    """
    from app.functions.estimators import ESTIMATORS

    entry = get(name)
    if entry is None:
        raise ValueError(f"No library function called {name!r}.")
    attributes: dict[str, Any] = {"name": entry["name"], "params": list(entry["labels"]), "p0": list(entry["values"]),
                                  "expression": entry.get("expression", ""), "execute": staticmethod(numeric(entry))}
    estimator = ESTIMATORS.get(str(entry.get("guess", "")))
    if estimator is not None:
        attributes["initial_guess"] = staticmethod(estimator)
    return type(str(entry["class_name"]), (), attributes)


# BEGIN GENERATED - by dev/tools/translate_function_library.py, do not edit by hand
ENTRIES: tuple[dict, ...] = ({'name': 'Arctan sigmoid',
  'category': 'Sigmoidal curves',
  'description': 'Smooth transition with heavier tails than logistic.',
  'keywords': '',
  'expression': '<b>Arctan sigmoid</b><br>y = C + A [0.5 + atan(k (x - x₀))/π]',
  'goals': [],
  'params': ['A', 'k', 'x0', 'offset'],
  'labels': ['height A', 'steepness k', 'midpoint x0', 'offset'],
  'values': [1.0, 1.0, 0.0, 0.0],
  'ndim': 1,
  'guess': '',
  'class_name': 'arctan_sigmoid',
  'kind': 'expression',
  'code': 'A*(atan(k*(x - x0))/pi + 0.5) + offset'},
 {'name': 'Arrhenius Kelvin',
  'category': 'Semiconductor and process',
  'description': 'Arrhenius-type temperature dependence. X is temperature in Kelvin.',
  'keywords': '',
  'expression': '<b>Arrhenius</b><br>y = C + A exp(-Ea / (kB T))',
  'goals': [],
  'params': ['A', 'eV', 'offset'],
  'labels': ['A', 'Ea eV', 'offset'],
  'values': [1.0, 0.7, 0.0],
  'ndim': 1,
  'guess': '',
  'class_name': 'arrhenius_kelvin',
  'kind': 'expression',
  'code': 'A*exp(-11604.5181215503*eV/Max(1.0e-12, x)) + offset'},
 {'name': 'Asymmetric Gaussian',
  'category': 'Peak functions',
  'description': 'Gaussian peak with different left and right widths.',
  'keywords': '',
  'expression': '<b>Asymmetric Gaussian</b><br>σ = σL for x < μ, σR otherwise',
  'goals': [],
  'params': ['A', 'mu', 'sigma_left', 'sigma_right', 'offset'],
  'labels': ['amplitude A', 'center mu', 'sigma left', 'sigma right', 'offset'],
  'values': [1.0, 0.0, 1.0, 2.0, 0.0],
  'ndim': 1,
  'guess': '',
  'class_name': 'asymmetric_gaussian_peak',
  'kind': 'expression',
  'code': 'A*exp(-0.5*(-mu + x)**2*Piecewise((pos(sigma_left)**(-2), mu > x), (pos(sigma_right)**(-2), True))) + '
          'offset'},
 {'name': 'Beta CDF scaled',
  'category': 'Statistical distributions',
  'description': 'Scaled beta cumulative distribution over a finite interval.',
  'keywords': '',
  'expression': '<b>Beta CDF scaled</b><br>t=(x-low)/width; y = C + A I_t(α,β)',
  'goals': [],
  'params': ['A', 'alpha', 'beta', 'x_', 'width', 'offset'],
  'labels': ['height A', 'alpha', 'beta', 'lower x', 'width', 'offset'],
  'values': [1.0, 2.0, 2.0, 0.0, 1.0, 0.0],
  'ndim': 1,
  'guess': '',
  'class_name': 'beta_cdf',
  'kind': 'expression',
  'code': 'A*betainc_regularized(pos(alpha), pos(beta), 0, Min(1.0, Max(0.0, (x - x_)/pos(width)))) + offset'},
 {'name': 'Beta PDF scaled',
  'category': 'Statistical distributions',
  'description': 'Scaled beta density over a finite x interval.',
  'keywords': '',
  'expression': '<b>Beta PDF scaled</b><br>t=(x-low)/width; y = C + A t^(α-1)(1-t)^(β-1)/(B(α,β) width)',
  'goals': [],
  'params': ['A', 'alpha', 'beta', 'x_', 'width', 'offset'],
  'labels': ['area A', 'alpha', 'beta', 'lower x', 'width', 'offset'],
  'values': [1.0, 2.0, 2.0, 0.0, 1.0, 0.0],
  'ndim': 1,
  'guess': '',
  'class_name': 'beta_pdf',
  'kind': 'expression',
  'code': 'A*Piecewise((exp((pos(alpha) - 1.0)*log(Min(0.999999999999, Max(1.0e-12, (x - x_)/pos(width)))) + '
          '(pos(beta) - 1.0)*log(1 - Min(0.999999999999, Max(1.0e-12, (x - x_)/pos(width)))) + loggamma(pos(alpha) + '
          'pos(beta)) - loggamma(pos(alpha)) - loggamma(pos(beta)))/pos(width), (x >= x_) & (x <= x_ + pos(width))), '
          '(0.0, True)) + offset'},
 {'name': 'Cauchy CDF',
  'category': 'Statistical distributions',
  'description': 'Scaled Cauchy cumulative distribution plus offset.',
  'keywords': '',
  'expression': '<b>Cauchy CDF</b><br>y = C + A [0.5 + atan((x-x0)/γ)/π]',
  'goals': [],
  'params': ['A', 'x0', 'gamma', 'offset'],
  'labels': ['height A', 'location x0', 'gamma', 'offset'],
  'values': [1.0, 0.0, 1.0, 0.0],
  'ndim': 1,
  'guess': '',
  'class_name': 'cauchy_cdf',
  'kind': 'expression',
  'code': 'A*(atan((x - x0)/pos(gamma))/pi + 0.5) + offset'},
 {'name': 'Cauchy PDF',
  'category': 'Statistical distributions',
  'description': 'Scaled Cauchy density plus offset.',
  'keywords': '',
  'expression': '<b>Cauchy PDF</b><br>y = C + A / (πγ [1 + ((x-x0)/γ)²])',
  'goals': [],
  'params': ['A', 'x0', 'gamma', 'offset'],
  'labels': ['area A', 'location x0', 'gamma', 'offset'],
  'values': [1.0, 0.0, 1.0, 0.0],
  'ndim': 1,
  'guess': '',
  'class_name': 'cauchy_pdf',
  'kind': 'expression',
  'code': 'A/(pi*((x - x0)**2/pos(gamma)**2 + 1.0)*pos(gamma)) + offset'},
 {'name': 'Linear chirp',
  'category': 'Periodic functions',
  'description': 'Sine with linearly changing frequency.',
  'keywords': '',
  'expression': '<b>Linear chirp</b><br>y = A sin(φ + 2π(f0 x + 0.5 k x²)) + C',
  'goals': [],
  'params': ['A', 'f0', 'k', 'phi', 'offset'],
  'labels': ['amplitude A', 'f0', 'chirp rate k', 'phase phi', 'offset'],
  'values': [1.0, 1.0, 0.1, 0.0, 0.0],
  'ndim': 1,
  'guess': '',
  'class_name': 'chirp_linear',
  'kind': 'expression',
  'code': 'A*sin(phi + 2.0*pi*(f0*x + 0.5*k*x**2)) + offset'},
 {'name': 'Constant',
  'category': 'Basic functions',
  'description': 'Constant baseline.',
  'keywords': '',
  'expression': '<b>Constant</b><br>y = C',
  'goals': [],
  'params': ['C'],
  'labels': ['C'],
  'values': [0.0],
  'ndim': 1,
  'guess': 'constant',
  'class_name': 'constant',
  'kind': 'expression',
  'code': 'C'},
 {'name': 'Cosine',
  'category': 'Periodic functions',
  'description': 'Cosine oscillation.',
  'keywords': '',
  'expression': '<b>Cosine</b><br>y = A cos(ωx + φ) + C',
  'goals': [],
  'params': ['A', 'omega', 'phi', 'offset'],
  'labels': ['amplitude A', 'angular frequency omega', 'phase phi', 'offset'],
  'values': [1.0, 6.283185307179586, 0.0, 0.0],
  'ndim': 1,
  'guess': 'cosine',
  'class_name': 'cosine',
  'kind': 'expression',
  'code': 'A*cos(omega*x + phi) + offset'},
 {'name': 'Cubic',
  'category': 'Basic functions',
  'description': 'Third-order polynomial.',
  'keywords': '',
  'expression': '<b>Cubic</b><br>y = c0 + c1 x + c2 x² + c3 x³',
  'goals': [],
  'params': ['c0', 'c1', 'c2', 'c3'],
  'labels': ['c0', 'c1', 'c2', 'c3'],
  'values': [0.0, 1.0, 0.0, 0.0],
  'ndim': 1,
  'guess': 'cubic',
  'class_name': 'cubic',
  'kind': 'expression',
  'code': 'c0 + c1*x + c2*x**2 + c3*x**3'},
 {'name': 'Damped sine',
  'category': 'Periodic functions',
  'description': 'Exponentially damped sinusoid.',
  'keywords': '',
  'expression': '<b>Damped sine</b><br>y = A exp(-d x) sin(ωx + φ) + C',
  'goals': [],
  'params': ['A', 'omega', 'phi', 'd', 'offset'],
  'labels': ['amplitude A', 'omega', 'phase phi', 'damping d', 'offset'],
  'values': [1.0, 6.283185307179586, 0.0, 0.1, 0.0],
  'ndim': 1,
  'guess': '',
  'class_name': 'damped_sine',
  'kind': 'expression',
  'code': 'A*exp(-d*x)*sin(omega*x + phi) + offset'},
 {'name': 'Dose response power',
  'category': 'Semiconductor and process',
  'description': 'Power-law process response to dose or time.',
  'keywords': '',
  'expression': '<b>Dose response power</b><br>y = C + A (x - x0)^n',
  'goals': [],
  'params': ['A', 'x_shift', 'n', 'offset'],
  'labels': ['A', 'x shift', 'exponent n', 'offset'],
  'values': [1.0, 0.0, 1.0, 0.0],
  'ndim': 1,
  'guess': '',
  'class_name': 'dose_response_power',
  'kind': 'expression',
  'code': 'A*Max(1.0e-12, x - x_shift)**n + offset'},
 {'name': 'Double exponential decay',
  'category': 'Growth and saturation',
  'description': 'Two exponential time constants plus offset.',
  'keywords': '',
  'expression': '<b>Double exponential decay</b><br>y = A₁ exp(-k₁x) + A₂ exp(-k₂x) + C',
  'goals': [],
  'params': ['A1', 'k1', 'A2', 'k2', 'offset'],
  'labels': ['A1', 'k1', 'A2', 'k2', 'offset'],
  'values': [1.0, 0.2, 0.5, 0.02, 0.0],
  'ndim': 1,
  'guess': '',
  'class_name': 'double_exponential_decay',
  'kind': 'expression',
  'code': 'A1*exp(-k1*x) + A2*exp(-k2*x) + offset'},
 {'name': 'Double logistic pulse',
  'category': 'Sigmoidal curves',
  'description': 'Pulse with separate rising and falling logistic edges.',
  'keywords': '',
  'expression': '<b>Double logistic pulse</b><br>y = C + A rise(x) fall(x)',
  'goals': [],
  'params': ['A', 'rise_steepness', 'rise_midpoint', 'fall_steepness', 'fall_midpoint', 'offset'],
  'labels': ['height A', 'rise steepness', 'rise midpoint', 'fall steepness', 'fall midpoint', 'offset'],
  'values': [1.0, 1.0, -1.0, 1.0, 1.0, 0.0],
  'ndim': 1,
  'guess': '',
  'class_name': 'double_logistic_pulse',
  'kind': 'expression',
  'code': '1.0*A/((1.0 + exp(-rise_steepness*(-rise_midpoint + x)))*(exp(fall_steepness*(-fall_midpoint + x)) + '
          '1.0)) + offset'},
 {'name': 'Error-function sigmoid',
  'category': 'Sigmoidal curves',
  'description': 'Normal-CDF-like transition.',
  'keywords': '',
  'expression': '<b>Error-function sigmoid</b><br>y = C + 0.5 A [1 + erf((x - x₀)/(√2 σ))]',
  'goals': [],
  'params': ['A', 'x0', 'sigma', 'offset'],
  'labels': ['height A', 'midpoint x0', 'sigma', 'offset'],
  'values': [1.0, 0.0, 1.0, 0.0],
  'ndim': 1,
  'guess': '',
  'class_name': 'erf_sigmoid',
  'kind': 'expression',
  'code': '0.5*A*(erf(0.707106781186547*(x - x0)/pos(sigma)) + 1.0) + offset'},
 {'name': 'Exponential decay',
  'category': 'Growth and saturation',
  'description': 'Single exponential decay with offset.',
  'keywords': '',
  'expression': '<b>Exponential decay</b><br>y = A exp(-k x) + C',
  'goals': [],
  'params': ['A', 'k', 'offset'],
  'labels': ['A', 'rate k', 'offset'],
  'values': [1.0, 0.1, 0.0],
  'ndim': 1,
  'guess': 'exponential_decay',
  'class_name': 'exponential_decay',
  'kind': 'expression',
  'code': 'A*exp(-k*x) + offset'},
 {'name': 'Exponential growth',
  'category': 'Growth and saturation',
  'description': 'Exponential increase with offset.',
  'keywords': '',
  'expression': '<b>Exponential growth</b><br>y = A exp(k x) + C',
  'goals': [],
  'params': ['A', 'k', 'offset'],
  'labels': ['A', 'rate k', 'offset'],
  'values': [1.0, 0.1, 0.0],
  'ndim': 1,
  'guess': 'exponential_growth',
  'class_name': 'exponential_growth',
  'kind': 'expression',
  'code': 'A*exp(k*x) + offset'},
 {'name': 'Exponential survival',
  'category': 'Reliability models',
  'description': 'Survival/reliability curve for constant hazard rate.',
  'keywords': '',
  'expression': '<b>Exponential survival</b><br>y = C + A exp(-λ x)',
  'goals': [],
  'params': ['A', 'lam', 'offset'],
  'labels': ['A', 'lambda', 'offset'],
  'values': [1.0, 0.1, 0.0],
  'ndim': 1,
  'guess': '',
  'class_name': 'exponential_survival',
  'kind': 'expression',
  'code': 'A*exp(-pos(lam)*Max(0.0, x)) + offset'},
 {'name': 'Freundlich',
  'category': 'Adsorption and surface',
  'description': 'Empirical adsorption isotherm.',
  'keywords': '',
  'expression': '<b>Freundlich</b><br>y = C + K x^(1/n)',
  'goals': [],
  'params': ['K', 'n', 'offset'],
  'labels': ['K', 'n', 'offset'],
  'values': [1.0, 2.0, 0.0],
  'ndim': 1,
  'guess': '',
  'class_name': 'freundlich',
  'kind': 'expression',
  'code': 'K*Max(1.0e-12, x)**(1.0/pos(n)) + offset'},
 {'name': 'Gamma CDF',
  'category': 'Statistical distributions',
  'description': 'Scaled gamma cumulative distribution plus offset.',
  'keywords': '',
  'expression': '<b>Gamma CDF</b><br>y = C + A P(α, (x-location)/θ)',
  'goals': [],
  'params': ['A', 'alpha', 'theta', 'location', 'offset'],
  'labels': ['height A', 'shape alpha', 'scale theta', 'location', 'offset'],
  'values': [1.0, 2.0, 1.0, 0.0, 0.0],
  'ndim': 1,
  'guess': '',
  'class_name': 'gamma_cdf',
  'kind': 'expression',
  'code': 'A*lowergamma(pos(alpha), Max(0.0, (-location + x)/pos(theta)))/gamma(pos(alpha)) + offset'},
 {'name': 'Gamma PDF',
  'category': 'Statistical distributions',
  'description': 'Scaled gamma density plus offset.',
  'keywords': '',
  'expression': '<b>Gamma PDF</b><br>y = C + A GammaPDF(x-location; α, θ)',
  'goals': [],
  'params': ['A', 'alpha', 'theta', 'location', 'offset'],
  'labels': ['area A', 'shape alpha', 'scale theta', 'location', 'offset'],
  'values': [1.0, 2.0, 1.0, 0.0, 0.0],
  'ndim': 1,
  'guess': '',
  'class_name': 'gamma_pdf',
  'kind': 'expression',
  'code': 'A*exp((pos(alpha) - 1.0)*log(Max(1.0e-12, -location + x)) - pos(alpha)*log(pos(theta)) - '
          'loggamma(pos(alpha)) - Max(1.0e-12, -location + x)/pos(theta)) + offset'},
 {'name': 'Gaussian peak',
  'category': 'Peak functions',
  'description': 'Symmetric Gaussian peak with offset.',
  'keywords': '',
  'expression': '<b>Gaussian</b><br>y = C + A exp(-(x - μ)² / (2 σ²))',
  'goals': [],
  'params': ['A', 'mu', 'sigma', 'offset'],
  'labels': ['amplitude A', 'center mu', 'sigma', 'offset'],
  'values': [1.0, 0.0, 1.0, 0.0],
  'ndim': 1,
  'guess': 'gaussian_peak',
  'class_name': 'gaussian_peak',
  'kind': 'expression',
  'code': 'A*exp(-0.5*(-mu + x)**2/pos(sigma)**2) + offset'},
 {'name': 'Gaussian process window',
  'category': 'Semiconductor and process',
  'description': 'Process response with an optimum x value and symmetric fall-off.',
  'keywords': '',
  'expression': '<b>Gaussian process window</b><br>y = C + A exp(-0.5 ((x - xopt)/w)²)',
  'goals': [],
  'params': ['A', 'x_', 'width', 'offset'],
  'labels': ['response A', 'optimum x', 'width', 'offset'],
  'values': [1.0, 0.0, 1.0, 0.0],
  'ndim': 1,
  'guess': '',
  'class_name': 'gaussian_process_window',
  'kind': 'expression',
  'code': 'A*exp(-0.5*(x - x_)**2/pos(width)**2) + offset'},
 {'name': 'Gompertz growth',
  'category': 'Sigmoidal curves',
  'description': 'Asymmetric growth curve.',
  'keywords': '',
  'expression': '<b>Gompertz</b><br>y = C + A exp(-B exp(-k x))',
  'goals': [],
  'params': ['A', 'B', 'k', 'offset'],
  'labels': ['A', 'B', 'growth rate k', 'offset'],
  'values': [1.0, 1.0, 1.0, 0.0],
  'ndim': 1,
  'guess': '',
  'class_name': 'gompertz_growth',
  'kind': 'expression',
  'code': 'A*exp(-B*exp(-k*x)) + offset'},
 {'name': 'Hill',
  'category': 'Growth and saturation',
  'description': 'Cooperative saturation curve.',
  'keywords': '',
  'expression': '<b>Hill</b><br>y = C + Vmax xⁿ / (Kⁿ + xⁿ)',
  'goals': [],
  'params': ['Vmax', 'K_half', 'Hill_coefficient', 'offset'],
  'labels': ['Vmax', 'K half', 'Hill coefficient', 'offset'],
  'values': [1.0, 1.0, 2.0, 0.0],
  'ndim': 1,
  'guess': '',
  'class_name': 'hill',
  'kind': 'expression',
  'code': 'Vmax*Max(1.0e-12, x)**pos(Hill_coefficient)/nz(Max(1.0e-12, K_half)**pos(Hill_coefficient) + Max(1.0e-12, '
          'x)**pos(Hill_coefficient)) + offset'},
 {'name': 'Inverse temperature linear',
  'category': 'Semiconductor and process',
  'description': 'Linear relation versus inverse temperature.',
  'keywords': '',
  'expression': '<b>Inverse temperature linear</b><br>y = C + A / T',
  'goals': [],
  'params': ['A', 'offset'],
  'labels': ['A', 'offset'],
  'values': [1.0, 0.0],
  'ndim': 1,
  'guess': '',
  'class_name': 'inverse_temperature_linear',
  'kind': 'expression',
  'code': 'A/Max(1.0e-12, x) + offset'},
 {'name': 'Langmuir',
  'category': 'Adsorption and surface',
  'description': 'Langmuir adsorption/saturation model.',
  'keywords': '',
  'expression': '<b>Langmuir</b><br>y = C + Qmax K x / (1 + K x)',
  'goals': [],
  'params': ['Qmax', 'K', 'offset'],
  'labels': ['Qmax', 'K', 'offset'],
  'values': [1.0, 1.0, 0.0],
  'ndim': 1,
  'guess': '',
  'class_name': 'langmuir',
  'kind': 'expression',
  'code': 'Qmax*pos(K)*Max(1.0e-12, x)/(pos(K)*Max(1.0e-12, x) + 1.0) + offset'},
 {'name': 'Linear',
  'category': 'Basic functions',
  'description': 'Straight line with intercept and slope.',
  'keywords': '',
  'expression': '<b>Linear</b><br>y = b + m x',
  'goals': [],
  'params': ['intercept', 'slope'],
  'labels': ['intercept', 'slope'],
  'values': [0.0, 1.0],
  'ndim': 1,
  'guess': 'linear',
  'class_name': 'linear',
  'kind': 'expression',
  'code': 'intercept + slope*x'},
 {'name': 'Logarithmic',
  'category': 'Basic functions',
  'description': 'Scaled natural logarithm plus offset.  X is clipped positive for numerical safety.',
  'keywords': '',
  'expression': '<b>Logarithmic</b><br>y = A ln(x - x0) + C',
  'goals': [],
  'params': ['A', 'x_shift', 'offset'],
  'labels': ['A', 'x shift', 'offset'],
  'values': [1.0, 0.0, 0.0],
  'ndim': 1,
  'guess': '',
  'class_name': 'logarithmic',
  'kind': 'expression',
  'code': 'A*log(Max(1.0e-12, x - x_shift)) + offset'},
 {'name': 'Logistic 4P',
  'category': 'Sigmoidal curves',
  'description': 'Four-parameter logistic curve.',
  'keywords': '',
  'expression': '<b>Logistic 4P</b><br>y = bottom + span / (1 + exp(-k (x - x₀)))',
  'goals': [],
  'params': ['bottom', 'span', 'k', 'x0'],
  'labels': ['bottom', 'span', 'steepness k', 'midpoint x0'],
  'values': [0.0, 1.0, 1.0, 0.0],
  'ndim': 1,
  'guess': 'logistic4',
  'class_name': 'logistic4',
  'kind': 'expression',
  'code': 'bottom + span/(1.0 + exp(-k*(x - x0)))'},
 {'name': 'Logistic 5P asymmetric',
  'category': 'Sigmoidal curves',
  'description': 'Five-parameter logistic curve with asymmetry.',
  'keywords': '',
  'expression': '<b>Logistic 5P</b><br>y = bottom + span / (1 + exp(-k (x - x₀)))ˢ',
  'goals': [],
  'params': ['bottom', 'span', 'k', 'x0', 's'],
  'labels': ['bottom', 'span', 'steepness k', 'midpoint x0', 'asymmetry s'],
  'values': [0.0, 1.0, 1.0, 0.0, 1.0],
  'ndim': 1,
  'guess': '',
  'class_name': 'logistic5',
  'kind': 'expression',
  'code': 'bottom + span/(1.0 + exp(-k*(x - x0)))**pos(s)'},
 {'name': 'Lognormal CDF',
  'category': 'Statistical distributions',
  'description': 'Scaled lognormal cumulative distribution plus offset.',
  'keywords': '',
  'expression': '<b>Lognormal CDF</b><br>y = C + A LogNormalCDF(x-location; μ, σ)',
  'goals': [],
  'params': ['A', 'mu', 'sigma', 'location', 'offset'],
  'labels': ['height A', 'log-mean mu', 'log-sigma', 'location', 'offset'],
  'values': [1.0, 0.0, 0.5, 0.0, 0.0],
  'ndim': 1,
  'guess': '',
  'class_name': 'lognormal_cdf',
  'kind': 'expression',
  'code': '0.5*A*(erf(0.707106781186547*(-mu + log(Max(1.0e-12, -location + x)))/pos(sigma)) + 1.0) + offset'},
 {'name': 'Lognormal PDF',
  'category': 'Statistical distributions',
  'description': 'Scaled lognormal density plus offset.',
  'keywords': '',
  'expression': '<b>Lognormal PDF</b><br>y = C + A LogNormalPDF(x-location; μ, σ)',
  'goals': [],
  'params': ['A', 'mu', 'sigma', 'location', 'offset'],
  'labels': ['area A', 'log-mean mu', 'log-sigma', 'location', 'offset'],
  'values': [1.0, 0.0, 0.5, 0.0, 0.0],
  'ndim': 1,
  'guess': '',
  'class_name': 'lognormal_pdf',
  'kind': 'expression',
  'code': '0.707106781186547*A*exp(-0.5*(-mu + log(Max(1.0e-12, -location + '
          'x)))**2/pos(sigma)**2)/(sqrt(pi)*pos(sigma)*Max(1.0e-12, -location + x)) + offset'},
 {'name': 'Lorentzian peak',
  'category': 'Peak functions',
  'description': 'Lorentzian peak with full width at half maximum.',
  'keywords': '',
  'expression': '<b>Lorentzian</b><br>y = C + A (0.5 Γ)² / ((x - x₀)² + (0.5 Γ)²)',
  'goals': [],
  'params': ['A', 'x0', 'gamma', 'offset'],
  'labels': ['amplitude A', 'center x0', 'FWHM gamma', 'offset'],
  'values': [1.0, 0.0, 1.0, 0.0],
  'ndim': 1,
  'guess': 'lorentzian_peak',
  'class_name': 'lorentzian_peak',
  'kind': 'expression',
  'code': '0.25*A*pos(gamma)**2/((x - x0)**2 + 0.25*pos(gamma)**2) + offset'},
 {'name': 'Michaelis-Menten',
  'category': 'Growth and saturation',
  'description': 'Hyperbolic saturation.',
  'keywords': '',
  'expression': '<b>Michaelis-Menten</b><br>y = C + Vmax x / (Km + x)',
  'goals': [],
  'params': ['Vmax', 'Km', 'offset'],
  'labels': ['Vmax', 'Km', 'offset'],
  'values': [1.0, 1.0, 0.0],
  'ndim': 1,
  'guess': 'michaelis_menten',
  'class_name': 'michaelis_menten',
  'kind': 'expression',
  'code': 'Vmax*x/nz(Km + x) + offset'},
 {'name': 'Normal CDF',
  'category': 'Statistical distributions',
  'description': 'Scaled normal cumulative distribution plus offset.',
  'keywords': '',
  'expression': '<b>Normal CDF</b><br>y = C + 0.5 A [1 + erf((x-μ)/(σ√2))]',
  'goals': [],
  'params': ['A', 'mu', 'sigma', 'offset'],
  'labels': ['height A', 'mean mu', 'sigma', 'offset'],
  'values': [1.0, 0.0, 1.0, 0.0],
  'ndim': 1,
  'guess': '',
  'class_name': 'normal_cdf',
  'kind': 'expression',
  'code': '0.5*A*(erf(0.707106781186547*(-mu + x)/pos(sigma)) + 1.0) + offset'},
 {'name': 'Normal PDF',
  'category': 'Statistical distributions',
  'description': 'Scaled normal probability density plus offset.',
  'keywords': '',
  'expression': '<b>Normal PDF</b><br>y = C + A exp(-0.5 z²) / (σ √(2π)), z=(x-μ)/σ',
  'goals': [],
  'params': ['A', 'mu', 'sigma', 'offset'],
  'labels': ['area A', 'mean mu', 'sigma', 'offset'],
  'values': [1.0, 0.0, 1.0, 0.0],
  'ndim': 1,
  'guess': '',
  'class_name': 'normal_pdf',
  'kind': 'expression',
  'code': '0.707106781186547*A*exp(-0.5*(-mu + x)**2/pos(sigma)**2)/(sqrt(pi)*pos(sigma)) + offset'},
 {'name': 'Pearson VII peak',
  'category': 'Peak functions',
  'description': 'Flexible peak shape between Gaussian-like and Lorentzian-like profiles.',
  'keywords': '',
  'expression': '<b>Pearson VII</b><br>y = C + A [1 + ((x - x₀)/w)² / m]^(-m)',
  'goals': [],
  'params': ['A', 'x0', 'w', 'm', 'offset'],
  'labels': ['amplitude A', 'center x0', 'width w', 'shape m', 'offset'],
  'values': [1.0, 0.0, 1.0, 2.0, 0.0],
  'ndim': 1,
  'guess': '',
  'class_name': 'pearson_vii_peak',
  'kind': 'expression',
  'code': 'A/((x - x0)**2/(pos(m)*pos(w)**2) + 1.0)**pos(m) + offset'},
 {'name': 'Poisson yield',
  'category': 'Semiconductor and process',
  'description': 'Simple Poisson yield relation versus area or defect opportunity.',
  'keywords': '',
  'expression': '<b>Poisson yield</b><br>y = C + Y0 exp(-D x)',
  'goals': [],
  'params': ['Y0', 'D', 'offset'],
  'labels': ['Y0', 'defect density D', 'offset'],
  'values': [1.0, 0.01, 0.0],
  'ndim': 1,
  'guess': '',
  'class_name': 'poisson_yield',
  'kind': 'expression',
  'code': 'Y0*exp(-pos(D)*Max(0.0, x)) + offset'},
 {'name': 'Tenth-order polynomial',
  'category': 'Basic functions',
  'description': 'Tenth-order polynomial.',
  'keywords': '',
  'expression': '<b>Tenth-order polynomial</b><br>y = c0 + c1 x + c2 x² + c3 x³ + c4 x⁴ + c5 x⁵ + c6 x⁶ + c7 x⁷ + c8 '
                'x⁸ + c9 x⁹ + c10 x¹⁰',
  'goals': [],
  'params': ['c0', 'c1', 'c2', 'c3', 'c4', 'c5', 'c6', 'c7', 'c8', 'c9', 'c10'],
  'labels': ['c0', 'c1', 'c2', 'c3', 'c4', 'c5', 'c6', 'c7', 'c8', 'c9', 'c10'],
  'values': [0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
  'ndim': 1,
  'guess': 'polynomial10',
  'class_name': 'polynomial10',
  'kind': 'expression',
  'code': 'c0 + c1*x + c10*x**10 + c2*x**2 + c3*x**3 + c4*x**4 + c5*x**5 + c6*x**6 + c7*x**7 + c8*x**8 + c9*x**9'},
 {'name': 'Seventh-order polynomial',
  'category': 'Basic functions',
  'description': 'Seventh-order polynomial.',
  'keywords': '',
  'expression': '<b>Seventh-order polynomial</b><br>y = c0 + c1 x + c2 x² + c3 x³ + c4 x⁴ + c5 x⁵ + c6 x⁶ + c7 x⁷',
  'goals': [],
  'params': ['c0', 'c1', 'c2', 'c3', 'c4', 'c5', 'c6', 'c7'],
  'labels': ['c0', 'c1', 'c2', 'c3', 'c4', 'c5', 'c6', 'c7'],
  'values': [0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
  'ndim': 1,
  'guess': 'polynomial7',
  'class_name': 'polynomial7',
  'kind': 'expression',
  'code': 'c0 + c1*x + c2*x**2 + c3*x**3 + c4*x**4 + c5*x**5 + c6*x**6 + c7*x**7'},
 {'name': 'Eighth-order polynomial',
  'category': 'Basic functions',
  'description': 'Eighth-order polynomial.',
  'keywords': '',
  'expression': '<b>Eighth-order polynomial</b><br>y = c0 + c1 x + c2 x² + c3 x³ + c4 x⁴ + c5 x⁵ + c6 x⁶ + c7 x⁷ + '
                'c8 x⁸',
  'goals': [],
  'params': ['c0', 'c1', 'c2', 'c3', 'c4', 'c5', 'c6', 'c7', 'c8'],
  'labels': ['c0', 'c1', 'c2', 'c3', 'c4', 'c5', 'c6', 'c7', 'c8'],
  'values': [0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
  'ndim': 1,
  'guess': 'polynomial8',
  'class_name': 'polynomial8',
  'kind': 'expression',
  'code': 'c0 + c1*x + c2*x**2 + c3*x**3 + c4*x**4 + c5*x**5 + c6*x**6 + c7*x**7 + c8*x**8'},
 {'name': 'Ninth-order polynomial',
  'category': 'Basic functions',
  'description': 'Ninth-order polynomial.',
  'keywords': '',
  'expression': '<b>Ninth-order polynomial</b><br>y = c0 + c1 x + c2 x² + c3 x³ + c4 x⁴ + c5 x⁵ + c6 x⁶ + c7 x⁷ + c8 '
                'x⁸ + c9 x⁹',
  'goals': [],
  'params': ['c0', 'c1', 'c2', 'c3', 'c4', 'c5', 'c6', 'c7', 'c8', 'c9'],
  'labels': ['c0', 'c1', 'c2', 'c3', 'c4', 'c5', 'c6', 'c7', 'c8', 'c9'],
  'values': [0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
  'ndim': 1,
  'guess': 'polynomial9',
  'class_name': 'polynomial9',
  'kind': 'expression',
  'code': 'c0 + c1*x + c2*x**2 + c3*x**3 + c4*x**4 + c5*x**5 + c6*x**6 + c7*x**7 + c8*x**8 + c9*x**9'},
 {'name': 'Power law',
  'category': 'Basic functions',
  'description': 'Power relation with offset.',
  'keywords': '',
  'expression': '<b>Power law</b><br>y = A xⁿ + C',
  'goals': [],
  'params': ['A', 'n', 'offset'],
  'labels': ['A', 'exponent n', 'offset'],
  'values': [1.0, 1.0, 0.0],
  'ndim': 1,
  'guess': 'power_law',
  'class_name': 'power_law',
  'kind': 'expression',
  'code': 'A*Max(1.0e-12, x)**n + offset'},
 {'name': 'Pseudo-Voigt peak',
  'category': 'Peak functions',
  'description': 'Weighted blend of Gaussian and Lorentzian components.',
  'keywords': '',
  'expression': '<b>Pseudo-Voigt</b><br>y = C + A [η L(x) + (1 - η) G(x)]',
  'goals': [],
  'params': ['A', 'center', 'width', 'eta', 'offset'],
  'labels': ['amplitude A', 'center', 'width', 'Lorentzian fraction eta', 'offset'],
  'values': [1.0, 0.0, 1.0, 0.5, 0.0],
  'ndim': 1,
  'guess': 'pseudo_voigt_peak',
  'class_name': 'pseudo_voigt_peak',
  'kind': 'expression',
  'code': 'A*((1.0 - Min(1.0, Max(0.0, eta)))*exp(-0.5*(-center + x)**2/pos(width)**2) + 0.25*pos(width)**2*Min(1.0, '
          'Max(0.0, eta))/((-center + x)**2 + 0.25*pos(width)**2)) + offset'},
 {'name': 'Quadratic',
  'category': 'Basic functions',
  'description': 'Second-order polynomial.',
  'keywords': '',
  'expression': '<b>Quadratic</b><br>y = c0 + c1 x + c2 x²',
  'goals': [],
  'params': ['c0', 'c1', 'c2'],
  'labels': ['c0', 'c1', 'c2'],
  'values': [0.0, 1.0, 0.0],
  'ndim': 1,
  'guess': 'quadratic',
  'class_name': 'quadratic',
  'kind': 'expression',
  'code': 'c0 + c1*x + c2*x**2'},
 {'name': 'Quartic',
  'category': 'Basic functions',
  'description': 'Fourth-order polynomial.',
  'keywords': '',
  'expression': '<b>Quartic</b><br>y = c0 + c1 x + c2 x² + c3 x³ + c4 x⁴',
  'goals': [],
  'params': ['c0', 'c1', 'c2', 'c3', 'c4'],
  'labels': ['c0', 'c1', 'c2', 'c3', 'c4'],
  'values': [0.0, 1.0, 0.0, 0.0, 0.0],
  'ndim': 1,
  'guess': 'quartic',
  'class_name': 'quartic',
  'kind': 'expression',
  'code': 'c0 + c1*x + c2*x**2 + c3*x**3 + c4*x**4'},
 {'name': 'Quintic',
  'category': 'Basic functions',
  'description': 'Fifth-order polynomial.',
  'keywords': '',
  'expression': '<b>Quintic</b><br>y = c0 + c1 x + c2 x² + c3 x³ + c4 x⁴ + c5 x⁵',
  'goals': [],
  'params': ['c0', 'c1', 'c2', 'c3', 'c4', 'c5'],
  'labels': ['c0', 'c1', 'c2', 'c3', 'c4', 'c5'],
  'values': [0.0, 1.0, 0.0, 0.0, 0.0, 0.0],
  'ndim': 1,
  'guess': 'quintic',
  'class_name': 'quintic',
  'kind': 'expression',
  'code': 'c0 + c1*x + c2*x**2 + c3*x**3 + c4*x**4 + c5*x**5'},
 {'name': 'Rational 2/1',
  'category': 'Basic functions',
  'description': 'Second-order numerator over first-order denominator.',
  'keywords': '',
  'expression': '<b>Rational 2/1</b><br>y = (a0 + a1 x + a2 x²) / (1 + b1 x)',
  'goals': [],
  'params': ['a0', 'a1', 'a2', 'b1'],
  'labels': ['a0', 'a1', 'a2', 'b1'],
  'values': [0.0, 1.0, 0.0, 0.0],
  'ndim': 1,
  'guess': '',
  'class_name': 'rational_21',
  'kind': 'expression',
  'code': '(a0 + a1*x + a2*x**2)/nz(b1*x + 1.0)'},
 {'name': 'Reciprocal',
  'category': 'Basic functions',
  'description': 'Inverse relation with offset.',
  'keywords': '',
  'expression': '<b>Reciprocal</b><br>y = A / x + C',
  'goals': [],
  'params': ['A', 'offset'],
  'labels': ['A', 'offset'],
  'values': [1.0, 0.0],
  'ndim': 1,
  'guess': '',
  'class_name': 'reciprocal',
  'kind': 'expression',
  'code': 'A/safe(x) + offset'},
 {'name': 'Richards generalized logistic',
  'category': 'Sigmoidal curves',
  'description': 'Generalized logistic with an additional shape parameter.',
  'keywords': '',
  'expression': '<b>Richards</b><br>y = bottom + span / (1 + ν exp(-k (x - x₀)))^(1/ν)',
  'goals': [],
  'params': ['bottom', 'span', 'k', 'x0', 'nu'],
  'labels': ['bottom', 'span', 'growth rate k', 'midpoint x0', 'shape nu'],
  'values': [0.0, 1.0, 1.0, 0.0, 1.0],
  'ndim': 1,
  'guess': '',
  'class_name': 'richards',
  'kind': 'expression',
  'code': 'bottom + span/(pos(nu)*exp(-k*(x - x0)) + 1.0)**(1.0/pos(nu))'},
 {'name': 'Saturating exponential',
  'category': 'Growth and saturation',
  'description': 'First-order approach to a plateau.',
  'keywords': '',
  'expression': '<b>Saturating exponential</b><br>y = C + A (1 - exp(-k x))',
  'goals': [],
  'params': ['plateau_span', 'k', 'offset'],
  'labels': ['plateau span', 'rate k', 'offset'],
  'values': [1.0, 0.1, 0.0],
  'ndim': 1,
  'guess': '',
  'class_name': 'saturation_exponential',
  'kind': 'expression',
  'code': 'offset + plateau_span*(1.0 - exp(-k*x))'},
 {'name': 'Sextic',
  'category': 'Basic functions',
  'description': 'Sixth-order polynomial.',
  'keywords': '',
  'expression': '<b>Sextic</b><br>y = c0 + c1 x + c2 x² + c3 x³ + c4 x⁴ + c5 x⁵ + c6 x⁶',
  'goals': [],
  'params': ['c0', 'c1', 'c2', 'c3', 'c4', 'c5', 'c6'],
  'labels': ['c0', 'c1', 'c2', 'c3', 'c4', 'c5', 'c6'],
  'values': [0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0],
  'ndim': 1,
  'guess': 'sextic',
  'class_name': 'sextic',
  'kind': 'expression',
  'code': 'c0 + c1*x + c2*x**2 + c3*x**3 + c4*x**4 + c5*x**5 + c6*x**6'},
 {'name': 'Sine',
  'category': 'Periodic functions',
  'description': 'Sinusoidal oscillation.',
  'keywords': '',
  'expression': '<b>Sine</b><br>y = A sin(ωx + φ) + C',
  'goals': [],
  'params': ['A', 'omega', 'phi', 'offset'],
  'labels': ['amplitude A', 'angular frequency omega', 'phase phi', 'offset'],
  'values': [1.0, 6.283185307179586, 0.0, 0.0],
  'ndim': 1,
  'guess': 'sine',
  'class_name': 'sine',
  'kind': 'expression',
  'code': 'A*sin(omega*x + phi) + offset'},
 {'name': 'Tanh sigmoid',
  'category': 'Sigmoidal curves',
  'description': 'Hyperbolic tangent transition.',
  'keywords': '',
  'expression': '<b>Tanh sigmoid</b><br>y = C + 0.5 A [1 + tanh(k (x - x₀))]',
  'goals': [],
  'params': ['A', 'k', 'x0', 'offset'],
  'labels': ['height A', 'steepness k', 'midpoint x0', 'offset'],
  'values': [1.0, 1.0, 0.0, 0.0],
  'ndim': 1,
  'guess': '',
  'class_name': 'tanh_sigmoid',
  'kind': 'expression',
  'code': '0.5*A*(tanh(k*(x - x0)) + 1.0) + offset'},
 {'name': 'Temkin',
  'category': 'Adsorption and surface',
  'description': 'Logarithmic adsorption-like response.',
  'keywords': '',
  'expression': '<b>Temkin</b><br>y = C + B ln(A x)',
  'goals': [],
  'params': ['B', 'A', 'offset'],
  'labels': ['B', 'A', 'offset'],
  'values': [1.0, 1.0, 0.0],
  'ndim': 1,
  'guess': '',
  'class_name': 'temkin',
  'kind': 'expression',
  'code': 'B*log(Max(1.0e-12, x*pos(A))) + offset'},
 {'name': 'Voigt peak',
  'category': 'Peak functions',
  'description': 'Convolution-like Gaussian/Lorentzian Voigt profile.',
  'keywords': '',
  'expression': '<b>Voigt</b><br>y = C + A Re[wofz(z)] / (σ √(2π))',
  'goals': [],
  'params': ['A', 'center', 'sigma', 'gamma', 'offset'],
  'labels': ['amplitude A', 'center', 'Gaussian sigma', 'Lorentzian gamma', 'offset'],
  'values': [1.0, 0.0, 1.0, 0.5, 0.0],
  'ndim': 1,
  'guess': '',
  'class_name': 'voigt_peak',
  'kind': 'expression',
  'code': 'A*voigt(x - center, pos(sigma), pos(gamma)) + offset'},
 {'name': 'Weibull CDF',
  'category': 'Statistical distributions',
  'description': 'Scaled Weibull cumulative distribution plus offset.',
  'keywords': '',
  'expression': '<b>Weibull CDF</b><br>y = C + A [1 - exp(-((x-x0)/λ)^k)]',
  'goals': [],
  'params': ['A', 'k', 'lam', 'x0', 'offset'],
  'labels': ['height A', 'shape k', 'scale lambda', 'location x0', 'offset'],
  'values': [1.0, 2.0, 1.0, 0.0, 0.0],
  'ndim': 1,
  'guess': '',
  'class_name': 'weibull_cdf',
  'kind': 'expression',
  'code': 'A*(1.0 - exp(-(Max(0.0, x - x0)/pos(lam))**pos(k))) + offset'},
 {'name': 'Weibull hazard',
  'category': 'Reliability models',
  'description': 'Weibull instantaneous hazard model.',
  'keywords': '',
  'expression': '<b>Weibull hazard</b><br>y = C + A (β/η) (x/η)^(β-1)',
  'goals': [],
  'params': ['A', 'beta', 'eta', 'offset'],
  'labels': ['A', 'shape beta', 'scale eta', 'offset'],
  'values': [1.0, 1.5, 1.0, 0.0],
  'ndim': 1,
  'guess': '',
  'class_name': 'weibull_hazard',
  'kind': 'expression',
  'code': 'A*(Max(1.0e-12, x)/pos(eta))**(pos(beta) - 1.0)*pos(beta)/pos(eta) + offset'},
 {'name': 'Weibull PDF',
  'category': 'Statistical distributions',
  'description': 'Scaled Weibull density plus offset.',
  'keywords': '',
  'expression': '<b>Weibull PDF</b><br>y = C + A (k/λ) ((x-x0)/λ)^(k-1) exp(-((x-x0)/λ)^k)',
  'goals': [],
  'params': ['A', 'k', 'lam', 'x0', 'offset'],
  'labels': ['area A', 'shape k', 'scale lambda', 'location x0', 'offset'],
  'values': [1.0, 2.0, 1.0, 0.0, 0.0],
  'ndim': 1,
  'guess': '',
  'class_name': 'weibull_pdf',
  'kind': 'expression',
  'code': 'A*finite((Max(0.0, x - x0)/pos(lam))**(pos(k) - 1.0)*pos(k)*exp(-(Max(0.0, x - '
          'x0)/pos(lam))**pos(k))/pos(lam)) + offset'},
 {'name': 'Weibull survival',
  'category': 'Reliability models',
  'description': 'Weibull reliability/survival curve.',
  'keywords': '',
  'expression': '<b>Weibull survival</b><br>y = C + A exp(-(x/η)^β)',
  'goals': [],
  'params': ['A', 'beta', 'eta', 'offset'],
  'labels': ['A', 'shape beta', 'scale eta', 'offset'],
  'values': [1.0, 1.5, 1.0, 0.0],
  'ndim': 1,
  'guess': '',
  'class_name': 'weibull_survival',
  'kind': 'expression',
  'code': 'A*exp(-(Max(0.0, x)/pos(eta))**pos(beta)) + offset'},
 {'name': 'Gaussian2D',
  'category': 'Surfaces',
  'description': 'Bump or dip on a flat baseline.',
  'keywords': '',
  'expression': '<b>Gaussian2D</b><br>z = a + amp exp(-((x-x0)&sup2;/(2 sx&sup2;) + (y-y0)&sup2;/(2 sy&sup2;)))',
  'goals': [],
  'params': ['a', 'amp', 'x0', 'sx', 'y0', 'sy'],
  'labels': ['a', 'amp', 'x0', 'sx', 'y0', 'sy'],
  'values': [0.0, 1.0, 0.0, 1.0, 0.0, 1.0],
  'ndim': 2,
  'guess': 'gaussian2d',
  'class_name': 'gaussian2d',
  'kind': 'expression',
  'code': 'a + amp*exp(-((x - x0)**2/(2*nz(sx)**2) + (y - y0)**2/(2*nz(sy)**2)))'},
 {'name': 'Paraboloid',
  'category': 'Surfaces',
  'description': 'Elliptic bowl centred at (x0, y0).',
  'keywords': '',
  'expression': '<b>Paraboloid</b><br>z = a + b (x-x0)&sup2; + c (y-y0)&sup2;',
  'goals': [],
  'params': ['a', 'b', 'x0', 'c', 'y0'],
  'labels': ['a', 'b', 'x0', 'c', 'y0'],
  'values': [0.0, 1.0, 0.0, 1.0, 0.0],
  'ndim': 2,
  'guess': 'paraboloid',
  'class_name': 'paraboloid',
  'kind': 'expression',
  'code': 'a + b*(x - x0)**2 + c*(y - y0)**2'},
 {'name': 'Plane',
  'category': 'Surfaces',
  'description': 'Flat inclined plane through the data.',
  'keywords': '',
  'expression': '<b>Plane</b><br>z = a + b x + c y',
  'goals': [],
  'params': ['a', 'b', 'c'],
  'labels': ['a', 'b', 'c'],
  'values': [0.0, 1.0, 1.0],
  'ndim': 2,
  'guess': 'plane',
  'class_name': 'plane',
  'kind': 'expression',
  'code': 'a + b*x + c*y'},
 {'name': 'Ripple2D',
  'category': 'Surfaces',
  'description': 'Separable oscillation in x and y.',
  'keywords': '',
  'expression': '<b>Ripple2D</b><br>z = a + amp sin(kx x) cos(ky y)',
  'goals': [],
  'params': ['a', 'amp', 'kx', 'ky'],
  'labels': ['a', 'amp', 'kx', 'ky'],
  'values': [0.0, 1.0, 1.0, 1.0],
  'ndim': 2,
  'guess': 'ripple2d',
  'class_name': 'ripple2d',
  'kind': 'expression',
  'code': 'a + amp*sin(kx*x)*cos(ky*y)'},
 {'name': 'Saddle',
  'category': 'Surfaces',
  'description': 'Hyperbolic paraboloid: rises along x, falls along y.',
  'keywords': '',
  'expression': '<b>Saddle</b><br>z = a + b x&sup2; - c y&sup2;',
  'goals': [],
  'params': ['a', 'b', 'c'],
  'labels': ['a', 'b', 'c'],
  'values': [0.0, 1.0, 1.0],
  'ndim': 2,
  'guess': 'saddle',
  'class_name': 'saddle',
  'kind': 'expression',
  'code': 'a + b*x**2 - c*y**2'},
 {'name': 'Eckerle4 (NIST, higher difficulty)',
  'category': 'NIST reference models',
  'description': 'Circular interference transmittance against wavelength: one Gaussian peak.',
  'keywords': '',
  'expression': '<b>Eckerle4</b><br>y = (b1 / b2) exp(-½ ((x - b3) / b2)²)',
  'goals': [],
  'params': ['b1', 'b2', 'b3'],
  'labels': ['b1', 'b2', 'b3'],
  'values': [1.0, 10.0, 500.0],
  'ndim': 1,
  'guess': 'nist_eckerle4',
  'class_name': 'nist_eckerle4',
  'kind': 'expression',
  'code': 'b1*exp(-0.5*(-b3 + x)**2/b2**2)/b2'},
 {'name': 'Gauss3 (NIST, average difficulty)',
  'category': 'NIST reference models',
  'description': 'Two overlapping Gaussian peaks on a decaying exponential background.',
  'keywords': '',
  'expression': '<b>Gauss3</b><br>y = b1 exp(-b2 x) + b3 exp(-(x - b4)² / b5²) + b6 exp(-(x - b7)² / b8²)',
  'goals': [],
  'params': ['b1', 'b2', 'b3', 'b4', 'b5', 'b6', 'b7', 'b8'],
  'labels': ['b1', 'b2', 'b3', 'b4', 'b5', 'b6', 'b7', 'b8'],
  'values': [94.9, 0.009, 90.1, 113.0, 20.0, 73.8, 140.0, 20.0],
  'ndim': 1,
  'guess': 'nist_gauss3',
  'class_name': 'nist_gauss3',
  'kind': 'expression',
  'code': 'b1*exp(-b2*x) + b3*exp(-(-b4 + x)**2/b5**2) + b6*exp(-(-b7 + x)**2/b8**2)'},
 {'name': 'Misra1a (NIST, lower difficulty)',
  'category': 'NIST reference models',
  'description': 'Dental research, monomolecular adsorption: volume against pressure.',
  'keywords': '',
  'expression': '<b>Misra1a</b><br>y = b1 (1 - exp(-b2 x))',
  'goals': [],
  'params': ['b1', 'b2'],
  'labels': ['b1', 'b2'],
  'values': [500.0, 0.0001],
  'ndim': 1,
  'guess': 'nist_misra1a',
  'class_name': 'nist_misra1a',
  'kind': 'expression',
  'code': 'b1*(1.0 - exp(-b2*x))'},
 {'name': 'Rat43 (NIST, higher difficulty)',
  'category': 'NIST reference models',
  'description': 'Onion bulb dry weight against growing time: a generalised logistic.',
  'keywords': '',
  'expression': '<b>Rat43</b><br>y = b1 / (1 + exp(b2 - b3 x))^(1/b4)',
  'goals': [],
  'params': ['b1', 'b2', 'b3', 'b4'],
  'labels': ['b1', 'b2', 'b3', 'b4'],
  'values': [100.0, 10.0, 1.0, 1.0],
  'ndim': 1,
  'guess': 'nist_rat43',
  'class_name': 'nist_rat43',
  'kind': 'expression',
  'code': 'b1/(exp(b2 - b3*x) + 1.0)**(1.0/b4)'},
 {'name': 'Thurber (NIST, higher difficulty)',
  'category': 'NIST reference models',
  'description': 'Semiconductor electron mobility against the log of density: a rational function.',
  'keywords': '',
  'expression': '<b>Thurber</b><br>y = (b1 + b2 x + b3 x² + b4 x³) / (1 + b5 x + b6 x² + b7 x³)',
  'goals': [],
  'params': ['b1', 'b2', 'b3', 'b4', 'b5', 'b6', 'b7'],
  'labels': ['b1', 'b2', 'b3', 'b4', 'b5', 'b6', 'b7'],
  'values': [1000.0, 1000.0, 400.0, 40.0, 0.7, 0.3, 0.03],
  'ndim': 1,
  'guess': 'nist_thurber',
  'class_name': 'nist_thurber',
  'kind': 'expression',
  'code': '(b1 + b2*x + b3*x**2 + b4*x**3)/(b5*x + b6*x**2 + b7*x**3 + 1.0)'})
# END GENERATED
