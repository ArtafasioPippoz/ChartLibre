"""Calculus on a stored function's series: exact - SymPy's derivative and integral of its formula, not of its
points - and the result a stored function of the same parameters, drawn live."""
from __future__ import annotations

import numpy as np
import pytest
from PySide6.QtWidgets import QCheckBox

from app.analysis import surface_study
from app.analysis import symbolic_calculus as symbolic
from app.data.repo.function_sql import GridRange, function_sql
from app.data.sqlite_repo import SqliteRepo
from app.data_operations import sympy_store
from app.data_operations.calculus_dialog import (
    DERIV_ANALYTIC,
    DERIV_GRADIENT,
    DERIV_SAVGOL,
    INTEGRAL_ANALYTIC,
    INTEGRAL_DEFINITE,
    SeriesCalculusDialog,
)


def test_the_formulas(monkeypatch) -> None:
    monkeypatch.setattr(symbolic, "SECONDS_PER_INTEGRAL", 2.0)  # the last one is not found
    assert symbolic.derivative("a*x**3 + b", ["a", "b"]) == "3*a*x**2"
    assert symbolic.derivative("sin(k*x)", ["k"], order=2) == "-k**2*sin(k*x)"
    assert symbolic.checked_primitive("2*a*x", ["a"], {"a": 3.0}, (1.0, 4.0), from_start=True) == "a*(x**2 - 1.0)"
    total, _exact = symbolic.definite("a*x**2", ["a"], {"a": 3.0}, 0.0, 2.0)
    assert total == pytest.approx(8.0)
    with pytest.raises(ValueError, match="closed-form"):
        symbolic.primitive("exp(-x**2)*log(x + sin(x))", [])
    np.testing.assert_allclose(symbolic.evaluate("2*a", ["a"], {"a": 1.5}, np.arange(3.0)), [3.0, 3.0, 3.0])


def test_a_complex_value_is_not_its_real_part() -> None:
    np.testing.assert_array_equal(symbolic.evaluate("x + sqrt(-2)", [], {}, np.array([1.0, 2.0])), [np.nan, np.nan])


def test_an_integral_not_found_in_time_says_so_each_time(monkeypatch) -> None:
    """Asked again it answers at once, still as "not in time": it is not kept with the function as "none"."""
    monkeypatch.setattr(symbolic, "SECONDS_PER_INTEGRAL", 0.5)
    for _ in range(2):
        with pytest.raises(symbolic.NotInTime):
            symbolic.primitive("exp(-x**2)*log(x + sin(x) + 3)", [])
    assert symbolic.integrals_of("exp(-x**2)*log(x + sin(x) + 3)") == ""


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
    dialog = _dialog(repo, figure_id, DERIV_ANALYTIC)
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
    dialog = _dialog(repo, figure_id, INTEGRAL_ANALYTIC)
    try:
        dialog._parameter_form_spec.set_values({"from_start": True})
        (running,) = dialog.compute_results()
        np.testing.assert_allclose(running.y, 1.5 * running.x ** 2, atol=1e-12)  # from 0: 3 x²/2
        assert running.total == pytest.approx(6.0)
        dialog.model_combo.setCurrentText(INTEGRAL_DEFINITE)
        (area,) = dialog.compute_results()
        assert area.total == pytest.approx(6.0, abs=1e-12)
    finally:
        dialog.close()


@pytest.mark.parametrize(("code", "start", "stop"), [
    ("a*x**2 + b*x + 1", -5.0, 5.0), ("1/(x - 1)", -3.0, 3.0), ("1/(2 + cos(x))", 0.0, 14.0),
    ("0.25*a*pos(b)**2/((x - 1)**2 + 0.25*pos(b)**2)", -5.0, 5.0), ("a*x/nz(b + x)", 0.0, 10.0),
    ("Max(0, x)", -3.0, 3.0), ("Abs(x)", -3.0, 3.0), ("sin(x)/x", -9.0, 9.0)])
def test_the_antiderivative_is_the_area_under_the_function(code: str, start: float, stop: float) -> None:
    """Against SciPy's quadrature, between points with no pole from one to the other."""
    from scipy.integrate import quad

    names, values = ["a", "b"], {"a": 2.0, "b": 1.5}
    text = symbolic.checked_primitive(code, names, values, (start, stop))
    edges = np.linspace(start, stop, 9)
    for left, right in zip(edges[:-1], edges[1:], strict=True):
        if code == "1/(x - 1)" and left <= 1.0 <= right:
            continue
        area, _error = quad(lambda x: float(symbolic.evaluate(code, names, values, np.array([x]))[0]), left, right)
        ends = symbolic.evaluate(text, names, values, np.array([left, right]))
        assert ends[1] - ends[0] == pytest.approx(area, abs=1e-6)


@pytest.mark.parametrize("code", ["sqrt(x**2 + y**2)", "1/(x**2 + y**2 + 1)", "a*x*y - y**3",
                                  "a*exp(-((x - 1)**2/(2*nz(b)**2) + y**2/2))"])
@pytest.mark.parametrize("over", ["x", "y"])
def test_the_antiderivative_of_a_surface_on_both_sides_of_the_axes(code: str, over: str) -> None:
    """SymPy's integral of sqrt(x**2 + y**2) in x has the wrong sign where y < 0."""
    from scipy.integrate import quad

    names, values = ["a", "b"], {"a": 2.0, "b": 1.5}
    text = symbolic.checked_primitive(code, names, values, (-2.0, 2.0), variables=(over,), across=(-3.0, 3.0))

    def at(formula: str, along: float, fixed: float) -> float:
        x, y = (along, fixed) if over == "x" else (fixed, along)
        return float(symbolic.evaluate2d(formula, names, values, np.array([x]), np.array([y]))[0])

    for fixed in (-1.4, 0.8):
        area, _error = quad(lambda along: at(code, along, fixed), -1.5, 1.1)  # noqa: B023 - used at once
        assert at(text, 1.1, fixed) - at(text, -1.5, fixed) == pytest.approx(area, abs=1e-6)


def test_a_long_search_is_given_up() -> None:
    def endless() -> str:
        while True:
            try:
                sum(range(1000))
            except Exception:  # noqa: BLE001 - as SymPy does
                pass

    with pytest.raises(ValueError, match="0.2 seconds"):
        symbolic.within_time(endless, 0.2)
    assert symbolic.within_time(lambda: "x", 0.2) == "x"


def test_a_function_keeps_its_antiderivative(qapp, repo: SqliteRepo, monkeypatch: pytest.MonkeyPatch) -> None:
    """Looked for once: kept in the project with the function, until its formula changes."""
    looked: list[str] = []
    search = symbolic._primitive
    monkeypatch.setattr(symbolic, "_primitive", lambda *args: looked.append(args[0]) or search(*args))
    monkeypatch.setattr(symbolic, "_LOOKED_FOR", {})

    def integral(figure_id: int) -> None:
        symbolic._LOOKED_FOR.clear()  # as after a restart
        dialog = _dialog(repo, figure_id, INTEGRAL_ANALYTIC)
        try:
            assert dialog.apply()
        finally:
            dialog.close()

    figure_id = _function_figure(repo, "a*cos(x)", "a", {"a": 2.0})
    integral(figure_id)
    assert looked == ["a*cos(x)"] and "a*sin(x)" in sympy_store.get(repo, "Curve")["integrals"]
    integral(figure_id)
    assert looked == ["a*cos(x)"]
    stored = sympy_store.get(repo, "Curve")
    sympy_store.save(repo, {**stored, "description": "the same formula"})
    assert sympy_store.get(repo, "Curve")["integrals"]
    sympy_store.save(repo, {**stored, "code_string": "a*sin(x)"})
    assert not sympy_store.get(repo, "Curve")["integrals"]


def test_an_integral_not_found_in_time_is_not_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(symbolic, "_LOOKED_FOR", {})
    monkeypatch.setattr(symbolic, "SECONDS_PER_INTEGRAL", 0.01)
    with pytest.raises(ValueError, match="seconds"):
        symbolic.primitive("exp(-x**2)*log(x + sin(x))", [])
    assert symbolic.integrals_of("exp(-x**2)*log(x + sin(x))") == ""


def test_a_wrong_antiderivative_is_not_taken() -> None:
    def right(text: str, code: str, interval: tuple[float, float] = (-4.0, 4.0)) -> bool:
        return symbolic._is_integral_of(text, code, [], {}, interval, None)

    assert right("x**3/3 + 7", "x**2") and not right("x**3/2", "x**2")
    # The tangent half-angle form jumps at every odd multiple of pi.
    assert not right("2*sqrt(3)/3*atan(sqrt(3)*tan(x/2)/3)", "1/(2 + cos(x))", (0.0, 14.0))
    assert not right("log(x)", "1/x") and right("log(Abs(x))", "1/x")


def test_the_numerical_models_read_the_points(qapp, repo: SqliteRepo) -> None:
    figure_id = _function_figure(repo, "a*x**3", "a", {"a": 2.0})
    dialog = _dialog(repo, figure_id, DERIV_GRADIENT)
    try:
        (result,) = dialog.compute_results()
        assert "symbolic" not in result.metadata and result.function is None
        assert not np.allclose(result.y, 6.0 * result.x ** 2, rtol=1e-12)  # a finite difference
    finally:
        dialog.close()


def test_the_analytic_models_are_for_functions_not_points(qapp, repo: SqliteRepo) -> None:
    """Offered, and chosen at first, for a stored function; greyed and refused for a table's points."""
    import pandas as pd

    def enabled(dialog) -> bool:
        return dialog.model_combo.model().item(dialog.model_combo.findText(DERIV_ANALYTIC)).isEnabled()

    dialog = SeriesCalculusDialog(repo=repo, figure_id=_function_figure(repo, "x**2", "", {}), parent=None)
    try:
        dialog.source_chart_radio.setChecked(True)
        dialog.series_selector.select_all_series()
        assert dialog.current_model() == DERIV_ANALYTIC and enabled(dialog)
    finally:
        dialog.close()
    repo.import_dataframe(pd.DataFrame({"x": np.arange(9.0), "y": np.arange(9.0)}), table_name="t")
    figure_id = int(repo.create_figure_descriptor(name="P"))
    axis_id = int(repo.create_axis_descriptor(figure_id=figure_id, axis_index=0, chart_type="Scatter Plot",
                                              title="", x_label="x", y_label="y", options={}))
    repo.create_series_descriptor(axis_id=axis_id, series_index=0, name="t", style={}, roles={"x": "x", "y": "y"},
                                  sql_query="SELECT x, y FROM t")
    dialog = SeriesCalculusDialog(repo=repo, figure_id=figure_id, parent=None)
    try:
        dialog.source_chart_radio.setChecked(True)
        dialog.series_selector.select_all_series()
        assert dialog.current_model() == DERIV_SAVGOL and not enabled(dialog)
        with pytest.raises(ValueError, match="stored function"):
            dialog.compute_series("t", None, (DERIV_ANALYTIC, {}))
    finally:
        dialog.close()


def test_an_antiderivative_has_no_constant_and_is_real_on_both_sides() -> None:
    assert symbolic.primitive("x**2", []) == "x**3/3"
    assert symbolic.primitive("1/(x - 1)", []) == "log(Abs(x - 1))"
    assert symbolic.primitive("1/x", [], on_plane=True) == "log(x)"
    assert symbolic.primitive("x*y", [], variables=("x", "y")) == "x**2*y**2/4"
    with pytest.raises(ValueError, match="closed-form"):
        symbolic.primitive("exp(-x**2)*log(x + sin(x))", [])


def test_cancel_after_preview_takes_the_derived_function_away(qapp, repo: SqliteRepo) -> None:
    figure_id = _function_figure(repo, "a*x**3", "a", {"a": 2.0})
    dialog = _dialog(repo, figure_id, DERIV_ANALYTIC)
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
    assert symbolic.checked_primitive("6*x", [], {}, (0.0, 2.0), variables=("x", "x"), from_start=True) == "x**3"
    assert surface_study.formula(surface_study.DX, "x**2*y", []) == "2*x*y"
    assert surface_study.formula(surface_study.GRADIENT, "x + 2*y", []) == "sqrt(5)"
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


@pytest.mark.parametrize("name", ["Voigt peak", "Beta CDF scaled", "Hill", "Linear chirp", "Arrhenius Kelvin"])
def test_a_library_functions_antiderivative_is_drawn_from_the_project(qapp, repo: SqliteRepo, name: str) -> None:
    """Written by hand, with functions SymPy does not have: SQLite must compute it as the dialog did."""
    from app.functions import library

    entry = library.get(name)
    values = dict(zip(entry["params"], map(float, entry["values"]), strict=True))
    figure_id = _function_figure(repo, entry["code"], ", ".join(values), values)
    dialog = _dialog(repo, figure_id, INTEGRAL_ANALYTIC)
    try:
        (result,) = dialog.compute_results()
        assert "Exact formula" in dialog.format_results([result])
        dialog.destination_combo.setCurrentIndex(dialog.destination_combo.findData(dialog.DEST_NEW_AXIS))
        assert dialog.apply()
    finally:
        dialog.close()
    drawn = repo.query_df(repo.load_figure_descriptor(figure_id).axes[-1].series[0].sql_query)
    np.testing.assert_allclose(drawn["y"], result.y, rtol=1e-12)


def _study(dialog: SeriesCalculusDialog, place: str = "", **values) -> None:
    next(box for box in dialog.findChildren(QCheckBox) if box.text() == "Function study").setChecked(True)
    dialog._parameter_form_spec.set_values(values)
    dialog.destination_combo.setCurrentIndex(dialog.destination_combo.findData(place or dialog.DEST_NEW_FIGURE))


def test_the_study_draws_the_function_marked_and_its_derivatives(qapp, repo: SqliteRepo) -> None:
    """x**3 - a*x: f with its points, f', f'' and the antiderivative, an axis each, in a figure with the report."""
    from app.widgets.chart_panel import FIGURE_VIEW_OPTIONS_KEY

    figure_id = _function_figure(repo, "x**3 - a*x", "a", {"a": 3.0})
    dialog = _dialog(repo, figure_id, DERIV_ANALYTIC)
    try:
        _study(dialog)
        (result,) = dialog.compute_results()
        # The series runs over x = 0..2: the maximum at -1 is outside it.
        points = {(kind, round(x, 5), round(y, 5)) for x, y, kind in result.study["points"]}
        assert ("minimum", 1.0, -2.0) in points and ("zero", 1.73205, 0.0) in points
        assert not any(kind == "maximum" for kind, _x, _y in points)
        formulas = dict(result.study["formulas"])
        assert formulas["f′(x)"] == "-a + 3*x**2" and result.study["limits"]["x -> +oo"] == "oo"
        report = dialog.format_results([result])
        assert "Maxima and minima" in report and "3·x^2" in report and "**" not in report
        before = {figure for figure, _name in repo.load_figures_from_db()}
        assert dialog.apply()
    finally:
        dialog.close()
    (made,) = {figure for figure, _name in repo.load_figures_from_db()} - before
    axes = repo.load_figure_descriptor(made).axes
    assert [series.name for series in axes[0].series][0] == "Curve"
    assert {"Minima", "Zeros"} <= {series.name for series in axes[0].series}
    assert len(axes) == 4
    for axis, expected in zip(axes[1:], (lambda x: 3 * x**2 - 3, lambda x: 6 * x, lambda x: x**4 / 4 - 1.5 * x**2),
                              strict=True):
        rows = repo.query_df(axis.series[0].sql_query)
        np.testing.assert_allclose(rows["y"], expected(rows["x"]), atol=1e-9)
    assert "Maxima and minima" in repo.get_figure_options(made)[FIGURE_VIEW_OPTIONS_KEY]["notes_html"]


def test_the_study_marks_asymptotes_and_says_what_has_no_formula(qapp, repo: SqliteRepo, monkeypatch) -> None:
    monkeypatch.setattr(symbolic, "SECONDS_PER_INTEGRAL", 3.0)
    figure_id = _function_figure(repo, "1/(x - 1) + x", "", {})
    dialog = _dialog(repo, figure_id, DERIV_ANALYTIC)
    try:
        _study(dialog, axis_second=False)
        (result,) = dialog.compute_results()
        function, first, integral = result.panels
        assert {"x = 1", "y = x"} <= {mark[0] for mark in function.marks}
        assert function.options["limits_mode"] == "auto_x" and [mark[0] for mark in first.marks] == ["x = 1"]
        assert integral.function["code_string"] == "x**2/2 + log(Abs(x - 1))"
        # On the same axis: only the marks, the curve is there.
        _study(dialog, dialog.DEST_SAME_AXIS)
        assert dialog.apply()
        names = [series.name for series in repo.load_figure_descriptor(figure_id).axes[0].series]
        assert names.count("Curve") == 1 and "y = x" in names
    finally:
        dialog.close()
    figure_id = _function_figure(repo, "exp(-x**2)*log(x + sin(x) + 2)", "", {})
    dialog = _dialog(repo, figure_id, INTEGRAL_ANALYTIC)
    try:
        _study(dialog, axis_second=True)
        (result,) = dialog.compute_results()
        assert len(result.panels) == 3 and "Not drawn" in dialog.format_results([result])
    finally:
        dialog.close()


def test_a_result_on_a_new_figure_takes_its_report_there(qapp, repo: SqliteRepo) -> None:
    """The window shows the new figure: its notes were empty ("No analysis"), the report on the first one."""
    from app.widgets.chart_panel import FIGURE_VIEW_OPTIONS_KEY

    figure_id = _function_figure(repo, "x**2", "", {})
    dialog = _dialog(repo, figure_id, DERIV_ANALYTIC)
    try:
        dialog.destination_combo.setCurrentIndex(dialog.destination_combo.findData(dialog.DEST_NEW_FIGURE))
        assert dialog.apply()
        made = dialog._result_figure_id
    finally:
        dialog.close()
    assert made != figure_id and "Exact formula" in repo.get_figure_options(made)[FIGURE_VIEW_OPTIONS_KEY]["notes_html"]


def test_the_study_knows_the_guards_and_the_kinks() -> None:
    """The library's formulas use pos() and Max(): computed by the study as they are drawn, not "undefined"."""
    study = symbolic.study("K*Max(1.0e-12, x)**(1.0/pos(n)) + offset", ["K", "n", "offset"],
                           {"K": 1.0, "n": 2.0, "offset": 0.0}, 0.1, 10.0)
    assert study.limits["x -> +oo"] == "oo"
    peak = symbolic.study("exp(-((x - 5)/pos(s))**2) + Max(0.0, x - 8)", ["s"], {"s": 1.0}, 0.0, 10.0)
    assert any(kind == "maximum" and x == pytest.approx(5.0, abs=1e-6) for x, _y, kind in peak.points)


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
    area = symbolic.checked_primitive(code, names, {"K": 1.0, "n": 2.0}, (0.0, 10.0), from_start=True)
    assert symbolic.evaluate(area, names, {"K": 1.0, "n": 2.0}, np.array([4.0]))[0] == pytest.approx(16 / 3, abs=1e-6)


@pytest.mark.parametrize(("code", "expected"), [
    ("1/(x**2 - 1)", [(0.0, "maximum")]), ("1/x**2", []), ("log(Abs(x))", [(-1.0, "zero"), (1.0, "zero")]),
    ("1/x**3", []), ("sqrt(Abs(x))", [(0.0, "minimum"), (0.0, "zero")]),
    ("sign(x)*Abs(x)**(1/3)", [(0.0, "inflection"), (0.0, "zero")])])
def test_a_pole_is_no_zero_no_extremum_and_no_inflection(code: str, expected: list[tuple[float, str]]) -> None:
    """The sign changes there through infinity, not through zero."""
    points = symbolic.study(code, [], {}, -3.0, 3.0).points
    assert sorted((round(x, 5) + 0.0, kind) for x, _y, kind in points) == sorted(expected)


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
    text = symbolic.checked_primitive("1/(x - 1)", [], {}, (0.0, 0.9), from_start=True)
    assert symbolic.evaluate(text, [], {}, np.array([0.5]))[0] == pytest.approx(np.log(0.5))
    assert "I" not in symbolic.written(text, [])
