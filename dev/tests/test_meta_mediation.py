"""Meta-analysis and mediation (app.analysis.meta) and their place in Statistics."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.analysis.meta import mediation, meta_analysis


def test_equal_studies_pool_to_their_mean() -> None:
    found = meta_analysis([1.0, 2.0, 3.0], [1.0, 1.0, 1.0])
    fixed, random = found.pooled.to_dict("records")
    assert fixed["Estimate"] == pytest.approx(2.0)
    assert fixed["Upper 95%"] - fixed["Estimate"] == pytest.approx(1.959964 / np.sqrt(3))
    assert random["Estimate"] == pytest.approx(2.0)
    assert found.heterogeneity["Q"] == pytest.approx(2.0) and found.heterogeneity["tau2"] == pytest.approx(0.0)
    assert found.studies["Weight"].sum() == pytest.approx(1.0)


def test_studies_that_disagree_widen_the_random_interval() -> None:
    found = meta_analysis([0.0, 2.0, 4.0], [0.3, 0.3, 0.3])
    fixed, random = found.pooled.to_dict("records")
    assert random["Upper 95%"] - random["Lower 95%"] > 3 * (fixed["Upper 95%"] - fixed["Lower 95%"])
    assert found.heterogeneity["I2"] > 0.9
    with pytest.raises(ValueError, match="two"):
        meta_analysis([1.0], [0.1])


def test_a_known_indirect_effect_is_recovered() -> None:
    rng = np.random.default_rng(2)
    x = rng.normal(size=500)
    m = 0.8 * x + rng.normal(size=500)
    y = 0.5 * m + 0.2 * x + rng.normal(size=500)
    found = mediation(x, m, y, resamples=500).set_index("Effect")
    indirect = found.loc["Indirect (a × b)"]
    assert indirect["Lower 95%"] < 0.4 < indirect["Upper 95%"]
    assert found.loc["Total", "Estimate"] == pytest.approx(indirect["Estimate"] + found.loc["Direct", "Estimate"])


def test_the_report_and_the_forest_plot(qapp, tmp_path) -> None:
    from matplotlib.figure import Figure

    from app.data.sqlite_repo import SqliteRepo
    from app.data_operations.statistics_dialog import SeriesStatisticsDialog
    from app.plugin_api.charts.render_figure import render_figure_from_descriptor

    repo = SqliteRepo(db_path=tmp_path / "meta.dhub")
    repo.import_dataframe(pd.DataFrame({"study": ["O'Hara", "Rossi", "Lee"], "effect": [0.2, 0.5, 0.4],
                                        "se": [0.1, 0.2, 0.15]}), table_name="trials", normalize_columns=False)
    figure = int(repo.create_figure_descriptor(name="m", nrows=1, ncols=1))
    axis = int(repo.create_axis_descriptor(figure_id=figure, axis_index=0, chart_type="Scatter Plot", title="t",
                                           x_label="", y_label="", options={}))
    repo.create_series_descriptor(axis_id=axis, series_index=0, name="trials",
                                  sql_query='SELECT study AS x, effect AS y, se FROM trials',
                                  roles={"x": "x", "y": "y"}, style={})
    dialog = SeriesStatisticsDialog(repo=repo, figure_id=figure)
    try:
        dialog.series_selector.reload(select_all_series=True)
        dialog.model_combo.setCurrentIndex(dialog.model_combo.findData("meta"))
        dialog.destination_combo.setCurrentIndex(dialog.destination_combo.findData(dialog.DEST_NEW_FIGURE))
        results = dialog.compute_results()
        report = dialog._format_statistics_html(results[0])
        assert "Random effects" in report and "Heterogeneity" in report
        dialog._draw_model_charts(results[0])
        descriptor = repo.load_figure_descriptor(int(dialog._result_figure_id))
        drawn = Figure()
        render_figure_from_descriptor(figure=drawn, descriptor=descriptor, repo=repo)
        labels = [t.get_text() for t in drawn.axes[0].get_yticklabels()]
        assert labels[0] == "O'Hara" and "Random effects" in labels
    finally:
        dialog.close()
        repo.close()
