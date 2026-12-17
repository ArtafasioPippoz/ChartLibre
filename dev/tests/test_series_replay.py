"""An analysis of chart series is run again on the series' own queries: a filter, a limit or another column kept."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app import analysis_api
from app.data.sqlite_repo import SqliteRepo


@pytest.fixture
def project(qapp, tmp_path):
    repo = SqliteRepo(db_path=tmp_path / "f.dhub")
    x = np.arange(20.0)
    y = np.where(x < 10, 2.0 * x + 1.0, -5.0 * x + 200.0)  # slope 2 below 10 only
    frame = pd.DataFrame({"x": x, "y": y, "e": np.where(x < 10, 0.1, 5.0), "g": np.where(x < 10, "a", "b")})
    repo.import_dataframe(frame, table_name="t", normalize_columns=False)
    repo.import_dataframe(frame, table_name="other", normalize_columns=False)
    yield repo
    repo.close()


def _fit_series(repo, sql, roles=None, **options):
    """A fit of a chart's series, as recorded."""
    series = [{"name": "s", "sql": sql, "roles": roles or {"x": "x", "y": "y"}}]
    result = analysis_api.run_analysis(repo, "Fit Curve", "t", {"x": ["x"], "y": ["y"]}, series=series, **options)
    return result, repo.operations()[-1]


def _curve(repo, record):
    """The fitted curve as its series reads it: the function with the fitted parameters (issue #44)."""
    series = next(s for s in repo.get_series(int(record.results[0]["axis_id"])) if str(s["name"]).startswith("Fit: "))
    return repo.query_df(f'SELECT x, y FROM ({series["sql_query"]}) ORDER BY x, y').to_numpy(float)


@pytest.mark.parametrize("sql", [
    "SELECT x AS x, y AS y FROM t WHERE x < 10",
    "SELECT x AS x, y AS y FROM t WHERE g = 'a'",
    "SELECT x AS x, y AS y FROM t ORDER BY x LIMIT 10",
])
@pytest.mark.parametrize("how", ["run_again", "code", "settings", "function"])
def test_the_filter_is_kept(project, tmp_path, sql, how) -> None:
    result, first = _fit_series(project, sql)
    before = _curve(project, first)
    assert before[:, 0].max() == 9.0
    assert np.polyfit(before[:, 0], before[:, 1], 1)[0] == pytest.approx(2.0)
    analyse = analysis_api.make_callables(lambda: project)[0]
    if how == "run_again":
        outcome, = analysis_api.run_records(project, [first])
        assert not isinstance(outcome, analysis_api.AnalysisError), outcome
    elif how == "code":
        eval(analysis_api.record_call(first, project), {"Analysis": analyse})
    elif how == "settings":
        saved = tmp_path / "fit.json"
        assert analysis_api.save_settings(saved, first, project)["version"] == 2
        analysis_api.run_settings(project, analysis_api.load_settings(saved))
    else:
        namespace = {"Analysis": analyse}
        exec(analysis_api.function_code("again", first), namespace)
        namespace["again"]()
    second = project.operations()[-1]
    assert second.id != first.id
    np.testing.assert_allclose(_curve(project, second), before, rtol=1e-9)
    # The figure the result is on stays.
    assert result.figures and all(project.load_figure_descriptor(figure) is not None for figure in result.figures)


def test_error_bars_of_the_series_are_run_again(project) -> None:
    sql = "SELECT x AS x, y AS y, e AS yerr FROM t"
    roles = {"x": "x", "y": "y", "yerr": "yerr"}
    _result, first = _fit_series(project, sql, roles, entries={"fit_setup": {"weights": "errors"}})
    before = _curve(project, first)
    assert np.polyfit(before[:, 0], before[:, 1], 1)[0] == pytest.approx(2.0, abs=0.05)  # weighted
    outcome, = analysis_api.run_records(project, [first])
    assert not isinstance(outcome, analysis_api.AnalysisError), outcome
    np.testing.assert_allclose(_curve(project, project.operations()[-1]), before, rtol=1e-9)


def test_a_tables_columns_need_no_query(project) -> None:
    analysis_api.run_analysis(project, "Fit Curve", "t", {"x": ["x"], "y": ["y"]})
    record = project.operations()[-1]
    assert "series=" not in analysis_api.record_call(record, project)
    assert analysis_api.settings_of(record, project)["version"] == 1


def test_a_series_query_is_not_moved_to_another_table_or_allowed_to_write(project) -> None:
    result, _record = _fit_series(project, "SELECT x AS x, y AS y FROM t WHERE x < 10")
    with pytest.raises(analysis_api.AnalysisError, match="cannot be run on other"):
        result.rerun(table="other")
    with pytest.raises(analysis_api.AnalysisError, match="cannot be run"):
        _fit_series(project, "DELETE FROM t")
    assert len(project.table_frame("t")) == 20
    assert len(project.operations()) == 1


def test_a_surface_fit_keeps_its_z(project) -> None:
    x, y = np.meshgrid(np.arange(5.0), np.arange(5.0))
    project.import_dataframe(pd.DataFrame({"x": x.ravel(), "y": y.ravel(), "z": (1 + 2 * x + 3 * y).ravel()}),
                             table_name="s", normalize_columns=False)
    series = [{"name": "s", "sql": "SELECT x AS x, y AS y, z AS z FROM s WHERE x < 4",
               "roles": {"x": "x", "y": "y", "z": "z"}}]
    analysis_api.run_analysis(project, "Fit Curve", "s", {"x": ["x"], "y": ["y"]}, model="Plane", series=series)
    first = project.operations()[-1]
    outcome, = analysis_api.run_records(project, [first])
    assert not isinstance(outcome, analysis_api.AnalysisError), outcome
    second = project.operations()[-1]
    before, after = (project.query_df(f'SELECT * FROM "{record.results[0]["table"]}"') for record in (first, second))
    assert len(after) == len(before) == 20
    np.testing.assert_allclose(after["z_fit"], before["z_fit"], rtol=1e-9)
