"""Special functions SymPy has no form of, or writes as SciPy cannot compute: each with its derivative in the last
argument, as SymPy's, and its values. library.SPECIAL and special_numerics.MODULES take them from here.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

import numpy as np
import sympy as sp


def _function(name: str, arguments: int, slope: Callable[..., sp.Expr] | None) -> type[sp.Function]:
    """A SymPy function *name*, whose derivative in its last argument is *slope* of all of them."""
    def fdiff(self: Any, argindex: int = arguments) -> sp.Expr:
        if argindex != arguments or slope is None:
            raise sp.core.function.ArgumentIndexError(self, argindex)
        return slope(*self.args)

    return type(name, (sp.Function,), {"nargs": arguments, "fdiff": fdiff})


def _struve_term(n: Any, x: Any) -> sp.Expr:
    return (x / 2) ** n / (sp.sqrt(sp.pi) * sp.gamma(n + sp.Rational(3, 2)))


erfcx = _function("erfcx", 1, lambda x: 2 * x * erfcx(x) - 2 / sp.sqrt(sp.pi))
expint_n = _function("expint_n", 2, lambda n, x: -expint_n(n - 1, x))
lambert_w = _function("lambert_w", 1, lambda x: sp.exp(-lambert_w(x)) / (1 + lambert_w(x)))
#: The derivative of order k of Dirichlet's eta, (1 - 2**(1 - x)) zeta(x).
eta_derivative = _function("eta_derivative", 2, lambda k, x: eta_derivative(k + 1, x))
clausen = _function("clausen", 1, lambda x: -sp.log(sp.Abs(2 * sp.sin(x / 2))))
struve_h = _function("struve_h", 2, lambda n, x: (struve_h(n - 1, x) - struve_h(n + 1, x) + _struve_term(n, x)) / 2)
struve_l = _function("struve_l", 2, lambda n, x: (struve_l(n - 1, x) + struve_l(n + 1, x) + _struve_term(n, x)) / 2)
# Kelvin's equation gives the second derivatives.
kelvin_ber = _function("kelvin_ber", 1, lambda x: kelvin_berp(x))
kelvin_bei = _function("kelvin_bei", 1, lambda x: kelvin_beip(x))
kelvin_berp = _function("kelvin_berp", 1, lambda x: -kelvin_bei(x) - kelvin_berp(x) / x)
kelvin_beip = _function("kelvin_beip", 1, lambda x: kelvin_ber(x) - kelvin_beip(x) / x)
kummer_m = _function("kummer_m", 3, lambda a, b, x: a / b * kummer_m(a + 1, b + 1, x))
tricomi_u = _function("tricomi_u", 3, lambda a, b, x: -a * tricomi_u(a + 1, b + 1, x))
parabolic_d = _function("parabolic_d", 2, lambda v, x: x / 2 * parabolic_d(v, x) - parabolic_d(v + 1, x))
jacobi_p = _function("jacobi_p", 4, lambda n, a, b, x: (n + a + b + 1) / 2 * jacobi_p(n - 1, a + 1, b + 1, x))
# Mathieu's equation gives the second derivatives, from the characteristic value.
mathieu_ce = _function("mathieu_ce", 3, lambda n, q, x: mathieu_cep(n, q, x))
mathieu_se = _function("mathieu_se", 3, lambda n, q, x: mathieu_sep(n, q, x))
mathieu_cep = _function("mathieu_cep", 3, lambda n, q, x: (2 * q * sp.cos(2 * x) - mathieu_an(n, q)) * mathieu_ce(n, q, x))
mathieu_sep = _function("mathieu_sep", 3, lambda n, q, x: (2 * q * sp.cos(2 * x) - mathieu_bn(n, q)) * mathieu_se(n, q, x))
mathieu_an = _function("mathieu_an", 2, None)
mathieu_bn = _function("mathieu_bn", 2, None)
#: coth(x) - 1/x, without the difference of two infinities at 0.
langevin = _function("langevin", 1, lambda x: 1 - langevin(x) ** 2 - 2 * langevin_ratio(x))
langevin_ratio = _function("langevin_ratio", 1, lambda x: (1 - langevin(x) ** 2 - 3 * langevin_ratio(x)) / x)

SPECIAL: dict[str, type[sp.Function]] = {
    function.__name__: function for function in (
        erfcx, expint_n, lambert_w, eta_derivative, clausen, struve_h, struve_l, kelvin_ber, kelvin_bei, kelvin_berp,
        kelvin_beip, kummer_m, tricomi_u, parabolic_d, jacobi_p, mathieu_ce, mathieu_se, mathieu_cep, mathieu_sep,
        mathieu_an, mathieu_bn, langevin, langevin_ratio)}


# ----------------------------------------------------------------------
# The values
# ----------------------------------------------------------------------

def _scipy(name: str) -> Callable[..., np.ndarray]:
    def values(*args: Any) -> np.ndarray:
        from scipy import special

        return getattr(special, name)(*(np.asarray(one, dtype=float) for one in args))
    return values


def _expint_n(n: Any, x: Any) -> np.ndarray:
    """For a whole n, 0 and the negative ones too: the slopes ask for them."""
    from scipy.special import expn

    order, x = int(np.rint(float(np.asarray(n)))), np.asarray(x, dtype=float)
    if order >= 0:
        return expn(order, x)
    value = np.exp(-x) / x
    for k in range(1, -order + 1):  # E(-k) = (k E(1 - k) + e**-x)/x
        value = (k * value + np.exp(-x)) / x
    return value


def _lambert_w(x: Any) -> np.ndarray:
    from scipy.special import lambertw

    w = lambertw(np.asarray(x, dtype=float))
    return np.where(w.imag == 0, w.real, np.nan)


def _eta_derivative(k: Any, x: Any) -> np.ndarray:
    """By Borwein's sum, good to all digits for x > 0: its terms are powers, differentiated one by one."""
    from scipy.special import gammaln

    order, size, x = int(np.asarray(k)), 30, np.asarray(x, dtype=float)
    i = np.arange(size + 1)
    parts = np.cumsum(np.exp(np.log(size) + gammaln(size + i) + i * np.log(4.0) - gammaln(size - i + 1) - gammaln(2 * i + 1)))
    total = np.zeros(x.shape)
    for n in range(size):
        total = total + (-1) ** n * (1 - parts[n] / parts[-1]) * (-np.log(n + 1.0)) ** order * (n + 1.0) ** -x
    return total


def _clausen(x: Any) -> np.ndarray:
    """From its series about 0, x brought between -pi and pi."""
    from scipy.special import bernoulli, factorial

    t = np.remainder(np.asarray(x, dtype=float) + np.pi, 2 * np.pi) - np.pi
    size = np.where(t == 0, 1.0, np.abs(t))
    total = t - t * np.log(size)
    for k, number in enumerate(np.abs(bernoulli(50)[2::2]), start=1):
        total = total + number * t ** (2 * k + 1) / (2 * k * factorial(2 * k + 1))
    return total


def _mathieu(name: str, which: int) -> Callable[..., np.ndarray]:
    """SciPy's take a whole order and degrees, and give the function and its slope per radian."""
    def values(n: Any, q: Any, x: Any) -> np.ndarray:
        from scipy import special

        return getattr(special, name)(np.rint(n), np.asarray(q, dtype=float), np.degrees(x))[which]
    return values


def _mathieu_value(name: str) -> Callable[..., np.ndarray]:
    def values(n: Any, q: Any) -> np.ndarray:
        from scipy import special

        return getattr(special, name)(np.rint(n), np.asarray(q, dtype=float))
    return values


def _langevin_ratio(x: Any) -> np.ndarray:
    """langevin(x)/x: 1/3 at 0."""
    x = np.asarray(x, dtype=float)
    small, square = np.abs(x) < 0.1, x * x
    away = np.where(small, 1.0, x)
    return np.where(small, 1 / 3 - square * (1 / 45 - square * (2 / 945 - square / 4725)),
                    (1 / np.tanh(away) - 1 / away) / away)


def _hyperbolic(which: int) -> Callable[..., np.ndarray]:
    def values(x: Any) -> np.ndarray:
        from scipy.special import shichi

        return shichi(np.asarray(x, dtype=float))[which]
    return values


def _parabolic_d(v: Any, x: Any) -> np.ndarray:
    from scipy.special import pbdv

    return pbdv(np.asarray(v, dtype=float), np.asarray(x, dtype=float))[0]


MODULES: dict[str, Any] = {
    "erfcx": _scipy("erfcx"), "erfinv": _scipy("erfinv"), "expint_n": _expint_n, "lambert_w": _lambert_w,
    "eta_derivative": _eta_derivative, "clausen": _clausen, "struve_h": _scipy("struve"), "struve_l": _scipy("modstruve"),
    "kelvin_ber": _scipy("ber"), "kelvin_bei": _scipy("bei"), "kelvin_berp": _scipy("berp"), "kelvin_beip": _scipy("beip"),
    "kummer_m": _scipy("hyp1f1"), "tricomi_u": _scipy("hyperu"), "parabolic_d": _parabolic_d,
    "jacobi_p": _scipy("eval_jacobi"), "mathieu_ce": _mathieu("mathieu_cem", 0), "mathieu_se": _mathieu("mathieu_sem", 0),
    "mathieu_cep": _mathieu("mathieu_cem", 1), "mathieu_sep": _mathieu("mathieu_sem", 1),
    "mathieu_an": _mathieu_value("mathieu_a"), "mathieu_bn": _mathieu_value("mathieu_b"),
    "langevin": lambda x: x * _langevin_ratio(x), "langevin_ratio": _langevin_ratio,
    "Shi": _hyperbolic(0), "Chi": _hyperbolic(1),
}
