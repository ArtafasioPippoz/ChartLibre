"""An applied fit records its model and setup: model= by script, run again and the copied code make the same fit."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app import analysis_api
from app.data.sqlite_repo import SqliteRepo
from app.data_operations.fit_dialog.dialog import SeriesFitDialog


@pytest.fixture
def project(qapp, tmp_path):
    repo = SqliteRepo(db_path=tmp_path / "f.dhub")
    x = np.linspace(0.0, 4.0, 50)
    noise = 0.05 * np.sin(23.0 * x)
    repo.import_dataframe(pd.DataFrame({"x": x, "y": 2.0 * np.exp(0.7 * x) + 1.0 + noise,
                                        "z": 3.0 * np.exp(0.5 * x) + 1.0 - noise}),
                          table_name="growth", normalize_columns=False)
    yield repo
    repo.close()


def _run(repo, y=("y",), **options):
    return analysis_api.run_analysis(repo, "Fit Curve", "growth", {"x": ["x"], "y": list(y)}, **options)


def _curves(repo, record):
    """The fitted curves *record* drew, as their series read them: the function with the fitted parameters, or
    the table of a model that is none (several peaks)."""
    axes = list(dict.fromkeys(int(item["axis_id"]) for item in record.results))
    series = [s for axis in axes for s in repo.get_series(axis) if str(s["name"]).startswith("Fit: ")]
    return [repo.query_df(f'SELECT x, y FROM ({s["sql_query"]}) ORDER BY x, y') for s in series]


def _again(repo, record, how):
    """*record* made again, by "Run again" or by its copied code; the new record."""
    if how == "run_again":
        outcome, = analysis_api.run_records(repo, [record])
        assert not isinstance(outcome, analysis_api.AnalysisError), outcome
    else:
        analyse = analysis_api.make_callables(lambda: repo)[0]
        outcome = eval(analysis_api.record_call(record, repo if how == "code" else None), {"Analysis": analyse})
    return repo.operations()[-1], outcome


def test_model_selects_a_catalogue_model(project) -> None:
    result = _run(project, model="Exponential growth")
    record = project.operations()[-1]
    assert record.parameters["model"] == "Exponential growth"
    assert record.entries["fit_setup"]["optimise"] is True
    assert "model='Exponential growth'" in analysis_api.record_call(record, project)
    assert "Exponential growth" in result.report_text


def test_an_unknown_model_is_an_error(project) -> None:
    with pytest.raises(analysis_api.AnalysisError, match="not one of Fit Curve's models"):
        _run(project, model="No such model")
    assert not project.operations()


@pytest.mark.parametrize("how", ["run_again", "code", "code_without_repo"])
@pytest.mark.parametrize("model,y", [("Exponential growth", ("y",)), ("Multi Gaussian (2)", ("y",)),
                                     ("Exponential growth", ("y", "z"))])
def test_the_same_fit_again(project, how, model, y) -> None:
    result = _run(project, y=y, model=model)
    first = project.operations()[-1]
    assert first.parameters["model"] == model
    before = _curves(project, first)
    second, _outcome = _again(project, first, how)
    assert second.id != first.id and second.parameters["model"] == model
    assert second.entries["fit_setup"] == first.entries["fit_setup"]
    after = _curves(project, second)
    assert len(after) == len(before) == len(first.results)
    for old, new in zip(before, after):
        np.testing.assert_allclose(new.to_numpy(float), old.to_numpy(float), rtol=1e-9)


def _window(repo) -> SeriesFitDialog:
    dialog, _name, _roles = analysis_api._filled_dialog(
        repo, "Fit Curve", "growth", {"x": ["x"], "y": ["y"]}, None, "", "new_figure", lambda: None)
    return dialog


@pytest.mark.parametrize("fitted", [True, False])
def test_what_the_window_applied_is_what_runs_again(project, qapp, fitted, monkeypatch) -> None:
    """Typed starting values, a bound, a fixed parameter and another algorithm; fitted, or only drawn."""
    dialog = _window(project)
    try:
        assert dialog.select_model("Exponential growth")
        rows = dialog._params_table.rowCount()
        for row in range(rows):
            dialog._params_table.item(row, 1).setText("1.5" if row else "2.5")
        dialog._params_table.item(0, 2).setText("0")
        dialog._get_fix_checkbox(rows - 1).setChecked(True)
        dialog._combo_loss.setCurrentIndex(dialog._combo_loss.findData("soft_l1"))
        dialog._max_nfev_edit.setText("500")
        if fitted:
            monkeypatch.setattr(type(dialog), "_runs_in_background", lambda self: False)
            dialog.run_before_ok()
            while dialog.job_running:
                qapp.processEvents()
        dialog.ok()
        while dialog.job_running:
            qapp.processEvents()
    finally:
        dialog.close()
        analysis_api._drop_scratch(project, dialog)
    first = project.operations()[-1]
    setup = first.entries["fit_setup"]
    assert setup["optimise"] is fitted
    assert [row[1] for row in setup["table"]][0] == "0.0" and setup["table"][-1][3] is True
    if fitted:
        assert setup["table"][0][0] == "2.5"  # where the fit started, not where it ended
    assert (setup["loss"], setup["max_nfev"]) == ("soft_l1", "500")
    before = _curves(project, first)[0]
    second, _outcome = _again(project, first, "code")
    assert second.entries["fit_setup"] == setup
    np.testing.assert_allclose(_curves(project, second)[0].to_numpy(float),
                               before.to_numpy(float), rtol=1e-9)


def test_a_result_and_a_saved_function_keep_the_setup(project, tmp_path) -> None:
    _run(project, model="Exponential growth")
    record = project.operations()[-1]
    analyse = analysis_api.make_callables(lambda: project)[0]
    namespace = {"Analysis": analyse}
    exec(analysis_api.function_code("growth_fit", record), namespace)
    result = namespace["growth_fit"]()
    assert project.operations()[-1].entries["fit_setup"] == record.entries["fit_setup"]
    saved = tmp_path / "fit.json"
    result.save(saved)
    analysis_api.run_settings(project, analysis_api.load_settings(saved))
    assert project.operations()[-1].parameters["model"] == "Exponential growth"
    result.rerun()
    assert project.operations()[-1].entries["fit_setup"] == record.entries["fit_setup"]


def test_a_fit_recorded_without_its_model_is_not_run_as_linear(project) -> None:
    from dataclasses import replace

    _run(project)
    record = project.operations()[-1]
    old = replace(record, parameters={k: v for k, v in record.parameters.items() if k != "model"},
                  entries={k: v for k, v in record.entries.items() if k != "fit_setup"})
    assert analysis_api.record_call(old, project) is None
    assert "without the model" in analysis_api.history_code([old], project)
    outcome, = analysis_api.run_records(project, [old])
    assert isinstance(outcome, analysis_api.AnalysisError)
    assert len(project.operations()) == 1


@pytest.mark.parametrize("mode", ["shared", "separate"])
def test_a_global_fits_layout_runs_again(project, qapp, mode) -> None:
    dialog, _name, _roles = analysis_api._filled_dialog(
        project, "Fit Curve", "growth", {"x": ["x"], "y": ["y", "z"]}, None, "Exponential growth", "new_figure",
        lambda: None)
    try:
        if mode == "shared":
            dialog._set_shared(1, True)
        else:
            dialog._fit_mode_combo.setCurrentIndex(1)
        dialog.run_before_ok()
        while dialog.job_running:
            qapp.processEvents()
        dialog.ok()
        while dialog.job_running:
            qapp.processEvents()
    finally:
        dialog.close()
        analysis_api._drop_scratch(project, dialog)
    first = project.operations()[-1]
    assert first.entries["fit_setup"]["optimise"] is True
    before = _curves(project, first)
    second, _outcome = _again(project, first, "run_again")
    assert second.entries["fit_setup"] == first.entries["fit_setup"]
    for old, new in zip(before, _curves(project, second), strict=True):
        np.testing.assert_allclose(new.to_numpy(float), old.to_numpy(float), rtol=1e-9)
