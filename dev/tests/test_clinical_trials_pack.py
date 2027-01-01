"""The clinical trials pack: published values where there are any, properties and simulation where not."""
from __future__ import annotations

import io
import math
import sqlite3
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
import statsmodels.formula.api as smf
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from scipy import stats

from app.analysis.diagnostics import kaplan_meier
from app.data.sqlite_repo import SqliteRepo
from app.utils import i18n
from app.plugin_api.charts.base import SeriesData
from app.plugin_api.charts.render_figure import render_figure_from_descriptor
from app.data.series_frame import SeriesFrame
from clinical_trials import baseline, demo, interim, randomise, safety, samplesize, subgroups, survival
from dev.tests.test_analysis_diagnostics import PLACEBO_E, PLACEBO_T, TREATED_E, TREATED_T

PACK = Path(__file__).resolve().parents[1] / "packs" / "clinical_trials"


# -- baseline ----------------------------------------------------------------------------------------------------
def test_the_baseline_table_by_hand() -> None:
    frame = pd.DataFrame({"arm": ["a"] * 4 + ["b"] * 4, "age": [1, 2, 3, 4, 3, 4, 5, 6.0],
                          "sex": list("FFFMFMMM"), "bmi": [20, None, 22, 24, 21, 23, 25, 27.0]})
    table = baseline.baseline_table(frame, "arm", ["age", "sex", "bmi"], ["age", "bmi"])
    rows = table.set_index(["Variable", "Level"])
    assert rows.loc[("Subjects", "n")].tolist()[:3] == ["8", "4", "4"]
    assert rows.loc[("age", "mean (SD)"), "a"] == "2.5 (1.29)"
    # Austin 2009: difference of means over the pooled standard deviation; of proportions likewise.
    assert rows.loc[("age", "mean (SD)"), "Std. difference"] == pytest.approx(2 / np.std([1, 2, 3, 4], ddof=1))
    assert rows.loc[("sex", "F"), "Std. difference"] == pytest.approx(0.5 / np.sqrt(0.75 * 0.25))
    assert rows.loc[("sex", "F"), "b"] == "1 (25.0%)"
    assert rows.loc[("bmi", "missing"), "Overall"] == "1"


def test_quartiles_are_jmps() -> None:
    assert baseline.describe(np.arange(1.0, 11.0), baseline.MEDIAN) == "5.5 [2.75, 8.25]"


def test_a_number_with_many_values_is_not_a_category() -> None:
    frame = pd.DataFrame({"arm": ["a", "b"] * 20, "age": np.arange(40)})
    assert baseline.baseline_table(frame, "arm", ["age"], [])["Level"].tolist() == ["n", "mean (SD)"]


# -- randomisation -----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("method", [randomise.BLOCKS, randomise.RANDOM_BLOCKS])
def test_every_block_is_balanced_and_the_seed_repeats(method: str) -> None:
    names, ratio = randomise.parse_arms("Control, Treatment:2")
    strata = randomise.parse_strata("site: A, B; sex: F, M")
    make = lambda seed: randomise.randomisation_list(names, ratio, 40, method=method, block_sizes=[3, 6],
                                                     strata=strata, seed=seed)
    frame = make(5)
    for _key, block in frame.groupby(["site", "sex", "block"]):
        counts = block["arm"].value_counts()
        assert counts["Treatment"] == 2 * counts["Control"]
    assert frame.groupby(["site", "sex"]).size().min() >= 40
    assert frame["number"].tolist() == list(range(1, len(frame) + 1))
    pd.testing.assert_frame_equal(frame, make(5))
    assert not frame["arm"].equals(make(6)["arm"])


def test_simple_randomisation_has_the_size_asked() -> None:
    frame = randomise.randomisation_list(["a", "b"], [1, 1], 1001, method=randomise.SIMPLE, seed=1)
    assert len(frame) == 1001 and "block" not in frame.columns


@pytest.mark.parametrize(("arms", "blocks"), [("a", [4]), ("a, b", [3]), ("a, a", [2])])
def test_a_list_that_cannot_be_made_is_refused(arms: str, blocks: list[int]) -> None:
    with pytest.raises(ValueError):
        names, ratio = randomise.parse_arms(arms)
        randomise.randomisation_list(names, ratio, 10, block_sizes=blocks)


# -- time to event ----------------------------------------------------------------------------------------------
def test_the_6mp_medians_and_survival_are_the_published_ones() -> None:
    """Klein & Moeschberger table 4.1 (survival); R's survfit with log-log limits for the median."""
    curve = kaplan_meier(TREATED_T, TREATED_E)
    for week, value in ((6, 0.857), (7, 0.807), (10, 0.753), (13, 0.690), (16, 0.627), (22, 0.538), (23, 0.448)):
        assert survival.survival_at(curve, week).value == pytest.approx(value, abs=5e-4)
    assert survival.median(curve).value == 23 and survival.median(kaplan_meier(PLACEBO_T, PLACEBO_E)).value == 8


def test_the_6mp_limits_are_rs_log_log_ones() -> None:
    curve = kaplan_meier(TREATED_T, TREATED_E)
    for week, low, high in ((6, 0.620, 0.952), (10, 0.503, 0.889), (23, 0.188, 0.680)):
        found = survival.survival_at(curve, week)
        assert (found.low, found.high) == (pytest.approx(low, abs=1e-3), pytest.approx(high, abs=1e-3))


def test_without_censoring_the_restricted_mean_is_the_mean() -> None:
    time = np.random.default_rng(1).exponential(10, 400)
    found = survival.rmst(time, np.ones_like(time), 12.0)
    held = np.minimum(time, 12.0)
    assert found.value == pytest.approx(held.mean())
    assert found.se == pytest.approx(held.std() / np.sqrt(held.size))


def test_without_censoring_the_incidence_is_the_share_and_its_binomial_error() -> None:
    rng = np.random.default_rng(2)
    time, status = rng.exponential(5, 300), rng.integers(1, 3, 300)
    share = np.mean((time <= 4) & (status == 1))
    value, se = survival.cumulative_incidence(time, status, 1).at(4)
    assert value == pytest.approx(share) and se == pytest.approx(np.sqrt(share * (1 - share) / 300))


def test_with_one_cause_the_incidence_is_one_minus_kaplan_meier_with_greenwoods_error() -> None:
    curve = kaplan_meier(TREATED_T, TREATED_E)
    found = survival.cumulative_incidence(TREATED_T, TREATED_E, 1)
    np.testing.assert_allclose(found.value, 1 - curve.survival)
    greenwood = np.cumsum(curve.events / (curve.at_risk * (curve.at_risk - curve.events)))
    np.testing.assert_allclose(found.se, curve.survival * np.sqrt(greenwood))


def test_the_causes_and_the_survival_add_to_one() -> None:
    frame = demo.trial()["outcomes"]
    time, status = frame["months"].to_numpy(), frame["status"].to_numpy()
    total = sum(survival.cumulative_incidence(time, status, cause).at(20)[0] for cause in (1, 2))
    assert total + survival.survival_at(kaplan_meier(time, status > 0), 20).value == pytest.approx(1.0)


# -- sample size ------------------------------------------------------------------------------------------------
def test_schoenfelds_events() -> None:
    found = samplesize.survival(hazard_ratio=0.7, control_median=12, accrual=12, follow_up=12)
    assert found.events == 247 and found.control == found.treatment and found.total > found.events


def test_dropout_and_allocation() -> None:
    found = samplesize.means(samplesize.NON_INFERIORITY, difference=0, sd=1, margin=0.5, allocation=2, dropout=0.2)
    assert found.treatment in (2 * found.control, 2 * found.control - 1)
    assert found.control_enrolled == int(np.ceil(found.control / 0.8))


def test_a_difference_beyond_the_margin_is_refused() -> None:
    with pytest.raises(ValueError):
        samplesize.means(samplesize.EQUIVALENCE, difference=1, sd=1, margin=0.5)


@pytest.mark.parametrize(("design", "difference"), [("non_inferiority", 0.0), ("equivalence", 0.0),
                                                    ("equivalence", 0.1)])
def test_simulated_trials_have_the_power_asked_for_means(design: str, difference: float) -> None:
    size = samplesize.means(design, difference=difference, sd=1.0, margin=0.5, alpha=0.025, power=0.8)
    rng, runs, n = np.random.default_rng(3), 40_000, size.control
    delta = rng.normal(difference, np.sqrt(2 / n), runs)
    half = stats.norm.ppf(0.975) * np.sqrt(2 / n)
    shown = delta - half > -0.5
    if design == "equivalence":
        shown &= delta + half < 0.5
    assert 0.79 < shown.mean() < 0.83


def test_simulated_trials_have_the_power_asked_for_proportions() -> None:
    size = samplesize.proportions(samplesize.NON_INFERIORITY, treatment=0.8, control=0.8, margin=0.1)
    rng, runs, n = np.random.default_rng(4), 100_000, size.control
    t, c = rng.binomial(n, 0.8, runs) / n, rng.binomial(n, 0.8, runs) / n
    half = stats.norm.ppf(0.975) * np.sqrt(t * (1 - t) / n + c * (1 - c) / n)
    assert 0.79 < (t - c - half > -0.1).mean() < 0.82


# -- subgroups --------------------------------------------------------------------------------------------------
def _six_mp() -> pd.DataFrame:
    return pd.DataFrame({"arm": ["6-MP"] * 21 + ["placebo"] * 21, "weeks": np.concatenate([TREATED_T, PLACEBO_T]),
                         "status": np.concatenate([TREATED_E, PLACEBO_E])})


def test_the_hazard_ratio_of_6mp_is_rs_coxph_one() -> None:
    """R: coxph(Surv(time, status) ~ arm), Efron ties, placebo against 6-MP: coefficient 1.5721."""
    found = subgroups.subgroup_analysis(_six_mp(), "arm", "weeks", [], subgroups.HAZARD_RATIO, status="status")
    row = found.table.iloc[0]
    assert (found.treatment, found.control, row["events"]) == ("placebo", "6-MP", 30)
    assert np.log(row["estimate"]) == pytest.approx(1.5721, abs=1e-4)


def _binary(seed: int = 5) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    n = 600
    arm, sex = rng.choice(["a", "b"], n), rng.choice(["F", "M"], n)
    outcome = rng.random(n) < np.where((arm == "b") & (sex == "M"), 0.6, 0.3)
    return pd.DataFrame({"arm": arm, "sex": sex, "outcome": np.where(outcome, "yes", "no"),
                         "value": rng.normal(0, 1, n) + 2.0 * ((arm == "b") & (sex == "M"))})


def test_a_subgroups_odds_ratio_is_its_cross_product_and_the_interaction_is_found() -> None:
    frame = _binary()
    found = subgroups.subgroup_analysis(frame, "arm", "outcome", ["sex"], subgroups.ODDS_RATIO, event="yes")
    men = frame[frame["sex"] == "M"]
    counts = pd.crosstab(men["arm"], men["outcome"])
    expected = (counts.loc["b", "yes"] / counts.loc["b", "no"]) / (counts.loc["a", "yes"] / counts.loc["a", "no"])
    table = found.table.set_index("label")
    assert table.loc["sex: M", "estimate"] == pytest.approx(expected, rel=1e-6)
    # The same likelihood-ratio test written as statsmodels' formulas.
    coded = frame.assign(counted=(frame["outcome"] == "yes").astype(int))
    full, reduced = (smf.logit(f"counted ~ arm {joined} sex", coded).fit(disp=False) for joined in ("*", "+"))
    assert table.loc["sex: F", "p_interaction"] == pytest.approx(stats.chi2.sf(2 * (full.llf - reduced.llf), 1))
    assert table["n"].tolist() == [600, (frame["sex"] == "F").sum(), len(men)]


def test_the_interaction_of_means_is_the_t_test_of_the_two_differences() -> None:
    frame = _binary()
    found = subgroups.subgroup_analysis(frame, "arm", "value", ["sex"], subgroups.MEAN_DIFFERENCE)
    cells = {key: part["value"].to_numpy() for key, part in frame.groupby(["arm", "sex"])}
    table = found.table.set_index("label")
    assert table.loc["sex: F", "estimate"] == pytest.approx(cells["b", "F"].mean() - cells["a", "F"].mean())
    residual = sum(((part - part.mean()) ** 2).sum() for part in cells.values()) / (len(frame) - 4)
    contrast = (cells["b", "M"].mean() - cells["a", "M"].mean()) - (cells["b", "F"].mean() - cells["a", "F"].mean())
    t = contrast / np.sqrt(residual * sum(1 / part.size for part in cells.values()))
    assert table.loc["sex: F", "p_interaction"] == pytest.approx(2 * stats.t.sf(abs(t), len(frame) - 4))


def test_a_subgroup_without_events_has_no_estimate_and_a_third_arm_is_refused() -> None:
    frame = _six_mp().assign(centre=["x"] * 40 + ["y"] * 2)
    found = subgroups.subgroup_analysis(frame, "arm", "weeks", ["centre"], subgroups.HAZARD_RATIO, status="status")
    assert np.isnan(found.table.set_index("label").loc["centre: y", "estimate"])
    frame.loc[0, "arm"] = "third"
    with pytest.raises(ValueError):
        subgroups.subgroup_analysis(frame, "arm", "weeks", [], subgroups.HAZARD_RATIO, status="status")


# -- safety -----------------------------------------------------------------------------------------------------
def _events() -> pd.DataFrame:
    """Ten subjects an arm; s1 has two nauseas and a diarrhoea, and counts once for each term and for the class."""
    rows = [("a", "s1", "Gut", "Nausea"), ("a", "s1", "Gut", "Nausea"), ("a", "s1", "Gut", "Diarrhoea"),
            ("b", "t1", "Gut", "Nausea"), ("b", "t2", "Gut", "Nausea"), ("b", "t2", "Skin", "Rash")]
    rows += [("a", f"s{i}", "", "") for i in range(2, 11)] + [("b", f"t{i}", None, None) for i in range(3, 11)]
    return pd.DataFrame(rows, columns=["arm", "subject", "soc", "term"])


def test_a_subject_counts_once_and_those_without_events_make_the_percentages() -> None:
    found = safety.adverse_events(_events(), "arm", "subject", "term", "soc")
    table = found.table.set_index("Term")
    assert found.subjects == (10, 10)
    assert table["a n"].to_dict() == {"Any adverse event": 1, "Gut": 1, "Nausea": 1, "Diarrhoea": 1, "Skin": 0, "Rash": 0}
    assert table["b n"].to_dict() == {"Any adverse event": 2, "Gut": 2, "Nausea": 2, "Diarrhoea": 0, "Skin": 1, "Rash": 1}
    assert table.loc["Nausea", "Risk difference"] == pytest.approx(10.0)
    assert found.table["Term"].tolist() == ["Any adverse event", "Gut", "Nausea", "Diarrhoea", "Skin", "Rash"]


def test_a_table_of_events_alone_needs_the_subjects_of_each_arm() -> None:
    events = _events()[_events()["term"].fillna("") != ""]
    with pytest.raises(ValueError, match="subjects of each arm"):
        safety.adverse_events(events, "arm", "subject", "term")
    found = safety.adverse_events(events, "arm", "subject", "term", per_arm="a: 20, b: 40")
    assert found.table.set_index("Term").loc["Nausea", "b %"] == pytest.approx(5.0)
    with pytest.raises(ValueError):
        safety.adverse_events(events, "arm", "subject", "term", per_arm="a: 20, b: 1")


def test_the_arm_that_lacks_its_event_free_subjects_is_named_and_an_arm_without_events_counts() -> None:
    events = _events()
    partial = events[(events["arm"] == "a") | (events["term"].fillna("") != "")]
    with pytest.raises(ValueError, match="Every subject of b "):
        safety.adverse_events(partial, "arm", "subject", "term")
    only_b = events[(events["arm"] == "b") & (events["term"].fillna("") != "")]
    table = safety.adverse_events(only_b, "arm", "subject", "term", per_arm="a: 10, b: 10").table.set_index("Term")
    assert (table.loc["Nausea", "a n"], table.loc["Nausea", "b n"]) == (0, 2)


def test_the_intervals_of_a_risk_difference() -> None:
    """Newcombe (1998), 56/70 against 48/80 by his method 10: 0.0524 to 0.3339. Agresti-Caffo by hand."""
    difference, low, high, _p = safety.compare(56, 70, 48, 80)
    assert (difference, low, high) == pytest.approx((0.2, 0.0524, 0.3339), abs=1e-4)
    _d, low, high, _p = safety.compare(56, 70, 48, 80, safety.AGRESTI_CAFFO)
    p, q = 57 / 72, 49 / 82
    half = stats.norm.ppf(0.975) * np.sqrt(p * (1 - p) / 72 + q * (1 - q) / 82)
    assert (low, high) == pytest.approx((p - q - half, p - q + half))


def test_the_adjusted_p_values_are_rs_p_adjust() -> None:
    p = np.array([0.01, 0.02, 0.03, 0.04, 0.05])
    assert safety.adjusted(p, safety.HOLM) == pytest.approx([0.05, 0.08, 0.09, 0.09, 0.09])
    assert safety.adjusted(p, safety.BENJAMINI_HOCHBERG) == pytest.approx([0.05] * 5)


def test_hys_law_takes_each_subjects_peaks_and_leaves_cholestasis_out() -> None:
    """FDA 2009: ALT "3-fold or greater", bilirubin "to >2xULN", no cholestasis."""
    from dev.packs.clinical_trials.charts.edish import hy_cases, peaks

    rows = pd.DataFrame({"subject": ["late", "late", "edge", "chole"], "alt": [5.0, 1.0, 3.0, 6.0],
                         "bilirubin": [1.0, 2.5, 4.0, 3.0], "alp": [1.0, 1.0, 1.0, 2.0]})
    found = peaks(rows).set_index("subject")
    assert hy_cases(found).to_dict() == {"late": True, "edge": True, "chole": False}
    assert hy_cases(found.drop(columns="alp"))["chole"]


def test_the_adverse_events_dialog_writes_and_draws(qapp, repo) -> None:
    from dev.demo.demo_operations import _wait_for_background
    from dev.packs.clinical_trials.data_operations.adverse_events_dialog import AdverseEventsDialog

    repo.import_dataframe(_events(), table_name="events", normalize_columns=False)
    dialog = AdverseEventsDialog(repo=repo, table="events")
    dialog.roles_widget.set_casting({"arm": ["arm"], "subject": ["subject"], "term": ["term"], "soc": ["soc"]})
    dialog.ok()
    _wait_for_background(dialog)
    assert dialog.created_figure_ids, dialog.problems()
    descriptor = repo.load_figure_descriptor(dialog.created_figure_ids[0])
    figure = Figure()
    FigureCanvasAgg(figure)
    render_figure_from_descriptor(figure=figure, descriptor=descriptor, repo=repo)
    dots, forest = figure.axes[:2]
    assert [text.get_text() for text in dots.get_yticklabels()] == ["Nausea", "Diarrhoea", "Rash"]
    assert [text.get_text() for text in forest.get_yticklabels()] == ["Nausea", "Diarrhoea", "Rash"]
    dialog.close()


# -- patient-level charts ---------------------------------------------------------------------------------------
def _patient_chart(repo, chart: str, frame: pd.DataFrame, options: dict[str, Any] | None = None) -> Any:
    repo.import_dataframe(frame, table_name="patients", normalize_columns=False)
    figure_id = int(repo.create_figure_descriptor(name=chart, nrows=1, ncols=1, options={}))
    axis_id = int(repo.create_axis_descriptor(figure_id=figure_id, axis_index=0, chart_type=chart, title="",
                                              x_label="", y_label="", options=options or {}))
    repo.create_series_descriptor(axis_id=axis_id, series_index=0, name="s", sql_query='SELECT * FROM "patients"',
                                  roles={name: name for name in frame.columns}, style={})
    figure = Figure()
    FigureCanvasAgg(figure)
    render_figure_from_descriptor(figure=figure, descriptor=repo.load_figure_descriptor(figure_id), repo=repo)
    figure.canvas.draw()
    return figure.axes[0]


def _visits() -> pd.DataFrame:
    """Three subjects at 0, 2, 4, 6: b has no row at 4, c has one there without its value."""
    rows = [(s, time, -5.0 * time) for s in "abc" for time in (0.0, 2.0, 4.0, 6.0) if (s, time) != ("b", 4.0)]
    return pd.DataFrame([(s, time, None if (s, time) == ("c", 4.0) else change) for s, time, change in rows],
                        columns=["subject", "time", "change"])


def _segments(ax) -> dict[int, list[tuple[float, float]]]:
    """The times each line of the chart joins."""
    found = {}
    for index, line in enumerate(line for line in ax.lines if line.get_marker() == "o"):
        x, y = (np.asarray(values, dtype=float) for values in line.get_data())
        found[index] = [(x[i], x[i + 1]) for i in range(len(x) - 1) if np.isfinite(y[i]) and np.isfinite(y[i + 1])]
    return found


def test_a_missed_visit_breaks_the_spider_line(repo) -> None:
    joined = _segments(_patient_chart(repo, "Spider Plot", _visits()))
    assert joined == {0: [(0, 2), (2, 4), (4, 6)], 1: [(0, 2)], 2: [(0, 2)]}


def test_without_breaks_only_an_empty_value_parts_the_spider_line(repo) -> None:
    joined = _segments(_patient_chart(repo, "Spider Plot", _visits(), {"break_gaps": False}))
    assert joined == {0: [(0, 2), (2, 4), (4, 6)], 1: [(0, 2), (2, 6)], 2: [(0, 2)]}


def test_subjects_seen_on_days_of_their_own_have_no_scheduled_visit() -> None:
    from clinical_trials import patients

    rows = pd.DataFrame({"subject": list("aaabbb"), "time": [0.0, 13.0, 29.0, 0.0, 15.0, 31.0], "change": 1.0})
    assert patients.scheduled_visits(rows).tolist() == [0.0]


def test_the_best_change_is_after_baseline_and_sorted(repo) -> None:
    """a only grew: its best is +10, not the baseline's 0. d has the baseline alone and no bar."""
    frame = pd.DataFrame([("a", 0, 0), ("a", 2, 10), ("a", 4, 30), ("b", 0, 0), ("b", 2, -50), ("b", 4, -20),
                          ("c", 0, 0), ("c", 2, -5), ("d", 0, 0)], columns=["subject", "time", "change"])
    ax = _patient_chart(repo, "Tumour Response", frame, {"names": True})
    assert [bar.get_height() for bar in ax.patches] == [10, -5, -50]
    assert [text.get_text() for text in ax.get_xticklabels()] == ["a", "c", "b"]


def test_the_swimmer_has_its_bars_events_and_arrows(repo) -> None:
    frame = pd.DataFrame([("a", 0, 3, "x", "", 0), ("a", 3, 5, "y", "", 1), ("b", 0, 9, "x", "", 0),
                          ("b", None, 4, "", "Response", 0)],
                         columns=["subject", "start", "end", "group", "event", "ongoing"])
    ax = _patient_chart(repo, "Swimmer Plot", frame)
    assert [text.get_text() for text in ax.get_yticklabels()] == ["b", "a"]  # the longest at the top
    bars = sorted((round(bar.get_y() + bar.get_height() / 2), bar.get_x(), bar.get_width()) for bar in ax.patches)
    assert bars == [(0, 0, 3), (0, 3, 2), (1, 0, 9)]
    marks = {line.get_label(): (list(line.get_xdata()), list(line.get_ydata())) for line in ax.lines}
    assert marks["Response"] == ([4], [1])
    assert ([5], [0]) in [(list(line.get_xdata()), list(line.get_ydata())) for line in ax.lines if line.get_marker() == ">"]


# -- charts -----------------------------------------------------------------------------------------------------
def _chart(name: str, data: dict[str, Any], options: dict | None = None) -> Any:
    from dev.packs.clinical_trials.charts.consort import ConsortAxisRenderer
    from dev.packs.clinical_trials.charts.visit_means import VisitMeansAxisRenderer

    figure = Figure(figsize=(9, 6), layout="tight")
    FigureCanvasAgg(figure)
    renderer = {"visits": VisitMeansAxisRenderer, "consort": ConsortAxisRenderer}[name]()
    ax = figure.subplots()
    renderer.render_axis(ax, [SeriesData(name="s", df=SeriesFrame(data), style={})], options or {})
    figure.savefig(io.BytesIO(), format="png")
    return ax


def test_the_means_and_the_numbers_are_those_of_the_rows_and_a_missing_visit_breaks_the_line() -> None:
    data = {"x": [0, 0, 4, 8, 8, 0, 4, 4], "y": [1, 3, 5, 6, 8, 2, 3, 5.0], "group": ["a"] * 5 + ["b"] * 3}
    ax = _chart("visits", data, {"dodge": False})
    first, second = [np.asarray(container.lines[0].get_ydata(orig=False), dtype=float) for container in ax.containers]
    np.testing.assert_allclose(first, [2, 5, 7])
    assert np.isnan(second[2])
    rows = [text for text in ax.texts if getattr(text, "is_at_risk_row", False)]
    assert [row.get_text() for row in rows] == ["n", "a", "b"]
    assert rows[1].counts(np.array([0, 4, 8.0])).tolist() == [2, 1, 2]
    assert rows[2].counts(np.array([0, 4, 8.0])).tolist() == [1, 2, 0]


def test_visits_may_be_names() -> None:
    ax = _chart("visits", {"x": ["Screening", "Baseline", "End"], "y": [1.0, 2, 3]})
    assert [label.get_text() for label in ax.get_xticklabels()] == ["Screening", "Baseline", "End"]


def _flow() -> dict[str, list]:
    frame = demo.trial()["flow"].rename(columns={"n": "count"})
    return {name: frame[name].tolist() for name in frame.columns}


def test_the_demo_flow_adds_up_and_a_wrong_number_is_said() -> None:
    assert not any("do not add up" in text.get_text() for text in _chart("consort", _flow()).texts)
    data = _flow()
    data["count"][-1] -= 1
    assert any("do not add up" in text.get_text() for text in _chart("consort", data).texts)


# -- through the application ------------------------------------------------------------------------------------
@pytest.mark.parametrize("chart", ["Means over Visits", "Kaplan-Meier"])
def test_a_large_series_is_not_sampled(chart: str, tmp_path: Path) -> None:
    """A sample of the rows would give wrong means, survival and numbers of subjects."""
    repo = SqliteRepo(tmp_path / "p.dhub")
    n = 5000
    repo.import_dataframe(pd.DataFrame({"x": np.ones(n), "y": np.ones(n)}), table_name="t", normalize_columns=False)
    figure_id = int(repo.create_figure_descriptor(name="f"))
    axis_id = int(repo.create_axis_descriptor(figure_id=figure_id, axis_index=0, chart_type=chart, title="",
                                              x_label="", y_label="", options={"at_risk": True}))
    roles = {"x": "x", "y": "y"} if chart == "Means over Visits" else {"time": "time", "event": "event"}
    names = list(roles)
    repo.create_series_descriptor(axis_id=axis_id, series_index=0, name="s", style={}, roles=roles,
                                  sql_query=f"SELECT x AS {names[0]}, y AS {names[1]} FROM t")
    figure = Figure()
    render_figure_from_descriptor(figure=figure, descriptor=repo.load_figure_descriptor(figure_id), repo=repo)
    rows = [text for text in figure.axes[0].texts if getattr(text, "is_at_risk_row", False)]
    repo.close()
    assert rows[-1].counts(np.array([1.0])).tolist() == [n]


def test_the_dialogs_write_and_draw(qapp, repo) -> None:
    from dev.demo.demo_operations import _wait_for_background
    from dev.packs.clinical_trials.data_operations.baseline_table_dialog import BaselineDialog
    from dev.packs.clinical_trials.data_operations.randomisation_dialog import RandomisationDialog
    from dev.packs.clinical_trials.data_operations.time_to_event_dialog import TimeToEventDialog
    from dev.packs.clinical_trials.data_operations.trial_size_dialog import TrialSizeDialog

    tables = demo.trial()
    for name in ("subjects", "outcomes"):
        repo.import_dataframe(tables[name], table_name=name, normalize_columns=False)
    cases = ((BaselineDialog, "subjects", {"arm": ["arm"], "variables": ["age", "sex"]}),
             (TimeToEventDialog, "outcomes", {"response": ["months"], "status": ["status"], "group": ["arm"]}))
    for cls, table, roles in cases:
        dialog = cls(repo=repo, table=table)
        dialog.roles_widget.set_casting(roles)
        dialog.ok()
        _wait_for_background(dialog)
        assert dialog.created_figure_ids, dialog.problems()
        dialog.close()
    for cls in (RandomisationDialog, TrialSizeDialog):
        figure_id = int(repo.create_figure_descriptor(name="scratch"))
        repo.create_axis_descriptor(figure_id=figure_id, axis_index=0, chart_type="Scatter Plot", title="",
                                    x_label="", y_label="", options={})
        dialog = cls(repo=repo, figure_id=figure_id)
        before = len(repo.list_user_tables()) + len(_generated(repo))
        dialog.ok()
        _wait_for_background(dialog)
        assert len(repo.list_user_tables()) + len(_generated(repo)) > before
        dialog.close()


def _generated(repo: SqliteRepo) -> list[str]:
    found = repo.query_df("SELECT name FROM sqlite_master WHERE type = 'table' AND name LIKE '\\_%' ESCAPE '\\'")
    return [name for name in found["name"] if not str(name).startswith("__")]


def test_the_demo_project_has_its_eleven_figures() -> None:
    path = next((PACK / "demo").glob("*.dhub"))
    with sqlite3.connect(f"file:{path}?mode=ro&immutable=1", uri=True) as connection:
        assert connection.execute("select count(*) from __figure_descriptors__").fetchone()[0] == 11


# -- translations -----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("code", ["de", "es", "fr"])
def test_every_translated_call_of_the_pack_has_a_translation(code: str) -> None:
    """Italian is not here: its catalogue is written by hand."""
    known = set()
    for folder in (Path(i18n.LOCALES_DIR, code), PACK / "locales" / code):
        for path in folder.rglob("*.po"):
            known |= set(i18n._parse_po(path))
    assert i18n.source_translator_calls(PACK) - known == set()


# -- interim looks ----------------------------------------------------------------------------------------------
EQUAL = interim.equal_looks


@pytest.mark.parametrize("looks, pocock, obrien_fleming", [
    # The constants of Jennison and Turnbull 2000, tables 2.1 and 2.3, as quoted by J. Koopmeiners' lectures
    # (University of Minnesota, PubH 8482, week 3) for 4 and 6 looks; 3 and 5 from Stata's manual (gs, gsbounds).
    (3, 2.2895, 2.0040), (4, 2.361, 2.024), (5, 2.4132, 2.0401), (6, 2.453, 2.053)])
def test_the_classic_boundaries_are_the_published_ones(looks: int, pocock: float, obrien_fleming: float) -> None:
    digits = 5e-5 if looks in (3, 5) else 5e-4
    found = interim.boundary(interim.POCOCK, EQUAL(looks))
    assert found.z == pytest.approx([pocock] * looks, abs=digits + 1e-6)
    found = interim.boundary(interim.OBRIEN_FLEMING, EQUAL(looks))
    assert found.z == pytest.approx(obrien_fleming * np.sqrt(looks / np.arange(1, looks + 1)), abs=2.5 * digits)


def test_sas_seqdesigns_obrien_fleming() -> None:
    """SAS Global Forum 2009, paper 311: 4 looks, power 0.9; a difference of 10 with SD 20, 171.8447 subjects."""
    found = interim.boundary(interim.OBRIEN_FLEMING, EQUAL(4), power=0.9)
    assert found.z == pytest.approx([4.04859, 2.86278, 2.33745, 2.02429], abs=2e-5)
    fixed = 4 * 20**2 * (stats.norm.isf(0.025) + stats.norm.ppf(0.9)) ** 2 / 10**2
    assert fixed * found.inflation == pytest.approx(171.8447, abs=1e-3)
    assert fixed * found.expected_null == pytest.approx(170.7627, abs=1e-3)
    assert fixed * found.expected_effect == pytest.approx(129.0137, abs=1e-3)


@pytest.mark.parametrize("kind, looks, power, ratio", [
    # Stata's manual: four digits. The lectures above, from tables 2.2 and 2.4 of the book: three.
    (interim.POCOCK, 3, 0.9, 1.1506), (interim.OBRIEN_FLEMING, 3, 0.9, 1.0161),
    (interim.POCOCK, 5, 0.8, 1.2286), (interim.OBRIEN_FLEMING, 5, 0.8, 1.0284),
    (interim.POCOCK, 4, 0.8, 1.202), (interim.POCOCK, 6, 0.8, 1.249), (interim.POCOCK, 8, 0.8, 1.279),
    (interim.POCOCK, 4, 0.9, 1.183), (interim.POCOCK, 6, 0.9, 1.225), (interim.POCOCK, 8, 0.9, 1.252),
    (interim.OBRIEN_FLEMING, 4, 0.8, 1.024), (interim.OBRIEN_FLEMING, 6, 0.8, 1.032),
    (interim.OBRIEN_FLEMING, 8, 0.8, 1.037), (interim.OBRIEN_FLEMING, 4, 0.9, 1.022),
    (interim.OBRIEN_FLEMING, 6, 0.9, 1.030), (interim.OBRIEN_FLEMING, 8, 0.9, 1.034)])
def test_the_largest_size_is_the_published_one(kind: str, looks: int, power: float, ratio: float) -> None:
    digits = 5e-5 if looks in (3, 5) else 5e-4
    assert interim.boundary(kind, EQUAL(looks), power=power).inflation == pytest.approx(ratio, abs=digits + 1e-6)


def test_lan_demets_is_gsdesigns_stata_and_rpacts() -> None:
    # gsDesign technical manual, 8.1: sfLDPocock, test.type 2, alpha 0.025 a side.
    found = interim.boundary(interim.SPEND_POCOCK, EQUAL(4), alpha=0.05, power=0.8)
    assert found.z == pytest.approx([2.368328, 2.367524, 2.358168, 2.350030], abs=2e-6)
    assert found.alpha_spent / 2 == pytest.approx([0.00893435, 0.01550287, 0.02069973, 0.025], abs=1e-7)
    # Stata's manual, gsbounds: error-spending O'Brien-Fleming style, upper one-sided.
    one = interim.boundary(interim.SPEND_OBRIEN_FLEMING, EQUAL(5), alpha=0.025, two_sided=False, power=0.8)
    assert one.z == pytest.approx([4.8769, 3.3570, 2.6803, 2.2898, 2.0310], abs=6e-5)
    assert one.inflation == pytest.approx(1.0247, abs=5e-5)
    # rpact's vignettes: unequal looks, and looks moved to 205 and 285 events of 387.
    for times, z, power in (((0.33, 0.67, 1), [3.731, 2.504, 1.994], None),
                            ((0.5, 0.75, 1), [2.963, 2.359, 2.014], [0.1680, 0.5400, 0.8]),
                            ((205 / 387, 285 / 387, 1), [2.867, 2.393, 2.011], None)):
        found = interim.boundary(interim.SPEND_OBRIEN_FLEMING, times, alpha=0.025, two_sided=False, power=0.8)
        assert found.z == pytest.approx(z, abs=6e-4)
        if power:
            assert found.power == pytest.approx(power, abs=6e-5)


@pytest.mark.parametrize("two_sided", [True, False])
def test_the_integration_agrees_with_the_multivariate_normal(two_sided: bool) -> None:
    times, z, drift = np.array([0.2, 0.55, 1.0]), np.array([2.6, 2.3, 2.1]), 1.7
    covariance = np.sqrt(np.minimum.outer(times, times) / np.maximum.outer(times, times))
    stay = [stats.multivariate_normal(drift * np.sqrt(times[:k]), covariance[:k, :k], abseps=1e-9, releps=1e-9,
                                      maxpts=2_000_000, seed=1).cdf(z[:k], lower_limit=-z[:k] if two_sided else None)
            for k in (1, 2, 3)]
    found = interim.crossing_probabilities(z, times, two_sided=two_sided, drift=drift)
    assert 1 - np.cumsum(found) == pytest.approx(stay, abs=1e-6)


@pytest.mark.parametrize("kind", [kind for kind in (interim.OBRIEN_FLEMING, interim.POCOCK, *interim.SPENDING)])
@pytest.mark.parametrize("times", [[1.0], [0.01, 0.02, 0.98, 1.0], EQUAL(20)])
def test_every_boundary_spends_alpha_and_reaches_the_power(kind: str, times: Any) -> None:
    for two_sided in (True, False):
        for alpha in (0.0001, 0.05, 0.3):
            found = interim.boundary(kind, times, alpha=alpha, two_sided=two_sided, power=0.85)
            assert found.alpha_spent[-1] == pytest.approx(alpha, rel=1e-6)
            assert found.power[-1] == pytest.approx(0.85, abs=1e-8)
            assert np.all(np.isfinite(found.z)) and found.inflation >= 1 - 1e-9


@pytest.mark.parametrize("times", [[0.5, 0.4, 1], [0.5, 0.9], [0.5, 0.505, 1], [0.0, 1], [0.5, 1.2], [float("nan"), 1]])
def test_fractions_that_are_no_plan_are_refused(times: list[float]) -> None:
    with pytest.raises(ValueError, match="fraction"):
        interim.boundary(interim.POCOCK, times)


def test_the_first_crossing_counts_and_a_one_sided_test_ignores_the_other_side() -> None:
    found = interim.boundary(interim.POCOCK, EQUAL(3))
    assert interim.crossed_at(found, [1.0, -2.5, 3.0]) == 2
    assert interim.crossed_at(found, [1.0, -2.5], two_sided=False) is None
    assert interim.crossed_at(found, [1.0]) is None
    assert interim.sizes(found, 200).tolist() == [math.ceil(200 * found.inflation * t) for t in found.times]


def test_the_interim_dialog_writes_draws_and_says_where_it_crossed(qapp, repo) -> None:
    from dev.demo.demo_operations import _wait_for_background
    from dev.packs.clinical_trials.data_operations.interim_dialog import InterimDialog

    figure_id = int(repo.create_figure_descriptor(name="scratch"))
    repo.create_axis_descriptor(figure_id=figure_id, axis_index=0, chart_type="Scatter Plot", title="",
                                x_label="", y_label="", options={})
    dialog = InterimDialog(repo=repo, figure_id=figure_id)
    dialog._parameter_form_spec.set_values({"kind": interim.SPEND_OBRIEN_FLEMING, "times": "0.5, 0.75, 1",
                                            "fixed_size": 380, "observed": "1.9, 2.5"})
    result = dialog.compute_results()[0]
    assert "Crossed at look 2" in dialog.result_section(result)
    assert result.to_df()["Observed z"].isna().tolist() == [False, False, True]
    dialog.ok()
    _wait_for_background(dialog)
    drawn = repo.query_df("SELECT id FROM __figure_descriptors__ ORDER BY id")["id"].tolist()
    assert drawn == [figure_id, int(dialog.created_figure_ids[-1])], "an empty figure was left beside the chart"
    axis = repo.load_figure_descriptor(int(dialog.created_figure_ids[-1])).axes[0]
    assert len(axis.series) == 3
    y = [repo.query_df(series.sql_query)["y"].tolist() for series in axis.series]
    assert y[0] == [-value for value in y[1]] and y[2] == [1.9, 2.5]
    dialog._parameter_form_spec.set_values({"observed": "1, 2, 3, 4"})
    with pytest.raises(ValueError, match="more observed"):
        dialog.compute_results()
    dialog.close()
