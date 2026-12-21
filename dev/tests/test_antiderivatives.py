"""The antiderivatives written by hand: each is compared with the area under its function, SymPy's not asked."""
from __future__ import annotations

import numpy as np
import pytest

from app.analysis import symbolic_calculus as symbolic
from app.functions import antiderivatives, library

#: Values away from the entry's own, where a formula right by chance is not.
OTHERS = {
    "Arrhenius Kelvin": {"A": 3.0, "eV": 2e-4, "offset": 0.3},
    "Beta CDF scaled": {"A": 2.0, "alpha": 1.7, "beta": 3.2, "x_": -1.0, "width": 4.0, "offset": 0.2},
    "Beta PDF scaled": {"A": 2.0, "alpha": 2.7, "beta": 3.2, "x_": -1.0, "width": 4.0, "offset": 0.2},
    "Linear chirp": {"A": 2.0, "f0": 0.4, "k": -0.3, "phi": 0.7, "offset": 0.2},
    "Damped sine": {"A": 2.0, "omega": 3.0, "phi": 0.7, "d": -0.2, "offset": 0.2},
    "Double logistic pulse": {"A": 2.0, "rise_steepness": 2.5, "rise_midpoint": 0.5, "fall_steepness": 2.5,
                              "fall_midpoint": 2.0, "offset": 0.2},
    "Gamma CDF": {"A": 2.0, "alpha": 3.4, "theta": 0.6, "location": -1.0, "offset": 0.2},
    "Gamma PDF": {"A": 2.0, "alpha": 3.4, "theta": 0.6, "location": -1.0, "offset": 0.2},
    "Hill": {"Vmax": 2.0, "K_half": 1.8, "Hill_coefficient": 1.0, "offset": 0.2},
    "Logistic 5P asymmetric": {"bottom": 0.4, "span": 2.0, "k": -9.0, "x0": 0.6, "s": 2.3},
    "Richards generalized logistic": {"bottom": 0.4, "span": 2.0, "k": 9.0, "x0": 0.6, "nu": 0.4},
    "Rat43 (NIST, higher difficulty)": {"b1": 7.0, "b2": 1.0, "b3": 12.0, "b4": 1.3},
    "Lognormal CDF": {"A": 2.0, "mu": 0.4, "sigma": 0.8, "location": -1.0, "offset": 0.2},
    "Lognormal PDF": {"A": 2.0, "mu": 0.4, "sigma": 0.8, "location": -1.0, "offset": 0.2},
    "Pearson VII peak": {"A": 2.0, "x0": 0.4, "w": 0.3, "m": 1.5, "offset": 0.2},
    "Pseudo-Voigt peak": {"A": 2.0, "center": 0.4, "width": 0.7, "eta": 0.3, "offset": 0.2},
    "Rational 2/1": {"a0": 1.0, "a1": 2.0, "a2": 0.5, "b1": 0.7},
    "Voigt peak": {"A": 2.0, "center": 0.4, "sigma": 0.1, "gamma": 0.8, "offset": 0.2},
    "Airy Ai": {"A": 2.0, "k": -1.3, "x0": 0.4, "offset": 0.2},
    "Airy Bi": {"A": 2.0, "k": 0.7, "x0": 0.4, "offset": 0.2},
    "Dawson function": {"A": 2.0, "x0": 0.4, "w": 0.6, "offset": 0.2},
    "Fermi-Dirac integral": {"A": 2.0, "j": 1.5, "x0": 0.4, "w": -0.7, "offset": 0.2},
    "Digamma": {"A": 2.0, "offset": 0.2},
    "Jacobi sn": {"A": 2.0, "k": 1.7, "m": 0.4, "offset": 0.2},
    "Jacobi cn": {"A": 2.0, "k": 1.7, "m": 0.4, "offset": 0.2},
    "Jacobi dn": {"A": 2.0, "k": 1.7, "m": 0.4, "offset": 0.2},
    "Student t PDF": {"A": 2.0, "x0": 0.4, "w": 0.7, "nu": 4.5, "offset": 0.2},
    "Legendre polynomial": {"A": 2.0, "n": 3.0, "x0": 0.4, "w": 6.0, "offset": 0.2},
    "Chebyshev polynomial": {"A": 2.0, "n": 1.0, "x0": 0.4, "w": 6.0, "offset": 0.2},
    "Hermite polynomial": {"A": 2.0, "n": 3.0, "x0": 0.4, "w": 2.0, "offset": 0.2},
    "Laguerre polynomial": {"A": 2.0, "n": 3.0, "x0": 0.4, "w": 2.0, "offset": 0.2},
    "Spherical Bessel j": {"A": 2.0, "n": 2.0, "k": 1.7, "offset": 0.2},
    "Square wave": {"A": 2.0, "f": 0.3, "phi": 0.7, "offset": 0.2},
    "Triangle wave": {"A": 2.0, "f": 0.3, "phi": 0.7, "offset": 0.2},
    "Sawtooth wave": {"A": 2.0, "f": 0.3, "phi": 0.7, "offset": 0.2},
    "Rectangular pulse": {"A": 2.0, "x0": 0.4, "w": 1.7, "offset": 0.2},
    "Ramp": {"slope": 2.0, "x0": 0.4, "offset": 0.2},
    "Weierstrass function": {"A": 2.0, "a": 0.6, "b": 2.0, "offset": 0.2},
    "Weibull CDF": {"A": 2.0, "k": 3.3, "lam": 1.6, "x0": -1.0, "offset": 0.2},
    "Weibull PDF": {"A": 2.0, "k": 3.3, "lam": 1.6, "x0": -1.0, "offset": 0.2},
    "Weibull hazard": {"A": 2.0, "beta": 2.5, "eta": 1.7, "offset": 0.2},
}


@pytest.fixture(autouse=True)
def _no_sympy(monkeypatch) -> None:
    def refused(*_args, **_options):
        raise ValueError("SymPy was asked")

    monkeypatch.setattr(symbolic, "_primitive", refused)
    monkeypatch.setattr(symbolic, "_LOOKED_FOR", {})
    monkeypatch.setattr(symbolic, "SECONDS_TO_SIMPLIFY", 0.2)


@pytest.mark.parametrize("name", list(antiderivatives.FORMULAS))
@pytest.mark.parametrize("from_start", [False, True])
def test_it_is_the_area_under_the_function(name: str, from_start: bool) -> None:
    entry = library.get(name)
    assert entry is not None
    code, names = str(entry["code"]), list(entry["params"])
    for values in (dict(zip(names, entry["values"], strict=True)), OTHERS[name]):
        assert list(values) == names
        for interval in ((-5.0, 6.0), (0.1, 5.0)):
            if from_start and name == "Digamma" and interval[0] == -5.0:
                continue  # a pole of Γ: no area starts there
            text = symbolic.checked_primitive(code, names, values, interval, from_start=from_start)
            if from_start:
                assert abs(symbolic.evaluate(text, names, values, np.array([interval[0]]))[0]) < 1e-9


def test_the_parameters_may_have_other_names() -> None:
    code = "h*exp(-0.5*(x - c)**2/pos(s)**2)*(1.0 - Min(1.0, Max(0.0, q)))"  # no library function
    with pytest.raises(ValueError, match="SymPy was asked"):
        symbolic.primitive(code, ["h", "c", "s", "q"])
    found = symbolic.primitive("H*voigt(x - c, pos(s), pos(g)) + b", ["H", "c", "s", "g", "b"])
    assert found == "H*voigt_area(-c + x, pos(s), pos(g)) + b*x"


def test_two_edges_of_different_steepness_have_none() -> None:
    """Not a curve that is wrong: no curve."""
    entry = library.get("Double logistic pulse")
    values = {**OTHERS["Double logistic pulse"], "fall_steepness": 1.0}
    with pytest.raises(ValueError):
        symbolic.checked_primitive(entry["code"], entry["params"], values, (-5.0, 5.0))


def test_the_special_functions_differentiate_back() -> None:
    x = np.linspace(-3.0, 0.9, 9)
    assert symbolic.derivative("voigt_area(x, 0.4, 0.3)", []) == "voigt(x, 0.4, 0.3)"
    exact = symbolic.evaluate(symbolic.derivative("hyp2f1(1, 2.5, 3.5, x)", []), [], {}, x)
    h = 1e-5
    f = symbolic.numeric("hyp2f1(1, 2.5, 3.5, x)", [], {})
    np.testing.assert_allclose(exact, (f(x + h) - f(x - h)) / (2 * h), rtol=1e-6)
