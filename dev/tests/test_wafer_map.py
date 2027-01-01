"""Wafer Map: the wafer's geometry (notch, flat, edge exclusion, dies, rotation), its measurements' map, die
means and bins, its defects' density - and the operation drawing them on the Wafer Map chart."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.analysis import wafer as wf
from app.data.sqlite_repo import SqliteRepo


def test_the_flat_and_the_edge_exclusion_leave_points_out() -> None:
    wafer = wf.Wafer(150, wf.FLAT, 270, edge_exclusion=0)
    assert wafer.flat_distance() == pytest.approx(np.sqrt(75 ** 2 - 28.75 ** 2))
    assert wafer.inside(np.array([0.0, 0.0, 74.0]), np.array([-60.0, -74.0, 0.0])).tolist() == [True, False, True]
    assert not wf.Wafer(300, edge_exclusion=5).inside(np.array([146.0]), np.array([0.0]))[0]


def test_the_outline_has_its_notch_where_the_mark_is() -> None:
    x, y = wf.Wafer(300, wf.NOTCH, 270).outline()
    radius = np.hypot(x, y)
    deepest = np.argmin(radius)
    assert radius[deepest] == pytest.approx(149.0, abs=0.05) and y[deepest] < -148 and abs(x[deepest]) < 0.5


def test_rotation_turns_counterclockwise() -> None:
    x, y = wf.rotate(np.array([10.0]), np.array([0.0]), 90)
    assert (x[0], y[0]) == pytest.approx((0.0, 10.0), abs=1e-12)


def test_whole_dies_only_and_each_point_on_its_die() -> None:
    wafer = wf.Wafer(100, wf.NO_MARK, edge_exclusion=0)
    dies = wf.die_grid(wafer, 10, 10)
    corners = [(dies["X"] + dx, dies["Y"] + dy) for dx in (-5, 5) for dy in (-5, 5)]
    assert all(wafer.inside(cx.to_numpy(), cy.to_numpy()).all() for cx, cy in corners)
    assert len(dies) == 61  # the whole 10 mm dies on a 100 mm disc, centred (a corner on the edge counts)
    die = wf.assign_dies(np.array([1.0, 12.0, 49.9]), np.array([1.0, -3.0, 0.0]), dies, 10, 10)
    assert dies.loc[die[0], ["Column", "Row"]].tolist() == [0, 0]
    assert dies.loc[die[1], ["Column", "Row"]].tolist() == [1, 0] and die[2] == -1  # on no whole die


def test_die_means_bins_and_the_defects_poisson_yield() -> None:
    wafer = wf.Wafer(100, wf.NO_MARK, edge_exclusion=0)
    dies = wf.die_grid(wafer, 10, 10)
    x, y, value = np.array([0.0, 1.0, 10.0, 20.0]), np.zeros(4), np.array([4.0, 6.0, 20.0, -1.0])
    die = wf.assign_dies(x, y, dies, 10, 10)
    measured = wf.die_summary(dies, die, value, 10, 10, lower=0.0, upper=10.0)
    by_place = measured.dies.set_index(["Column", "Row"])
    assert by_place.loc[(0, 0), "Mean"] == 5.0 and by_place.loc[(0, 0), "Bin name"] == "Pass"
    assert by_place.loc[(1, 0), "Bin name"] == "High" and by_place.loc[(2, 0), "Bin name"] == "Low"
    assert measured.summary["Yield (%)"] == pytest.approx(100 / 3)
    defects = wf.die_summary(dies, die, None, 10, 10)
    density = 4 / (len(dies) * 1.0)  # four defects on dies of 1 cm²
    assert defects.summary["Defect density (per cm²)"] == pytest.approx(density)
    assert defects.summary["Poisson yield exp(-D A) (%)"] == pytest.approx(100 * np.exp(-density))


def test_the_contour_grid_is_blank_off_the_wafer() -> None:
    wafer = wf.Wafer(200, wf.NO_MARK, edge_exclusion=0)
    rng = np.random.default_rng(0)
    r, t = np.sqrt(rng.uniform(0, 1, 60)) * 95, rng.uniform(0, 2 * np.pi, 60)
    x, y = r * np.cos(t), r * np.sin(t)
    grid = wf.contour_grid(x, y, 2.0 * x + 3.0, wafer, points=41)
    off = ~wafer.inside(grid["x"].to_numpy(), grid["y"].to_numpy())
    assert grid.loc[off, "value"].isna().all() and grid.loc[~off, "value"].notna().all()
    near_centre = grid[(grid["x"].abs() < 10) & (grid["y"].abs() < 10)]
    np.testing.assert_allclose(near_centre["value"], 2.0 * near_centre["x"] + 3.0, atol=0.5)


def test_the_operation_draws_the_map_dies_and_bins(qapp, repo: SqliteRepo) -> None:
    from matplotlib.figure import Figure

    from dev.packs.semiconductors.data_operations.wafer_map_dialog import WaferMapDialog
    from app.plugin_api.charts.render_figure import render_figure_from_descriptor

    rng = np.random.default_rng(1)
    r, t = np.sqrt(rng.uniform(0, 1, 49)) * 140, rng.uniform(0, 2 * np.pi, 49)
    x, y = r * np.cos(t), r * np.sin(t)
    repo.import_dataframe(pd.DataFrame({"x": x, "y": y, "t": 100 + 0.0004 * (x ** 2 + y ** 2)}), table_name="sites",
                          normalize_columns=False)
    figure_id = int(repo.create_figure_descriptor(name="Sites"))
    axis_id = int(repo.create_axis_descriptor(figure_id=figure_id, axis_index=0, chart_type="Scatter Plot",
                                              title="Sites", x_label="x", y_label="y", options={}))
    repo.create_series_descriptor(axis_id=axis_id, series_index=0, name="Thickness", style={},
                                  sql_query='SELECT x, y, t AS z FROM "sites"', roles={"x": "x", "y": "y", "z": "z"})
    dialog = WaferMapDialog(repo=repo, figure_id=figure_id, parent=None)
    try:
        dialog.source_chart_radio.setChecked(True)
        dialog.series_selector.select_all_series()
        dialog._parameter_form_spec.set_values({"die_width": 20.0, "die_height": 20.0, "upper": "108"})
        dialog.ok()
        qapp.processEvents()
        (made,) = dialog.created_figure_ids
    finally:
        dialog.close()
    descriptor = repo.load_figure_descriptor(made)
    assert [axis.title for axis in descriptor.axes] == ["Thickness: map", "Thickness: die means", "Thickness: die bins"]
    drawn = Figure(figsize=(10, 8))
    render_figure_from_descriptor(figure=drawn, descriptor=descriptor, repo=repo)
    contour = next(c for c in drawn.axes[0].collections if type(c).__name__ == "QuadContourSet")
    assert any(len(path.vertices) for path in contour.get_paths())  # every grid row reached it: not thinned
    assert drawn.axes[0].get_xlim() == pytest.approx((-157.5, 157.5))  # a circle, not stretched
    repo.undo_last()
    assert repo.load_figure_descriptor(made) is None


def test_full_grids_are_never_thinned_and_other_3d_charts_only_past_a_higher_limit() -> None:
    """Downsampling keeps one row in N: a full grid is no grid after it - never; a mesh or a 3D cloud only
    past DENSE_DOWNSAMPLE_FACTOR times the figure's threshold."""
    from app.plugin_api.charts import render_figure as rf

    assert {"Wafer Map", "Contour Plot", "Surface Plot"} <= rf._GRID_REQUIRED_CHART_TYPES
    for chart in ("Surface Plot (Scattered)", "Scatter Plot (3D)", "Heatmap", "Triangular Color Mesh",
                  "3D Line Plot", "Quiver"):
        assert rf._dense_chart(chart), chart
    assert not rf._dense_chart("Scatter Plot") and not rf._dense_chart("Wind Rose")
    assert rf.DENSE_DOWNSAMPLE_FACTOR == 100


def test_a_thinned_series_is_said_in_the_log(repo: SqliteRepo, monkeypatch) -> None:
    from app.plugin_api.charts import render_figure as rf

    said: list[str] = []
    monkeypatch.setattr(rf.applogger, "warning", lambda message, *args: said.append(message % args))
    repo.import_dataframe(pd.DataFrame({"x": np.arange(5000.0), "y": np.zeros(5000)}), table_name="long",
                          normalize_columns=False)
    figure_id = int(repo.create_figure_descriptor(name="Long"))
    axis_id = int(repo.create_axis_descriptor(figure_id=figure_id, axis_index=0, chart_type="Scatter Plot",
                                              title="Long", x_label="x", y_label="y", options={}))
    repo.create_series_descriptor(axis_id=axis_id, series_index=0, name="long", style={},
                                  sql_query='SELECT x, y FROM "long"', roles={"x": "x", "y": "y"})
    series = repo.load_figure_descriptor(figure_id).axes[0].series[0]
    frame = rf._load_series_df(repo=repo, series_desc=series, downsample_threshold=1000)
    assert len(frame) == 1000 and said == ["Series 'long': 5000 rows, about 1000 drawn (stride). Uncheck Fast, "
                                           "or raise the points in Settings > Charts, to draw them all."]


def test_two_wafers_share_one_figure(qapp, repo: SqliteRepo) -> None:
    from dev.packs.semiconductors.data_operations.wafer_map_dialog import WaferMapDialog

    rng = np.random.default_rng(2)
    r, t = np.sqrt(rng.uniform(0, 1, 49)) * 140, rng.uniform(0, 2 * np.pi, 49)
    x, y = r * np.cos(t), r * np.sin(t)
    repo.import_dataframe(pd.DataFrame({"x": x, "y": y, "a": 100 + 0.0004 * (x ** 2 + y ** 2), "b": 99 + 0.0003 * y ** 2}),
                          table_name="sites", normalize_columns=False)
    figure_id = int(repo.create_figure_descriptor(name="Sites"))
    axis_id = int(repo.create_axis_descriptor(figure_id=figure_id, axis_index=0, chart_type="Scatter Plot",
                                              title="Sites", x_label="x", y_label="y", options={}))
    for index, column in enumerate("ab"):
        repo.create_series_descriptor(axis_id=axis_id, series_index=index, name=f"Wafer {column}", style={},
                                      sql_query=f'SELECT x, y, "{column}" AS z FROM "sites"',
                                      roles={"x": "x", "y": "y", "z": "z"})
    dialog = WaferMapDialog(repo=repo, figure_id=figure_id, parent=None)
    try:
        dialog.source_chart_radio.setChecked(True)
        dialog.series_selector.select_all_series()
        dialog._parameter_form_spec.set_values({"die_width": 20.0, "die_height": 20.0})
        dialog.ok()
        qapp.processEvents()
        (made,) = dialog.created_figure_ids  # one figure, not one per wafer
    finally:
        dialog.close()
    titles = [axis.title for axis in repo.load_figure_descriptor(made).axes]
    assert any(title.startswith("Wafer a") for title in titles) and any(title.startswith("Wafer b") for title in titles)


def test_die_indices_become_millimetres_about_the_middle_of_the_tested_dies() -> None:
    x, y = wf.index_to_mm(np.array([0, 4]), np.array([0, 2]), 10, 5)
    assert x.tolist() == [-20.0, 20.0] and y.tolist() == [-5.0, 5.0]
    x, y = wf.index_to_mm(np.array([3]), np.array([3]), 10, 5, centre=(1.0, 1.0), x_right=False, y_up=False)
    assert (x[0], y[0]) == (-20.0, -10.0)


def test_a_retested_die_keeps_its_last_bin() -> None:
    dies = pd.DataFrame({"Column": [0, 1, 2], "Row": [0, 0, 0], "X": [0.0, 10.0, 20.0], "Y": [0.0, 0.0, 0.0]})
    result = wf.bin_dies(dies, np.array([0, 1, 0]), np.array([5.0, 5.0, 1.0]), wf.pass_bins_of("1, 2"))
    assert result.dies["Bin"].tolist() == [1, 5]  # the untested die is left out
    assert result.summary == {"Dies tested": 2, "Dies passing": 1, "Dies retested": 1, "Yield (%)": 50.0}
    counts = wf.bin_counts([result.dies, result.dies])
    assert counts["Dies"].tolist() == [2, 2] and counts["Share (%)"].tolist() == [50.0, 50.0]


def test_the_operation_draws_each_wafer_bins_and_one_pareto(qapp, repo: SqliteRepo) -> None:
    from matplotlib.figure import Figure

    from dev.packs.semiconductors.data_operations.wafer_map_dialog import WaferMapDialog
    from app.plugin_api.charts.render_figure import render_figure_from_descriptor

    column, row = (a.ravel() for a in np.meshgrid(np.arange(10), np.arange(10)))
    repo.import_dataframe(pd.DataFrame({"x": column, "y": row, "a": np.where(column == 0, 5, 1),
                                        "b": np.where(row < 2, 3, 1)}), table_name="test", normalize_columns=False)
    figure_id = int(repo.create_figure_descriptor(name="Test"))
    axis_id = int(repo.create_axis_descriptor(figure_id=figure_id, axis_index=0, chart_type="Scatter Plot",
                                              title="Test", x_label="x", y_label="y", options={}))
    for index, name in enumerate("ab"):
        repo.create_series_descriptor(axis_id=axis_id, series_index=index, name=f"Wafer {name}", style={},
                                      sql_query=f'SELECT x, y, "{name}" AS z FROM "test"',
                                      roles={"x": "x", "y": "y", "z": "z"})
    dialog = WaferMapDialog(repo=repo, figure_id=figure_id, parent=None)
    try:
        dialog.source_chart_radio.setChecked(True)
        dialog.series_selector.select_all_series()
        dialog._parameter_form_spec.set_values({"value_is": "bin", "positions": "index"})
        report = dialog.format_results(dialog.compute_results())
        dialog.ok()
        qapp.processEvents()
        (made,) = dialog.created_figure_ids
    finally:
        dialog.close()
    assert "85" in report  # 170 of 200 dies over both wafers
    descriptor = repo.load_figure_descriptor(made)
    assert [axis.title for axis in descriptor.axes] == [
        "Wafer a: die bins", "Wafer b: die bins", "Stacked: failing share (outlined: more than chance)", "Failing bins"]
    drawn = Figure(figsize=(10, 8))
    render_figure_from_descriptor(figure=drawn, descriptor=descriptor, repo=repo)
    assert [text.get_text() for text in drawn.axes[0].get_legend().get_texts()] == ["Bin 1: 90 (90.0%)",
                                                                                   "Bin 5: 10 (10.0%)"]
    assert sorted(bar.get_height() for bar in drawn.axes[3].patches) == [10, 20]


def _lot(failing: list[set[int]]) -> list[pd.DataFrame]:
    """Wafers of 10 dies in a row; each set is the failing columns of one wafer."""
    dies = pd.DataFrame({"Column": range(10), "Row": 0, "X": np.arange(10) * 10.0 - 45, "Y": 0.0})
    return [wf.bin_dies(dies, np.arange(10), np.where(np.isin(np.arange(10), list(bad)), 5, 1), {1}).dies
            for bad in failing]


def test_a_place_failing_on_every_wafer_is_more_than_chance() -> None:
    places = wf.stacked_fails(_lot([{2}, {2, 7}, {2}, {2}, {2, 4}]))
    assert places.loc[places["Systematic"] == 1, "Column"].tolist() == [2]
    third = places.set_index("Column").loc[2]
    assert (third["Wafers"], third["Fails"], third["Share (%)"]) == (5, 5, 100.0)
    assert third["p (corrected)"] == pytest.approx(10 * (7 / 50) ** 5)  # Holm: the smallest of 10, times 10
    assert wf.stacked_fails(_lot([{2}, {7}]), chosen_bin=3)["Fails"].sum() == 0
    zones = wf.zone_rates(places, 50.0, reticle=(2, 1)).set_index("Zone")
    assert zones.loc["Reticle 1, 1", "Failing"] == 6 and zones.loc["Reticle 2, 1", "Failing"] == 1
    assert zones.loc[["Centre", "Ring", "Edge"], "Dies tested"].sum() == 50


def test_wafers_placed_about_their_own_middle_are_stacked_on_the_same_places() -> None:
    first, second = _lot([set(), set()])
    shifted = second.iloc[2:].assign(X=lambda t: t["X"] - 10)
    stacked = wf.stack_dies([shifted, first])
    assert stacked.groupby("Column")["X"].nunique().eq(1).all()


def test_stacked_means_and_spread_over_the_wafers() -> None:
    dies = pd.DataFrame({"Column": [0], "Row": [0], "X": [0.0], "Y": [0.0]})
    stacked = wf.stacked_values([dies.assign(Mean=2.0), dies.assign(Mean=4.0)])
    assert stacked.loc[0, ["Wafers", "Mean"]].tolist() == [2, 3.0]
    assert stacked.loc[0, "Std Dev"] == pytest.approx(np.sqrt(2))


def test_a_grid_shifted_by_several_dies_still_covers_the_wafer() -> None:
    wafer = wf.Wafer(300)
    centred, shifted = wf.die_grid(wafer, 10, 10), wf.die_grid(wafer, 10, 10, 60, -200)
    assert len(centred) == len(shifted) and shifted["X"].min() == centred["X"].min()


def test_the_edge_exclusion_follows_the_flat() -> None:
    wafer = wf.Wafer(150, wf.FLAT, 270, edge_exclusion=3)
    x, y = wafer.usable_outline()
    assert y.min() == pytest.approx(3 - wafer.flat_distance()) and np.hypot(x, y).max() == pytest.approx(72)


def _compute(x: np.ndarray, y: np.ndarray, value: np.ndarray, **params: object):
    from dev.packs.semiconductors.data_operations.wafer_map_dialog import WaferMapDialog

    dialog = WaferMapDialog.__new__(WaferMapDialog)  # the computation alone: no window
    return WaferMapDialog.compute_series(dialog, "w", (x, y, value), params)


def test_a_scan_along_a_diameter_has_no_contour() -> None:
    x = np.linspace(-140, 140, 29)
    for turn in (0.0, 30.0):
        result = _compute(x, 0 * x, x, rotation=turn)
        assert result.grid.empty and result.summary["Sites"] == 29


def test_oblong_dies_turn_with_the_data() -> None:
    dies = wf.die_grid(wf.Wafer(300), 10, 5, 2, 0)
    bins = np.arange(len(dies)) % 3 + 1.0
    for turn in (0.0, 90.0, 180.0, -90.0):
        result = _compute(dies["X"].to_numpy(), dies["Y"].to_numpy(), bins, value_is="bin", pass_bins="1", rotation=turn,
                          die_width=10.0, die_height=5.0, die_offset_x=2.0)
        assert result.summary["Dies tested"] == len(dies) and result.summary["Dies retested"] == 0


def test_a_limit_takes_a_decimal_comma_and_refuses_words() -> None:
    from dev.packs.semiconductors.data_operations.wafer_map_dialog import _limit

    assert (_limit("1,5"), _limit(" "), _limit(0)) == (1.5, None, 0.0)
    with pytest.raises(ValueError, match="abc"):
        _limit("abc")
