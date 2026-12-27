"""Sample size and power: textbook values, the three unknowns agreeing, and the window."""
from __future__ import annotations

import pytest

from app.analysis import power as pw


@pytest.mark.parametrize("test, effect, n", [
    (pw.TWO_SAMPLE, 0.5, 64), (pw.PAIRED, 0.5, 34), (pw.ONE_SAMPLE, 0.5, 34), (pw.CORRELATION, 0.3, 85),
])
def test_textbook_sample_sizes(test: str, effect: float, n: int) -> None:
    answer = pw.solve(test, pw.SOLVE_N, effect=effect, power=0.8, alpha=0.05)
    assert answer.n == pytest.approx(n, abs=1) and answer.power >= 0.8


def test_anova_and_proportions() -> None:
    assert pw.solve(pw.ANOVA, pw.SOLVE_N, effect=0.25, groups=3).n == pytest.approx(158, abs=2)
    h = pw.proportion_effect(0.65, 0.5)
    assert pw.solve(pw.TWO_PROPORTIONS, pw.SOLVE_N, effect=h).n == pytest.approx(170, abs=2)
    assert pw.proportion_from_effect(h, 0.5) == pytest.approx(0.65)


@pytest.mark.parametrize("test", pw.TESTS)
def test_the_three_unknowns_agree(test: str) -> None:
    n = pw.solve(test, pw.SOLVE_N, effect=0.4).n
    assert pw.solve(test, pw.SOLVE_POWER, effect=0.4, n=n).power >= 0.8
    assert pw.solve(test, pw.SOLVE_EFFECT, n=n).effect == pytest.approx(0.4, abs=0.02)


def test_what_cannot_be_answered_says_so() -> None:
    with pytest.raises(ValueError):
        pw.solve(pw.TWO_SAMPLE, pw.SOLVE_N, effect=0.0)
    with pytest.raises(ValueError):
        pw.solve(pw.TWO_SAMPLE, pw.SOLVE_N, effect=1e-5)
    with pytest.raises(ValueError):
        pw.solve(pw.ANOVA, pw.SOLVE_POWER, n=2, groups=3)


def test_the_window_answers_and_draws(qapp, tmp_path) -> None:
    import pandas as pd

    from app import analysis_api
    from app.data.sqlite_repo import SqliteRepo

    path = tmp_path / "p.dhub"
    repo = SqliteRepo(db_path=path)
    try:
        repo.import_dataframe(pd.DataFrame({"x": [1, 2]}), table_name="t", normalize_columns=False)
        found = analysis_api.run_analysis(repo, "Sample size and power", "t", {}, {"effect": 0.5})
        assert "64" in str(found)
    finally:
        repo.close()
