"""Poles, residues and the other singularities; the operators and the critical points of f(x, y)."""
from __future__ import annotations

import math

import numpy as np
import pytest

from app.analysis import complex_study, surface_study


def _study(code: str, start: float = -5.0, stop: float = 5.0):
    return complex_study.study(code, [], {}, start, stop)


@pytest.mark.parametrize(("code", "poles"), [
    ("1/(x**2 + 1)", [(-1j, 1, 0.5j), (1j, 1, -0.5j)]),
    ("1/(x - 1)**3", [(1, 3, 0)]),
    ("x/((x - 1)**2*(x + 2))", [(-2, 1, -2 / 9), (1, 2, 2 / 9)]),
    ("exp(x)/x**2", [(0, 2, 1)]),
    ("tan(x)", [(-1.5 * math.pi, 1, -1), (-0.5 * math.pi, 1, -1), (0.5 * math.pi, 1, -1), (1.5 * math.pi, 1, -1)]),
    ("1/(exp(x) - 1)", [(0, 1, 1)]),
    ("1/(x*sin(x))", [(-math.pi, 1, 1 / math.pi), (0, 2, 0), (math.pi, 1, -1 / math.pi)]),
])
def test_poles_orders_and_residues(code: str, poles: list) -> None:
    found = _study(code)
    assert all(point.kind == "pole" for point in found.singularities) and found.complete
    assert [point.order for point in found.singularities] == [order for _at, order, _residue in poles]
    for point, (at, _order, residue) in zip(found.singularities, poles):
        assert point.at == pytest.approx(at, abs=1e-7) and point.residue == pytest.approx(residue, abs=1e-7)


def test_the_other_singularities() -> None:
    assert [(p.kind, p.at) for p in _study("sin(x)/x").singularities] == [("removable", 0)]
    assert [(p.kind, p.at) for p in _study("(x**2 - 1)/(x - 1)").singularities] == [("removable", 1)]
    (essential,) = _study("exp(1/x)").singularities
    assert essential.kind == "essential" and essential.residue == pytest.approx(1.0)
    assert [(p.kind, p.at) for p in _study("log(x - 1)").singularities] == [("branch point", 1)]
    assert {round(p.at.imag, 6) for p in _study("atan(x)").singularities} == {-1.0, 1.0}
    assert _study("Max(0, x)").refused == "not analytic: Max"


def test_no_zeros_are_found_around_an_essential_singularity() -> None:
    found = complex_study.study("exp(1/x)", [], {}, -1.0, 1.0)
    assert [p.kind for p in found.singularities] == ["essential"] and found.zeros == ()


def test_complex_zeros() -> None:
    assert dict(_study("x**2 + 4").zeros) == {-2j: 1, 2j: 1}
    assert _study("(x - 1)**2*(x + 3)").zeros == ((-3, 1), (1, 2))
    zeros = _study("sin(x)**2")
    assert [times for _at, times in zeros.zeros] == [2, 2, 2] and zeros.complete


def test_the_operators() -> None:
    def formula(operator: str, code: str = "x**2*y + y**3", other: str = "") -> str:
        return surface_study.formula(operator, code, [], other=other)

    assert formula("dxy") == "2*x" and formula("laplacian") == "8*y"
    assert formula("curl", "-y", "x") == "2" and formula("divergence", "-y", "x") == "0"
    assert formula("laplacian", "exp(x)*sin(y)") == "0"
    with pytest.raises(ValueError, match="other component"):
        formula("curl")
    x, y = np.meshgrid(np.linspace(-1, 1, 41), np.linspace(-2, 2, 61))
    np.testing.assert_allclose(surface_study.on_grid("laplacian", x, y, x**2 + 3 * y**2), 8.0, atol=1e-8)
    np.testing.assert_allclose(surface_study.on_grid("curl", x, y, -y, x), 2.0, atol=1e-9)


def test_the_critical_points() -> None:
    def points(code: str, half: float = 3.0):
        found, complete = surface_study.critical_points(code, [], {}, (-half, half), (-half, half))
        return {(p.kind, round(p.x, 5) + 0.0, round(p.y, 5) + 0.0) for p in found}, complete

    assert points("x**3 - 3*x + y**2") == ({("saddle", -1.0, 0.0), ("minimum", 1.0, 0.0)}, True)
    assert points("exp(-(x - 1)**2 - y**2)") == ({("maximum", 1.0, 0.0)}, True)
    assert points("x + y") == (set(), True)
    assert len(points("sin(x)*sin(y)")[0]) == 5
    assert points("x**2")[1] is False  # a valley floor


def test_a_complex_field_is_read_back() -> None:
    from app.functions import complex_field

    for part in ("modulus", "log_modulus", "argument", "real", "imaginary"):
        code = complex_field.wrap("exp(a*x)/(x**2 + 1)", part)
        assert complex_field.unwrap(code) == ("exp(a*x)/(x**2 + 1)", part)
    assert complex_field.unwrap("Abs(x*y)") is None and complex_field.unwrap("Abs(x + I*y)") is None


def test_the_editors_complex_field(qapp) -> None:
    from app.widgets.function_editor import FunctionEditor

    editor = FunctionEditor()
    editor.load({"function_name": "F", "source_type": "expression", "symbols": "a", "code_string": "a/(x**2 + 1)"})
    assert editor.ndim() == 1 and not editor.is_complex()
    editor.complex_box.setChecked(True)
    assert editor.ndim() == 2 and editor.y_range().start == -5.0 and editor.problem() == ""
    data = editor.function_data()
    assert data["code_string"] == "Abs(a/((x + I*y)**2 + 1))"
    again = FunctionEditor()
    again.load(data)
    assert again.is_complex() and again.text.toPlainText() == "a/(x**2 + 1)" and again.function_data() == data
    again.text.setPlainText("Max(0, x)")
    assert "Max" in again.problem()
    again.text.setPlainText("x*y")  # already a function of x and y
    assert not again.is_complex() and again.code() == "x*y"


def _surface_dialog(repo, code: str, model: str, **values):
    from app.data.repo.function_sql import GridRange, function_sql
    from app.data_operations import sympy_store
    from app.data_operations.calculus_dialog import SeriesCalculusDialog

    sympy_store.save(repo, {"function_name": "Hill", "source_type": "expression", "symbols": "a", "code_string": code})
    figure_id = int(repo.create_figure_descriptor(name="F"))
    axis_id = int(repo.create_axis_descriptor(figure_id=figure_id, axis_index=0, chart_type="Surface", title="Hill",
                                              x_label="x", y_label="y", options={}))
    repo.create_series_descriptor(axis_id=axis_id, series_index=0, name="Hill", style={},
                                  roles={"x": "x", "y": "y", "z": "z"},
                                  sql_query=function_sql("Hill", {"a": 1.0}, GridRange(-2.0, 2.0, 21),
                                                         GridRange(-2.0, 2.0, 21)))
    dialog = SeriesCalculusDialog(repo=repo, figure_id=figure_id, parent=None)
    dialog.source_chart_radio.setChecked(True)
    dialog.series_selector.select_all_series()
    dialog.model_combo.setCurrentText(model)
    dialog._parameter_form_spec.set_values(values)
    return dialog


def test_the_analytic_results_of_a_surface(qapp, repo) -> None:
    from app.data_operations.calculus_dialog import DERIV_ANALYTIC, INTEGRAL_ANALYTIC

    code = "a*x**2 - y**2*x"
    for model, values, expected in (
        (DERIV_ANALYTIC, {"operator": "laplacian"}, lambda x, y: 2 - 2 * x),
        (DERIV_ANALYTIC, {"operator": "gradient"}, lambda x, y: np.hypot(2 * x - y**2, 2 * x * y)),
        (DERIV_ANALYTIC, {"operator": "divergence", "field_v": "x*y"}, lambda x, y: 3 * x - y**2),
        (INTEGRAL_ANALYTIC, {"integral_over": "y"}, lambda x, y: x**2 * y - y**3 * x / 3),
        (INTEGRAL_ANALYTIC, {"integral_over": "xy"}, lambda x, y: x**3 * y / 3 - x**2 * y**3 / 6),
    ):
        dialog = _surface_dialog(repo, code, model, **values)
        try:
            (result,) = dialog.compute_results()
            np.testing.assert_allclose(result.z, expected(result.x, result.y), atol=1e-9)
            assert dialog.apply()
        finally:
            dialog.close()


def test_the_study_of_a_surface_has_an_axis_for_each_operator(qapp, repo) -> None:
    from app.data_operations.calculus_dialog import DERIV_ANALYTIC

    dialog = _surface_dialog(repo, "a*x**2 - y**2*x", DERIV_ANALYTIC, full_study=True, axis_curl=True, field_v="x*y",
                             axis_hessian=True)
    try:
        (result,) = dialog.compute_results()
        assert [panel.y_label for panel in result.panels] == ["y"] * 6
        assert [panel.title for panel in result.panels][1:] == [
            "Hill: ∂f/∂x", "Hill: ∂f/∂y", "Hill: ∇²f", "Hill: det H", "Hill: ∇×(f, v)"]
        assert len(result.panels[0].options["annotations"]) == 1
        report = dialog.format_results([result])
        assert "Critical points" in report and "Undecided" in report
        assert dialog.apply()
        assert len(repo.load_figure_descriptor(dialog._figure_id).axes) == 7
    finally:
        dialog.close()


def test_the_curl_with_a_typed_component(qapp, repo) -> None:
    from app.data_operations.calculus_dialog import SURFACE_OPERATOR

    dialog = _surface_dialog(repo, "-a*y", SURFACE_OPERATOR)
    try:
        values = {"operator": "curl", "field_v": "a*x", "symbolic": True}
        dialog.read_series(next(iter(dialog.selected_series())), "Hill")
        grid = np.meshgrid(np.linspace(-1, 1, 11), np.linspace(-1, 1, 11))
        data = (grid[0], grid[1], -grid[1], False)
        for exact in (True, False):
            result = dialog.compute_series("Hill", data, (SURFACE_OPERATOR, {**values, "symbolic": exact}))
            np.testing.assert_allclose(result.z, 2.0, atol=1e-9)
        with pytest.raises(ValueError, match="second component"):
            dialog.compute_series("Hill", data, (SURFACE_OPERATOR, {**values, "field_v": ""}))
    finally:
        dialog.close()


def test_a_complex_field_has_a_complex_derivative_and_antiderivative(qapp, repo) -> None:
    from app.data_operations.calculus_dialog import DERIV_ANALYTIC, INTEGRAL_ANALYTIC

    for model, expected in ((DERIV_ANALYTIC, "re(2*a*(x + I*y))"), (INTEGRAL_ANALYTIC, "re(a*(x + I*y)**3/3)")):
        dialog = _surface_dialog(repo, "re(a*(x + I*y)**2)", model)
        try:
            (result,) = dialog.compute_results()
            assert result.function["code_string"] == expected
            assert "z" in result.metadata["written"]
        finally:
            dialog.close()
    dialog = _surface_dialog(repo, "Abs(a/((x + I*y)**2 + 1))", DERIV_ANALYTIC, full_study=True)
    try:
        (result,) = dialog.compute_results()
        assert [panel.title for panel in result.panels] == ["Hill", "Hill: f′(z)", "Hill: f′′(z)", "Hill: ∫f(z) dz"]
        assert ["Pole" in note["text"] for note in result.panels[0].options["annotations"]] == [True, True]
        report = dialog.format_results([result])
        assert "Pole" in report and "-0.5i" in report and "a/(z^2 + 1)" in report
        assert dialog.apply()
    finally:
        dialog.close()

def test_the_special_functions() -> None:
    poles = [p for p in complex_study.study("gamma(x)", [], {}, -3.5, 2.5).singularities]
    assert [round(p.at.real, 6) + 0.0 for p in poles] == [-3.0, -2.0, -1.0, 0.0]
    assert [p.residue.real for p in poles] == pytest.approx([-1 / 6, 1 / 2, -1, 1], abs=1e-6)
    zeta = complex_study.study("zeta(x)", [], {}, -5.0, 5.0, imaginary=(-16.0, 16.0))
    (pole,) = zeta.singularities
    assert (pole.kind, pole.order) == ("pole", 1) and pole.at == pytest.approx(1) and pole.residue == pytest.approx(1)
    found = sorted(round(at.imag, 3) + 0.0 for at, _times in zeta.zeros if abs(at.real - 0.5) < 1e-6)
    assert found == [-14.135, 14.135]


def test_the_librarys_complex_functions_draw() -> None:
    from app.functions import complex_field, complex_library, library

    for entry in complex_library.ENTRIES:
        assert library.get(entry["name"]) is entry and complex_field.unwrap(entry["code"]) is not None
        left, right, low, high = entry["plane"]
        x, y = np.meshgrid(np.linspace(left, right, 40), np.linspace(low, high, 40))
        with np.errstate(all="ignore"):
            values = library.numeric(entry)(x.ravel(), y.ravel(), np.array(entry["values"]))
        assert np.isfinite(values).mean() > 0.97, entry["name"]
        assert np.nanstd(values[np.isfinite(values)]) > 0, entry["name"]


def test_a_complex_function_is_made_saved_and_read_back(qapp, repo, tmp_path) -> None:
    from app.data_operations import sympy_store
    from app.widgets.fit_function_form import LIBRARY, PROJECT, FitFunctionForm

    form = FitFunctionForm(None, repo=lambda: repo)
    form.select_model(LIBRARY, "Complex tangent")
    assert form.is_complex() and form.formula.text() == "tan(x)" and form.problem() == ""
    assert [box.value() for box in form.plane] == [-5.0, 5.0, -3.0, 3.0]
    form._draw()
    assert not form.preview.pixmap().isNull()
    assert form.symbolic_derivatives() and "cos(x)**(-2)" in form.derivatives.text()
    name = form.save(ask=False)
    row = sympy_store.get(repo, name)
    assert row["code_string"] == "log(Abs(tan((x + I*y))))" and float(row["y_to"]) == 3.0
    assert "Im" not in row["symbols"]
    path = form.save_file(str(tmp_path / "t.py"))
    form.new_function()
    assert not form.is_complex()
    assert form.import_file(path) and form.formula.text() == "tan(x)" and form.plane[3].value() == 3.0
    form.new_function()
    form.select_model(PROJECT, name)
    assert form.is_complex() and form.plane[2].value() == -3.0
    form.formula.setText("x*y")
    assert not form.is_complex() and form.source() == "x*y"


def test_a_complex_library_function_is_drawn_on_its_plane_and_never_fitted(qapp, repo) -> None:
    from app.data_operations.fit_dialog.dialog import SeriesFitDialog
    from app.data_operations.function_dialog import SeriesFunctionDialog

    repo_figure = int(repo.create_figure_descriptor(name="F"))
    dialog = SeriesFunctionDialog(repo=repo, figure_id=repo_figure, parent=None)
    try:
        tree = dialog._function_tree
        items = [tree.topLevelItem(i).child(k) for i in range(tree.topLevelItemCount())
                 for k in range(tree.topLevelItem(i).childCount())]
        tree.setCurrentItem(next(item for item in items if item.text(0) == "Gamma function"))
        (x, y) = dialog._ranges()
        assert (x.start, x.stop, y.start, y.stop) == (-5.5, 4.5, -4.0, 4.0)
        (result,) = dialog.compute_results()
        assert result.stored["code_string"] == "log(Abs(gamma((x + I*y))))"
    finally:
        dialog.close()
    fit = SeriesFitDialog(repo=repo, figure_id=repo_figure, parent=None)
    try:
        assert "Complex functions" not in fit._catalog_data()
    finally:
        fit.close()
