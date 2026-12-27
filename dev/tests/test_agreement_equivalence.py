"""Kappa, equivalence (TOST) and proportion intervals (app.analysis.statistics), and their place in Statistics."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from scipy import stats

from app.analysis import statistics as st


def test_kappa_of_a_worked_table() -> None:
    # 50 subjects, two raters: observed 0.7, chance 0.5, kappa 0.4.
    table = pd.DataFrame([[20, 5], [10, 15]], index=["yes", "no"], columns=["yes", "no"])
    rows = st.agreement_measures(table)
    assert len(rows) == 1 and rows[0]["estimate"] == pytest.approx(0.4)
    assert rows[0]["low"] < 0.4 < rows[0]["high"]


def test_weighted_kappas_need_three_levels_and_the_same_levels() -> None:
    table = pd.DataFrame([[10, 2, 0], [1, 8, 3], [0, 2, 9]], index=list("abc"), columns=list("abc"))
    plain, linear, quadratic = (row["estimate"] for row in st.agreement_measures(table))
    assert plain < linear < quadratic
    assert st.agreement_measures(table.rename(columns={"a": "z"})) == []


def test_tost_is_the_larger_of_the_two_one_sided_t_tests() -> None:
    rng = np.random.default_rng(4)
    a, b = rng.normal(0.0, 1.0, 80), rng.normal(0.1, 1.0, 80)
    row = st.equivalence_tests(a, b, 0.5)[0]
    low = stats.ttest_ind(a + 0.5, b, equal_var=False, alternative="greater").pvalue
    high = stats.ttest_ind(a - 0.5, b, equal_var=False, alternative="less").pvalue
    assert row["pvalue"] == pytest.approx(max(low, high))
    paired = st.equivalence_tests(a, b, 0.5, paired=True)[0]
    assert paired["pvalue"] == pytest.approx(max(
        stats.ttest_1samp(a - b, -0.5, alternative="greater").pvalue,
        stats.ttest_1samp(a - b, 0.5, alternative="less").pvalue))


def test_proportion_intervals_only_for_zeros_and_ones() -> None:
    rows = {row["method"]: row for row in st.proportion_intervals([1] * 10 + [0] * 90)}
    assert rows["Wilson"]["low"] == pytest.approx(0.05523, abs=1e-4)
    assert rows["Wilson"]["high"] == pytest.approx(0.17437, abs=1e-4)
    assert rows["Clopper-Pearson (exact)"]["low"] == pytest.approx(0.04900, abs=1e-4)
    assert st.proportion_intervals([0.0, 2.0]) == []


def test_the_report_shows_them() -> None:
    from app.data_operations.statistics_dialog import (
        SeriesStatisticsDialog,
        SeriesStatsResult,
        SeriesStatsSample,
        SeriesTable,
    )

    dialog = SeriesStatisticsDialog.__new__(SeriesStatisticsDialog)
    ones = np.array([0.0, 1.0] * 20)
    samples = [SeriesStatsSample(name, np.arange(40.0), ones, np.arange(40)) for name in ("first", "second")]
    report = dialog._format_statistics_html(SeriesStatsResult(
        samples=samples, popmean=0.0, alternative="two-sided", model="all", trim_percent=0.1, margin=0.3))
    assert "Proportion of ones" in report and "Equivalence (TOST), paired" in report
    frame = pd.DataFrame({"x": list("aabbaabb"), "y": list("abababab")})
    report = dialog._format_statistics_html(SeriesStatsResult(
        samples=[], popmean=0.0, alternative="two-sided", model="contingency", trim_percent=0.1,
        tables=[SeriesTable("t", frame, {"x": "x", "y": "y"}, "")]))
    assert "kappa" in report
