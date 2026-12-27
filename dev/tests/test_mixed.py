"""Mixed models (app.analysis.mixed) and Fit Model's Mixed Model."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.analysis import linear_model as lm
from app.analysis.mixed import restricted_loglike


def _batches(groups: int = 12, each: int = 6) -> pd.DataFrame:
    """A balanced one-way layout: batch effects of sd 3 and noise of sd 1."""
    rng = np.random.default_rng(3)
    batch = np.repeat([f"b{i:02d}" for i in range(groups)], each)
    dose = np.tile(np.linspace(-1.0, 1.0, each), groups)
    y = 10.0 + 2.0 * dose + np.repeat(rng.normal(0, 3, groups), each) + rng.normal(0, 1, groups * each)
    return pd.DataFrame({"batch": batch, "dose": dose, "yield": y})


def _spec(**extra) -> lm.ModelSpec:
    return lm.ModelSpec([lm.Factor("dose", low=-1.0, high=1.0)], ["yield"], [("dose",)],
                        personality="mixed", group="batch", **extra)


def test_a_balanced_layout_gives_the_anova_estimates() -> None:
    frame = _batches()
    fit = lm.fit_models(frame, _spec())[0]
    # dose is balanced within every batch: REML equals the estimates from the mean squares.
    y = frame["yield"] - np.polyfit(frame["dose"], frame["yield"], 1)[0] * frame["dose"]
    means = y.groupby(frame["batch"]).transform("mean")
    within = float(((y - means) ** 2).sum()) / (len(y) - 12 - 1)
    between = float(((means - y.mean()) ** 2).sum()) / 11
    variance = dict(zip(fit.components["Component"], fit.components["Variance"]))
    assert variance["Residual"] == pytest.approx(within, rel=1e-3)
    assert variance["Intercept"] == pytest.approx((between - within) / 6, rel=1e-3)
    assert fit.summary["ICC"] == pytest.approx(variance["Intercept"] / sum(variance.values()))
    assert fit.anova.iloc[0]["Prob > ChiSq"] < 1e-6
    assert len(fit.random_effects) == 12 and fit.random_effects["Intercept"].mean() == pytest.approx(0, abs=1e-6)
    assert fit.residuals.std() < 1.2
    assert lm.prediction_functions(fit, _spec().factors, frame, "Pred") == []


def test_the_likelihood_without_random_effects_is_statsmodels_own() -> None:
    from statsmodels.regression.mixed_linear_model import MixedLM

    frame = _batches()
    design = np.column_stack([np.ones(len(frame)), frame["dose"]])
    model = MixedLM(frame["yield"].to_numpy(), design, groups=frame["batch"].to_numpy())
    result = model.fit(reml=True)
    import statsmodels.api as sm

    params = result.params_object.copy()
    params.cov_re = np.full((1, 1), 1e-9)  # statsmodels cannot take exactly zero
    ols = sm.OLS(frame["yield"].to_numpy(), design).fit()
    assert model.get_scale(params.fe_params, params.cov_re, np.zeros(0)) == pytest.approx(ols.scale, rel=1e-6)
    assert model.loglike(params, profile_fe=False) == pytest.approx(
        restricted_loglike(frame["yield"].to_numpy(), design), rel=1e-6)


def test_a_random_slope_is_found() -> None:
    rng = np.random.default_rng(8)
    frame = _batches(30, 10)
    frame["yield"] += np.repeat(rng.normal(0, 2, 30), 10) * frame["dose"]
    fit = lm.fit_models(frame, _spec(slope="dose"))[0]
    variance = dict(zip(fit.components["Component"], fit.components["Variance"]))
    assert variance["Slope"] == pytest.approx(4.0, rel=0.5)
    assert list(fit.anova["Test"]) == ["Random intercept", "Random slope"]
    assert fit.anova.iloc[1]["Prob > ChiSq"] < 1e-6
    assert "Slope" in fit.random_effects


def test_no_group_is_refused() -> None:
    with pytest.raises(ValueError, match="random effect"):
        lm.fit_models(_batches(), lm.ModelSpec([lm.Factor("dose")], ["yield"], [("dose",)], personality="mixed"))


def test_the_window_reports_and_draws(qapp, tmp_path) -> None:
    from app.data.sqlite_repo import SqliteRepo
    from app.data_operations.fit_model_dialog import FitModelDialog
    from dev.tests._helpers import wait_for_job

    repo = SqliteRepo(db_path=tmp_path / "m.dhub")
    repo.import_dataframe(_batches(), table_name="batches", normalize_columns=False)
    dialog = FitModelDialog(repo=repo, table="batches")
    try:
        dialog.roles_widget.set_casting({"response": ["yield"]})
        dialog._personality.setCurrentIndex(dialog._personality.findData("mixed"))
        dialog._terms = []
        dialog._add_terms([("dose",)])
        assert dialog.problems()
        dialog._group.setCurrentIndex(dialog._group.findData("batch"))
        assert not dialog.problems()
        dialog.ok()
        wait_for_job(qapp, dialog)
        figure = repo.load_figure_descriptor(dialog.created_figure_ids[0])
        assert figure is not None
        assert "Q-Q Plot" in [axis.name for axis in figure.axes]
        from matplotlib.figure import Figure

        from app.plugin_api.charts.render_figure import render_figure_from_descriptor

        drawn = Figure()
        render_figure_from_descriptor(figure=drawn, descriptor=figure, repo=repo)
        assert all(axes.collections or axes.lines or axes.patches for axes in drawn.axes)
        notes = repo.get_figure_options(dialog.created_figure_ids[0])["view"]["notes_html"]
        assert "Variance components" in notes and "ICC" in notes
    finally:
        dialog.close()
        repo.close()
