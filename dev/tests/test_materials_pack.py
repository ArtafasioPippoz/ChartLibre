"""The materials science pack: fit models, XRD, tensile test, Tauc and the .xrdml reader."""
from __future__ import annotations

import inspect
import json
import shutil
import sqlite3
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from scipy.optimize import least_squares

import app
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


def test_fit_curve_offers_the_packs_models(qapp, repo, tmp_path, monkeypatch) -> None:
    """An installed pack's classes are models of Fit Curve, drawn as a table; the samples of app/functions are not."""
    from app.data_operations.fit_dialog import SeriesFitDialog, dialog as fit_dialog
    from app.scanners.functions_scanner import FunctionScanner
    from app.utils.packs import MARKER
    from app.widgets.function_picker import fit_catalog

    installed = tmp_path / "functions" / "materials"
    installed.mkdir(parents=True)
    (installed / MARKER).write_text('{"id": "materials"}')
    shutil.copy(models.__file__, installed)
    shutil.copy(Path(app.__file__).parent / "functions" / "user_functions.py", installed.parent)
    monkeypatch.setattr(fit_dialog, "FunctionScanner",
                        lambda: FunctionScanner(root=installed.parent, extra_roots=()))
    scanner = fit_dialog.FunctionScanner()
    assert {"Materials science", "User functions"} <= set(scanner.catalog())
    catalog = fit_catalog(repo, scanner)
    assert len(catalog["Materials science"]) == len(_CASES) and "User functions" not in catalog
    assert "Materials science" not in fit_catalog(repo, scanner, packs=False)

    y = models.debye_heat_capacity.execute(_T, np.array([343.0, 1.0]))
    repo.import_dataframe(pd.DataFrame({"T": _T, "Cp": y}), table_name="copper", normalize_columns=False)
    figure = int(repo.create_figure_descriptor(name="Cp"))
    axis = int(repo.create_axis_descriptor(figure_id=figure, axis_index=0, chart_type="Scatter Plot", title="Cp",
                                           x_label="T", y_label="Cp", options={}))
    repo.create_series_descriptor(axis_id=axis, series_index=0, name="copper", roles={"x": "x", "y": "y"}, style={},
                                  sql_query='SELECT "T" AS x, "Cp" AS y FROM "copper"')
    dialog = SeriesFitDialog(repo=repo, figure_id=figure, parent=None)
    try:
        dialog.series_selector.reload(select_all_series=True)
        assert dialog.select_model("Debye heat capacity")
        dialog.evaluate(dialog._after_fit, background=False, optimise=True)
        (result,) = dialog.compute_results()
        np.testing.assert_allclose(result.params, [343.0, 1.0], rtol=1e-4)
        assert result.stored is None and result.source_sql == ""
        assert dialog.preview()
        curve = repo.load_figure_descriptor(figure).axes[0].series[-1]
        drawn = repo.query_df(curve.sql_query)
        np.testing.assert_allclose(drawn["y"], models.debye_heat_capacity.execute(drawn["x"].to_numpy(), result.params))
        dialog.ok()
    finally:
        dialog.close()

    other = int(repo.create_figure_descriptor(name="Other"))
    axis = int(repo.create_axis_descriptor(figure_id=other, axis_index=0, chart_type="Scatter Plot", title="Cp",
                                           x_label="T", y_label="Cp", options={}))
    repo.create_series_descriptor(axis_id=axis, series_index=0, name="copper", roles={"x": "x", "y": "y"}, style={},
                                  sql_query='SELECT "T" AS x, "Cp" AS y FROM "copper"')
    dialog = SeriesFitDialog(repo=repo, figure_id=other, parent=None)
    try:
        dialog.series_selector.reload(select_all_series=True)
        assert dialog.select_model("Einstein heat capacity")
        dialog.evaluate(dialog._after_fit, background=False, optimise=True)
        dialog.ok()
    finally:
        dialog.close()
    debye, einstein = (repo.load_figure_descriptor(one).axes[0].series[-1] for one in (figure, other))
    assert debye.sql_query != einstein.sql_query  # the second fit did not write over the first one's curve
    pd.testing.assert_frame_equal(repo.query_df(debye.sql_query)[["x", "y"]], drawn[["x", "y"]])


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


def _tensile_result(frame: pd.DataFrame, **params):
    from dev.packs.materials.data_operations.tensile_test_dialog import TensileTestDialog

    casting = SimpleNamespace(columns=lambda role: [frame.columns[0] if role == "x" else frame.columns[1]])
    given = {"input": "stress", "unit": "auto", "offset": 0.2, **params}
    return TensileTestDialog.compute(None, frame, casting, given, "")


@pytest.mark.parametrize("name, scale, cell, params, percent", [
    ("strain", 1.0, None, {}, False),
    ("strain", 100.0, None, {}, True),
    ("strain", 100.0, None, {"unit": "percent"}, True),
    ("strain", 100.0, "{} %", {}, True),
    ("strain", 100.0, "{}%", {"unit": "percent"}, True),
    ("Strain (%)", 100.0, None, {"elastic": "0.05, 0.3"}, True),
    ("strain", 100.0, None, {"elastic": "0.05%, 0.3%"}, True),
    ("strain", 1.0, None, {"elastic": "0.0005, 0.003"}, False),
])
def test_the_tensile_values_in_either_unit(qapp, name, scale, cell, params, percent) -> None:
    strain, stress = _tensile_curve()
    values = list(scale * strain)
    if cell:
        values = [cell.format(repr(float(v)).replace(".", ",")) for v in values]
    result = _tensile_result(pd.DataFrame({name: values, "stress": stress}), **params)
    found, expected = result.test, tensile.analyse(strain, stress)
    assert result.percent is percent
    assert found.modulus == pytest.approx(70000, rel=1e-6)
    assert found.proof_stress == pytest.approx(expected.proof_stress)
    assert found.strength == pytest.approx(stress.max())
    assert found.elongation == pytest.approx(0.115, rel=1e-3)
    assert found.toughness == pytest.approx(expected.toughness)
    np.testing.assert_allclose(found.true_strain, expected.true_strain, atol=1e-12)
    np.testing.assert_allclose(found.true_stress, expected.true_stress)


def test_a_percent_record_is_drawn_in_percent(qapp, repo) -> None:
    from dev.packs.materials.data_operations.tensile_test_dialog import TensileTestDialog

    strain, stress = _tensile_curve()
    figure = _run(TensileTestDialog, repo, "pct", pd.DataFrame({"e": 100 * strain, "s": stress}),
                  {"x": "e", "y": "s"}, {"offset": 0.5})
    assert figure.axes[0].x_label.endswith("(%)")
    assert repo.table_frame("_pct_curve")["strain"].max() == pytest.approx(100 * strain.max())
    line = repo.table_frame("_pct_offset")
    assert line["stress"].iloc[0] == 0 and line["strain"].iloc[0] == pytest.approx(0.5, abs=1e-6)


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


def test_the_demo_holds_every_analysis_with_its_report() -> None:
    from dev.demo.demo_materials import ANALYSES, DEMO, FITS

    folder = Path(__file__).resolve().parents[1] / "packs" / "materials" / "demo"
    assert [path.name for path in folder.glob("*.dhub")] == [DEMO.path_name]
    connection = sqlite3.connect(f"file:{folder / DEMO.path_name}?mode=ro&immutable=1", uri=True)
    figures = connection.execute("SELECT name, options_json FROM __figure_descriptors__ ORDER BY id").fetchall()
    connection.close()
    assert [name for name, _options in figures] == [entry[0] for entry in (*ANALYSES, *FITS)]
    assert all("<table" in json.loads(options)["view"]["notes_html"] for _name, options in figures)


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


def test_the_modulus_of_a_metal_that_yields_early() -> None:
    stress = np.linspace(0, 220, 600)
    strain = stress / 120000 + (np.maximum(stress - 60, 0) / 400) ** 2
    assert tensile.analyse(strain, stress).modulus == pytest.approx(120000, rel=0.02)


@pytest.mark.parametrize("step", [0.002, 0.05, 0.5])
def test_stripping_a_flat_background(step: float) -> None:
    two_theta = np.arange(20.0, 60.0, step)
    stripped = xrd.strip_kalpha2(two_theta, np.full(two_theta.size, 150.0), ratio=0.5)
    np.testing.assert_allclose(stripped, 100.0)


@pytest.mark.parametrize("line", ["10,5 100,0", "10,5;100", "10.5, 100", "10.5,100", "10.5 100"])
def test_an_xy_file_with_either_decimal_mark(tmp_path: Path, line: str) -> None:
    from dev.packs.materials.importers.diffraction import XyPatternImporter

    (tmp_path / "a.xy").write_text(line + "\n")
    frame = XyPatternImporter().read(str(tmp_path / "a.xy")).frame
    assert frame.to_numpy().tolist() == [[10.5, 100.0]]


def _published(table: str) -> pd.DataFrame:
    """A table of measurements from the literature, out of the pack's demo project."""
    folder = Path(__file__).resolve().parents[1] / "packs" / "materials" / "demo"
    connection = sqlite3.connect(f"file:{folder / 'Materials - Analyses.dhub'}?mode=ro&immutable=1", uri=True)
    frame = pd.read_sql(f'SELECT * FROM "{table}"', connection)
    connection.close()
    return frame


def test_ceria_of_the_round_robin() -> None:
    data = _published("xrd_peaks")
    columns = [data[name].to_numpy(float) for name in ("two_theta", "fwhm", "fwhm_standard")]
    found = xrd.williamson_hall(columns[0], columns[1], 1.5406, instrument=columns[2])
    assert 22 < found.size / 10 < 28   # nm; published 22.4 to 24.1
    assert abs(found.strain) < 3e-4
    uncorrected = xrd.williamson_hall(columns[0], columns[1], 1.5406)
    assert found.size > uncorrected.size


def test_s355_steel_against_its_certificate() -> None:
    data = _published("tensile_test")
    found = tensile.analyse(data["strain_percent"].to_numpy() / 100, data["stress"].to_numpy())
    assert found.modulus / 1000 == pytest.approx(199, rel=0.02)
    assert found.upper_yield == pytest.approx(379, abs=1)
    assert found.strength == pytest.approx(504, abs=1)
    assert found.lower_yield < found.upper_yield


def test_a_smooth_curve_has_no_yield_point() -> None:
    strain = np.linspace(0, 0.2, 2000)
    stress = np.minimum(70000 * strain, 300 * (1 + strain) ** 0.5)
    assert np.isnan(tensile.analyse(strain, stress).upper_yield)


def test_published_gap_energy_area_and_silica() -> None:
    data = _published("tauc_uv_vis")
    gap = tauc.analyse(data["wavelength"].to_numpy(), data["reflectance"].to_numpy(), kind=tauc.REFLECTANCE,
                       transition="indirect")
    assert gap.gap == pytest.approx(3.2, abs=0.1)
    data = _published("kissinger_dsc")
    assert thermal.kissinger(data["rate"], data["peak_K"]).energy == pytest.approx(95.01, abs=0.1)
    data = _published("bet_isotherm")
    found = thermal.bet(data["pressure"].to_numpy(), data["volume"].to_numpy(), low=0.05, high=0.20)
    assert found.area == pytest.approx(26.116, rel=0.02) and 0.2 < found.rising_to < 0.3
    data = _published("nanoindentation")
    found = indentation.analyse(data["depth"].to_numpy(), data["load"].to_numpy(), poisson=0.18)
    assert found.hardness == pytest.approx(9.63, rel=0.07) and found.modulus == pytest.approx(71.9, rel=0.05)


def test_a_spectrum_with_inductive_points(qapp, repo) -> None:
    data = _published("impedance_spectrum")
    z = data["z_real"].to_numpy() + 1j * data["z_imag"].to_numpy()
    kept = z.imag <= 0
    assert 0 < np.count_nonzero(~kept) < 15
    poor = impedance.fit("R-(R||CPE)", data["frequency"].to_numpy()[kept], z[kept])
    assert poor.at_limit == ("n1",)
    good = impedance.fit("R-(R||CPE)-(R||CPE)", data["frequency"].to_numpy()[kept], z[kept])
    assert good.deviation < 0.02 and not good.at_limit


def test_the_sheet_density_needs_no_thickness() -> None:
    field = np.linspace(-0.3, 0.3, 11)
    found = transport.hall(field, -1e-3 * field, 1e-6, 0.0, sheet=100.0)
    assert found.sheet_density == pytest.approx(1 / (1000 * 1.602176634e-19) / 1e4)
    assert np.isnan(found.carrier_density) and found.mobility == pytest.approx(1000 / 100 * 1e4)


def test_a_fixed_parameter_has_no_error_when_only_evaluated() -> None:
    from app.analysis.fit import fit_curve

    x = np.linspace(0, 10, 30)
    y = 2 * x + 1 + 0.1 * np.sin(7 * x)
    fixed = np.array([False, True])
    ends = (np.full(2, -np.inf), np.full(2, np.inf))
    line = lambda x, p: p[0] * x + p[1]  # noqa: E731
    fitted = fit_curve(line, x, y, np.array([1.0, 1.0]), *ends, fixed=fixed, optimise=True)
    shown = fit_curve(line, x, y, fitted.params, *ends, fixed=fixed, optimise=False)
    assert not np.isfinite(shown.std[1]) and shown.dof == fitted.dof == 29
    assert shown.std[0] == pytest.approx(fitted.std[0], rel=1e-4)
