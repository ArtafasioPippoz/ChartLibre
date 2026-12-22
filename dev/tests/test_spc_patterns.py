"""Advanced SPC, troubleshooting: trend, changes of level, cycles and what repeats with the calendar."""
from __future__ import annotations

import numpy as np
import pandas as pd

from app.analysis import spc_patterns as pat
from app.analysis import spc_study as spc


def _run(values: np.ndarray, timed: bool = True) -> pat.Patterns:
    frame = pd.DataFrame({"t": pd.date_range("2026-03-02", periods=values.size, freq="h").astype(str),
                          "x": values})
    sources, _notes = spc.split_sources(frame, "x", time="t" if timed else "")
    return pat.patterns(spc.study(sources), timed=timed)


def _said(found: pat.Patterns) -> str:
    return "; ".join(text.format(**values) for text, values in found.machines[0].findings)


def _noise(n: int = 240) -> np.ndarray:
    return np.random.default_rng(11).normal(10, 1, n)


def test_noise_is_left_alone():
    assert _said(_run(_noise())) == ""


def test_a_step_is_found_where_it_is():
    values = _noise()
    values[150:] += 3
    found = _run(values)

    assert "the level moved from" in _said(found) and "2026-03-08 06:00" in _said(found)
    assert pat.change_points(values) == [150]


def test_a_daily_cycle_is_a_cycle_and_depends_on_the_hour():
    values = _noise() + 3 * np.sin(2 * np.pi * np.arange(240) / 24)
    found = _run(values)

    said = _said(found)
    assert "a cycle about every 24 points" in said and "depends on the hour" in said
    assert "not random" in said and "follows the one before" in said
    assert found.strongest in {"Hour", "Shift"}
    # The calendar heatmap: a mean for each weekday and hour that has values, and what is behind it.
    heat = found.heat
    assert list(heat.columns) == ["Weekday", "Hour", "Mean", "Count"] and heat["Count"].sum() == 240
    assert heat["Hour"].nunique() == 24 and heat["Mean"].max() - heat["Mean"].min() > 3
    assert len(found.acf) == pat.ACF_LAGS and len(found.cusum) == 240


def test_a_drift_is_a_trend():
    assert "a trend of" in _said(_run(_noise() + np.linspace(0, 4, 240), timed=False))


def test_a_short_record_is_said_to_be_short():
    found = _run(np.arange(6.0))

    assert found.tests.empty and "Fewer than" in found.machines[0].notes[0][0]
