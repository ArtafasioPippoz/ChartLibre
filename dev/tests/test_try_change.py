""""Try a change": under "How to read this", the same analysis without its most extreme value, or with half the
rows, next to the result on all of them. The table is never written."""
from __future__ import annotations

import time

import numpy as np
import pandas as pd
import pytest
from _operations import operation_module

from app.data.sqlite_repo import SqliteRepo
from app.plugin_api import reading_guide
from app.plugin_api.data_operations import try_change
from app.utils import report_html


def _values() -> np.ndarray:
    """A stable process of 40 values, but for one far above (row 13)."""
    values = np.random.default_rng(2).normal(10, 1, 40)
    values[12] = 30.0
    return values


def test_the_extreme_value_is_the_one_farthest_from_the_middle_of_its_column() -> None:
    frame = pd.DataFrame({"flat": [1.0] * 40, "y": _values(), "word": ["a"] * 40})
    assert try_change.most_extreme(frame, ["flat", "y"]) == (12, "y")
    assert try_change.most_extreme(frame, ["flat"]) is None and try_change.most_extreme(frame, []) is None

    fewer, sentence = try_change.changed(frame, try_change.EXTREME, ["y"])
    assert len(fewer) == 39 and 30.0 not in fewer["y"].tolist() and "y = 30" in sentence and "row 13" in sentence
    assert len(frame) == 40  # the rows given are not touched


def test_half_the_rows_are_the_same_half_each_time_in_their_order() -> None:
    frame = pd.DataFrame({"y": np.arange(41.0)})
    first, sentence = try_change.changed(frame, try_change.HALF, ["y"])
    again, _sentence = try_change.changed(frame, try_change.HALF, ["y"])
    assert len(first) == 20 and first.equals(again) and first["y"].is_monotonic_increasing
    assert "20 of the 41 rows" in sentence
    assert try_change.changed(frame.head(9), try_change.HALF, ["y"]) is None
    assert try_change.changed(frame.head(4), try_change.EXTREME, ["y"]) is None


def test_the_links_go_in_the_guide_and_not_into_files() -> None:
    box = report_html.reading_guide("How to read this", ["One."])
    report = try_change.with_links(report_html.document("T", "", box), [try_change.EXTREME, try_change.HALF])
    assert "Try a change" in report
    assert try_change.parse_change(try_change.change_url(try_change.HALF)) == try_change.HALF
    assert try_change.parse_change("https://chartlibre.invalid/next?op=x") is None
    assert "chartlibre.invalid/try" not in try_change.without_links(report)
    assert try_change.with_links("<p>no guide</p>", [try_change.HALF]) == "<p>no guide</p>"
    assert "Try a change" not in try_change.with_links(report_html.document("T", "", box), [])


def _contents(repo: SqliteRepo) -> tuple[list[str], int]:
    return sorted(repo.list_user_tables()["Table"]), len(repo.query_df('SELECT * FROM "line"'))


def _series_figure(repo: SqliteRepo, values: np.ndarray) -> int:
    repo.import_dataframe(pd.DataFrame({"n": np.arange(1, len(values) + 1), "y": values}), table_name="line",
                          normalize_columns=False)
    figure_id = int(repo.create_figure_descriptor(name="Line"))
    axis_id = int(repo.create_axis_descriptor(figure_id=figure_id, axis_index=0, chart_type="Scatter Plot",
                                              title="line", x_label="n", y_label="y", options={}))
    repo.create_series_descriptor(axis_id=axis_id, series_index=0, name="Line",
                                  sql_query='SELECT n AS x, y AS y FROM "line"', roles={"x": "x", "y": "y"},
                                  style={})
    return figure_id


def test_a_series_answer_is_compared_without_its_extreme_value(qapp, repo: SqliteRepo) -> None:
    figure_id = _series_figure(repo, _values())
    dialog = operation_module("in_control_dialog").InControlDialog(repo=repo, figure_id=figure_id)
    try:
        assert dialog.preview()
        assert "Try a change" in dialog._results_label._html
        assert "chartlibre.invalid/try" not in dialog._results_label._for_export()
        before_contents = _contents(repo)

        dialog._follow_link(try_change.change_url(try_change.EXTREME))  # the link, as clicked
        window = dialog.comparison
        whole, fewer = window.reports
        assert "All the rows" in whole and "Without the most extreme value" in fewer
        assert "is not in control" in whole and "is not in control" not in fewer
        assert "Line = 30" in window.note.text() and "The table is unchanged." in window.note.text()
        assert "How to read this" not in whole and "What next?" not in fewer
        assert _contents(repo) == before_contents
        window.close()
    finally:
        dialog.close()


def _finished(qapp, dialog) -> None:
    deadline = time.monotonic() + 60
    while dialog.job_running and time.monotonic() < deadline:
        qapp.processEvents()
        time.sleep(0.01)


def test_a_table_answer_is_compared_with_half_the_rows(qapp, repo: SqliteRepo) -> None:
    rng = np.random.default_rng(3)
    frame = pd.DataFrame({"group": ["a", "b"] * 30, "y": rng.normal(10, 1, 60)})
    frame.loc[frame["group"] == "b", "y"] += 1.0
    repo.import_dataframe(frame, table_name="line", normalize_columns=False)
    dialog = operation_module("differences_dialog").DifferencesDialog(repo=repo, table="line")
    try:
        dialog.roles_widget.set_casting({"response": ["y"], "group": ["group"]})
        assert dialog.preview()
        _finished(qapp, dialog)  # a table analysis always computes on a worker thread
        assert "Try a change" in dialog._results_label._html
        before_contents = _contents(repo)

        dialog._follow_link(try_change.change_url(try_change.HALF))
        window = dialog.comparison
        whole, fewer = window.reports
        assert "With half the rows" in fewer and whole != fewer
        assert "30 of the 60 rows" in window.note.text()
        assert _contents(repo) == before_contents and len(dialog._frame) == 60
        window.close()
    finally:
        dialog.close()


def test_the_model_kept_is_the_run_on_screen_not_the_change(qapp, repo: SqliteRepo) -> None:
    figure_id = _series_figure(repo, _values())
    dialog = operation_module("regression_dialog").SeriesRegressionDialog(repo=repo, figure_id=figure_id)
    try:
        dialog.series_selector.reload(select_all_series=True)
        assert dialog.preview()
        kept = list(dialog.fitted_models)
        dialog.run_try_change(try_change.EXTREME)
        assert dialog.comparison.reports[0] != dialog.comparison.reports[1]
        assert dialog.fitted_models == kept
        dialog.comparison.close()
    finally:
        dialog.close()


@pytest.mark.parametrize("module, name, casting", [
    ("normality_dialog", "NormalityDialog", None),
    ("distribution_dialog", "DistributionDialog", None),
    ("in_control_dialog", "InControlDialog", None),
    ("regression_dialog", "SeriesRegressionDialog", None),
    ("differences_dialog", "DifferencesDialog", {"response": ["y"], "group": ["group"]}),
    ("fit_y_by_x_dialog", "FitYByXDialog", {"response": ["y"], "factor": ["n"]}),
    ("fit_model_dialog", "FitModelDialog", {"response": ["y"]}),
])
def test_every_analysis_that_offers_it_compares_both_changes(qapp, repo: SqliteRepo, module: str, name: str,
                                                             casting: dict | None) -> None:
    kind = getattr(operation_module(module), name)
    assert kind.TRY_A_CHANGE
    if casting is None:
        dialog = kind(repo=repo, figure_id=_series_figure(repo, _values()))
        dialog.series_selector.reload(select_all_series=True)
    else:
        repo.import_dataframe(pd.DataFrame({"n": np.arange(1.0, 41.0), "y": _values(), "group": ["a", "b"] * 20}),
                              table_name="line", normalize_columns=False)
        dialog = kind(repo=repo, table="line")
        dialog.roles_widget.set_casting(casting)
        if hasattr(dialog, "_add_terms"):  # Fit Model: its effect added, as Add does
            dialog._add_terms([("n",)])
    try:
        assert dialog.preview()
        _finished(qapp, dialog)
        page = dialog._results_label._html
        for change in try_change.CHANGES:
            assert try_change.change_url(change) in page
            dialog.run_try_change(change)
            _finished(qapp, dialog)
            whole, fewer = dialog.comparison.reports
            assert whole != fewer and "How to read this" not in whole + fewer
            dialog.comparison.close()
    finally:
        dialog.close()


def test_no_links_without_the_guide(qapp, repo: SqliteRepo, monkeypatch) -> None:
    monkeypatch.setattr(reading_guide, "enabled", lambda: False)
    figure_id = _series_figure(repo, _values())
    dialog = operation_module("in_control_dialog").InControlDialog(repo=repo, figure_id=figure_id)
    try:
        assert dialog.preview()
        assert "Try a change" not in dialog._results_label._html
    finally:
        dialog.close()


def test_too_little_left_is_said_beside_the_report(qapp, repo: SqliteRepo, monkeypatch) -> None:
    repo.import_dataframe(pd.DataFrame({"y": _values(), "group": ["a", "b"] * 20}), table_name="line",
                          normalize_columns=False)
    dialog = operation_module("differences_dialog").DifferencesDialog(repo=repo, table="line")
    try:
        dialog.roles_widget.set_casting({"response": ["y"], "group": ["group"]})
        assert dialog.preview()
        _finished(qapp, dialog)
        compute = dialog.compute

        def fails_on_half(frame, casting, params, model):
            if len(frame) < 40:
                raise ValueError("Too few rows in a group.")
            return compute(frame, casting, params, model)

        monkeypatch.setattr(dialog, "compute", fails_on_half)
        dialog.run_try_change(try_change.HALF)
        _finished(qapp, dialog)
        whole, fewer = dialog.comparison.reports
        assert "Too few rows in a group." in fewer and "All the rows" in whole
        dialog.comparison.close()
    finally:
        dialog.close()
