"""The symbolic calculus against numbers computed another way, where SymPy alone was wrong or failed."""
from __future__ import annotations

import mpmath
import numpy as np
import pytest
import sympy as sp

from app.analysis import surface_study, symbolic_calculus as symbolic
from app.functions import library, safe_formula

ENTRIES = {entry["name"]: entry for entry in library.entries()}


@pytest.mark.parametrize("name", ["Langmuir", "Cauchy PDF", "Exponential survival", "Lorentzian peak", "Reciprocal",
                                  "Gaussian peak"])
def test_the_exact_area_of_a_library_function_is_the_area_under_it(name: str) -> None:
    entry = ENTRIES[name]
    parameters = list(entry["params"])
    values = dict(zip(parameters, map(float, entry["values"])))
    f = symbolic.numeric(entry["code"], parameters, values)
    x = np.linspace(0.5, 3.2, 20001)
    area, _exact = symbolic.definite(entry["code"], parameters, values, 0.5, 3.2)
    assert area == pytest.approx(np.trapezoid(f(x), x), rel=1e-6)


@pytest.mark.parametrize("order", [1, 2, 3])
@pytest.mark.parametrize("name", ["Weibull CDF", "Gamma CDF", "Beta CDF scaled"])
def test_a_curve_that_starts_somewhere_has_slope_0_before(name: str, order: int) -> None:
    entry = ENTRIES[name]
    parameters = list(entry["params"])
    values = dict(zip(parameters, map(float, entry["values"])))
    slope = symbolic.derivative(entry["code"], parameters, order)
    before, after = symbolic.evaluate(slope, parameters, values, np.array([-1.5, 0.4]))
    assert before == 0.0
    assert np.isfinite(after) and after != 0.0


def test_an_infinite_area_is_refused() -> None:
    with pytest.raises(ValueError):
        symbolic.definite("1/x**2", [], {}, -1.0, 2.0)


@pytest.mark.parametrize(("formula", "at"), [("sqrt(Abs(x))", -4.0), ("log(Abs(x))", -2.0), ("Abs(x**2-2)", 0.5)])
def test_a_modulus_has_a_derivative_on_both_sides(formula: str, at: float) -> None:
    f = symbolic.numeric(formula, [], {})
    for x in (at, -at):
        slope = (f(np.float64(x + 1e-5)) - f(np.float64(x - 1e-5))) / 2e-5
        assert symbolic.evaluate(symbolic.derivative(formula, []), [], {}, np.array([x]))[0] == pytest.approx(slope)


def test_a_modulus_in_a_surface_has_a_gradient() -> None:
    text = surface_study.formula(surface_study.DX, "Abs(x*y)", [])
    assert symbolic.evaluate2d(text, [], {}, np.array([-1.0, 2.0]), np.array([3.0, 3.0])) == pytest.approx([-3, 3])


def test_a_quotient_of_an_incomplete_beta_is_computed_whole() -> None:
    from scipy.special import betainc

    got = symbolic.evaluate("betainc_regularized(2, 3, 0.1, x)/2", [], {}, np.array([0.4]))[0]
    assert got == pytest.approx((betainc(2, 3, 0.4) - betainc(2, 3, 0.1)) / 2)


def test_a_function_and_a_parameter_of_one_name() -> None:
    beta = sp.Symbol("beta")
    assert safe_formula.sympify("beta(2, 3)*beta", locals={"beta": beta}) == sp.beta(2, 3) * beta


def test_a_guard_that_holds_x_at_0_leaves_no_limit_on_that_side() -> None:
    entry = ENTRIES["Arrhenius Kelvin"]
    parameters = list(entry["params"])
    values = dict(zip(parameters, map(float, entry["values"])))
    study = symbolic.study(entry["code"], parameters, values, 0.5, 5.0)
    assert study.limits["x -> -oo"] == "not defined"
    assert all(where != "x -> -oo" for _kind, _line, where in study.asymptotes)


def test_the_integral_of_a_bessel_function_is_drawn() -> None:
    text = symbolic.primitive("besselj(0, x)", [], on_plane=True)
    f = sp.lambdify(sp.Symbol("x"), symbolic.parse(text, [])[0], library.NUMPY_MODULES)
    z = np.array([1 + 1j, -6 + 3j, 20.0])
    want = [complex(mpmath.quad(lambda t: mpmath.besselj(0, t * end) * end, [0, 0.25, 0.5, 0.75, 1])) for end in z]
    assert f(z) == pytest.approx(want, rel=1e-8)


@pytest.mark.parametrize("order", [1, 2, 3])
def test_polygamma_of_a_complex_number(order: int) -> None:
    z = np.array([0.3 + 0.4j, -9.5 + 0.2j, 30 + 1j])
    f = sp.lambdify(sp.Symbol("x"), sp.polygamma(order, sp.Symbol("x")), library.NUMPY_MODULES)
    assert f(z) == pytest.approx([complex(mpmath.psi(order, one)) for one in z], rel=1e-9)


def test_a_time_limit_python_dropped_once_is_given_again() -> None:
    import time

    dropped = []

    def work() -> None:
        try:
            while True:
                time.sleep(0.01)
        except BaseException:  # noqa: BLE001 - as Python does in a weakref's callback
            dropped.append(True)
        while time.monotonic() < end:
            time.sleep(0.01)

    end = time.monotonic() + 5.0
    with pytest.raises(symbolic.NotInTime):
        symbolic.within_time(work, 0.1)
    assert dropped and time.monotonic() < end


def test_a_complex_antiderivative_does_not_jump_where_the_function_does_not() -> None:
    text = symbolic.primitive("sqrt(x - 1)*sqrt(x + 1)", [], on_plane=True)
    f = sp.lambdify(sp.Symbol("x"), symbolic.parse(text, [])[0], library.NUMPY_MODULES)
    for line in (1.0, -3.0):
        for height in (0.7, -2.0):
            left, right = f(np.array([line - 1e-9 + 1j * height, line + 1e-9 + 1j * height]))
            assert abs(left - right) < 1e-6


def test_the_voigt_profile_has_exact_derivatives_of_every_order_near_and_far() -> None:
    mp = mpmath.mp

    def profile(u: mpmath.mpf, s: mpmath.mpf, g: mpmath.mpf) -> mpmath.mpf:
        z = (u + 1j * g) / (s * mp.sqrt(2))
        return mp.re(mp.exp(-z * z) * mp.erfc(-1j * z)) / (s * mp.sqrt(2 * mp.pi))

    code, names, at = "A*voigt(x - c, pos(s), pos(g)) + b", ["A", "c", "s", "g", "b"], [2.0, 1.0, 0.5, 0.3, 0.1]
    x = np.array([-60.0, -6.0, -0.4, 1.0, 1.3, 2.2, 5.0, 7.5, 40.0, 900.0])
    with mp.workdps(60):
        for order in (1, 2, 3, 4):
            text = symbolic.derivative(code, names, order)
            found = library.numeric({"name": "d", "kind": "expression", "code": text, "params": names, "ndim": 1})
            exact = [float(2 * mp.diff(lambda u: profile(u, mp.mpf("0.5"), mp.mpf("0.3")), mp.mpf(float(v)) - 1, order))
                     for v in x]
            np.testing.assert_allclose(found(x, np.array(at)), exact, rtol=1e-8, atol=1e-13)
