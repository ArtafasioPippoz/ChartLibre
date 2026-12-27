"""Repeated-measures ANOVA, MANOVA and GEE (app.analysis.repeated) and their place in Fit Model."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from scipy import stats

from app.analysis import linear_model as lm


def _visits(subjects: int = 30, levels: int = 2) -> pd.DataFrame:
    rng = np.random.default_rng(9)
    person = np.repeat(np.arange(subjects), levels)
    visit = np.tile([f"v{i}" for i in range(levels)], subjects)
    value = (np.repeat(rng.normal(0, 2, subjects), levels) + np.tile(np.arange(levels) * 1.0, subjects)
             + rng.normal(0, 1, subjects * levels))
    return pd.DataFrame({"person": person, "visit": visit, "value": value,
                         "other": value * 0.5 + rng.normal(0, 1, subjects * levels)})


def _spec(personality: str, responses=("value",), **extra) -> lm.ModelSpec:
    return lm.ModelSpec([lm.Factor("visit", lm.NOMINAL)], list(responses), [("visit",)], personality=personality,
                        **extra)


def test_two_levels_give_the_paired_t_test() -> None:
    frame = _visits()
    fit = lm.fit_models(frame, _spec("repeated", group="person"))[0]
    paired = stats.ttest_rel(frame["value"][1::2].to_numpy(), frame["value"][0::2].to_numpy())
    assert fit.effect_tests["F Ratio"][0] == pytest.approx(paired.statistic ** 2)
    assert fit.effect_tests["Prob > F"][0] == pytest.approx(paired.pvalue)
    assert list(fit.estimates["Subjects"]) == [30, 30]


def test_a_missing_cell_is_refused() -> None:
    with pytest.raises(ValueError, match="every subject"):
        lm.fit_models(_visits().iloc[1:], _spec("repeated", group="person"))


def test_manova_agrees_with_anova_for_one_effect() -> None:
    frame = _visits(levels=3)
    fit = lm.fit_models(frame, _spec("manova", ("value", "other")))[0]
    assert fit.response == "value, other"
    assert set(fit.anova["Test"]) >= {"Wilks' lambda", "Pillai's trace"}
    assert fit.effect_tests["Prob > F"][0] < 0.05
    with pytest.raises(ValueError, match="two"):
        lm.fit_models(frame, _spec("manova"))


def test_gee_finds_the_step_and_the_correlation() -> None:
    fit = lm.fit_models(_visits(200), _spec("gee", group="person"))[0]
    values = dict(zip(fit.estimates["Term"], fit.estimates["Estimate"]))
    assert 2 * values["visit[v0]"] == pytest.approx(-1.0, abs=0.25)  # the two levels are 1 apart
    assert fit.summary["Correlation within a group"] == pytest.approx(0.8, abs=0.08)


@pytest.mark.parametrize("personality, responses", [("repeated", ["value"]), ("gee", ["value"]),
                                                     ("manova", ["value", "other"])])
def test_the_window_reports(qapp, tmp_path, personality: str, responses: list[str]) -> None:
    from app.data.sqlite_repo import SqliteRepo
    from app.data_operations.fit_model_dialog import FitModelDialog
    from dev.tests._helpers import wait_for_job

    repo = SqliteRepo(db_path=tmp_path / "r.dhub")
    repo.import_dataframe(_visits(), table_name="visits", normalize_columns=False)
    dialog = FitModelDialog(repo=repo, table="visits")
    try:
        dialog.roles_widget.set_casting({"response": responses}, {"visit": "nominal"})
        dialog._personality.setCurrentIndex(dialog._personality.findData(personality))
        dialog._terms = []
        dialog._add_terms([("visit",)])
        if personality != "manova":
            dialog._group.setCurrentIndex(dialog._group.findData("person"))
        assert not dialog.problems()
        dialog.ok()
        wait_for_job(qapp, dialog)
        figure = repo.load_figure_descriptor(dialog.created_figure_ids[0])
        assert figure is not None
        notes = repo.get_figure_options(dialog.created_figure_ids[0])["view"]["notes_html"]
        assert "Response" in notes
    finally:
        dialog.close()
        repo.close()
