"""Advanced SPC, troubleshooting: season and remainder, residuals, spread, common causes, odd data."""
from __future__ import annotations

import numpy as np
import pandas as pd

from app.analysis import spc_process as proc
from app.analysis import spc_study as spc


def _run(columns: dict[str, np.ndarray], freq: str = "h") -> proc.Process:
    size = len(next(iter(columns.values())))
    moments = pd.date_range("2026-03-02", periods=size, freq=freq).astype(str)
    frame = pd.DataFrame([(name, t, v) for name, values in columns.items() for t, v in zip(moments, values)],
                         columns=["m", "t", "x"])
    sources, _notes = spc.split_sources(frame, "x", source="m", time="t")
    return proc.process(spc.study(sources), timed=True)


def _said(items) -> str:
    return "; ".join(text.format(**values) for text, values in items)


def _noise(seed: int = 5, n: int = 240) -> np.ndarray:
    return np.random.default_rng(seed).normal(10, 1, n)


def test_independent_noise_says_nothing():
    found = _run({"A": _noise(5), "B": _noise(6)})

    assert _said(found.machines[0].process) == "" and _said(found.machines[0].data) == ""
    assert "No two machines move together" in _said(found.together)


def test_a_daily_season_is_taken_out():
    found = _run({"A": _noise() + 4 * np.sin(2 * np.pi * np.arange(240) / 24)})

    assert "a season of 24 points" in _said(found.machines[0].process)
    assert len(found.remainder) == 240 and found.remainder["Signal"].notna().sum() < 12


def test_autocorrelated_values_get_a_residual_chart():
    noise = _noise() - 10
    values = np.zeros(240)
    for i in range(1, 240):
        values[i] = 0.8 * values[i - 1] + noise[i]
    found = _run({"A": values})

    assert "AR(1)" in _said(found.machines[0].process)
    assert found.residual["Signal"].notna().sum() < 8


def test_a_shared_cause_and_a_widening_spread():
    shared = _noise(1) - 10
    widening = _noise(2)
    widening = 10 + (widening - 10) * np.linspace(0.3, 3, 240)
    found = _run({"A": _noise(3) + shared, "B": _noise(4) + shared, "C": widening})

    assert "A and B move together" in _said(found.together)
    assert "spread" in _said(found.machines[2].process)


def test_coarse_stuck_and_gapped_data_are_said():
    values = np.round(_noise(n=60))
    values[10:18] = 10
    moments = pd.date_range("2026-03-02", periods=60, freq="h").to_series()
    moments.iloc[30:] += pd.Timedelta(days=2)
    frame = pd.DataFrame({"t": moments.astype(str).to_numpy(), "x": values})
    sources, _notes = spc.split_sources(frame, "x", time="t")
    said = _said(proc.process(spc.study(sources), timed=True).machines[0].data)

    assert "different values" in said and "times in a row" in said and "1 gaps in time" in said
    assert proc.two_populations(np.r_[_noise(7, 80), _noise(8, 80) + 6])


def test_holes_and_doubles_are_said_before_the_chart():
    frame = pd.DataFrame({"t": ["2026-03-02 01:00", "2026-03-02 01:00", "2026-03-02 02:00", None],
                          "x": [1.0, 2.0, np.nan, 3.0]})
    sources, _notes = spc.split_sources(frame, "x", time="t")
    said = _said(proc.data_checks(spc.study(sources), frame, measure="x", time="t"))

    assert "1 rows have no x" in said and "1 rows have no t" in said and "repeat a moment" in said
