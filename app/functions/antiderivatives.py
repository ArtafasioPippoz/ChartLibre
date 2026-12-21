"""The antiderivatives of library functions that SymPy does not find, or finds late, written by hand.

By the name of the library entry, with its parameters and guards. They are from integral tables (NIST's DLMF,
chapters 6-8 and 15; the partial expectations of the distributions), and Calculus compares each with the area under
the function, as it does SymPy's: a wrong one is not drawn.

No antiderivative is known of Γ(z) and ζ(z); Thurber's, a cubic over a cubic, needs the roots of the denominator.
"""
from __future__ import annotations

from collections.abc import Sequence
from functools import lru_cache

import sympy as sp

from app.functions.special_library import PHASE, SCALED, WEIERSTRASS_TERMS


def _phi(z: str) -> str:
    """The normal distribution function at *z*."""
    return f"(1 + erf(({z})/sqrt(2)))/2"


def _logistic_power(y: str, k: str, s: str) -> str:
    """∫ (1 + exp(-y))**(-s) dx, for a *y* of slope *k* in x. Near 1 the logistic has lost the digits of y the
    hypergeometric function needs: from y = 12 its expansion there, good to exp(-3y)."""
    w = f"(1/(1 + exp(-({y}))))"
    return (f"Piecewise(({w}**({s})*hyp2f1(1, {s}, {s} + 1, {w})/({s}), {y} < 12), "
            f"({y} - EulerGamma - digamma({s}) + {s}*exp(-({y})) - {s}*({s} + 1)*exp(-2*({y}))/4, True))/nz({k})")


_X = "Max(1.0e-12, x)"
_KELVIN = "11604.5181215503*nz(eV)"
_BETA = "Min(1.0, Max(0.0, (x - x_)/pos(width)))"
_GAMMA = "(Max(0.0, x - location)/pos(theta))"
_LOGNORMAL = "((log(Max(1.0e-12, x - location)) - mu)/pos(sigma))"
_WEIBULL = "(Max(0.0, x - x0)/pos(lam))"
_CHIRP = "(phi - pi*f0**2/nz(k))"
_CHIRP_AT = "(sqrt(2*Abs(nz(k)))*(x + f0/nz(k)))"

FORMULAS: dict[str, str] = {
    "Arrhenius Kelvin": f"A*({_X}*exp(-{_KELVIN}/{_X}) + {_KELVIN}*Ei(-{_KELVIN}/{_X})) + offset*x",
    "Beta CDF scaled":
        f"A*pos(width)*((x - x_)/pos(width)*beta_cdf({_BETA}, pos(alpha), pos(beta)) - pos(alpha)"
        f"/(pos(alpha) + pos(beta))*beta_cdf({_BETA}, pos(alpha) + 1, pos(beta)))"
        " + offset*x",
    "Beta PDF scaled": f"A*beta_cdf({_BETA}, pos(alpha), pos(beta)) + offset*x",
    "Linear chirp":
        f"A*(sign(nz(k))*cos({_CHIRP})*fresnels({_CHIRP_AT}) + sin({_CHIRP})*fresnelc({_CHIRP_AT}))"
        "/sqrt(2*Abs(nz(k))) + offset*x",
    "Damped sine":
        "-A*exp(-d*x)*(d*sin(omega*x + phi) + omega*cos(omega*x + phi))/pos(d**2 + omega**2) + offset*x",
    # Elementary for two edges of one steepness only: not defined for others.
    "Double logistic pulse":
        "A*Piecewise(((log(1 + exp(rise_steepness*(x - rise_midpoint)))"
        " - log(1 + exp(rise_steepness*(x - fall_midpoint))))"
        "/nz(rise_steepness*(1 - exp(rise_steepness*(rise_midpoint - fall_midpoint)))),"
        " Eq(rise_steepness, fall_steepness)), (nan, True)) + offset*x",
    "Gamma CDF":
        f"A*pos(theta)*({_GAMMA}*lowergamma(pos(alpha), {_GAMMA}) - lowergamma(pos(alpha) + 1, {_GAMMA}))"
        "/gamma(pos(alpha)) + offset*x",
    "Gamma PDF": f"A*lowergamma(pos(alpha), {_GAMMA})/gamma(pos(alpha)) + offset*x",
    "Hill":
        f"Vmax*{_X}*(1 - hyp2f1(1, 1/pos(Hill_coefficient), 1 + 1/pos(Hill_coefficient),"
        f" -({_X}/Max(1.0e-12, K_half))**pos(Hill_coefficient))) + offset*x",
    "Logistic 5P asymmetric": f"bottom*x + span*{_logistic_power('k*(x - x0)', 'k', 'pos(s)')}",
    "Richards generalized logistic":
        f"bottom*x + span*{_logistic_power('(k*(x - x0) - log(pos(nu)))', 'k', '(1/pos(nu))')}",
    "Rat43 (NIST, higher difficulty)": f"b1*{_logistic_power('(b3*x - b2)', 'b3', '(1/b4)')}",
    "Lognormal CDF":
        f"A*(Max(1.0e-12, x - location)*{_phi(_LOGNORMAL)}"
        f" - exp(mu + pos(sigma)**2/2)*{_phi(_LOGNORMAL + ' - pos(sigma)')}) + offset*x",
    "Lognormal PDF": f"A*{_phi(_LOGNORMAL)} + offset*x",
    "Pearson VII peak": "A*(x - x0)*hyp2f1(1/2, pos(m), 3/2, -(x - x0)**2/(pos(m)*pos(w)**2)) + offset*x",
    "Pseudo-Voigt peak":
        "A*pos(width)*((1 - Min(1.0, Max(0.0, eta)))*sqrt(pi/2)*erf((x - center)/(sqrt(2)*pos(width)))"
        " + Min(1.0, Max(0.0, eta))*atan(2*(x - center)/pos(width))/2) + offset*x",
    "Rational 2/1":
        "Piecewise((a0*x + a1*x**2/2 + a2*x**3/3, Eq(b1, 0)), (a2*x**2/(2*nz(b1)) + (a1/nz(b1) - a2/nz(b1)**2)*x"
        " + (a0 - a1/nz(b1) + a2/nz(b1)**2)*log(Abs(1 + b1*x))/nz(b1), True))",
    "Voigt peak": "A*voigt_area(x - center, pos(sigma), pos(gamma)) + offset*x",
    "Weibull CDF":
        f"A*pos(lam)*({_WEIBULL} - lowergamma(1/pos(k), {_WEIBULL}**pos(k))/pos(k)) + offset*x",
    "Weibull PDF": f"-A*exp(-{_WEIBULL}**pos(k)) + offset*x",
    "Airy Ai": "A*airyai_area(k*(x - x0))/nz(k) + offset*x",
    "Airy Bi": "A*airybi_area(k*(x - x0))/nz(k) + offset*x",
    "Dawson function":
        "A*nz(w)*((x - x0)/nz(w))**2*hyper((1, 1), (3/2, 2), -((x - x0)/nz(w))**2)/2 + offset*x",
    "Fermi-Dirac integral": "-A*nz(w)*polylog(j + 2, -exp((x - x0)/nz(w))) + offset*x",
    "Digamma": "A*log(Abs(gamma(x))) + offset*x",
    "Jacobi sn": "A*log(jacobi_dn(k*x, m) - sqrt(m)*jacobi_cn(k*x, m))/(nz(k)*sqrt(m)) + offset*x",
    "Jacobi cn": "A*atan(sqrt(m)*jacobi_sn(k*x, m)/jacobi_dn(k*x, m))/(nz(k)*sqrt(m)) + offset*x",
    "Jacobi dn": "A*jacobi_am(k*x, m)/nz(k) + offset*x",
    "Student t PDF":
        "A*gamma((pos(nu) + 1)/2)/(gamma(pos(nu)/2)*sqrt(pi*pos(nu))*pos(w))*(x - x0)"
        "*hyp2f1(1/2, (pos(nu) + 1)/2, 3/2, -((x - x0)/pos(w))**2/pos(nu)) + offset*x",
    "Legendre polynomial": f"A*nz(w)*(legendre(n + 1, {SCALED}) - legendre(n - 1, {SCALED}))/(2*n + 1) + offset*x",
    "Chebyshev polynomial":
        f"A*nz(w)*Piecewise(({SCALED}**2/2, Eq(n, 1)), (chebyshevt(n + 1, {SCALED})/(2*(n + 1))"
        f" - chebyshevt(n - 1, {SCALED})/(2*nz(n - 1)), True)) + offset*x",
    "Hermite polynomial": f"A*nz(w)*hermite(n + 1, {SCALED})/(2*(n + 1)) + offset*x",
    "Laguerre polynomial": f"A*nz(w)*(laguerre(n, {SCALED}) - laguerre(n + 1, {SCALED})) + offset*x",
    "Spherical Bessel j":
        "A*sqrt(pi)*(k*x)**(n + 1)/(2**(n + 1)*gamma(n + 3/2)*(n + 1)*nz(k))"
        "*hyper(((n + 1)/2,), (n + 3/2, (n + 3)/2), -(k*x)**2/4) + offset*x",
    "Square wave": f"A*acos(cos({PHASE}))/(2*pi*nz(f)) + offset*x",
    "Triangle wave":
        f"A*sign(cos({PHASE}))*(asin(sin({PHASE}))**2 - pi**2/4)/(2*pi**2*nz(f)) + offset*x",
    "Sawtooth wave": f"A*atan(tan({PHASE}/2))**2/(pi**2*nz(f)) + offset*x",
    "Rectangular pulse": "A*Min(pos(w)/2, Max(-pos(w)/2, x - x0)) + offset*x",
    "Ramp": "slope*Max(0, x - x0)**2/2 + offset*x",
    "Weierstrass function":
        "A*(" + " + ".join(f"a**{n}*sin(pi*b**{n}*x)/(pi*nz(b)**{n})" for n in range(WEIERSTRASS_TERMS))
        + ") + offset*x",
    # Below 0 the hazard is held at its value at 1e-12.
    "Weibull hazard":
        f"A*(({_X}/pos(eta))**pos(beta) + (x - {_X})*pos(beta)/pos(eta)*({_X}/pos(eta))**(pos(beta) - 1)) + offset*x",
}


@lru_cache(maxsize=1)
def _pairs() -> tuple[tuple[sp.Expr, sp.Expr, tuple[sp.Symbol, ...]], ...]:
    """(f, its antiderivative, the parameters) of each entry above."""
    from app.functions import library, safe_formula

    pairs = []
    for name, text in FORMULAS.items():
        entry = library.get(name)
        assert entry is not None, name
        names = list(entry["params"])
        integral = safe_formula.sympify(text, locals=library.sympy_locals(names, code=text))
        pairs.append((library.expression(entry), integral, tuple(sp.Symbol(one) for one in names)))
    return tuple(pairs)


def known(expr: sp.Expr, parameters: Sequence[sp.Symbol]) -> sp.Expr | None:
    """The antiderivative in x of *expr*, when it is one of these functions - its parameters, in the same order, may
    have other names."""
    for function, integral, own in _pairs():
        if len(own) == len(parameters):
            names = dict(zip(own, parameters, strict=True))
            if function.xreplace(names) == expr:
                return integral.xreplace(names)
    return None
