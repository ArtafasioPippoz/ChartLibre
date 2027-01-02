"""A function of x drawn over the complex plane: f(x + i·y), x the real part and y the imaginary one.

What is drawn is a number at each point - the modulus, the argument... - so it is an f(x, y) like any other: the
stored formula is Abs(f(x + I*y)), and everything that draws or studies a surface takes it. The editor shows
f(x) and which of them; the two are read back from that text.
"""
from __future__ import annotations

import re

from app.functions import scipy_functions

_POINT = "(x + I*y)"
_X = re.compile(r"(?<![\w.])x(?!\w)")

MODULUS, LOG_MODULUS, ARGUMENT, REAL, IMAGINARY = "modulus", "log_modulus", "argument", "real", "imaginary"
#: The rectangle of the plane shown unless another is given: Re from, to, Im from, to.
PLANE = (-5.0, 5.0, -5.0, 5.0)
_WRAPPED: dict[str, tuple[str, str]] = {
    LOG_MODULUS: ("log(Abs(", "))"), MODULUS: ("Abs(", ")"), ARGUMENT: ("arg(", ")"), REAL: ("re(", ")"),
    IMAGINARY: ("im(", ")"),
}
#: Functions of a real number only: they compare, or round.
REAL_ONLY = frozenset({"Max", "Min", "Heaviside", "floor", "ceiling", "voigt", "voigt_derivative", "voigt_area",
                       "beta_cdf", "Piecewise", "polylog", "elliptic_k", "elliptic_e", "elliptic_f", "dawson",
                       "jacobi_sn", "jacobi_cn", "jacobi_dn", "jacobi_am", "airyai_area", "airybi_area",
                       *scipy_functions.SPECIAL})


def is_drawable(formula: str) -> bool:
    """Whether *formula* is one of x alone, so that f(x + iy) can be drawn; a half typed one may be."""
    return not re.search(r"(?<![\w.])[yz](?!\w)", formula)


def wrap(formula: str, part: str) -> str:
    """The formula in x and y that draws *part* of f(x + iy)."""
    before, after = _WRAPPED[part]
    return f"{before}{_X.sub(_POINT, formula.strip())}{after}"


def unwrap(code: str) -> tuple[str, str] | None:
    """(f(x), the part drawn) of a formula wrap() wrote; None for any other."""
    code = code.strip()
    for part, (before, after) in _WRAPPED.items():
        if code.startswith(before) and code.endswith(after) and _POINT in code:
            formula = code[len(before):len(code) - len(after)].replace(_POINT, "x")
            if wrap(formula, part) == code and not re.search(r"(?<![\w.])y(?!\w)", formula):
                return formula, part
    return None
