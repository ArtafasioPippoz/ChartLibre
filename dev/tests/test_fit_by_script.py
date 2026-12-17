"""run_analysis of Fit Curve optimises, as the window's Fit button then OK, and says which figures it drew."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app import analysis_api
from app.data.sqlite_repo import SqliteRepo


@pytest.fixture
def project(qapp, tmp_path):
    repo = SqliteRepo(db_path=tmp_path / "f.dhub")
    x = np.linspace(170.0, 230.0, 60)  # distinct x: nothing to merge
    repo.import_dataframe(pd.DataFrame({"x": x, "y": -5780.0 + 49.7 * x + 100.0 * np.sin(7.0 * x)}),
                          table_name="birds", normalize_columns=False)
    yield repo
    repo.close()


def _series_of(repo, figure_id):
    return [series for axis in repo.load_figure_descriptor(figure_id).axes for series in axis.series]


def _curve(repo, result):
    """The fitted curve as its series draws it - the chosen function with the fitted parameters (issue #44)."""
    series = next(s for figure in result.figures for s in _series_of(repo, figure) if s.name.startswith("Fit: "))
    assert "chartlibre_function" in str(series.sql_query)
    return repo.query_df(series.sql_query)


@pytest.mark.parametrize("draw_on", ["new_figure", "same_axis"])
def test_the_fit_is_optimised_and_its_curve_drawn(project, draw_on) -> None:
    result = analysis_api.run_analysis(project, "Fit Curve", "birds", {"x": ["x"], "y": ["y"]}, draw_on=draw_on)
    assert "Evaluated at the current parameters" not in result.report_text
    assert not result.tables  # no table: the curve is the function
    curve = _curve(project, result)
    slope, intercept = np.polyfit(curve["x"], curve["y"], 1)
    data = project.query_df("SELECT x, y FROM birds")
    expected = np.polyfit(data["x"], data["y"], 1)
    assert slope == pytest.approx(expected[0], rel=1e-4)
    assert intercept == pytest.approx(expected[1], rel=1e-3)
    assert result.figures
    names = [[series.name for series in _series_of(project, figure)] for figure in result.figures]
    assert any(name.startswith("Fit: ") for name in names[0]), names  # the curve's figure comes first
    if draw_on == "same_axis":
        assert len(result.figures) == 1 and "y" in names[0], names  # on the data
    assert len(project.operations()) == 1


def test_a_fit_that_gives_nothing_is_an_error_and_writes_nothing(project, monkeypatch) -> None:
    from app.analysis import fit as fit_engine

    def broken(*_args, **_kwargs):
        raise ValueError("no optimum here")

    monkeypatch.setattr(fit_engine, "fit_curve", broken)
    with pytest.raises(analysis_api.AnalysisError, match="no optimum here"):
        analysis_api.run_analysis(project, "Fit Curve", "birds", {"x": ["x"], "y": ["y"]})
    assert not project.operations()
    assert project.query_df("SELECT COUNT(*) AS n FROM __figure_descriptors__")["n"][0] == 0


def test_repeated_x_are_fitted_row_by_row(project) -> None:
    """Least squares on the rows, not on the mean per x: the numbers numpy gives."""
    rng = np.random.default_rng(4)
    x = rng.integers(170, 190, 200).astype(float)
    y = -5780.0 + 49.7 * x + rng.normal(0.0, 400.0, x.size)
    project.import_dataframe(pd.DataFrame({"x": x, "y": y}), table_name="ties", normalize_columns=False)
    result = analysis_api.run_analysis(project, "Fit Curve", "ties", {"x": ["x"], "y": ["y"]}, draw_on="same_axis")
    curve = _curve(project, result)
    expected = np.polyfit(x, y, 1)
    np.testing.assert_allclose(curve["y"], np.polyval(expected, curve["x"]), rtol=1e-8)
    assert f"{x.size - 2} residual degrees of freedom" in result.report_text


def test_too_few_distinct_x_for_the_parameters_is_refused(project) -> None:
    project.import_dataframe(pd.DataFrame({"x": [5.0] * 20, "y": np.arange(20.0)}), table_name="one_x",
                             normalize_columns=False)
    with pytest.raises(analysis_api.AnalysisError, match="distinct x"):
        analysis_api.run_analysis(project, "Fit Curve", "one_x", {"x": ["x"], "y": ["y"]})
