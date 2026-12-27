"""The materials science pack: fit models, XRD, tensile test, Tauc and the .xrdml reader."""
from __future__ import annotations

import inspect
import sqlite3
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from scipy.optimize import least_squares

from dev.packs.materials.functions import materials_models as models
from materials import impedance, indentation, tauc, tensile, thermal, transport, xrd

_T = np.linspace(20, 600, 80)
_F = np.logspace(0, 7, 90)
_CASES = {
    "vogel_fulcher_tammann": (np.linspace(300, 500, 40), [1e-3, 900.0, 220.0]),
    "williams_landel_ferry": (np.linspace(0, 100, 40), [9.0, 100.0]),
    "avrami": (np.linspace(0.5, 30, 40), [0.12, 2.3]),
    "hall_petch": (np.linspace(1, 100, 30), [70.0, 600.0]),
    "hollomon": (np.linspace(0.005, 0.3, 40), [520.0, 0.22]),
    "paris_law": (np.linspace(8, 60, 30), [-11.2, 3.1]),
    "debye_heat_capacity": (_T, [340.0, 1.0]),
    "einstein_heat_capacity": (_T, [240.0, 1.0]),
    "bloch_gruneisen": (_T, [0.2, 12.0, 320.0]),
    "cauchy_dispersion": (np.linspace(0.4, 1.0, 40), [1.45, 0.004, 0.0001]),
    "sellmeier": (np.linspace(0.3, 2.0, 60), [1.0, 0.01, 0.9, 90.0]),
    "urbach_tail": (np.linspace(2.0, 2.5, 30), [-18.0, 0.12]),
    "bet_isotherm": (np.linspace(0.02, 0.4, 25), [2.4, 80.0]),
    "cole_cole_real": (_F, [2.5, 6.0, -4.0, 0.75]),
    "cole_cole_imaginary": (_F, [6.0, -4.0, 0.75]),
    "havriliak_negami_real": (_F, [2.5, 6.0, -4.0, 0.8, 0.6]),
    "havriliak_negami_imaginary": (_F, [6.0, -4.0, 0.8, 0.6]),
}


def test_every_model_has_a_case() -> None:
    declared = {name for name, value in inspect.getmembers(models, inspect.isclass)
                if value.__module__ == models.__name__ and not name.startswith("_")}
    assert declared == set(_CASES)


@pytest.mark.parametrize("name", _CASES)
def test_a_model_recovers_its_parameters(name: str) -> None:
    model = getattr(models, name)
    x, true = _CASES[name]
    true = np.asarray(true)
    y = model.execute(x, true)
    assert np.all(np.isfinite(y)) and len(model.params) == len(model.p0) == len(true)
    noisy = y * (1 + 1e-4 * np.random.default_rng(0).standard_normal(y.size))
    start = model.initial_guess(x, noisy) or model.p0
    fit = least_squares(lambda p: (model.execute(x, p) - noisy) / np.abs(noisy).max(), start, x_scale="jac")
    np.testing.assert_allclose(model.execute(x, fit.x), y, rtol=5e-3, atol=2e-3 * np.abs(y).max())


def test_debye_reaches_dulong_petit_and_the_cubic_law() -> None:
    high, low = models.debye_heat_capacity.execute(np.array([3000.0, 5.0]), np.array([300.0, 1.0]))
    assert high == pytest.approx(3 * 8.314462618, rel=1e-3)
    assert low == pytest.approx(12 / 5 * np.pi ** 4 * 8.314462618 * (5 / 300) ** 3, rel=2e-2)


def test_silicon_reflections_give_its_cell() -> None:
    a, wavelength = 5.431, xrd.ANODES["Cu"][0]
    h, k, l = np.array([1, 2, 3, 4]), np.array([1, 2, 1, 0]), np.array([1, 0, 1, 0])
    two_theta = xrd.convert(a / np.sqrt(h ** 2 + k ** 2 + l ** 2), "d", wavelength)["2theta"]
    assert two_theta[0] == pytest.approx(28.44, abs=0.01)
    assert xrd.cell_parameters(two_theta, h, k, l, wavelength).a == pytest.approx(a)
    q = xrd.convert(two_theta, "2theta", wavelength)["q"]
    np.testing.assert_allclose(xrd.convert(q, "q", wavelength)["2theta"], two_theta)


def test_a_hexagonal_cell_needs_both_kinds_of_index() -> None:
    with pytest.raises(ValueError):
        xrd.cell_parameters(np.array([30.0, 62.0]), np.array([1, 2]), np.array([0, 0]), np.array([0, 0]), 1.54,
                            "hexagonal")


def test_williamson_hall_gives_back_size_and_strain() -> None:
    two_theta = np.array([30.0, 45.0, 60.0, 75.0, 90.0])
    theta = np.radians(two_theta / 2)
    beta = 0.9 * 1.540598 / (400.0 * np.cos(theta)) + 4 * 0.002 * np.tan(theta)
    width = np.sqrt(np.degrees(beta) ** 2 + 0.05 ** 2)
    found = xrd.williamson_hall(two_theta, width, 1.540598, instrument=0.05)
    assert found.size == pytest.approx(400.0) and found.strain == pytest.approx(0.002)


def test_stripping_leaves_the_kalpha1_peak() -> None:
    x = np.arange(60.0, 80.0, 0.01)
    k1, k2 = xrd.ANODES["Cu"]
    peak = lambda centre: np.exp(-((x - centre) / 0.08) ** 2)
    centre2 = 2 * np.degrees(np.arcsin(k2 / k1 * np.sin(np.radians(35.0))))
    measured = 100 * peak(70.0) + 50 * peak(centre2)
    np.testing.assert_allclose(xrd.strip_kalpha2(x, measured), 100 * peak(70.0), atol=1.5)


def _run(dialog_class, repo, table: str, frame, roles: dict[str, str], params: dict):
    """Press OK in *dialog_class* on *frame*; the figure it made."""
    repo.import_dataframe(frame, table_name=table, normalize_columns=False)
    dialog = dialog_class(repo=repo, table=table, parent=None)
    try:
        dialog.roles_widget.set_casting({role: [column] for role, column in roles.items()})
        dialog._parameter_form_spec.set_values(params)
        dialog.ok()
        from PySide6.QtWidgets import QApplication
        deadline = time.monotonic() + 20
        while (dialog.job_running or not dialog.created_figure_ids) and time.monotonic() < deadline:
            QApplication.processEvents()
            time.sleep(0.01)
        assert dialog.created_figure_ids, "no figure was made"
        return repo.load_figure_descriptor(dialog.created_figure_ids[0])
    finally:
        dialog.close()


def test_the_xrd_operation_draws_williamson_hall(qapp, repo) -> None:
    from dev.packs.materials.data_operations.xrd_dialog import XrdDialog

    frame = pd.DataFrame({"pos": [30.0, 45, 60, 75], "w": [0.30, 0.33, 0.37, 0.43]})
    figure = _run(XrdDialog, repo, "peaks", frame, {"position": "pos", "width": "w"}, {"task": "size"})
    assert figure.axes[0].title == "Williamson-Hall" and len(figure.axes[0].series) == 2


def _tensile_curve():
    """E = 70 GPa, then hardening from 280 MPa, broken at 0.12."""
    plastic = np.concatenate((np.zeros(1), np.logspace(-6, np.log10(0.115), 400)))
    stress = 250 + 400 * plastic ** 0.25
    strain = stress / 70000 + plastic
    elastic = np.linspace(0, strain[0], 60)[:-1]
    return np.concatenate((elastic, strain)), np.concatenate((70000 * elastic, stress))


def test_the_tensile_values() -> None:
    strain, stress = _tensile_curve()
    found = tensile.analyse(strain, stress)
    assert found.modulus == pytest.approx(70000, rel=1e-6)
    assert found.proof_stress == pytest.approx(250 + 400 * 0.002 ** 0.25, rel=2e-3)
    assert found.strength == pytest.approx(stress.max()) and found.elongation == pytest.approx(0.115, rel=1e-3)
    assert found.toughness == pytest.approx(np.trapezoid(stress, strain))
    in_force = tensile.analyse(*tensile.engineering(stress * 80.0, strain * 50.0, 80.0, 50.0))
    assert in_force.modulus == pytest.approx(found.modulus)


def test_the_tensile_operation_draws_the_curve(qapp, repo) -> None:
    from dev.packs.materials.data_operations.tensile_test_dialog import TensileTestDialog

    strain, stress = _tensile_curve()
    figure = _run(TensileTestDialog, repo, "pull", pd.DataFrame({"e": strain, "s": stress}), {"x": "e", "y": "s"}, {})
    assert len(figure.axes[0].series) == 3


def _edge(gap: float = 3.2):
    wavelength = np.linspace(300, 500, 401)
    energy = tauc.HC_EV_NM / wavelength
    alpha = np.sqrt(np.clip(energy - gap, 0, None)) / energy * 3
    return wavelength, alpha / np.log(10)


def test_tauc_gives_back_the_gap() -> None:
    found = tauc.analyse(*_edge())
    assert found.gap == pytest.approx(3.2, abs=0.01) and found.r_squared > 0.999


def test_the_tauc_operation_draws_the_plot(qapp, repo) -> None:
    from dev.packs.materials.data_operations.tauc_dialog import TaucDialog

    wavelength, absorbance = _edge()
    figure = _run(TaucDialog, repo, "uv", pd.DataFrame({"nm": wavelength, "a": absorbance}), {"x": "nm", "y": "a"}, {})
    assert len(figure.axes[0].series) == 2


def test_the_diffraction_readers(tmp_path) -> None:
    from dev.packs.materials.importers.diffraction import XrdmlImporter, XyPatternImporter

    (tmp_path / "a.xye").write_text("# header\n10.0 5 1\n10.1 7 1\n")
    assert XyPatternImporter().read(str(tmp_path / "a.xye")).frame["intensity"].tolist() == [5, 7]
    (tmp_path / "a.xrdml").write_text(
        '<xrdMeasurements xmlns="http://www.xrdml.com/XRDMeasurement/1.5"><scan><dataPoints>'
        '<positions axis="2Theta" unit="deg"><startPosition>10</startPosition><endPosition>12</endPosition>'
        '</positions><intensities unit="counts">1 2 3</intensities></dataPoints></scan></xrdMeasurements>')
    assert XrdmlImporter().read(str(tmp_path / "a.xrdml")).frame["two_theta"].tolist() == [10, 11, 12]
    (tmp_path / "b.xrdml").write_text('<!DOCTYPE a [<!ENTITY x "y">]><a>&x;</a>')
    with pytest.raises(ValueError):
        XrdmlImporter().read(str(tmp_path / "b.xrdml"))


@pytest.mark.parametrize("project", ["XRD peaks of silicon", "Tensile test", "Tauc plot", "Impedance spectrum", "Nanoindentation",
                                     "Hall measurement", "Kissinger DSC peaks", "BET isotherm",
                                     "Copper heat capacity (NIST-JANAF)", "Fused silica dispersion (Malitson)"])
def test_a_demo_opens(project: str) -> None:
    path = Path(__file__).resolve().parents[1] / "packs" / "materials" / "demo" / f"Materials - {project}.dhub"
    with sqlite3.connect(f"file:{path}?mode=ro&immutable=1", uri=True) as connection:
        assert connection.execute("SELECT count(*) FROM sqlite_master WHERE type='table'").fetchone()[0] > 1


@pytest.mark.parametrize("circuit, true", [
    ("R-(R||C)", [10, 200, 1e-6]), ("R-(R||CPE)", [10, 200, 3e-6, 0.85]),
    ("R-(R||CPE)-(R||CPE)", [5, 100, 1e-8, 0.95, 400, 1e-5, 0.8]),
    ("Randles (R-(CPE||(R-W)))", [20, 150, 2e-5, 0.9, 40])])
def test_an_equivalent_circuit_is_recovered(circuit, true) -> None:
    frequency = np.logspace(-2, 6, 70)
    z = impedance.impedance(circuit, frequency, np.asarray(true, dtype=float))
    found = impedance.fit(circuit, frequency, z)
    assert found.deviation < 1e-4
    np.testing.assert_allclose(found.values, true, rtol=2e-2)


def _indent():
    load_depth = np.linspace(0, 500, 100)
    unload = np.linspace(500, 380, 80)
    return (np.concatenate((load_depth, unload)),
            np.concatenate((10 * (load_depth / 500) ** 2, 10 * ((unload - 350) / 150) ** 1.4)))


def test_oliver_and_pharr() -> None:
    found = indentation.analyse(*_indent())
    assert found.stiffness == pytest.approx(1.4 * 10 / 150, rel=1e-4)
    contact = 500 - 0.75 * 10 / found.stiffness
    assert found.hardness == pytest.approx(10 / (24.5 * contact ** 2) * 1e6, rel=1e-4)
    assert 0 < found.modulus and found.reduced_modulus < 1141


def test_van_der_pauw_and_hall() -> None:
    assert transport.sheet_resistance(100, 100) == pytest.approx(np.pi * 100 / np.log(2))
    n, d, current, b = 1e22, 1e-7, 1e-3, np.linspace(-1, 1, 9)  # electrons per m³
    voltage = -current * b / (n * 1.602176634e-19 * d) + 2e-4
    found = transport.hall(b, voltage, current, d, sheet=500)
    assert found.carrier == "electrons" and found.carrier_density == pytest.approx(1e16)
    assert found.mobility == pytest.approx(1 / (n * 1.602176634e-19 * 500 * d) * 1e4)


def test_kissinger_and_bet() -> None:
    peak = np.array([600.0, 610, 620, 632])
    rate = 60 * 1e12 * 8.314462618 / 180e3 * np.exp(-180e3 / (8.314462618 * peak)) * peak ** 2
    found = thermal.kissinger(rate, peak)
    assert found.energy == pytest.approx(180) and found.prefactor == pytest.approx(1e12, rel=1e-6)
    x = np.linspace(0.05, 0.3, 12)
    area = thermal.bet(x, 30 * 100 * x / ((1 - x) * (1 - x + 100 * x)))
    assert area.monolayer == pytest.approx(30) and area.c == pytest.approx(100)
    assert area.area == pytest.approx(30 * 4.353, rel=1e-3)


def test_every_later_operation_draws_its_figure(qapp, repo) -> None:
    from dev.packs.materials.data_operations.bet_surface_dialog import BetSurfaceDialog
    from dev.packs.materials.data_operations.hall_dialog import HallDialog
    from dev.packs.materials.data_operations.impedance_dialog import ImpedanceDialog
    from dev.packs.materials.data_operations.kissinger_dialog import KissingerDialog
    from dev.packs.materials.data_operations.nanoindentation_dialog import NanoindentationDialog

    frequency = np.logspace(-1, 5, 40)
    z = impedance.impedance("R-(R||CPE)", frequency, np.array([10, 200, 3e-6, 0.85]))
    x = np.linspace(0.05, 0.3, 12)
    depth, load = _indent()
    cases = (
        (ImpedanceDialog, {"f": frequency, "a": z.real, "b": z.imag}, ("frequency", "real", "imaginary"), {}),
        (NanoindentationDialog, {"h": depth, "p": load}, ("depth", "load"), {}),
        (HallDialog, {"b": [-1.0, 0, 1], "v": [1e-3, 0, -1e-3]}, ("field", "voltage"), {"r_a": 100, "r_b": 120}),
        (KissingerDialog, {"r": [5.0, 10, 20], "t": [300.0, 310, 321]}, ("rate", "peak"), {}),
        (BetSurfaceDialog, {"x": x, "v": 30 * 100 * x / ((1 - x) * (1 - x + 100 * x))}, ("pressure", "volume"), {}),
    )
    for number, (dialog, columns, roles, params) in enumerate(cases):
        frame = pd.DataFrame(columns)
        figure = _run(dialog, repo, f"later{number}", frame, dict(zip(roles, frame.columns)), params)
        assert figure.axes[0].series, dialog.Name
