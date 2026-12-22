"""Advanced SPC: the split by machine, each one's limits, the global ones and the chart proposed."""
from __future__ import annotations

import statistics
from datetime import date

import numpy as np
import pandas as pd
import pytest

from app.analysis import control_charts as cc
from app.analysis import special_charts as special
from app.analysis import spc_study as spc

#: Moving ranges of A: 2 1 2 1 (mean 1.5); of B: 4 4 4 2 (mean 3.5).
A = [10, 12, 11, 13, 12]
B = [20, 24, 20, 24, 22]
D2 = 1.128


def _machines() -> pd.DataFrame:
    # The machines' rows are interleaved, as a log of both would be.
    return pd.DataFrame({"machine": ["A", "B"] * 5, "t": np.repeat(np.arange(5), 2),
                         "x": [v for pair in zip(A, B) for v in pair]})


def test_each_machine_has_its_own_limits_from_its_own_moving_ranges():
    sources, notes = spc.split_sources(_machines(), "x", source="machine", time="t")
    study = spc.study(sources)
    first, second = study.sources

    assert notes == []
    assert study.chart == cc.CHART_INDIVIDUALS
    assert [first.source.name, second.source.name] == ["A", "B"]
    assert list(first.source.values) == A and list(first.source.rows) == [0, 2, 4, 6, 8]
    assert first.limits.center == pytest.approx(11.6)
    assert first.limits.sigma == pytest.approx(1.5 / D2)
    assert second.limits.sigma == pytest.approx(3.5 / D2)
    upper, lower = first.limits.band(np.array([1]))
    assert (upper[0], lower[0]) == (pytest.approx(11.6 + 4.5 / D2), pytest.approx(11.6 - 4.5 / D2))


def test_pooled_sigma_ignores_the_machines_offset_and_overall_includes_it():
    sources, _notes = spc.split_sources(_machines(), "x", source="machine")
    study = spc.study(sources)
    pooled, overall = study.global_limits[spc.POOLED], study.global_limits[spc.OVERALL]

    assert pooled.center == overall.center == pytest.approx(16.8)
    assert pooled.sigma == pytest.approx(2.5 / D2)  # (6 + 14) / 8 ranges; none joins A to B
    assert overall.sigma == pytest.approx(statistics.stdev(A + B))
    assert overall.sigma > pooled.sigma
    # Pooled limits are 16.8 +- 6.649: A's 10 and B's 24 are outside.
    assert [r.outside_global[spc.POOLED] for r in study.sources] == [1, 2]

    table = study.table()
    assert list(table["Source"]) == ["A", "B", "All (pooled within)", "All (overall)"]
    assert table["Values"].tolist() == [5, 5, 10, 10]


def test_subgrouped_limits_match_the_control_chart_operation():
    frame = pd.DataFrame({"batch": np.repeat([1, 2], 3), "x": [1, 2, 3, 4, 6, 8]})
    sources, _notes = spc.split_sources(frame, "x", subgroup="batch")
    study = spc.study(sources, cc.CHART_XBAR_R)
    result = study.sources[0]

    assert list(sources[0].points) == [2.0, 6.0]
    assert result.limits.center == pytest.approx(4.0)
    assert result.limits.sigma == pytest.approx(3.0 / 1.693)  # R-bar / d2(3)
    single = cc.variables_chart(cc.CHART_XBAR_R, np.arange(6.0), frame["x"].to_numpy(float), subgroup=3)
    upper, lower = result.limits.band(np.array([3]))
    assert (upper[0], lower[0]) == (pytest.approx(single.upper), pytest.approx(single.lower))


def test_unequal_subgroups_give_a_band_that_follows_the_size():
    frame = pd.DataFrame({"batch": [1, 1, 2, 2, 2, 2, 3], "x": [1, 3, 2, 4, 2, 4, 3]})
    sources, _notes = spc.split_sources(frame, "x", subgroup="batch")

    assert spc.propose_chart(sources).chart == cc.CHART_XBAR_S
    limits = spc.study(sources).sources[0].limits
    # The subgroup of one value has no dispersion: it is plotted, not used for sigma.
    expected = (statistics.stdev([1, 3]) / 0.7979 + statistics.stdev([2, 4, 2, 4]) / 0.9213) / 2
    assert limits.sigma == pytest.approx(expected)
    upper, _lower = limits.band(sources[0].sizes)
    assert upper[2] > upper[0] > upper[1]


@pytest.mark.parametrize(("size", "chart"), [(1, cc.CHART_INDIVIDUALS), (5, cc.CHART_XBAR_R),
                                             (8, cc.CHART_XBAR_R), (9, cc.CHART_XBAR_S)])
def test_the_chart_proposed_follows_the_subgroup_size(size, chart):
    frame = pd.DataFrame({"g": np.repeat(np.arange(25), size), "x": np.random.default_rng(1).normal(size=25 * size)})
    sources, _notes = spc.split_sources(frame, "x", subgroup="g" if size > 1 else "")

    assert spc.propose_chart(sources).chart == chart
    assert spc.propose_chart(sources, small_shifts=True).chart == special.CHART_EWMA


def test_attribute_charts_proposed():
    charts = [spc.propose_attribute_chart(defective_units=d, constant_size=c).chart
              for d in (True, False) for c in (True, False)]
    assert charts == [cc.CHART_NP, cc.CHART_P, cc.CHART_C, cc.CHART_U]


def test_warnings_for_few_points_and_autocorrelation():
    short, _notes = spc.split_sources(pd.DataFrame({"x": [1.0, 2.0, 1.5]}), "x")
    drifting, _notes = spc.split_sources(pd.DataFrame({"x": np.linspace(0, 10, 40)}), "x")

    assert [w[1]["n"] for w in spc.propose_chart(short).warnings] == [3]
    assert any("autocorrelation" in text for text, _values in spc.propose_chart(drifting).warnings)


def test_rows_without_a_value_and_machines_too_small_are_said():
    frame = pd.DataFrame({"m": ["A", "A", "A", "B"], "x": [1, None, 2, 5], "t": ["2026-01-03", "2026-01-01",
                                                                               "2026-01-02", "2026-01-01"]})
    sources, notes = spc.split_sources(frame, "x", source="m", time="t")

    assert [s.name for s in sources] == ["A"]
    assert list(sources[0].values) == [2, 1]  # in date order
    assert [values for _text, values in notes] == [{"count": 1}, {"source": "B"}]
    with pytest.raises(ValueError):
        spc.split_sources(frame.tail(1), "x")


def test_capability_per_machine_uses_its_own_sigma():
    sources, _notes = spc.split_sources(_machines(), "x", source="machine")
    study = spc.study(sources, lsl=0, usl=30)

    assert study.sources[0].capability.indices["Cp"] == pytest.approx(30 / (6 * 1.5 / D2))
    assert "Cpk" in study.table().columns


#: A stable run with two gross errors: the small one shows only once the large one is out.
SPIKED = [10, 11, 10, 11, 10, 11, 10, 11, 60, 10, 11, 10, 11, 10, 11, 10, 11, 16, 10, 11]


def test_screening_recomputes_until_nothing_new_and_never_bridges_a_gap():
    sources, _notes = spc.split_sources(pd.DataFrame({"x": SPIKED}), "x")
    found, _notes = spc.suggest_exclusions(sources)

    assert [(e.point, e.rows, e.found_in) for e in found] == [(8, (8,), 1), (17, (17,), 2)]
    result = spc.study(sources, excluded=[8, 17]).sources[0]
    assert result.excluded.sum() == 2 and result.kept_values.size == 18
    # Every moving range between kept neighbours is 1: those touching an excluded point are not used.
    assert result.limits.sigma == pytest.approx(1 / D2)
    assert result.limits.center == pytest.approx(10.5)
    # Excluded points are still judged.
    assert {8, 17} <= {v.index for v in result.violations}


def test_excluding_one_row_leaves_out_its_whole_subgroup():
    frame = pd.DataFrame({"batch": np.repeat([1, 2, 3], 3), "x": [1, 2, 3, 4, 6, 8, 2, 3, 4]})
    sources, _notes = spc.split_sources(frame, "x", subgroup="batch")
    study = spc.study(sources, cc.CHART_XBAR_R, excluded=[4])

    assert study.sources[0].excluded.tolist() == [False, True, False]
    assert study.sources[0].limits.sigma == pytest.approx(2 / 1.693)
    assert study.table()["Values"].tolist() == [6, 6, 6]


def test_screening_warns_when_much_would_go():
    sources, _notes = spc.split_sources(pd.DataFrame({"x": [10, 11] * 10 + [40] * 4}), "x")
    found, notes = spc.suggest_exclusions(sources)

    assert [e.point for e in found] == [20, 21, 22, 23]
    assert [values["percent"] for text, values in notes if "left out" in text] == [pytest.approx(100 * 4 / 24)]


def test_limits_are_saved_in_the_project_read_back_and_judge_new_data(repo):
    sources, _notes = spc.split_sources(_machines(), "x", source="machine")
    study = spc.study(sources, excluded=[0])
    spc.save_limits(repo, spc.limits_table(study, "x", causes={0: "setup"}))
    spc.save_limits(repo, spc.limits_table(study, "y"))
    spc.save_limits(repo, spc.limits_table(study, "x", causes={0: "setup"}))  # the same again: nothing changes

    table = repo.table_frame(spc.LIMITS_TABLE)
    assert sorted(table["Measure"]) == ["x"] * 4 + ["y"] * 4
    first = table[(table["Measure"] == "x") & (table["Source"] == "A")].iloc[0]
    assert (first["Excluded rows"], first["Causes"]) == ("[0]", '{"0": "setup"}')

    saved = spc.read_limits(table, "x")
    assert saved.chart == cc.CHART_INDIVIDUALS
    assert saved.sources["A"] == study.sources[0].limits
    assert saved.shared[spc.POOLED] == study.global_limits[spc.POOLED]

    new = pd.DataFrame({"machine": ["A", "A", "C", "C"], "x": [30, 31, 5, 6]})
    later, _notes = spc.split_sources(new, "x", source="machine")
    monitored = spc.study(later, fixed=saved)
    assert monitored.sources[0].limits == saved.sources["A"]
    assert [v.index for v in monitored.sources[0].violations] == [0, 1]
    assert [values for _text, values in monitored.notes] == [{"source": "C"}]
    with pytest.raises(ValueError):
        spc.read_limits(table, "z")


@pytest.mark.parametrize(("shift", "scale", "said"), [(0.0, 1.0, "No difference"), (3.0, 1.0, "centres differ"),
                                                      (0.0, 5.0, "vary differently")])
def test_the_comparison_says_which_limits_the_machines_need(shift, scale, said):
    base = np.random.default_rng(2).normal(size=60)
    other = np.random.default_rng(9).normal(size=60)
    frame = pd.DataFrame({"m": ["A"] * 60 + ["B"] * 60, "x": np.concatenate([base, shift + scale * other])})
    sources, _notes = spc.split_sources(frame, "x", source="m")
    comparison = spc.compare_sources(spc.study(sources))

    assert said in comparison.verdict[0]
    assert len(comparison.pairs) == 1
    assert spc.compare_sources(spc.study(sources[:1])) is None


def test_the_points_table_holds_what_the_charts_draw():
    sources, _notes = spc.split_sources(_machines(), "x", source="machine", time="t")
    table = spc.points_table(spc.study(sources, excluded=[0]), timed=True)

    first = table[table["Machine"] == "A"]
    assert first["When"].tolist() == [0, 1, 2, 3, 4]
    assert first["Excluded"].notna().tolist() == [True, False, False, False, False]
    assert first["Z"].iloc[1] == pytest.approx((12 - first["CL"].iloc[0]) / (first["UCL"].iloc[0] - first["CL"].iloc[0]) * 3)


def test_replaced_limits_are_kept_as_history_with_their_reason(repo):
    sources, _notes = spc.split_sources(_machines(), "x", source="machine")
    spc.save_limits(repo, spc.limits_table(spc.study(sources), "x", when=date(2026, 3, 1)))
    second = spc.study(sources, excluded=[0])
    spc.save_limits(repo, spc.limits_table(second, "x", when=date(2026, 4, 1), reason="new nozzle"))

    table = repo.table_frame(spc.LIMITS_TABLE)
    old, new = table[table["Status"] == spc.SUPERSEDED], table[table["Status"] == spc.CURRENT]
    assert (len(old), len(new)) == (4, 4)
    assert set(old["Until"]) == {"2026-04-01"} and set(old["Version"]) == {1}
    assert set(new["Version"]) == {2} and set(new["Reason"]) == {"new nozzle"}
    assert spc.read_limits(table, "x").sources["A"] == second.sources[0].limits


def test_only_the_chosen_rules_signal():
    # Ten in a row above the centre, none beyond the limits.
    sources, _notes = spc.split_sources(pd.DataFrame({"x": [10, 11] * 6 + [8.9, 9.1] * 6}), "x")

    assert spc.study(sources, rules=(1,)).sources[0].violations == []
    assert spc.study(sources, rules=(1, 2)).sources[0].violations
    assert {r for v in spc.study(sources, rules=(1, 2)).sources[0].violations for r in v.rules} == {2}


def test_the_spread_charts_have_the_textbook_limits():
    sources, _notes = spc.split_sources(_machines(), "x", source="machine")
    moving = spc.dispersion(spc.study(sources).sources[0], cc.CHART_INDIVIDUALS)

    assert moving.kind == "MR" and np.isnan(moving.values[0])
    assert moving.values[1:].tolist() == [2, 1, 2, 1]
    assert moving.center[1] == pytest.approx(1.5)
    assert moving.upper[1] == pytest.approx(3.267 * 1.5, rel=1e-3)  # D4 for n = 2
    assert moving.lower[1] == 0 and not moving.signal.any()

    frame = pd.DataFrame({"batch": np.repeat([1, 2], 5), "x": [1, 2, 3, 4, 5, 2, 4, 6, 8, 10]})
    groups, _notes = spc.split_sources(frame, "x", subgroup="batch")
    ranges = spc.dispersion(spc.study(groups, cc.CHART_XBAR_R).sources[0], cc.CHART_XBAR_R)
    assert ranges.values.tolist() == [4, 8]
    assert ranges.upper[0] == pytest.approx(2.114 * 6, rel=1e-3)  # D4 x R-bar for n = 5


def _shifted() -> list[spc.Source]:
    rng = np.random.default_rng(1)
    frame = pd.DataFrame({"y": np.concatenate([rng.normal(10, 1, 40), rng.normal(11, 1, 20)])})
    return spc.split_sources(frame, "y")[0]


@pytest.mark.parametrize("chart", spc.SMALL_SHIFT_CHARTS)
def test_an_ewma_or_cusum_study_plots_its_own_line_and_signals_the_shift(chart):
    sources = _shifted()
    shewhart = spc.study(sources, cc.CHART_INDIVIDUALS)
    result = spc.study(sources, chart)
    found = result.sources[0]
    table = spc.points_table(result, timed=False)

    assert found.trace is not None and shewhart.sources[0].trace is None
    # The centre and sigma are the individuals chart's; the plotted values, limits and signals are the chart's.
    assert found.limits == shewhart.sources[0].limits
    assert len(table) == 60 and not np.allclose(table["Value"], spc.points_table(shewhart, timed=False)["Value"])
    assert found.violations and found.violations[-1].index >= 40  # the shift is signalled
    assert not any(v.index >= 40 for v in shewhart.sources[0].violations)  # Shewhart misses the shift
    assert table["Signal"].notna().sum() == len(found.violations)


def test_the_ewma_weight_and_the_cusum_decision_interval_are_used():
    sources = _shifted()
    slow = spc.study(sources, special.CHART_EWMA, smoothing=0.05).sources[0].trace
    quick = spc.study(sources, special.CHART_EWMA, smoothing=0.9).sources[0].trace
    assert np.ptp(slow.values) < np.ptp(quick.values)
    strict = spc.study(sources, special.CHART_CUSUM, cusum_h=2.0).sources[0]
    lax = spc.study(sources, special.CHART_CUSUM, cusum_h=9.0).sources[0]
    assert len(strict.violations) > len(lax.violations)
    assert strict.trace.upper[0] < lax.trace.upper[0]
