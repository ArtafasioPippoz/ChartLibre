"""The special functions, polynomials, waveforms and surfaces of the library: their values, slopes and drawing."""
from __future__ import annotations

import mpmath
import numpy as np
import pytest

from app.analysis import surface_study, symbolic_calculus as symbolic
from app.functions import dlmf_library, library, physics_library, special_library, special_numerics

CURVES = (*special_library.CURVES, *dlmf_library.ENTRIES, *physics_library.ENTRIES)
NAMED = {"ids": lambda entry: entry["class_name"]}


def test_names_are_unique_and_every_parameter_has_a_value() -> None:
    entries = library.entries()
    for key in ("name", "class_name"):
        assert len({entry[key] for entry in entries}) == len(entries)
    for entry in (*CURVES, *special_library.SURFACE_ENTRIES):
        assert library.get(entry["name"]) is entry and len(entry["range"]) == 2 * entry["ndim"]


@pytest.mark.parametrize("entry", CURVES, **NAMED)
def test_a_curve_is_finite_where_it_is_shown_and_its_derivative_is_its_slope(entry: dict) -> None:
    names, p, (start, stop) = entry["params"], np.array(entry["values"]), entry["range"]
    # Off the round numbers, where a square wave jumps.
    x = np.linspace(start, stop, 42)[1:-1] + 0.0123 * (stop - start) / 41
    f, h = library.numeric(entry), 1e-6 * (stop - start)
    assert np.isfinite(f(x, p)).all()
    slope = symbolic.evaluate(symbolic.derivative(entry["code"], names), names, dict(zip(names, p)), x)
    np.testing.assert_allclose(slope, (f(x + h, p) - f(x - h, p)) / (2 * h), rtol=1e-4, atol=1e-4)


@pytest.mark.parametrize("entry", special_library.SURFACE_ENTRIES, **NAMED)
def test_a_surface_is_finite_where_it_is_shown_and_its_derivatives_are_its_slopes(entry: dict) -> None:
    names, p, (left, right, low, high) = entry["params"], np.array(entry["values"]), entry["range"]
    f, h = library.numeric(entry), 1e-6
    x, y = (grid.ravel() for grid in np.meshgrid(np.linspace(left, right, 21), np.linspace(low, high, 21)))
    assert np.isfinite(f(x, y, p)).all()  # the centre too
    x, y = x + 0.011, y + 0.007
    for which, dx, dy in ((surface_study.DX, h, 0.0), (surface_study.DY, 0.0, h)):
        slope = symbolic.evaluate2d(surface_study.formula(which, entry["code"], names), names, dict(zip(names, p)), x, y)
        np.testing.assert_allclose(slope, (f(x + dx, y + dy, p) - f(x - dx, y - dy, p)) / (2 * h), rtol=1e-4,
                                   atol=1e-4)


def test_the_routines_written_here_agree_with_mpmath() -> None:
    for order, z in ((2, -3.0), (2, 0.999999), (1.5, -1e20), (1.5, -1e27), (-0.5, -50.0), (-1.5, 0.3), (0, 0.5)):
        assert float(special_numerics.polylog(order, z)) == pytest.approx(float(mpmath.polylog(order, z).real), rel=1e-10)
    assert np.isnan(special_numerics.polylog(2, 1.5)) and float(special_numerics.polylog(2, 1.0)) == pytest.approx(np.pi ** 2 / 6)
    for which, of in enumerate((mpmath.airyai, mpmath.airybi)):
        x = np.array([-40.0, -3.0, 0.5, 8.0])
        np.testing.assert_allclose(special_numerics.airy_area(which)(x),
                                   [float(of(one, derivative=-1)) for one in x], rtol=1e-10)
    assert special_numerics.airy_area(0)(np.array([500.0]))[0] == pytest.approx(1 / 3)
    assert float(special_numerics.hermite(2.5, -1.3)) == pytest.approx(float(mpmath.hermite(2.5, -1.3)))
    # A series whose terms are far larger than their sum: mpmath's instead.
    assert library._hyper((1, 1), (1.5, 2), np.array([-34.81]))[0] == pytest.approx(
        float(mpmath.hyper([1, 1], [1.5, 2], -34.81)), rel=1e-10)


#: The DLMF's functions at their default parameters, as mpmath computes them.
BY_MPMATH = {
    "Scaled complementary error function": lambda x: mpmath.exp(x * x) * mpmath.erfc(x),
    "Imaginary error function": mpmath.erfi,
    "Inverse error function": mpmath.erfinv,
    "Gamma function (real)": mpmath.gamma,
    "Trigamma": lambda x: mpmath.psi(1, x),
    "Beta function": lambda x: mpmath.beta(x, 2),
    "Exponential integral of order n": lambda x: mpmath.expint(2, x),
    "Hyperbolic sine integral": mpmath.shi,
    "Hyperbolic cosine integral": mpmath.chi,
    "Lambert W (real)": mpmath.lambertw,
    "Riemann zeta (real)": mpmath.zeta,
    "Hurwitz zeta": lambda x: mpmath.zeta(2, x),
    "Clausen function": lambda x: mpmath.clsin(2, x),
    "Airy Ai′": lambda x: mpmath.airyai(x, derivative=1),
    "Airy Bi′": lambda x: mpmath.airybi(x, derivative=1),
    "Struve H": lambda x: mpmath.struveh(1, x),
    "Modified Struve L": lambda x: mpmath.struvel(1, x),
    "Kelvin ber": lambda x: mpmath.ber(0, x),
    "Kelvin bei": lambda x: mpmath.bei(0, x),
    "Spherical Bessel y": lambda x: mpmath.sqrt(mpmath.pi / (2 * x)) * mpmath.bessely(1.5, x),
    "Modified spherical Bessel i": lambda x: mpmath.sinh(x) / x,
    "Modified spherical Bessel k": lambda x: mpmath.pi / 2 * mpmath.exp(-x) / x,
    "Incomplete elliptic integral F": lambda x: mpmath.ellipf(x, 0.8),
    "Incomplete elliptic integral E": lambda x: mpmath.ellipe(x, 0.8),
    "Kummer M": lambda x: mpmath.hyp1f1(1, 2, x),
    "Tricomi U": lambda x: mpmath.hyperu(1, 1.5, x),
    "Gauss hypergeometric": lambda x: mpmath.hyp2f1(0.5, 1, 1.5, x),
    "Parabolic cylinder D": lambda x: mpmath.pcfd(2, x),
    "Jacobi theta θ₃": lambda x: mpmath.jtheta(3, x, 0.5),
    "Chebyshev polynomial, second kind": lambda x: mpmath.chebyu(5, x),
    "Gegenbauer polynomial": lambda x: mpmath.gegenbauer(4, 1.5, x),
    "Jacobi polynomial": lambda x: mpmath.jacobi(4, 1, 0.5, x),
    "Associated Laguerre polynomial": lambda x: mpmath.laguerre(3, 1, x),
    "Associated Legendre function": lambda x: 7.5 * (7 * x * x - 1) * (1 - x * x),  # P(4, 2), in closed form
}


@pytest.mark.parametrize("name", BY_MPMATH)
def test_a_function_of_the_dlmf_has_mpmaths_values(name: str) -> None:
    entry = library.get(name)
    x = np.linspace(*entry["range"], 9)
    expected = [float(mpmath.re(BY_MPMATH[name](mpmath.mpf(float(one))))) for one in x]
    np.testing.assert_allclose(library.numeric(entry)(x, np.array(entry["values"])), expected, rtol=1e-9, atol=1e-11)


def test_every_function_of_the_dlmf_is_compared_with_something() -> None:
    # Mathieu's are not in mpmath: below, by their equation and their known values.
    assert {entry["name"] for entry in dlmf_library.ENTRIES} == {*BY_MPMATH, "Mathieu ce", "Mathieu se"}


def _at(name: str, x: float, **values: float) -> float:
    entry = library.get(name)
    return float(library.numeric(entry)(np.array([x]), np.array([values.get(one, value) for one, value in zip(
        entry["params"], entry["values"])]))[0])


def test_mathieus_functions_solve_their_equation() -> None:
    assert _at("Mathieu ce", 0.7, q=0.0) == pytest.approx(np.cos(0.7)) and _at("Mathieu se", 0.7, q=0.0) == pytest.approx(
        np.sin(0.7))
    # DLMF 28.1's normalisation: the mean square over a turn is 1/2.
    x = np.linspace(0, 2 * np.pi, 400, endpoint=False)
    for name, value in (("Mathieu ce", "mathieu_a"), ("Mathieu se", "mathieu_b")):
        y = library.numeric(library.get(name))(x, np.array([1.0, 1.0, 3.0, 0.0]))
        assert np.mean(y * y) == pytest.approx(0.5)
        wave = np.fft.fftfreq(x.size, 1 / x.size)
        curvature = np.fft.ifft(-wave ** 2 * np.fft.fft(y)).real
        from scipy import special

        np.testing.assert_allclose(curvature + (getattr(special, value)(1, 3.0) - 6.0 * np.cos(2 * x)) * y, 0, atol=1e-8)


def test_the_laws_of_physics_give_their_known_numbers() -> None:
    def peak(name: str, **values: float) -> float:
        entry = library.get(name)
        x = np.linspace(*entry["range"], 200_001)
        return float(x[np.nanargmax(library.numeric(entry)(x, np.array([values.get(one, value) for one, value in zip(
            entry["params"], entry["values"])])))])

    assert peak("Planck law (wavelength)") * 5772 == pytest.approx(2897.772, rel=1e-4)  # Wien's constant
    assert peak("Planck law (frequency)") == pytest.approx(0.1602, rel=1e-3)  # the microwave background's 160.2 GHz
    assert peak("Maxwell-Boltzmann speeds") == pytest.approx(422.0, rel=1e-4)
    wavelengths = np.linspace(0.05, 200, 400_001)
    light = library.numeric(library.get("Planck law (wavelength)"))(wavelengths, np.array([1.191042972e8, 5772.0]))
    assert np.pi * np.trapezoid(light, wavelengths) == pytest.approx(_at("Stefan-Boltzmann law", 5772.0, eps=1.0, T0=0.0),
                                                                     rel=1e-4)
    assert _at("Antoine vapour pressure", 100.0) == pytest.approx(760.0, rel=2e-3)
    assert _at("Clausius-Clapeyron vapour pressure", 373.15) == pytest.approx(1.01325)
    assert _at("Barometric formula", 11000.0) == pytest.approx(226.3, rel=1e-3)
    assert _at("Compton scattering", 180.0) == pytest.approx(184.3, rel=1e-3)
    assert _at("Klein-Nishina formula", 0.0) == pytest.approx(0.0794079)
    assert _at("Fresnel reflectance, s", 0.0) == pytest.approx(0.04) == _at("Fresnel reflectance, p", 0.0)
    assert _at("Fresnel reflectance, p", 56.3099) == pytest.approx(0.0, abs=1e-9)
    assert _at("Fresnel reflectance, s", 60.0, n=1 / 1.5) == pytest.approx(1.0)  # total reflection
    assert _at("Brillouin function", 0.8, J=0.5) == pytest.approx(np.tanh(0.8))
    assert _at("Brillouin function", 0.8, J=1e5) == pytest.approx(_at("Langevin function", 0.8), rel=1e-4)
    assert _at("Langevin function", 1e-9) == pytest.approx(1e-9 / 3) and _at("Langevin function", 0.0) == 0.0
    assert _at("Lennard-Jones potential", 2 ** (1 / 6)) == pytest.approx(-1.0)
    assert _at("Low-pass filter", 1.0) == pytest.approx(0.5 ** 0.5)
    assert _at("Driven oscillator, amplitude", 1.0) == pytest.approx(5.0)
    assert _at("Driven oscillator, phase", 1.0) == pytest.approx(np.pi / 2)
    assert _at("Diffraction grating", 0.0) == pytest.approx(1.0) == _at("Diffraction grating", float(np.arcsin(0.2)))
    assert _at("Sphere form factor", 4.493409 / 5) == pytest.approx(0.0, abs=1e-9)
    assert _at("Tunnel barrier", 2.0, V=0.0) == pytest.approx(1.0)
    # Under the barrier, and over it where half a wave fits: all pass.
    kappa = np.sqrt(26.24684 * 0.5)
    assert _at("Tunnel barrier", 0.5) == pytest.approx(1 / (1 + np.sinh(kappa * 0.5) ** 2))
    assert _at("Tunnel barrier", 1.0 + np.pi ** 2 / (26.24684 * 0.25)) == pytest.approx(1.0)
    assert min(_at("Paschen law", x) for x in np.linspace(0.7, 3.0, 400)) == pytest.approx(
        np.e * 365 / 15 * np.log(101.0), rel=1e-3)


def test_known_values() -> None:
    def at(name: str, *where: float, **values: float) -> float:
        entry = library.get(name)
        p = [values.get(one, value) for one, value in zip(entry["params"], entry["values"])]
        return float(library.numeric(entry)(*(np.array([one]) for one in where), np.array(p))[0])

    assert at("Rosenbrock", 1.0, 1.0) == 0 and at("Himmelblau", 3.0, 2.0) == 0
    assert at("Rastrigin", 0.0, 0.0) == 0 and at("Ackley", 0.0, 0.0) == pytest.approx(0, abs=1e-12)
    assert at("Airy disc", 0.0, 0.0) == pytest.approx(1) and at("Airy disc", 3.8317, 0.0) == pytest.approx(0, abs=1e-8)
    assert at("Drum mode", 1.0, 0.0) == pytest.approx(0, abs=1e-6)
    assert at("Elliptic integral K", 0.0) == pytest.approx(np.pi / 2)
    assert at("Fermi-Dirac integral", 0.7, j=0.0) == pytest.approx(np.log1p(np.exp(0.7)))
    assert at("Sawtooth wave", 0.25) == pytest.approx(0.5) and at("Triangle wave", 0.25) == pytest.approx(1)


def test_a_library_function_is_drawn_on_the_range_worth_seeing(qapp, repo) -> None:
    from PySide6.QtCore import Qt

    from app.data_operations.function_dialog import SeriesFunctionDialog

    dialog = SeriesFunctionDialog(repo=repo, figure_id=int(repo.create_figure_descriptor(name="F")), parent=None)
    try:
        for name, wanted in (("Rosenbrock", (-2.0, 2.0, -1.0, 3.0)), ("Legendre polynomial", (-1.0, 1.0))):
            (item, *_rest) = dialog._function_tree.findItems(
                name, Qt.MatchFlag.MatchExactly | Qt.MatchFlag.MatchRecursive, 0)
            dialog._function_tree.setCurrentItem(item)
            x, y = dialog._ranges()
            assert (x.start, x.stop, y.start, y.stop)[:len(wanted)] == wanted
            assert dialog.compute_results()
    finally:
        dialog.close()
