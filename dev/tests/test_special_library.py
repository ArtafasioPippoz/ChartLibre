"""The special functions, polynomials, waveforms and surfaces of the library: their values, slopes and drawing."""
from __future__ import annotations

import mpmath
import numpy as np
import pytest

from app.analysis import surface_study, symbolic_calculus as symbolic
from app.functions import library, special_library, special_numerics

NAMED = {"ids": lambda entry: entry["class_name"]}


def test_names_are_unique_and_every_parameter_has_a_value() -> None:
    entries = library.entries()
    for key in ("name", "class_name"):
        assert len({entry[key] for entry in entries}) == len(entries)
    for entry in special_library.ENTRIES:
        assert library.get(entry["name"]) is entry and len(entry["range"]) == 2 * entry["ndim"]


@pytest.mark.parametrize("entry", special_library.CURVES, **NAMED)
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
