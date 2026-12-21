"""Numpy values of special functions SymPy writes by a name SciPy does not have, or has under another."""
from __future__ import annotations

from typing import Any

import numpy as np


def li(x: Any) -> np.ndarray:
    from scipy.special import expi

    with np.errstate(all="ignore"):
        return expi(np.log(np.asarray(x)))


def elliptic_k(m: Any) -> np.ndarray:
    from scipy.special import ellipk

    return ellipk(np.asarray(m, dtype=float))


def elliptic_e(*args: Any) -> np.ndarray:
    """The complete one, E(m), or E(z | m)."""
    from scipy.special import ellipe, ellipeinc

    return ellipe(np.asarray(args[0], dtype=float)) if len(args) == 1 else ellipeinc(*args)


def elliptic_f(z: Any, m: Any) -> np.ndarray:
    from scipy.special import ellipkinc

    return ellipkinc(z, m)


def dawson(x: Any) -> np.ndarray:
    from scipy.special import dawsn

    return dawsn(np.asarray(x, dtype=float))


def jacobi(which: int) -> Any:
    """sn (0), cn (1), dn (2) or the amplitude (3), as f(u, m)."""
    def values(u: Any, m: Any) -> np.ndarray:
        from scipy.special import ellipj

        return ellipj(np.asarray(u, dtype=float), np.asarray(m, dtype=float))[which]

    return values


def airy_area(which: int) -> Any:
    """The integral from 0 of Ai (0) or Bi (1), by Gauss' rule: SciPy's itairy is good to 6 digits, and past 7 less."""
    def values(x: Any) -> np.ndarray:
        from scipy.special import airy

        x = np.asarray(x, dtype=float)
        nodes, weights = np.polynomial.legendre.leggauss(16)
        # Past 20 Ai is 0; the rest is left to it, or its peak would fall between the nodes.
        end, total = np.minimum(x, 20.0) if which == 0 else x, np.zeros(x.shape)
        for piece in range(32):
            for node, weight in zip(nodes, weights, strict=True):
                total += weight * airy(end * (piece + (node + 1.0) / 2.0) / 32.0)[2 * which]
        return total * end / 64.0

    return values


def hermite(n: Any, x: Any) -> np.ndarray:
    """SciPy's for a whole n, which is all it takes; between two, as a fit may ask, by the parabolic cylinder's."""
    from scipy.special import eval_hermite, pbdv

    order, x = float(np.asarray(n)), np.asarray(x)
    if order == round(order) or np.iscomplexobj(x):
        return eval_hermite(int(round(order)), x)
    return 2.0 ** (order / 2) * np.exp(x * x / 2) * pbdv(order, np.sqrt(2.0) * x)[0]


def polylog(s: Any, z: Any) -> np.ndarray:
    """Li_s(z) for a real z up to 1 (nan past it): the Bose and Fermi integrals, of any order.

    z/Γ(s) ∫ t**(s-1)/(e**t - z) dt by the double exponential rule; an order of 0 or less through z d/dz, which takes
    q = z/(e**t - z) to q(1 + q). Past z = -e**60 Sommerfeld's expansion, good to all digits there."""
    from scipy.special import gamma, rgamma, zeta

    order, z = float(np.asarray(s)), np.asarray(z, dtype=float)
    flat, result = z.ravel(), np.full(z.size, np.nan)
    with np.errstate(all="ignore"):
        if order == 1:
            return np.where(z <= 1, -np.log1p(-z), np.nan)
        steps = max(0, int(np.floor(1.0 - order)) + (1 if order <= 0 else 0)) if order <= 0 else 0
        above = order + steps
        power = np.poly1d([1.0, 0.0])
        for _step in range(steps):
            power = power.deriv() * np.poly1d([1.0, 1.0, 0.0])
        u = np.arange(-5.0, 6.7, 0.01)
        t = np.exp(u - np.exp(-u))
        weight = 0.01 * t ** above * (1.0 + np.exp(-u)) / gamma(above)
        near = (flat <= 1) & (flat > -np.exp(60.0))
        for start in range(0, flat.size, 2000):  # not a table of every point by every node at once
            part = np.flatnonzero(near[start:start + 2000]) + start
            q = flat[part, None] / (np.expm1(t)[None, :] + (1.0 - flat[part, None]))
            result[part] = power(q) @ weight
        result[flat == 1] = zeta(order) if order > 1 else np.inf
        far = np.flatnonzero(flat <= -np.exp(60.0))
        x = np.log(-flat[far])
        eta = [0.5] + [(1.0 - 2.0 ** (1 - 2 * k)) * zeta(2 * k) for k in range(1, 9)]
        result[far] = -2.0 * sum(one * x ** (order - 2 * k) * rgamma(order + 1 - 2 * k) for k, one in enumerate(eta))
    return result.reshape(z.shape)


MODULES: dict[str, Any] = {
    "li": li, "elliptic_k": elliptic_k, "elliptic_e": elliptic_e, "elliptic_f": elliptic_f, "polylog": polylog,
    "dawson": dawson, "hermite": hermite, "airyai_area": airy_area(0), "airybi_area": airy_area(1),
    "jacobi_sn": jacobi(0), "jacobi_cn": jacobi(1), "jacobi_dn": jacobi(2), "jacobi_am": jacobi(3),
}
