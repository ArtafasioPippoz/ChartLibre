"""Advanced SPC's window: the outliers proposed and ticked, Preview rolled back, OK keeping the limits."""
from __future__ import annotations

import time

import numpy as np
import pandas as pd
import pytest

from app.analysis import spc_study as spc
from dev.demo.demo_quality import filling_machines
from dev.packs.quality.data_operations.spc_study_dialog import SpcStudyDialog


@pytest.fixture
def dialog(qapp, repo):
    repo.import_dataframe(filling_machines(), table_name="filling", normalize_columns=False)
    built = SpcStudyDialog(repo=repo, table="filling")
    built.roles_widget.set_casting({"response": ["fill_g"], "machine": ["machine"], "time": ["hour"]})
    yield built
    built.close()


def _run(qapp, dialog, *, commit: bool) -> bool:
    done: list[bool] = []
    dialog._run_operation(commit=commit, then=done.append)
    # The job shares a thread pool with the rest of the suite: wait for it, however long it queues, and stop at
    # once when it has failed (then is only called on success).
    deadline = time.monotonic() + 180
    idle_since = None
    while not done and time.monotonic() < deadline:
        qapp.processEvents()
        if dialog.job_running:
            idle_since = None
        elif idle_since is None:
            idle_since = time.monotonic()
        elif time.monotonic() - idle_since > 2:  # the answer is delivered just after the job ends
            break
        time.sleep(0.01)
    return bool(done and done[0])


def _tables(repo) -> set[str]:
    return set(repo.list_user_tables()["Table"])


def test_a_preview_leaves_nothing_and_ok_keeps_the_limits_with_the_cause(qapp, repo, dialog):
    dialog.find_outliers()
    assert dialog.exclusions.rowCount() == 1
    assert (dialog.exclusions.item(0, 1).text(), dialog.exclusions.item(0, 3).text()) == ("B", "2026-03-02 18:00")
    dialog.exclusions.item(0, 5).setText("blocked nozzle")

    assert _run(qapp, dialog, commit=False)
    dialog.discard_unapplied()
    assert spc.LIMITS_TABLE not in _tables(repo)

    assert _run(qapp, dialog, commit=True)
    table = repo.table_frame(spc.LIMITS_TABLE)
    machine_b = table[table["Source"] == "B"].iloc[0]
    row = 12 * 3 + 2  # the 13th hour, the second machine; the table's own row id counts from 1
    assert machine_b["Excluded rows"] == f"[{row}]"
    assert machine_b["Causes"] == f'{{"{row}": "blocked nozzle"}}'
    assert len(table) == 5
    assert "blocked nozzle" in dialog._results.text()
    assert "centres differ" in dialog._results.text()
    by_machine, by_period, compared = dialog.created_figure_ids
    assert [axis.name for axis in repo.load_figure_descriptor(by_period).axes] == \
        ["Time Series", "Time Series", "Forest Plot", "Time Series", "Time Series"]  # hourly: one value a cell
    assert "Analysis of means: A, B, C differ" in dialog._results.text()  # C high, so A and B are below the mean
    assert [axis.title for axis in repo.load_figure_descriptor(by_machine).axes] == \
        ["A", "A - MR", "B", "B - MR", "C", "C - MR"]
    assert [axis.name for axis in repo.load_figure_descriptor(compared).axes] == \
        ["Time Series", "Time Series", "Forest Plot"]
    # No empty cell: three machines stacked, and the last of three panels across the row.
    stacked, side = repo.load_figure_descriptor(by_machine), repo.load_figure_descriptor(compared)
    assert (stacked.nrows, stacked.ncols) == (3, 2)
    assert (side.axes[-1].options or {})["col_span"] == 2


def test_unticked_points_stay_and_other_columns_forget_the_exclusions(dialog):
    from PySide6.QtCore import Qt

    dialog.find_outliers()
    dialog.exclusions.item(0, 0).setCheckState(Qt.CheckState.Unchecked)
    assert dialog.excluded_rows() == {}

    dialog.roles_widget.set_casting({"response": ["fill_g"]})
    dialog.inputs_changed()
    assert dialog.exclusions.rowCount() == 0


def test_a_chart_that_does_not_fit_the_subgroups_is_said(qapp, dialog):
    dialog._parameter_form_spec.set_values({"chart": "X-bar and R"})

    assert not _run(qapp, dialog, commit=True)
    assert "Subgroup" in dialog._results.text()


def test_a_shift_as_period_gives_the_spread_inside_a_cell(qapp, repo, dialog):
    dialog._parameter_form_spec.set_values({"period": "shift"})

    assert _run(qapp, dialog, commit=True)
    by_period = dialog.created_figure_ids[1]
    assert len(repo.load_figure_descriptor(by_period).axes) == 6


def test_troubleshooting_ranks_the_machines_and_saves_no_limits(qapp, repo, dialog):
    dialog._parameter_form_spec.set_values({"activity": "troubleshoot", "period": "shift"})

    assert _run(qapp, dialog, commit=True)
    assert spc.LIMITS_TABLE not in _tables(repo)
    assert "Where to look first" in dialog._results.text()
    diagnosed = [repo.load_figure_descriptor(figure) for figure in dialog.created_figure_ids]
    names = [[axis.name for axis in figure.axes] for figure in diagnosed]
    assert ["Box Plot", "ECDF", "Multi-Vari Chart"] in names
    assert ["Box Plot", "Pareto Chart", "Time Series"] in names
    assert "separated mostly by Machine" in dialog._results.text()
    assert "Patterns in time" in dialog._results.text()
    assert "Behind the record" in dialog._results.text()
    assert any(figure[:2] == ["Time Series", "Scatter Plot"] for figure in names)
    assert any("Heatmap" in figure for figure in names)


def test_troubleshooting_against_saved_limits(qapp, repo, dialog):
    dialog._parameter_form_spec.set_values({"activity": "troubleshoot", "limits_from": "saved"})
    assert not _run(qapp, dialog, commit=True)
    assert "No limits are saved" in dialog._results.text()

    dialog._parameter_form_spec.set_values({"activity": "limits", "limits_from": ""})
    assert _run(qapp, dialog, commit=True)
    saved = repo.table_frame(spc.LIMITS_TABLE)
    dialog._parameter_form_spec.set_values({"activity": "troubleshoot", "limits_from": "saved"})

    assert _run(qapp, dialog, commit=True)
    assert "saved in the project" in dialog._results.text()
    assert repo.table_frame(spc.LIMITS_TABLE).equals(saved)
    assert "At a signal" in dialog._results.text()
    log = repo.table_frame(spc.LOG_TABLE)
    assert set(log["Machine"]) <= {"A", "B", "C"} and len(log) and (log["Cause"] == "").all()

    # A second run adds nothing and leaves what was written there.
    log.loc[0, "Cause"] = "blocked nozzle"
    repo.import_dataframe(log, table_name=spc.LOG_TABLE, normalize_columns=False)
    assert _run(qapp, dialog, commit=True)
    again = repo.table_frame(spc.LOG_TABLE)
    assert len(again) == len(log) and again.loc[0, "Cause"] == "blocked nozzle"


def test_a_run_started_as_the_last_one_ends_is_not_refused(qapp, dialog):
    """The task was still "running" while its outcome was handed over: the next run was dropped in silence."""
    started: list[bool] = []

    def again(_succeeded: bool) -> None:
        dialog._parameter_form_spec.set_values({"activity": "troubleshoot"})
        started.append(dialog._run_operation(commit=True, then=started.append))

    dialog._run_operation(commit=True, then=again)
    deadline = time.monotonic() + 60
    while len(started) < 2 and time.monotonic() < deadline:
        qapp.processEvents()
        time.sleep(0.01)
    assert started == [True, True]


def test_values_that_follow_each_other_get_a_residual_figure(qapp, repo):
    rng = np.random.default_rng(2)
    values = np.zeros(120)
    for i in range(1, 120):
        values[i] = 0.8 * values[i - 1] + rng.normal()
    repo.import_dataframe(pd.DataFrame({"x": values + 10}), table_name="wave", normalize_columns=False)
    built = SpcStudyDialog(repo=repo, table="wave")
    try:
        built.roles_widget.set_casting({"response": ["x"]})
        built._parameter_form_spec.set_values({"activity": "troubleshoot"})

        assert _run(qapp, built, commit=True)
        titles = [axis.title for figure in built.created_figure_ids
                  for axis in repo.load_figure_descriptor(figure).axes]
        assert any("residuals of AR(1)" in title for title in titles)
    finally:
        built.close()


def test_the_guided_analysis_offers_it_with_the_columns_cast():
    from app.plugin_api.data_operations import guided_plan
    from app.plugin_api.data_operations.table_profile import TableProfile

    profile = TableProfile(table="filling", rows=120, measures=["fill_g"], groups=["machine"], times=["hour"], kinds={"machine": "nominal"})
    idea = next(q for q in guided_plan.plan(profile, ["fill_g", "machine", "hour"]).questions
                if q.key == "analysis:Advanced SPC")

    assert idea.roles == {"response": ["fill_g"], "machine": ["machine"], "time": ["hour"]}


def test_an_events_table_is_set_against_the_charts(qapp, repo, dialog):
    moments = pd.date_range("2026-03-02 08:00", periods=5, freq="5h")
    repo.import_dataframe(pd.DataFrame({"date": moments.astype(str), "machine": "C", "event": "refill"}),
                          table_name="events", normalize_columns=False)
    built = SpcStudyDialog(repo=repo, table="filling")
    try:
        built.roles_widget.set_casting({"response": ["fill_g"], "machine": ["machine"], "time": ["hour"]})
        built.events_table.setCurrentIndex(built.events_table.findData("events"))
        assert built._events_choice() == {"table": "events", "lasting": {"refill": "p5"}, "date": "date",
                                          "machine": "machine", "kind": "event"}
        lasts = built.events_kinds.cellWidget(0, 1)
        lasts.setCurrentIndex(lasts.findData("t14400"))

        assert _run(qapp, built, commit=True)
        assert "Events and the charts" in built._results.text()
        names = [str(name) for _figure, name in repo.load_figures_from_db()]
        assert any(name.endswith("fill_g and events") for name in names)
        assert "4 hours" in built._results.text()
    finally:
        built.close()


def test_a_control_chart_on_daily_values_draws_its_limits(qapp, repo):
    """The line chart cuts gaps wider than 2 h: daily limits showed only as a rolling average."""
    from app.data_operations.quality.control_chart_dialog import SeriesControlChartDialog

    days = pd.date_range("2026-04-01", periods=12, freq="D").strftime("%Y-%m-%d")
    repo.import_dataframe(pd.DataFrame({"day": days, "y": [3, 4, 2, 5, 3, 4, 3, 2, 4, 3, 5, 4]}), table_name="daily",
                          normalize_columns=False)
    figure = repo.create_figure_descriptor(name="daily")
    axis = repo.create_axis_descriptor(figure_id=figure, axis_index=0, chart_type="Time Series", title="y",
                                       x_label="day", y_label="y", options={})
    repo.create_series_descriptor(axis_id=axis, series_index=0, name="y", roles={"x": "x", "y": "y"},
                                  sql_query='SELECT day AS x, y FROM "daily"', style={})
    built = SeriesControlChartDialog(repo=repo, figure_id=figure, parent=None)
    try:
        built.series_selector.select_all_series()
        done: list[bool] = []
        built.apply(then=done.append)
        deadline = time.monotonic() + 60
        while not done and time.monotonic() < deadline:
            qapp.processEvents()
            time.sleep(0.01)
        assert done == [True]
        charted = repo.load_figure_descriptor(figure).axes[-1].options
        assert charted["show_rolling"] is False and charted["gap_threshold"] == "432000s"
    finally:
        built.close()


@pytest.mark.parametrize(("draw_on", "grid"), [("", (3, 1, 3)), ("new_axis", (4, 1, 4))])
def test_between_within_draws_its_three_charts(qapp, repo, draw_on, grid):
    """I-MR-R/S: a figure of its own by default, or three axes under the source's; the tables go with an undo."""
    from app.analysis.control_charts import CHART_BETWEEN_WITHIN, CHART_XBAR_R
    from app.data_operations.quality.control_chart_dialog import SeriesControlChartDialog

    hours = pd.date_range("2026-04-01", periods=40, freq="h").strftime("%Y-%m-%d %H:%M:%S")
    repo.import_dataframe(pd.DataFrame({"at": hours, "y": np.random.default_rng(2).normal(10.0, 1.0, 40)}),
                          table_name="shift", normalize_columns=False)
    figure = repo.create_figure_descriptor(name="shift")
    axis = repo.create_axis_descriptor(figure_id=figure, axis_index=0, chart_type="Time Series", title="y",
                                       x_label="at", y_label="y", options={})
    repo.create_series_descriptor(axis_id=axis, series_index=0, name="y", roles={"x": "x", "y": "y"},
                                  sql_query='SELECT "at" AS x, y FROM "shift"', style={})
    built = SeriesControlChartDialog(repo=repo, figure_id=figure, parent=None)

    def choose(chart: str) -> None:  # from the list, as a user does
        built.model_combo.setCurrentIndex(built.model_combo.findText(chart))
        assert built.current_model() == chart

    try:
        built.series_selector.select_all_series()
        choose(CHART_BETWEEN_WITHIN)
        # Three charts: "Draw on" moves to a new figure, and back for a chart of one.
        assert built.destination_chosen() == built.DEST_NEW_FIGURE
        choose(CHART_XBAR_R)
        assert built.destination_chosen() == built.DEST_NEW_AXIS
        choose(CHART_BETWEEN_WITHIN)
        if draw_on:
            built.destination_combo.setCurrentIndex(built.destination_combo.findData(draw_on))
        assert _run(qapp, built, commit=True)
        drawn = repo.load_figure_descriptor(repo.load_figures_from_db()[-1][0])
        assert (drawn.nrows, drawn.ncols, len(drawn.axes)) == grid
        assert drawn.axes[-1].options["show_rolling"] is False
        tables = {"ControlChart_y_means": 8, "ControlChart_y_mr": 7, "ControlChart_y_spread": 8}
        assert {name: repo.row_count(name) for name in tables} == tables
        assert not pd.api.types.is_numeric_dtype(repo.table_frame("ControlChart_y_means")["x"])  # dates again
        assert repo.undo_last() is not None
        assert not set(tables) & _tables(repo)
    finally:
        built.close()


def test_ewma_and_cusum_are_charts_to_choose_and_keep_their_limits(qapp, repo, dialog):
    from app.analysis import special_charts as special
    for chart in (special.CHART_EWMA, special.CHART_CUSUM):
        dialog._parameter_form_spec.set_values({"chart": chart})
        assert _run(qapp, dialog, commit=True)
        saved = spc.read_limits(repo.table_frame(spc.LIMITS_TABLE), "fill_g")
        assert saved.chart == chart
