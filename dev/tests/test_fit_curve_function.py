"""Fit Curve's result is the chosen function with the fitted parameters (issue #44): the curve a series of the
function, evaluated by SQLite at each draw, and no hidden table unless a band or a chart of the rows asks for one."""
from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from app.data.sqlite_repo import SqliteRepo
from app.data_operations import sympy_store
from app.data_operations.fit_dialog import SeriesFitDialog
from app.utils.logger import applogger

X = np.linspace(0.0, 6.0, 40)


@pytest.fixture
def setting(qapp, tmp_db_path: Path) -> Iterator[tuple[SqliteRepo, int, SeriesFitDialog]]:
    for suffix in (".dhub", ".dhub-wal", ".dhub-shm"):
        tmp_db_path.with_suffix(suffix).unlink(missing_ok=True)
    repo = SqliteRepo(db_path=tmp_db_path)
    frame = pd.DataFrame({"x": X, "y": 4.0 * np.exp(-0.7 * X) + 1.0})
    repo.import_dataframe(frame, table_name="decay", normalize_columns=False)
    figure_id = repo.create_figure_descriptor(name="Fit")
    axis_id = repo.create_axis_descriptor(figure_id=figure_id, axis_index=0, chart_type="Scatter Plot",
                                          title="decay", x_label="x", y_label="y", options={})
    repo.create_series_descriptor(axis_id=axis_id, series_index=0, name="decay",
                                  sql_query='SELECT "x", "y" FROM "decay"', roles={"x": "x", "y": "y"}, style={})
    dialog = SeriesFitDialog(repo=repo, figure_id=figure_id, parent=None)
    dialog.series_selector.reload(select_all_series=True)
    yield repo, axis_id, dialog
    dialog.close()
    repo.close()
    applogger.set_status_bar(None)


def test_the_curve_is_the_library_function_with_the_fitted_parameters(setting) -> None:
    repo, axis_id, dialog = setting
    assert dialog.select_model("Exponential decay")
    dialog.chart_form.set_values({chart: False for chart in ("residual_chart", "fit_vs_measured_chart",
                                                              "prediction_band", "confidence_band")})
    dialog.on_estimate_initial_values()
    dialog.evaluate(dialog._after_fit, background=False, optimise=True)
    tables_before = set(repo.list_user_tables(include_internal=True)["Table"])
    result = dialog.compute_results()[0]
    assert result.source_sql and result.stored is not None
    result.apply(dialog, axis_id)

    name = result.stored["function_name"]
    assert sympy_store.get(repo, name) is not None  # the library's function, copied into the project
    curve = [s for s in repo.get_series(axis_id) if "chartlibre_function" in str(s["sql_query"])]
    assert curve  # (the Fit's preview besides, until the window closes)
    assert set(repo.list_user_tables(include_internal=True)["Table"]) == tables_before  # no table written
    drawn = repo.query_df(curve[-1]["sql_query"])
    np.testing.assert_allclose(result.params, [4.0, 0.7, 1.0], rtol=1e-4)
    np.testing.assert_allclose(drawn["y"].to_numpy(float), 4.0 * np.exp(-0.7 * drawn["x"].to_numpy(float)) + 1.0,
                               rtol=1e-4)
    assert drawn["x"].min() == pytest.approx(X.min()) and drawn["x"].max() == pytest.approx(X.max())


def test_a_band_still_reads_a_table(setting) -> None:
    repo, axis_id, dialog = setting
    assert dialog.select_model("Exponential decay")
    dialog.chart_form.set_values({"residual_chart": False, "fit_vs_measured_chart": False,
                                  "prediction_band": False, "confidence_band": True})
    dialog.on_estimate_initial_values()
    dialog.evaluate(dialog._after_fit, background=False, optimise=True)
    result = dialog.compute_results()[0]
    result.apply(dialog, axis_id)
    queries = [str(s["sql_query"]) for s in repo.get_series(axis_id)]
    assert any("chartlibre_function" in q for q in queries)  # the curve, the function
    assert any("ci_low" in q for q in queries)  # the band, its table



def test_the_bands_are_at_the_level_asked_for(setting, monkeypatch) -> None:
    from app.analysis import fit

    dialog, asked, band = setting[2], [], fit.confidence_band
    monkeypatch.setattr(fit, "confidence_band", lambda *a, **k: asked.append(k["level"]) or band(*a, **k))
    assert dialog.select_model("Exponential decay")
    dialog.on_estimate_initial_values()
    for level in (95.0, 68.0):
        dialog.chart_form.set_values({"confidence_band": True, "prediction_band": False, "band_level": level})
        dialog.evaluate(dialog._after_fit, background=False, optimise=True)
        result = dialog.compute_results()[0]
        assert set(asked) == {level / 100.0}  # the data are exact, so the bands have no width to compare
        asked.clear()
        names = [spec.name for spec in dialog.result_series_specs(setting[1], "t", result)]
        assert any(name.startswith(f"{level:g}% confidence band") for name in names)


def test_a_translated_model_name_is_still_its_function(setting, monkeypatch) -> None:
    """In Italian the list shows "Decadimento esponenziale": the job's name is that label, the function the
    library's own - it was a table (issue #44)."""
    repo, axis_id, dialog = setting
    assert dialog.select_model("Exponential decay")
    monkeypatch.setattr(type(dialog), "_model_name", lambda self: "Decadimento esponenziale")
    import app.data_operations.fit_dialog.dialog as module
    monkeypatch.setattr(module, "_", lambda text: "Decadimento esponenziale" if text == "Exponential decay" else text)
    dialog.on_estimate_initial_values()
    dialog.evaluate(dialog._after_fit, background=False, optimise=True)
    result = dialog.compute_results()[0]
    assert result.source_sql and result.stored["function_name"] == "Exponential_decay"


def test_a_multi_peak_curve_is_a_function_of_the_project(setting) -> None:
    """The multi-peak panel writes a SymPy expression: its curve the project's function Multi_Gaussian_2."""
    repo, axis_id, dialog = setting
    dialog._multi_family_combo.setCurrentText("Gaussian")
    dialog._multi_count_spin.setValue(2)
    dialog._multi_tie_width.setChecked(True)
    dialog.on_multi_peak()
    result = dialog.compute_results()[0]  # the table's starting values, drawn
    assert result.source_sql and result.stored["function_name"] == "Multi_Gaussian_2"
    assert result.stored["symbols"] == "A1,c1,A2,c2,w,offset"
    result.apply(dialog, axis_id)
    curve = next(s for s in repo.get_series(axis_id) if "Multi_Gaussian_2" in str(s["sql_query"]))
    drawn = repo.query_df(curve["sql_query"])
    from app.analysis.fit import multi_peak_model

    model = multi_peak_model("Gaussian", 2, tie_width=True)
    np.testing.assert_allclose(drawn["y"], model(drawn["x"].to_numpy(float), result.params), rtol=1e-12)


def test_the_models_are_sympy_functions_only(setting) -> None:
    from app.functions import library

    _repo, _axis_id, dialog = setting
    # The installed packs' models, whatever is installed here, are classes with a file: test_materials_pack.
    names = [model["name"] for models in dialog._catalog_data().values() for model in models if not model.get("path")]
    assert "Voigt peak" in names and "Sample user linear" not in names and "Sample user plane" not in names
    assert all(library.get(name)["kind"] == "expression" for name in names)


def test_a_dated_x_is_still_a_function_drawn_at_its_dates(qapp, tmp_db_path: Path) -> None:
    """Stock prices over dates: the fit runs on seconds since the epoch, the function too, and the series turns
    its x back into dates - it was a table (_curva)."""
    for suffix in (".dhub", ".dhub-wal", ".dhub-shm"):
        tmp_db_path.with_suffix(suffix).unlink(missing_ok=True)
    repo = SqliteRepo(db_path=tmp_db_path)
    dates = pd.date_range("2015-01-01", periods=60, freq="D")
    days = np.arange(60.0)
    frame = pd.DataFrame({"date": dates.strftime("%Y-%m-%d"), "close": 100.0 + 0.5 * days})
    repo.import_dataframe(frame, table_name="prices", normalize_columns=False)
    figure_id = repo.create_figure_descriptor(name="Stock")
    axis_id = repo.create_axis_descriptor(figure_id=figure_id, axis_index=0, chart_type="Time Series",
                                          title="prices", x_label="date", y_label="close", options={})
    repo.create_series_descriptor(axis_id=axis_id, series_index=0, name="AAPL",
                                  sql_query='SELECT "date" AS x, "close" AS y FROM "prices"',
                                  roles={"x": "x", "y": "y"}, style={})
    dialog = SeriesFitDialog(repo=repo, figure_id=figure_id, parent=None)
    try:
        dialog.series_selector.reload(select_all_series=True)
        assert dialog.select_model("Linear")
        dialog.chart_form.set_values({chart: False for chart in ("residual_chart", "fit_vs_measured_chart",
                                                                  "prediction_band", "confidence_band")})
        dialog.on_estimate_initial_values()
        dialog.evaluate(dialog._after_fit, background=False, optimise=True)
        tables_before = set(repo.list_user_tables(include_internal=True)["Table"])
        result = dialog.compute_results()[0]
        assert result.source_sql
        result.apply(dialog, axis_id)
        assert set(repo.list_user_tables(include_internal=True)["Table"]) == tables_before
        curve = [s for s in repo.get_series(axis_id) if "chartlibre_function" in str(s["sql_query"])]
        drawn = repo.query_df(curve[-1]["sql_query"])
        x = pd.to_datetime(drawn["x"])
        assert x.min() == dates.min() and x.max() == dates.max()
        expected = 100.0 + 0.5 * ((x - dates.min()) / pd.Timedelta(days=1)).to_numpy(float)
        np.testing.assert_allclose(drawn["y"].to_numpy(float), expected, rtol=1e-6)
    finally:
        dialog.close()
        repo.close()
        applogger.set_status_bar(None)


def test_estimating_with_no_series_checked_says_so_without_a_traceback(setting, monkeypatch, caplog) -> None:
    import logging

    import app.data_operations.fit_dialog.dialog as module

    _repo, _axis_id, dialog = setting
    assert dialog.select_model("Exponential decay")
    dialog.series_selector.reload(select_all_series=False)
    assert not dialog.series_selector.selected_series()
    shown = []
    monkeypatch.setattr(module, "show_message", lambda _parent, key, **kwargs: shown.append((key, str(kwargs["error"]))))
    with caplog.at_level(logging.WARNING, logger="chartlibre"):
        dialog.on_estimate_initial_values()
    assert shown == [("series.estimate_failed", "Select one source series in the Data panel.")]
    assert not [record for record in caplog.records if record.levelno >= logging.ERROR or record.exc_info]
