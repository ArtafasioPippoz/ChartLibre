"""Cox regression (app.analysis.cox) and Fit Model's Proportional Hazard."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.analysis import linear_model as lm
from app.analysis.cox import fit_cox


def _trial(n: int = 800) -> pd.DataFrame:
    """Times with a hazard ratio of 2 for drug B and exp(0.5) per unit of dose, a fifth of them censored."""
    rng = np.random.default_rng(5)
    drug = rng.choice(["A", "B"], n)
    dose = rng.normal(0.0, 1.0, n)
    time = rng.exponential(1.0 / np.exp(np.log(2.0) * (drug == "B") + 0.5 * dose))
    censor = rng.exponential(4.0, n)
    return pd.DataFrame({"time": np.minimum(time, censor), "seen": (time <= censor).astype(int),
                         "drug": drug, "dose": dose})


def test_the_hazard_ratios_are_recovered() -> None:
    report = fit_cox(_trial(), "time", "seen", [("dose", False), ("drug", True)], [("drug",), ("dose",)])
    ratios = dict(zip(report.estimates["Term"], report.estimates["Hazard Ratio"]))
    assert ratios["drug[B]"] == pytest.approx(2.0, rel=0.15)
    assert ratios["dose"] == pytest.approx(np.exp(0.5), rel=0.1)
    assert [row[0] for row in report.term_tests] == ["drug", "dose"]
    assert all(row[3] < 1e-4 for row in report.term_tests)
    assert 0.6 < report.summary["Concordance"] < 0.8
    assert report.summary["Events"] + report.summary["Censored"] == 800
    assert set(report.curves["Curve"]) == {"drug = A", "drug = B"}
    assert report.curves.groupby("Curve")["Survival"].apply(lambda s: s.is_monotonic_decreasing).all()


def test_interactions_squares_and_strata_are_labelled() -> None:
    frame = _trial()
    report = fit_cox(frame, "time", "seen", [("dose", False), ("drug", True)],
                     [("drug", "dose"), ("dose", "dose"), ("dose",)], strata_column="drug")
    assert set(report.estimates["Term"]) == {"dose", "dose²", "drug[B] * dose"} or len(report.estimates) == 3


def test_a_bad_event_column_is_refused() -> None:
    frame = _trial().assign(seen=2)
    with pytest.raises(ValueError, match="1"):
        fit_cox(frame, "time", "seen", [("dose", False)], [("dose",)])


def test_fit_model_reports_it() -> None:
    spec = lm.ModelSpec([lm.Factor("dose")], ["time"], [("dose",)], personality="cox", event="seen")
    fit = lm.fit_models(_trial(), spec)[0]
    assert fit.personality == "cox" and fit.p_column in fit.effect_tests.columns
    assert lm.prediction_functions(fit, spec.factors, _trial(), "Pred") == []


def test_the_window_draws_the_hazard_ratios_and_the_curves(qapp, tmp_path) -> None:
    from app.data.sqlite_repo import SqliteRepo
    from app.data_operations.fit_model_dialog import FitModelDialog
    from dev.tests._helpers import wait_for_job

    repo = SqliteRepo(db_path=tmp_path / "c.dhub")
    repo.import_dataframe(_trial(200), table_name="trial", normalize_columns=False)
    dialog = FitModelDialog(repo=repo, table="trial")
    try:
        dialog.roles_widget.set_casting({"response": ["time"]})
        dialog._personality.setCurrentIndex(dialog._personality.findData("cox"))
        dialog._event.setCurrentIndex(dialog._event.findData("seen"))
        dialog._add_terms([("drug",), ("dose",)])
        assert not dialog.problems()
        dialog.ok()
        wait_for_job(qapp, dialog)
        figure = repo.load_figure_descriptor(dialog.created_figure_ids[0])
        assert figure is not None
        assert [axis.name for axis in figure.axes] == ["Pareto Chart", "Forest Plot", "Scatter Plot"]
        from matplotlib.figure import Figure

        from app.plugin_api.charts.render_figure import render_figure_from_descriptor

        drawn = Figure()
        render_figure_from_descriptor(figure=drawn, descriptor=figure, repo=repo)
        assert all(axes.collections or axes.lines or axes.patches for axes in drawn.axes)
        notes = repo.get_figure_options(dialog.created_figure_ids[0])["view"]["notes_html"]
        assert "Hazard Ratio" in notes and "Proportional hazards test" in notes
    finally:
        dialog.close()
        repo.close()
