"""Cointegration, VECM, the Theta method and MSTL in the Time Series engine."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.analysis import time_series as tsa


def _pair(n: int = 300) -> pd.DataFrame:
    """Two series that wander together: y = 2 x + noise."""
    rng = np.random.default_rng(12)
    x = np.cumsum(rng.normal(0, 1, n))
    return pd.DataFrame({"x": x, "y": 2 * x + rng.normal(0, 0.5, n)})


def test_cointegrated_series_are_seen_and_forecast_by_vecm() -> None:
    result = tsa.analyse(_pair(), "y", model=tsa.VECM, input="x", season=0, horizon=5)
    assert result.summary["Cointegration with the input, Engle-Granger p-value"] < 0.01
    weight = result.parameters.set_index("Term")["Estimate"]["beta (input's weight)"]
    assert weight == pytest.approx(-2.0, abs=0.1)
    assert len(result.forecast) == 5 and result.summary["RMSE of residuals"] < 3.0


def test_vecm_needs_the_input() -> None:
    with pytest.raises(ValueError, match="input"):
        tsa.analyse(_pair(), "y", model=tsa.VECM, season=0)


def test_theta_follows_a_seasonal_trend() -> None:
    t = np.arange(120)
    frame = pd.DataFrame({"y": 0.5 * t + 10 * np.sin(2 * np.pi * t / 12) + 100})
    result = tsa.analyse(frame, "y", model=tsa.THETA, season=12, horizon=12)
    later = np.arange(120, 132)
    truth = 0.5 * later + 10 * np.sin(2 * np.pi * later / 12) + 100
    assert np.abs(result.forecast["Forecast"].to_numpy() - truth).max() < 6.0


def test_two_seasons_are_split() -> None:
    t = np.arange(600)
    frame = pd.DataFrame({"y": 5 * np.sin(2 * np.pi * t / 12) + 3 * np.sin(2 * np.pi * t / 50)})
    rows = tsa.analyse(frame, "y", model=tsa.NONE, season=12, second_season=50).rows
    assert rows["Seasonal"].std() == pytest.approx(5 / np.sqrt(2), abs=0.5)
    assert rows["Seasonal 50"].std() == pytest.approx(3 / np.sqrt(2), abs=0.5)
