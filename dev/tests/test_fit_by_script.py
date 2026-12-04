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


@pytest.mark.parametrize("draw_on", ["new_figure", "same_axis"])
def test_the_fit_is_optimised_and_its_curve_drawn(project, draw_on) -> None:
    result = analysis_api.run_analysis(project, "Fit Curve", "birds", {"x": ["x"], "y": ["y"]}, draw_on=draw_on)
    assert "Evaluated at the current parameters" not in result.report_text
    curve = project.query_df(f'SELECT x, y_fit FROM "{result.tables[0]}"')
    slope, intercept = np.polyfit(curve["x"], curve["y_fit"], 1)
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
