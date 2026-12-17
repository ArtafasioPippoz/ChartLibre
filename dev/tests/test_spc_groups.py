"""Advanced SPC, machines as subgroups: periods, the three-way chart, ANOM and the variance components."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.analysis import spc_groups as groups
from app.analysis import spc_study as spc


def _frame(cell: int = 2, periods: int = 30, shifts=(0.0, 0.0, 5.0), seed: int = 4) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = [(p, name, 10 + shift + rng.normal()) for p in range(periods)
            for name, shift in zip("ABC", shifts) for _ in range(cell)]
    return pd.DataFrame(rows, columns=["t", "machine", "x"])


def _run(frame: pd.DataFrame, **period) -> groups.Groups:
    sources, _notes = spc.split_sources(frame, "x", source="machine", time="t")
    labels, said = groups.period_labels(frame, time="t", **period)
    return groups.study_groups(spc.study(sources), labels, said, "x")


def test_the_machine_far_from_the_others_is_found_and_owns_the_variance():
    found = _run(_frame())

    outside = [row.Machine for row in found.anom.itertuples() if not row.Low <= found.grand <= row.High]
    assert "C" in outside
    share = dict(zip(found.components["Source"], found.components["Percent"]))
    assert share["Between machines"] > 70
    assert sum(share.values()) == pytest.approx(100)
    assert len(found.cells) == 90 and found.cells["S"].notna().all()
    assert found.periods.sources[0].source.sizes.tolist() == [6] * 30
    # The machines inside a subgroup widen its spread well beyond the machines' own.
    assert found.periods.sources[0].limits.sigma > 2


def test_balanced_components_are_those_of_the_two_way_anova():
    # Two periods, two machines, two values: cell means 1, 3 / 5, 7; within each cell the variance is 2.
    frame = pd.DataFrame({"t": [1] * 4 + [2] * 4, "machine": ["A", "A", "B", "B"] * 2,
                          "x": [0, 2, 2, 4, 4, 6, 6, 8]})
    found = _run(frame)
    variance = dict(zip(found.components["Source"], found.components["Variance"]))

    assert variance["Within"] == pytest.approx(2)
    assert variance["Machine x period"] == 0
    assert variance["Between machines"] == pytest.approx((8 - 0) / 4)  # MS 8, interaction MS 0, n x P = 4
    assert variance["Between periods"] == pytest.approx((32 - 0) / 4)


def test_one_value_per_cell_is_said_and_has_no_spread_chart():
    found = _run(_frame(cell=1))

    assert found.cells["S"].isna().all()
    assert list(found.components["Source"])[-1] == "Machine x period and within"
    assert any("no spread inside a cell" in text for text, _values in found.notes)


def test_periods_from_dates():
    frame = pd.DataFrame({"t": ["2026-03-02 05:00", "2026-03-02 07:00", "2026-03-02 15:00", "2026-03-03 07:00"]})

    shift, _said = groups.period_labels(frame, time="t", kind=groups.SHIFT)
    day, _said = groups.period_labels(frame, time="t")

    assert shift.dt.strftime("%d %H").tolist() == ["01 22", "02 06", "02 14", "03 06"]
    assert day.dt.day.tolist() == [2, 2, 2, 3]  # no time is shared: the day
    with pytest.raises(ValueError):
        groups.period_labels(pd.DataFrame({"t": [1, 2]}), time="t", kind=groups.WEEK)
