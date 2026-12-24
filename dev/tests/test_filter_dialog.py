"""The Filtering dialog end to end (the arithmetic is in test_analysis_filtering.py)."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.data.sqlite_repo import SqliteRepo
from app.data_operations.filter_dialog import FILTER_ANALYTIC, FILTER_DETREND, FILTER_IIR, SeriesFilterDialog

FS = 200.0
T = np.arange(0.0, 10.0, 1.0 / FS)
LOW_TONE = np.sin(2 * np.pi * 2.0 * T)
HIGH_TONE = np.sin(2 * np.pi * 40.0 * T)
MIXED = LOW_TONE + HIGH_TONE
EDGE = slice(150, -150)  # away from the filters' settling transients


# ----------------------------------------------------------------------
# The dialog, end to end
# ----------------------------------------------------------------------


@pytest.fixture
def figure_with_mixed_signal(repo: SqliteRepo):
    repo.import_dataframe(
        pd.DataFrame({"t": T, "signal": MIXED}),
        table_name="sig", normalize_columns=False,
    )
    figure_id = int(repo.create_figure_descriptor(name="F", nrows=1, ncols=1))
    axis_id = int(
        repo.create_axis_descriptor(
            figure_id=figure_id, axis_index=0, chart_type="Scatter Plot",
            title="mix", x_label="t", y_label="y", options={},
        )
    )
    repo.create_series_descriptor(
        axis_id=axis_id, series_index=0, name="mix",
        sql_query="SELECT t, signal FROM sig",
        roles={"x": "t", "y": "signal"}, style={},
    )
    return figure_id, axis_id


def test_the_dialog_applies_an_iir_lowpass(
    qapp, repo: SqliteRepo, figure_with_mixed_signal
) -> None:
    figure_id, axis_id = figure_with_mixed_signal
    dialog = SeriesFilterDialog(repo=repo, figure_id=figure_id)
    try:
        dialog.model_combo.setCurrentText(FILTER_IIR)
        dialog._parameter_form_spec.set_values({"cutoff1": 10.0})

        results = dialog.compute_results()
        assert len(results) == 1
        assert results[0].y[EDGE] == pytest.approx(LOW_TONE[EDGE], abs=0.05)

        assert dialog.apply() is True
    finally:
        dialog.close()

    series = repo.get_series(axis_id) or []
    names = {str(row["name"]) for row in series}
    assert any("IIR" in name for name in names)




# ----------------------------------------------------------------------
# The default cutoff follows fs
# ----------------------------------------------------------------------
@pytest.fixture
def dated_series(repo: SqliteRepo):
    """A daily series dated in text, the way SQLite hands dates back: fs
    comes out near 1e-5 per second, so the old fixed default cutoff of 1
    was far above Nyquist and Preview failed."""
    days = pd.date_range("2024-01-01", periods=400, freq="D")
    values = np.sin(2 * np.pi * np.arange(400) / 100.0) + 0.5 * np.sin(2 * np.pi * np.arange(400) / 3.0)
    repo.import_dataframe(
        pd.DataFrame({"day": days.strftime("%Y-%m-%d"), "value": values}),
        table_name="daily", normalize_columns=False,
    )
    figure_id = int(repo.create_figure_descriptor(name="D", nrows=1, ncols=1))
    axis_id = int(repo.create_axis_descriptor(
        figure_id=figure_id, axis_index=0, chart_type="Scatter Plot",
        title="daily", x_label="day", y_label="value", options={},
    ))
    repo.create_series_descriptor(
        axis_id=axis_id, series_index=0, name="daily",
        sql_query="SELECT day, value FROM daily",
        roles={"x": "day", "y": "value"}, style={},
    )
    return figure_id, values


def test_the_untouched_cutoff_works_on_a_series_dated_in_seconds(
    qapp, repo: SqliteRepo, dated_series
) -> None:
    figure_id, values = dated_series
    dialog = SeriesFilterDialog(repo=repo, figure_id=figure_id)
    try:
        dialog.model_combo.setCurrentText(FILTER_IIR)
        assert dialog.parameter_values()["cutoff1"] == 0.0  # Auto - nobody typed anything

        result = dialog.compute_results()[0]
        fs = float(result.metadata["fs"])
        assert fs == pytest.approx(1.0 / 86400.0, rel=1e-3)
        assert float(result.metadata["cutoff"]) == pytest.approx(0.1 * fs)
        # A tenth of fs keeps the 100-day wave and drops the 3-day one.
        slow = np.sin(2 * np.pi * np.arange(400) / 100.0)
        assert result.y[100:-100] == pytest.approx(slow[100:-100], abs=0.15)
    finally:
        dialog.close()


def test_a_band_is_automatic_too_and_a_typed_cutoff_is_respected(
    qapp, repo: SqliteRepo, figure_with_mixed_signal
) -> None:
    figure_id, _axis_id = figure_with_mixed_signal
    dialog = SeriesFilterDialog(repo=repo, figure_id=figure_id)
    try:
        dialog.model_combo.setCurrentText(FILTER_IIR)
        dialog._parameter_form_spec.set_values({"response": "bandpass"})
        band = dialog.compute_results()[0]
        assert band.metadata["cutoff"] == f"{0.1 * FS:g} - {0.25 * FS:g}"

        dialog._parameter_form_spec.set_values({"response": "lowpass"})
        dialog._parameter_form_spec.set_values({"cutoff1": 10.0})
        assert dialog.compute_results()[0].metadata["cutoff"] == 10.0
    finally:
        dialog.close()


# ----------------------------------------------------------------------
# Threshold, strength and the analytic signal's settings
# ----------------------------------------------------------------------
def _shown(dialog: SeriesFilterDialog) -> set[str]:
    values = {**dialog.parameter_values(), "model": dialog.current_model()}
    return {param.name for param in dialog.PARAMS if param.is_visible(values)}


def test_every_operation_has_a_setting_for_how_much_it_does(
    qapp, repo: SqliteRepo, figure_with_mixed_signal
) -> None:
    dialog = SeriesFilterDialog(repo=repo, figure_id=figure_with_mixed_signal[0])
    try:
        dialog.model_combo.setCurrentText(FILTER_IIR)
        assert {"threshold", "strength"} <= _shown(dialog)
        dialog._parameter_form_spec.set_values({"response": "bandstop"})
        assert "threshold" not in _shown(dialog)
        dialog.model_combo.setCurrentText(FILTER_DETREND)
        assert _shown(dialog) == {"detrend", "strength"}
        dialog.model_combo.setCurrentText(FILTER_ANALYTIC)
        assert "faint" not in _shown(dialog) and "strength" not in _shown(dialog)
        dialog._parameter_form_spec.set_values({"analytic": "frequency"})
        assert {"center", "carrier_low", "carrier_high", "average", "faint"} <= _shown(dialog)
    finally:
        dialog.close()


def test_half_the_strength_leaves_half_of_what_the_filter_takes_out(
    qapp, repo: SqliteRepo, figure_with_mixed_signal
) -> None:
    dialog = SeriesFilterDialog(repo=repo, figure_id=figure_with_mixed_signal[0])
    try:
        dialog.model_combo.setCurrentText(FILTER_IIR)
        dialog._parameter_form_spec.set_values({"cutoff1": 10.0, "strength": 50.0})
        result = dialog.compute_results()[0]
        assert result.y[EDGE] == pytest.approx((LOW_TONE + 0.5 * HIGH_TONE)[EDGE], abs=0.05)
        assert result.metadata["strength"] == "50 %"
    finally:
        dialog.close()


def test_the_frequency_of_one_tone_goes_on_an_axis_of_its_own(
    qapp, repo: SqliteRepo, figure_with_mixed_signal
) -> None:
    figure_id, axis_id = figure_with_mixed_signal
    dialog = SeriesFilterDialog(repo=repo, figure_id=figure_id)
    try:
        dialog.model_combo.setCurrentText(FILTER_ANALYTIC)
        assert dialog.destination_chosen() == dialog.DEST_SAME_AXIS  # an envelope is in the signal's units
        dialog._parameter_form_spec.set_values({"analytic": "frequency", "carrier_low": 30.0, "carrier_high": 50.0})
        dialog.parameters_changed()
        assert dialog.destination_chosen() == dialog.DEST_NEW_AXIS

        result = dialog.compute_results()[0]
        assert result.y[EDGE] == pytest.approx(40.0, abs=0.2)
        assert result.metadata["carrier"] == "30 - 50"
        assert "40 cycles per unit of x" in dialog.how_to_read([result])[0]
        assert dialog.apply() is True
    finally:
        dialog.close()

    assert [row["name"] for row in repo.get_series(axis_id)] == ["mix"]
    assert len(repo.load_figure_descriptor(figure_id).axes) == 2
