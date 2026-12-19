"""Calculus on a stored function's series: exact - SymPy's derivative and integral of its formula, not of its
points - and the result a stored function of the same parameters, drawn live."""
from __future__ import annotations

import numpy as np
import pytest
from PySide6.QtWidgets import QCheckBox

from app.analysis import symbolic_calculus as symbolic
from app.data.repo.function_sql import GridRange, function_sql
from app.data.sqlite_repo import SqliteRepo
from app.data_operations import sympy_store
from app.data_operations.calculus_dialog import (
    DERIV_GRADIENT,
    INTEGRAL_CUMULATIVE,
    INTEGRAL_DEFINITE,
    SeriesCalculusDialog,
)


def test_the_formulas() -> None:
    assert symbolic.derivative("a*x**3 + b", ["a", "b"]) == "3*a*x**2"
    assert symbolic.derivative("sin(k*x)", ["k"], order=2) == "-k**2*sin(k*x)"
    assert symbolic.antiderivative("2*a*x", ["a"], start=1.0) == "a*(x**2 - 1.0)"
    total, _exact = symbolic.definite("a*x**2", ["a"], {"a": 3.0}, 0.0, 2.0)
    assert total == pytest.approx(8.0)
    with pytest.raises(ValueError, match="closed-form"):
        symbolic.antiderivative("exp(-x**2)*log(x + sin(x))", [], start=0.0)
    np.testing.assert_allclose(symbolic.evaluate("2*a", ["a"], {"a": 1.5}, np.arange(3.0)), [3.0, 3.0, 3.0])


def _function_figure(repo: SqliteRepo, code: str, symbols: str, values: dict[str, float]) -> int:
    sympy_store.save(repo, {"function_name": "Curve", "source_type": "expression", "symbols": symbols,
                            "code_string": code})
    figure_id = int(repo.create_figure_descriptor(name="F"))
    axis_id = int(repo.create_axis_descriptor(figure_id=figure_id, axis_index=0, chart_type="Scatter Plot",
                                              title="Curve", x_label="x", y_label="y", options={}))
    repo.create_series_descriptor(axis_id=axis_id, series_index=0, name="Curve", style={}, roles={"x": "x", "y": "y"},
                                  sql_query=function_sql("Curve", values, GridRange(0.0, 2.0, 21)))
    return figure_id


def _dialog(repo: SqliteRepo, figure_id: int, model: str) -> SeriesCalculusDialog:
    dialog = SeriesCalculusDialog(repo=repo, figure_id=figure_id, parent=None)
    dialog.source_chart_radio.setChecked(True)
    dialog.series_selector.select_all_series()
    dialog.model_combo.setCurrentText(model)
    return dialog


def test_the_derivative_of_a_function_series_is_its_formulas(qapp, repo: SqliteRepo) -> None:
    """d/dx (a*x**3) = 3*a*x**2 exactly - a finite difference would be off at every point - and OK keeps it
    as the stored function Curve_d1, drawn live; Undo takes it away."""
    figure_id = _function_figure(repo, "a*x**3", "a", {"a": 2.0})
    dialog = _dialog(repo, figure_id, DERIV_GRADIENT)
    try:
        (result,) = dialog.compute_results()
        np.testing.assert_allclose(result.y, 6.0 * result.x ** 2, rtol=1e-12)
        assert result.metadata["symbolic"] == "3*a*x**2"
        dialog.destination_combo.setCurrentIndex(dialog.destination_combo.findData(dialog.DEST_NEW_AXIS))
        assert dialog.apply()
    finally:
        dialog.close()
    stored = sympy_store.get(repo, "Curve_d1")
    assert stored is not None and stored["code_string"] == "3*a*x**2"
    drawn = repo.load_figure_descriptor(figure_id).axes[-1].series[0]
    rows = repo.query_df(drawn.sql_query)
    np.testing.assert_allclose(rows["y"], 6.0 * rows["x"] ** 2, rtol=1e-12)
    repo.undo_last()
    assert sympy_store.get(repo, "Curve_d1") is None


def test_the_integrals_of_a_function_series_are_exact(qapp, repo: SqliteRepo) -> None:
    figure_id = _function_figure(repo, "a*x", "a", {"a": 3.0})
    dialog = _dialog(repo, figure_id, INTEGRAL_CUMULATIVE)
    try:
        (running,) = dialog.compute_results()
        np.testing.assert_allclose(running.y, 1.5 * running.x ** 2, atol=1e-12)  # from 0: 3 x²/2
        assert running.total == pytest.approx(6.0)
        dialog.model_combo.setCurrentText(INTEGRAL_DEFINITE)
        (area,) = dialog.compute_results()
        assert area.total == pytest.approx(6.0, abs=1e-12)
    finally:
        dialog.close()


def test_off_or_with_a_baseline_it_is_computed_from_the_points(qapp, repo: SqliteRepo) -> None:
    figure_id = _function_figure(repo, "a*x**3", "a", {"a": 2.0})
    dialog = _dialog(repo, figure_id, DERIV_GRADIENT)
    try:
        dialog._parameter_form_spec.set_values({"symbolic": False})
        (result,) = dialog.compute_results()
        assert "symbolic" not in result.metadata and result.function is None
        assert not np.allclose(result.y, 6.0 * result.x ** 2, rtol=1e-12)  # a finite difference
    finally:
        dialog.close()


def test_cancel_after_preview_takes_the_derived_function_away(qapp, repo: SqliteRepo) -> None:
    figure_id = _function_figure(repo, "a*x**3", "a", {"a": 2.0})
    dialog = _dialog(repo, figure_id, DERIV_GRADIENT)
    try:
        assert dialog.preview()
        for _step in range(50):
            qapp.processEvents()
        assert sympy_store.get(repo, "Curve_d1") is not None
        dialog.discard_unapplied()
        assert sympy_store.get(repo, "Curve_d1") is None
    finally:
        dialog.close()


def test_has_it_changed_and_is_it_normal_on_a_function_series(qapp, repo: SqliteRepo) -> None:
    """A function's query reads its own grid ("_i"): no table of the project, so no What next? step on one."""
    from app.data_operations.change_dialog import ChangeDialog
    from app.data_operations.normality_dialog import NormalityDialog, source_table

    figure_id = _function_figure(repo, "a*x**3", "a", {"a": 2.0})
    query = repo.load_figure_descriptor(figure_id).axes[0].series[0].sql_query
    assert source_table(query) == "" and source_table('SELECT a AS x FROM "t"') == "t"
    for cls in (ChangeDialog, NormalityDialog):
        dialog = cls(repo=repo, figure_id=figure_id, parent=None)
        try:
            dialog.source_chart_radio.setChecked(True)
            dialog.series_selector.select_all_series()
            assert dialog.preview(), cls.__name__
            html = dialog.format_results(dialog.compute_results())
            assert "no such table" not in html
        finally:
            dialog.close()


def test_higher_orders_and_the_double_integral_formulas() -> None:
    assert symbolic.derivative("a*x**4", ["a"], order=3) == "24*a*x"
    assert symbolic.antiderivative("6*x", [], start=0.0, order=2) == "x**3"
    assert symbolic.partials("x**2*y", []) == ("2*x*y", "x**2")
    assert symbolic.gradient_magnitude("x + 2*y", []) == "sqrt(5)"
    total, _exact = symbolic.double_definite("a*x*y", ["a"], {"a": 2.0}, (0.0, 2.0), (0.0, 3.0))
    assert total == pytest.approx(18.0)
    np.testing.assert_allclose(symbolic.evaluate2d("x*y + a", ["a"], {"a": 1.0}, np.array([1.0, 2.0]),
                                                   np.array([3.0, 4.0])), [4.0, 9.0])


def test_a_third_derivative_and_a_second_integral_of_points() -> None:
    from app.analysis import calculus as calc

    x = np.linspace(0.0, 2.0, 201)
    third = calc.differentiate(calc.DERIVATIVE_SAVGOL, x, x ** 4, order=3, window=21, polyorder=4)
    np.testing.assert_allclose(third.values[20:-20], 24.0 * x[20:-20], atol=1e-3)
    twice = calc.cumulative_integral(x, calc.cumulative_integral(x, np.ones_like(x)))
    np.testing.assert_allclose(twice, x ** 2 / 2.0, atol=1e-3)


def test_a_function_of_x_and_y_has_an_exact_gradient_and_volume(qapp, repo: SqliteRepo) -> None:
    from app.data_operations.calculus_dialog import DERIV_GRADIENT_SURFACE, INTEGRAL_VOLUME_SURFACE

    sympy_store.save(repo, {"function_name": "Hill", "source_type": "expression", "symbols": "a",
                            "code_string": "a*x*y"})
    figure_id = int(repo.create_figure_descriptor(name="F"))
    axis_id = int(repo.create_axis_descriptor(figure_id=figure_id, axis_index=0, chart_type="Surface", title="Hill",
                                              x_label="x", y_label="y", options={}))
    repo.create_series_descriptor(axis_id=axis_id, series_index=0, name="Hill", style={},
                                  roles={"x": "x", "y": "y", "z": "z"},
                                  sql_query=function_sql("Hill", {"a": 2.0}, GridRange(0.0, 2.0, 11),
                                                         GridRange(0.0, 3.0, 11)))
    dialog = _dialog(repo, figure_id, INTEGRAL_VOLUME_SURFACE)
    try:
        (volume,) = dialog.compute_results()
        assert volume.total == pytest.approx(18.0) and "symbolic" in volume.metadata
        dialog.model_combo.setCurrentText(DERIV_GRADIENT_SURFACE)
        (gradient,) = dialog.compute_results()
        np.testing.assert_allclose(gradient.z, 2.0 * np.hypot(gradient.x, gradient.y), rtol=1e-9)
        assert gradient.function is not None and gradient.query.y is not None
    finally:
        dialog.close()


def test_the_study_of_a_function_series(qapp, repo: SqliteRepo) -> None:
    """x**3 - a*x: zeros, a maximum and a minimum, an inflection, the limits - and the points drawn on OK."""
    from app.data_operations.calculus_dialog import STUDY

    figure_id = _function_figure(repo, "x**3 - a*x", "a", {"a": 3.0})
    dialog = _dialog(repo, figure_id, STUDY)
    try:
        (result,) = dialog.compute_results()
        # The series runs over x = 0..2: the maximum at -1 is outside it.
        points = {(kind, round(x, 5), round(y, 5)) for x, y, kind in result.study["points"]}
        assert ("minimum", 1.0, -2.0) in points and ("zero", 1.73205, 0.0) in points
        assert not any(kind == "maximum" for kind, _x, _y in points)
        assert dict(result.study["formulas"])["f′(x)"] == "-a + 3*x**2" and result.study["limits"]["x -> +oo"] == "oo"
        report = dialog.format_results([result])
        assert "Maxima and minima" in report and "3·x^2" in report and "**" not in report
        dialog.destination_combo.setCurrentIndex(dialog.destination_combo.findData(dialog.DEST_NEW_AXIS))
        assert dialog.apply()
    finally:
        dialog.close()


def test_the_study_knows_the_guards_and_the_kinks() -> None:
    """The library's formulas use pos() and Max(): computed by the study as they are drawn, not "undefined"."""
    study = symbolic.study("K*Max(1.0e-12, x)**(1.0/pos(n)) + offset", ["K", "n", "offset"],
                           {"K": 1.0, "n": 2.0, "offset": 0.0}, 0.1, 10.0)
    assert study.limits["x -> +oo"] == "oo"
    peak = symbolic.study("exp(-((x - 5)/pos(s))**2) + Max(0.0, x - 8)", ["s"], {"s": 1.0}, 0.0, 10.0)
    assert any(kind == "maximum" and x == pytest.approx(5.0, abs=1e-6) for x, _y, kind in peak.points)


def test_the_full_study_is_added_to_a_derivatives_report(qapp, repo: SqliteRepo) -> None:
    figure_id = _function_figure(repo, "x**3 - a*x", "a", {"a": 3.0})
    dialog = _dialog(repo, figure_id, DERIV_GRADIENT)
    try:
        (plain,) = dialog.compute_results()
        assert plain.study is None and "Inflections" not in dialog.format_results([plain])
        next(box for box in dialog.findChildren(QCheckBox) if box.text() == "Full function study").setChecked(True)
        (result,) = dialog.compute_results()
        np.testing.assert_allclose(result.y, 3.0 * result.x ** 2 - 3.0, atol=1e-12)  # still the derivative
        report = dialog.format_results([result])
        assert "Exact formula" in report and "Maxima and minima" in report and "Limits" in report
    finally:
        dialog.close()


def test_a_flat_stretch_has_no_inflection() -> None:
    """Freundlich over x = 0..10: the guard's corner at 0 is no inflection of the curve."""
    study = symbolic.study("K*Max(1.0e-12, x)**(1.0/pos(n)) + offset", ["K", "n", "offset"],
                           {"K": 1.0, "n": 2.0, "offset": 0.0}, 0.0, 10.0)
    assert [(round(x, 9), kind) for x, _y, kind in study.points] == [(0.0, "zero")]
    code, names = "K*Max(1.0e-12, x)**(1.0/pos(n))", ["K", "n"]
    assert symbolic.written(code, names) == "K*x**(1/n)"
    slope = symbolic.written(code, names, order=1)
    assert "Heaviside" not in slope and "Max" not in slope
    assert symbolic.evaluate(slope, names, {"K": 2.0, "n": 2.0}, np.array([4.0]))[0] == pytest.approx(0.5)
    assert study.limits == {"x -> -oo": "not defined", "x -> +oo": "oo"}
    assert "Piecewise" not in symbolic.written(code, names, integral_from=0.0)


@pytest.mark.parametrize(("code", "start", "stop", "expected"), [
    ("(x**2 + 1)/(x - 1)", -5.0, 5.0, {("vertical", "x = 1"), ("oblique", "y = x + 1")}),
    ("2*x/(x + 3)", -5.0, 5.0, {("vertical", "x = -3"), ("horizontal", "y = 2")}),
    ("exp(-x)", -5.0, 5.0, {("horizontal", "y = 0")}),
    ("log(x)", 0.0, 5.0, {("vertical", "x = 0")}),
    ("sqrt(x**2 + 1)", -5.0, 5.0, {("oblique", "y = x"), ("oblique", "y = -x")}),
    ("tan(x)", 0.0, 4.0, {("vertical", "x = 1.5708")}),
    ("sin(x)/x", -5.0, 5.0, {("horizontal", "y = 0")}),  # x = 0 is a hole, not an asymptote
    ("3*x + 1", -5.0, 5.0, set()),
    ("x**2", -5.0, 5.0, set()),
])
def test_the_asymptotes(code: str, start: float, stop: float, expected: set[tuple[str, str]]) -> None:
    study = symbolic.study(code, [], {}, start, stop)
    assert {(kind, equation) for kind, equation, _where in study.asymptotes} == expected
    assert study.asymptotes_complete


@pytest.mark.parametrize(("code", "parity", "period", "axes", "centres"), [
    ("x**2 + 1", "even", None, [0.0], []),
    ("x**3 - 3*x", "odd", None, [], [(0.0, 0.0)]),
    ("(x - 2)**2", "", None, [2.0], []),
    ("(x - 1)**3 + 4", "", None, [], [(1.0, 4.0)]),
    ("(x**2 + 1)/(x - 1)", "", None, [], [(1.0, 2.0)]),
    ("exp(-(x - 1)**2)", "", None, [1.0], []),
    ("exp(x)", "", None, [], []),
    ("log(x)", "", None, [], []),
    ("x**2 + x**3/1000", "", None, [], []),  # nearly even is not even
    ("sin(x)", "odd", 2 * np.pi, [-np.pi / 2, np.pi / 2], [(-np.pi, 0.0), (0.0, 0.0), (np.pi, 0.0)]),
    ("sin(x)**2", "even", np.pi, None, None),
    ("sin(x) + cos(3*x)/2", "", 2 * np.pi, None, None),
    ("x + sin(x)", "odd", None, None, None),
])
def test_the_symmetries(code, parity, period, axes, centres) -> None:
    found = symbolic.study(code, [], {}, -4.0, 4.0).symmetry
    assert found.parity == parity
    assert (found.period and found.period[1]) == (period and pytest.approx(period))
    if axes is not None:
        assert list(found.axes) == pytest.approx(axes, abs=1e-6)
        assert np.array(found.centres).ravel() == pytest.approx(np.array(centres).ravel(), abs=1e-6)


def test_an_integral_beside_a_pole_is_real() -> None:
    text = symbolic.antiderivative("1/(x - 1)", [], start=0.0)
    assert symbolic.evaluate(text, [], {}, np.array([0.5]))[0] == pytest.approx(np.log(0.5))
    assert "I" not in symbolic.written("1/(x - 1)", [], integral_from=0.0)
