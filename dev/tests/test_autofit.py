"""Autofit: the right model found on data made from it, its scores, and the window on to Fit Curve."""
from __future__ import annotations

import time
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from PySide6.QtCore import QObject

from app.analysis import Stopped
from app.analysis import autofit as af
from app.analysis import autofit_combined as combined
from app.analysis import fit as fit_engine
from app.data.sqlite_repo import SqliteRepo
from app.functions import library

X = np.linspace(0.1, 10.0, 100)


def _noise(size: float, seed: int = 3) -> np.ndarray:
    return np.random.default_rng(seed).normal(0.0, size, X.size)


def _best(result: af.AutofitResult) -> af.Candidate:
    assert result.suggested is not None
    return result.candidates[result.suggested]


@pytest.mark.parametrize(("curve", "noise", "name"), [
    (2 + 3 * X, 1.0, "Linear"),
    (1 + X - 0.5 * X**2 + 0.04 * X**3, 0.2, "Cubic"),
    (2 * np.sin(0.75 * X + 1) + 5, 0.3, "Sine"),  # a little over one period
    (5 * np.exp(-0.3 * X) * np.sin(3 * X), 0.1, "Damped sine"),
    (5 * np.exp(-0.6 * X) + 1, 0.05, "Exponential decay"),
    (4 * np.exp(-0.5 * ((X - 6) / 0.7) ** 2) + 1, 0.15, "Gaussian peak"),
    (1 / ((X - 6) ** 2 + 0.25) + 1, 0.1, "Lorentzian peak"),
    (1 + 4 / (1 + np.exp(-2 * (X - 5))), 0.15, "Logistic 4P"),
    (8 * X / (2 + X), 0.1, "Michaelis-Menten"),
])
def test_the_model_the_data_were_made_from_is_suggested(curve, noise, name) -> None:
    assert _best(af.autofit(X, curve + _noise(noise))).name == name


def test_noise_is_a_constant_and_exact_data_their_simplest_model() -> None:
    chosen = [_best(af.autofit(X, _noise(1.0, seed), groups=af.GROUPS[:2])).name for seed in range(20)]
    assert chosen.count("Constant") >= 13 and chosen.count("Sine") <= 2
    assert _best(af.autofit(X, 2 + 3 * X)).name == "Linear"


def test_the_scores_are_their_formulas() -> None:
    y, sigma = 2 + 3 * X + _noise(0.5), np.full(X.size, 0.5)
    line = next(c for c in af.autofit(X, y, sigma).candidates if c.name == "Linear")
    slope, intercept = np.polyfit(X, y, 1)
    chi2 = float(np.sum(((y - intercept - slope * X) / 0.5) ** 2))
    assert line.chi2 == pytest.approx(chi2) and line.reduced_chi2 == pytest.approx(chi2 / 98)
    assert line.score == pytest.approx(chi2 + 4 + 12 / 97)
    squares = chi2 * 0.25
    line = next(c for c in af.autofit(X, y).candidates if c.name == "Linear")
    assert line.score == pytest.approx(100 * np.log(squares / 100) + 6 + 24 / 96)
    line = next(c for c in af.autofit(X, y, score=af.BIC).candidates if c.name == "Linear")
    assert line.score == pytest.approx(100 * np.log(squares / 100) + 3 * np.log(100))
    weights = [c.weight for c in af.autofit(X, y).candidates if not c.problem]
    assert sum(weights) == pytest.approx(1.0)


def test_the_limits_are_kept_and_said() -> None:
    result = af.autofit(X - 5.0, _noise(1.0), max_parameters=3)
    assert all(c.parameters <= 3 for c in result.candidates)
    reasons = dict(result.skipped)
    assert reasons["Cubic"] == "more than 3 parameters" and reasons["Power law"] == "not defined for negative x"
    with pytest.raises(ValueError):
        af.autofit([1.0, 2.0, 3.0], [1.0, 2.0, 3.0])
    with pytest.raises(Stopped):
        af.autofit(X, X, should_stop=lambda: True)


def test_a_long_series_is_ranked_on_a_part_of_it_the_same_each_time() -> None:
    x = np.linspace(0.1, 10.0, 50_000)
    y = 5 * np.exp(-0.6 * x) + 1 + np.random.default_rng(1).normal(0.0, 0.1, x.size)
    first, second = (af.autofit(x, y, max_points=2_000) for _ in range(2))
    assert (first.points, first.available, _best(first).name) == (2_000, 50_000, "Exponential decay")
    pd.testing.assert_frame_equal(first.ranking(), second.ranking())


def test_monte_carlo_finds_a_model_without_an_estimator() -> None:
    y = 1 + 4 * np.exp(-3 * np.exp(-0.9 * X)) + _noise(0.02)  # Gompertz: not symmetric, as the logistic is
    result = af.autofit(X, y, groups=("Sigmoidal curves",), searched=True, max_parameters=4)
    assert _best(result).name == "Gompertz growth"


def test_a_group_is_tried_only_when_asked_for() -> None:
    usual = {entry["category"] for entry in af.models()}
    assert usual == set(af.DEFAULT_GROUPS) and not any(af.family_of(entry) == af.SEARCHED for entry in af.models())
    special = af.models(["Special functions"])
    assert {entry["category"] for entry in special} == {"Special functions"} and len(special) > 50
    assert af.always_searched("Physical laws") and not af.always_searched("Peak functions")
    with pytest.raises(ValueError):
        af.models(["Surfaces"])


def test_a_law_of_physics_is_found_in_its_group() -> None:
    x = np.linspace(0.02, 3.0, 80)
    y = library.numeric(library.get("Driven oscillator, amplitude"))(x, np.array([2.0, 1.3, 6.0]))
    rng = np.random.default_rng(1)
    with pytest.MonkeyPatch.context() as patch:
        wanted = ("Driven oscillator, amplitude", "Langevin function", "Morse potential")
        patch.setattr(af, "models", lambda _groups, *, searched: [library.get(name) for name in wanted])
        result = af.autofit(x, y + rng.normal(0, 0.05, x.size), groups=["Physical laws"])
    assert _best(result).name == "Driven oscillator, amplitude"
    assert np.abs(_best(result).params) == pytest.approx([2.0, 1.3, 6.0], rel=0.05)


def test_a_model_that_takes_too_long_is_left_and_said(monkeypatch) -> None:
    monkeypatch.setattr(af, "MODEL_SECONDS", -1.0)
    result = af.autofit(X, 2 + 3 * X, groups=["Sigmoidal curves"], searched=True, max_parameters=4)
    assert not [c for c in result.candidates if c.family == af.SEARCHED]
    assert dict(result.skipped)["Gompertz growth"].startswith("too slow")


@pytest.mark.parametrize("order", [0, 1])
def test_a_bessel_function_is_found_with_its_order(order) -> None:
    from scipy.special import jv

    x = np.linspace(0.0, 20.0, 150)  # from 0, where an order below 0 has no value
    y = 3 * jv(order, 0.9 * x) + 0.5 + np.random.default_rng(2).normal(0, 0.05, x.size)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(af, "models", lambda _groups, *, searched: [library.get(name) for name in ("Sine", "Sinc", "Bessel J")])
        found = _best(af.autofit(x, y))
    assert found.name == "Bessel J" and found.params == pytest.approx([3.0, order, 0.9, 0.5], rel=0.1, abs=0.05)


def test_the_monte_carlo_iterations_are_those_asked_for(monkeypatch) -> None:
    asked: list[int] = []
    search = af.monte_carlo_p0
    monkeypatch.setattr(af, "monte_carlo_p0", lambda *a, **k: asked.append(k["iterations"]) or search(*a, **k))
    af.autofit(X, 2 + 3 * X + _noise(1.0), groups=("Basic functions",), searched=True, max_parameters=2, search_draws=200)
    assert asked == [200]  # Reciprocal


def test_more_iterations_reach_a_model_that_stopped_short() -> None:
    y = 5 * np.exp(-0.6 * X) + 1 + _noise(0.05)
    short = {c.name: c for c in af.autofit(X, y, max_iterations=3).candidates}
    full = {c.name: c for c in af.autofit(X, y).candidates}
    assert short["Exponential decay"].problem.startswith("did not converge") and not full["Exponential decay"].problem


# ----------------------------------------------------------------------
# The window
# ----------------------------------------------------------------------

@pytest.fixture
def repo(tmp_db_path):
    repo = SqliteRepo(db_path=tmp_db_path)
    y = 5 * np.exp(-0.6 * X) + 1 + _noise(0.05)
    repo.import_dataframe(pd.DataFrame({"t": X, "signal": y, "err": np.full(X.size, 0.05)}), table_name="decay")
    yield repo
    repo.close()


def _wait(qapp, dialog) -> None:
    end = time.monotonic() + 60
    while dialog.job_running and time.monotonic() < end:
        qapp.processEvents()
        time.sleep(0.005)
    qapp.processEvents()
    while getattr(dialog, "_draw_timer", None) and dialog._draw_timer.isActive() and time.monotonic() < end:
        qapp.processEvents()  # the model picked is drawn in the figure a moment later


class _Window(QObject):
    """What background_analysis asks of the main window."""

    def __init__(self, **parts) -> None:
        super().__init__()
        self.__dict__.update(parts)


def _ranked(qapp, repo, *, error: bool = False, combined: bool = False):
    from app.data_operations.autofit_dialog import AutofitDialog

    dialog = AutofitDialog(repo=repo, table="decay")
    dialog.revert_entries()
    dialog.roles_widget.set_casting({"response": ["signal"], "factor": ["t"], "error": ["err"] if error else []})
    dialog._parameter_form_spec.field("combined").setChecked(combined)
    dialog.preview()
    _wait(qapp, dialog)
    return dialog


def test_a_preview_is_drawn_in_the_figure_and_taken_away(qapp, repo) -> None:
    before = (len(repo.list_user_tables()), repo.load_figures_from_db())
    dialog = _ranked(qapp, repo)
    assert dialog._parameter_form_spec.field("max_points").text() == "100 of 100"
    assert dialog._ranking.rowCount() == len(dialog._result.candidates) > 5
    assert dialog._result.candidates[dialog._picked].name == "Exponential decay"
    def drawn() -> tuple:
        (figure, _name), = repo.load_figures_from_db()
        (axis,) = repo.load_figure_descriptor(figure).axes
        return repo.load_figure_descriptor(figure), [series.name for series in axis.series]

    descriptor, names = drawn()
    assert names == ["signal", "Exponential decay"] and not repo.undo_entries()
    notes = str(descriptor.options)
    assert notes.count("<table") == 1 and "#2e9e4f" in notes and "#d13438" in notes  # the ranking, and that alone
    dialog._ranking.selectRow([c.name for c in dialog._result.candidates].index("Quartic"))
    _wait(qapp, dialog)
    assert drawn()[1] == ["signal", "Quartic"]  # in place of the other
    dialog._discard_preview()
    assert (len(repo.list_user_tables()), repo.load_figures_from_db()) == before
    form = dialog._parameter_form_spec
    repo.import_dataframe(pd.DataFrame({"t": np.arange(20_000.0), "signal": 1.0}), table_name="long")
    dialog._load_tables("long")
    dialog.roles_widget.set_casting({"response": ["signal"], "factor": ["t"]})
    assert form.field("max_points").text() == f"{af.RANKED_POINTS} of 20000"  # not cut by the shorter table
    dialog._load_tables("decay")
    form.set_values({"groups": []})
    assert dialog.problems() == ["Tick at least one group of models to try."]
    form.set_values({"groups": ["Basic functions"]})
    dialog.roles_widget.set_casting({"response": ["signal"], "factor": ["err"]})
    assert dialog._ranking.rowCount() == 0 and not dialog.fine_fit_button.isEnabled()
    dialog.reject()


@pytest.mark.parametrize("error", [False, True])
def test_fine_fit_opens_fit_curve_on_the_model_picked(qapp, repo, error) -> None:
    from app.data_operations.fit_dialog import SeriesFitDialog

    dialog = _ranked(qapp, repo, error=error)
    row = next(i for i, c in enumerate(dialog._result.candidates) if c.name == "Quartic")
    dialog._ranking.selectRow(row)
    found = dialog._result.candidates[row].params
    dialog.fine_fit()
    _wait(qapp, dialog)
    step, settings = dialog.next_request, dialog.next_settings
    assert step.operation == "Fit Curve" and len(dialog.created_figure_ids) == 1

    fit = SeriesFitDialog(repo=repo, figure_id=step.figure or dialog.created_figure_ids[0])
    fit.revert_entries()
    if not error:
        assert step.figure is None
        fit.source_table_radio.setChecked(True)
        fit.table_source.set_spec("decay", "t", ["signal"])
    fit.apply_settings(settings)
    assert fit._model_name() == "Quartic"
    assert fit._collect_params_from_table()[0] == pytest.approx(found)
    assert [str(row["name"]) for row in fit.series_selector.selected_series()] == ["signal"]
    assert fit._weights_key() == ("errors" if error else "none")
    job = fit.prepare_job(optimise=True)
    assert job.run().params == pytest.approx(found, rel=1e-4)
    fit.reject()


def test_the_whole_order_of_a_bessel_function_is_held_in_fit_curve(qapp, repo) -> None:
    dialog = _ranked(qapp, repo)
    dialog._draw_timer.stop()
    result = dialog._result
    result.candidates[0] = af.Candidate("Bessel J", af.SEARCHED, 4, ["A", "n", "k", "offset"], np.array([3.0, 0.0, 0.9, 0.5]),
                                        np.array([0.1, 0.0, 0.1, 0.1]), 0.0, 1.0, 1.0, 1.0, 1.0)
    _step, settings = dialog._fit_step(result, 0)
    assert [row[3] for row in settings["fit"]["table"]] == [False, True, False, False]
    dialog.reject()


def test_ok_after_the_table_changed_writes_nothing(qapp, repo) -> None:
    dialog = _ranked(qapp, repo)
    tables = len(repo.list_user_tables())
    repo.import_dataframe(pd.DataFrame({"t": X, "signal": X, "err": X}), table_name="decay")
    dialog.ok()
    _wait(qapp, dialog)
    assert len(repo.list_user_tables()) == tables - 2  # the preview's, taken away
    assert not repo.load_figures_from_db() and not dialog.created_figure_ids and dialog._result is None
    dialog.reject()


def test_the_window_opens_beside_the_main_one_and_goes_with_the_project(qapp, repo) -> None:
    from PySide6.QtCore import Qt

    from app.data_operations.autofit_dialog import AutofitDialog
    from app.main_window import background_analysis

    opened: list = []
    window = _Window(_table_panel=SimpleNamespace(reload=lambda: None), _reload_tabs=lambda **_k: None,
                             _on_analysis_preview=lambda _figure: None,
                             _open_next_step=lambda step, settings=None: opened.append((step, settings)))
    dialog = _ranked(qapp, repo)
    background_analysis.open_beside(window, dialog)
    assert not dialog.isModal() and dialog.windowFlags() & Qt.WindowType.WindowMinimizeButtonHint
    assert background_analysis.show_again(window, AutofitDialog)
    dialog.fine_fit()
    qapp.processEvents()
    assert opened and opened[0][1]["fit"]["model"] == "Exponential decay"
    assert not background_analysis.show_again(window, AutofitDialog)

    second = _ranked(qapp, repo)
    background_analysis.open_beside(window, second)
    second.preview()
    background_analysis.close_all(window)
    _wait(qapp, second)
    assert not second.isVisible() and len(opened) == 1


@pytest.mark.background
def test_the_main_window_works_while_autofit_computes(qapp, repo, monkeypatch) -> None:
    from app.main_window.main_window import MainWindow
    from app.plugin_api.data_operations.dialog_base import DataOperationDialogBase
    from app.scanners.data_operation_scanner import data_operations
    from app.utils import recent_analyses

    fits: list = []
    monkeypatch.setattr(DataOperationDialogBase, "exec", lambda self: fits.append(self._fit_snapshot()) or self.reject())
    window = MainWindow(repo, repo.db_path)
    window._table_panel.select_table("decay")
    autofit = next(entry for entry in data_operations if entry.get("value") == "Autofit")
    window._on_table_operation_requested(autofit, roles={"response": ["signal"], "factor": ["t"]}, settings={})
    dialog = window._background_analyses[0]
    assert recent_analyses.names()[0] == autofit["name"]  # opened from the Analysis panel, not the rail
    assert f"{window.RECENT_PREFIX}{autofit['name']}" in window._left_panel.sections()["Recent"]
    dialog.showMinimized()
    dialog.preview()
    assert dialog.job_running
    repo.import_dataframe(pd.DataFrame({"a": [1, 2]}), table_name="made_meanwhile")  # the project is not held
    _wait(qapp, dialog)
    assert dialog._picked is not None and "made_meanwhile" in set(repo.list_user_tables()["Table"])
    dialog.fine_fit()
    qapp.processEvents()
    assert fits and fits[0]["model"] == "Exponential decay" and not window._background_analyses
    assert "made_meanwhile" in set(repo.list_user_tables()["Table"])
    window.close()


def test_taking_the_preview_away_leaves_what_the_user_did_meanwhile(qapp, repo) -> None:
    from app.plugin_api.data_operations.live_preview import LivePreview

    mine = int(repo.create_figure_descriptor(name="mine"))
    axis = int(repo.create_axis_descriptor(figure_id=mine, axis_index=0, chart_type="Scatter Plot", title="",
                                           x_label="", y_label="", options={}))
    live = LivePreview(repo, mine)
    repo.import_dataframe(pd.DataFrame({"x": [1.0]}), table_name="_shown")
    sql = 'SELECT "x" AS "x", "x" AS "y" FROM "_shown"'
    repo.create_series_descriptor(axis_id=axis, series_index=0, name="preview", sql_query=sql, roles={}, style={})
    live.finish()
    repo.import_dataframe(pd.DataFrame({"a": [1]}), table_name="meanwhile")
    repo.create_series_descriptor(axis_id=axis, series_index=1, name="meanwhile", sql_query='SELECT "a" FROM "meanwhile"',
                                  roles={}, style={})
    other = int(repo.create_figure_descriptor(name="made meanwhile"))
    live.remove()
    assert [row["name"] for row in repo.get_series(axis)] == ["meanwhile"]
    assert {figure for figure, _name in repo.load_figures_from_db()} == {mine, other}
    assert {"meanwhile", "decay"} <= set(repo.list_table_names()) and "_shown" not in repo.list_table_names()


def test_an_undo_after_the_preview_went_leaves_no_broken_chart(qapp, repo) -> None:
    dialog = _ranked(qapp, repo)
    repo.import_dataframe(pd.DataFrame({"a": [1]}), table_name="other")
    repo.snapshot_for_undo(repo.DESCRIPTOR_TABLES, label="Something in the main window")
    dialog.reject()
    assert not repo.load_figures_from_db()
    repo.undo_last()
    (figure, _name), = repo.load_figures_from_db()
    for axis in repo.load_figure_descriptor(figure).axes:
        for series in axis.series:
            assert len(repo.query_df(series.sql_query))


def test_the_ranking_grows_while_it_computes(qapp, repo, monkeypatch) -> None:
    monkeypatch.setattr(af, "REPORT_EVERY", 0.0)
    so_far: list[af.AutofitResult] = []
    last = af.autofit(X, 5 * np.exp(-0.6 * X) + _noise(0.05), on_ranking=so_far.append)
    sizes = [len(ranking.candidates) for ranking in so_far]
    assert sizes == sorted(sizes) and 0 < sizes[0] < len(last.candidates)

    dialog = _ranked(qapp, repo)
    dialog._show_ranking(so_far[2])
    dialog._ranking.cellClicked.emit(0, 0)
    picked = so_far[2].candidates[0].name
    dialog._show_ranking(last)
    assert last.candidates[dialog._picked].name == picked  # the user's choice is kept as rows are added
    dialog.reject()


def _steps() -> np.ndarray:
    return np.where(X < 3, 0.0, np.where(X < 5, 4.0, np.where(X < 7.5, 1.0, 6.0))) + _noise(0.2)


def test_the_learned_models_are_ranked_with_the_formulas() -> None:
    from app.data_operations.regression_dialog import _KIND

    assert all(_KIND[name] == kind for name, (kind, _settings) in af.autofit_learned.MODELS.items())
    groups = (*af.DEFAULT_GROUPS, af.LEARNED)
    for score in af.SCORES[:2]:  # a law keeps its formula, as it did without them
        for seed in range(3):
            result = af.autofit(X, 5 * np.exp(-0.6 * X) + 1 + _noise(0.05, seed), groups=groups, score=score)
            assert _best(result).name == "Exponential decay"
    learned = [c for c in result.candidates if c.family == af.LEARNED]
    assert len(learned) == 5 and all(c.parameters is None and c.r2 > 0.8 for c in learned if "Isotonic" not in c.name)
    for sigma in (None, np.full(X.size, 0.2)):  # steps up and down are no formula's
        result = af.autofit(X, _steps(), sigma, groups=groups)
        assert _best(result).family == af.LEARNED
    assert np.isfinite(result.curve(result.suggested)["Fit"]).all()
    assert dict(af.autofit(X[:12], X[:12], groups=groups).skipped)["Random Forest"] == "too few points"


def test_cross_validation_scores_a_line_as_aicc_does() -> None:
    """The two scales agree: a line scored by points left out has nearly its AICc (Stone, 1977)."""
    gaps = []
    for seed in range(40):
        y = 2 + 3 * X + _noise(1.0, seed)
        folds = np.array_split(np.random.default_rng(seed).permutation(X.size), 10)
        out = np.empty(X.size)
        for fold in folds:
            rest = np.setdiff1d(np.arange(X.size), fold)
            out[fold] = np.polyval(np.polyfit(X[rest], y[rest], 1), X[fold])
        line = np.polyval(np.polyfit(X, y, 1), X)
        aicc = af.criterion(af.AICC, misfit=float(np.sum((y - line) ** 2)), points=100, parameters=2, weighted=False)
        gaps.append(100 * np.log(np.mean((y - out) ** 2)) + 2.0 - aicc)
    assert abs(np.mean(gaps)) < 1.0


def test_fine_fit_of_a_learned_model_opens_regression(qapp, repo) -> None:
    from app.data_operations.regression_dialog import SeriesRegressionDialog

    repo.import_dataframe(pd.DataFrame({"t": X, "signal": _steps(), "err": 1.0}), table_name="decay")
    from app.data_operations.autofit_dialog import AutofitDialog

    dialog = AutofitDialog(repo=repo, table="decay")
    dialog.revert_entries()
    dialog._parameter_form_spec.set_values({"groups": [af.LEARNED]})
    dialog.roles_widget.set_casting({"response": ["signal"], "factor": ["t"]})
    dialog.preview()
    _wait(qapp, dialog)
    dialog._ranking.selectRow([c.name for c in dialog._result.candidates].index("Support Vector (SVR)"))
    dialog.fine_fit()
    _wait(qapp, dialog)
    step, settings = dialog.next_request, dialog.next_settings
    assert step.operation == "Regression" and step.figure is None and dialog.created_figure_ids
    regression = SeriesRegressionDialog(repo=repo, figure_id=dialog.created_figure_ids[0])
    regression.revert_entries()
    regression.apply_settings(settings)
    assert regression.current_model() == "Support Vector (SVR)" and regression.parameter_values()["tune"]
    regression.reject()


def test_the_groups_are_a_list_with_buttons(qapp, repo) -> None:
    from app.data_operations.autofit_dialog import AutofitDialog

    dialog = AutofitDialog(repo=repo, table="decay")
    dialog.revert_entries()
    groups = dialog._parameter_form_spec.field("groups")
    every, none, common = groups.buttons
    every.click()
    assert dialog.parameter_values()["groups"] == list(af.GROUPS)
    none.click()
    assert dialog.parameter_values()["groups"] == []
    common.click()
    assert dialog.parameter_values()["groups"] == list(af.DEFAULT_GROUPS)
    every.click()
    dialog.reject()
    again = AutofitDialog(repo=repo, table="decay")  # remembered
    assert again.parameter_values()["groups"] == list(af.GROUPS)
    again.revert_entries()
    again.reject()


def test_the_fit_engine_agrees() -> None:
    y = 2 + 3 * X + _noise(1.0)
    line = next(c for c in af.autofit(X, y).candidates if c.name == "Linear")
    fit = fit_engine.fit_curve(lambda x, p: p[0] + p[1] * x, X, y, np.ones(2))
    assert line.params == pytest.approx(fit.params) and line.std == pytest.approx(fit.std)


# ----------------------------------------------------------------------
# Combined with a line
# ----------------------------------------------------------------------

_PEAK = np.exp(-0.5 * ((X - 6) / 0.7) ** 2)


@pytest.mark.parametrize(("curve", "noise", "name", "last"), [
    (2 + (1 + 0.6 * X) * np.sin(2 * X + 1), 0.3, "Sine × line", 0.6),
    (np.sin(2 * X + 1) + 20 * X, 0.2, "Sine + line", 20.0),  # a wave the slope hides
    (1.5 * _PEAK + 1 - 3 * X, 0.1, "Gaussian peak + line", -3.0),
    (0.5 + (1 + 4 * X) * np.exp(-0.8 * X), 0.03, "Exponential decay × line", 4.0),
    (5 * np.exp(-1.5 * X) + 0.3 * X + 1, 0.03, "Exponential decay + line", 0.3),
])
def test_a_model_combined_with_a_line_is_found(curve, noise, name, last) -> None:
    best = _best(af.autofit(X, curve + _noise(noise), combined=True))
    assert best.name == name and best.labels[-1] == "slope C"
    assert best.params[-1] == pytest.approx(last, rel=0.15)


def test_a_line_is_not_added_where_it_is_not_needed() -> None:
    for curve, noise, name in ((2 + 3 * X, 1.0, "Linear"), (4 * _PEAK + 1, 0.15, "Gaussian peak")):
        assert _best(af.autofit(X, curve + _noise(noise), combined=True)).name == name


def test_the_terms_a_model_already_holds_are_left_out() -> None:
    def params(name: str, form: str, **near: float) -> list[str]:
        return combined.combine(library.get(name), form, X, near)["params"]

    # A + B f(x) + C x f(x), each term its own.
    assert params("Gaussian peak", combined.TIMES, mu=5.0) == ["A", "mu", "sigma", "offset", "C"]
    # B log(A x) holds a constant; (x / eta)^(beta - 1) a size.
    assert "offset" not in params("Temkin", combined.PLUS)
    assert "A" not in params("Weibull hazard", combined.TIMES, beta=2.0, eta=5.0)
    # Two amplitudes of its own: no third.
    assert params("Double exponential decay", combined.TIMES, k2=0.3) == ["A1", "k1", "A2", "k2", "offset", "C"]
    for name in ("Reciprocal", "Curie-Weiss law"):  # x / x is the constant already there
        with pytest.raises(ValueError, match="adds nothing"):
            params(name, combined.TIMES, theta=-3.0, Tc=-3.0)


def test_fine_fit_of_a_combination_keeps_its_formula_in_the_project(qapp, repo) -> None:
    from app.data_operations import sympy_store
    from app.data_operations.fit_dialog import SeriesFitDialog

    dialog = _ranked(qapp, repo, combined=True)
    row = next(i for i, c in enumerate(dialog._result.candidates) if c.entry is not None and not c.problem)
    dialog._ranking.selectRow(row)
    picked = dialog._result.candidates[row]
    assert sympy_store.rows(repo) == []  # nothing before it is asked for
    dialog.fine_fit()
    _wait(qapp, dialog)
    (stored,) = sympy_store.rows(repo)
    settings = dialog.next_settings
    assert settings["fit"]["model"] == stored["function_name"] and settings["fit"]["stored"]

    fit = SeriesFitDialog(repo=repo, figure_id=dialog.created_figure_ids[0])
    fit.revert_entries()
    fit.source_table_radio.setChecked(True)
    fit.table_source.set_spec("decay", "t", ["signal"])
    fit.apply_settings(settings)
    assert fit._collect_params_from_table()[0] == pytest.approx(picked.params)
    assert fit.prepare_job(optimise=True).run().params == pytest.approx(picked.params, rel=1e-2)
    fit.reject()
