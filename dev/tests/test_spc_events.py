"""Advanced SPC: events set against the charts."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.analysis import spc_events as events
from app.analysis import spc_study as spc


def _study(values_b: np.ndarray) -> spc.Study:
    rng = np.random.default_rng(3)
    moments = pd.date_range("2026-03-02", periods=values_b.size, freq="h").astype(str)
    frame = pd.DataFrame([(name, t, v) for name, values in (("A", rng.normal(10, 1, values_b.size)),
                                                            ("B", values_b))
                          for t, v in zip(moments, values)], columns=["m", "t", "x"])
    sources, _notes = spc.split_sources(frame, "x", source="m", time="t")
    return spc.study(sources)


def _said(items) -> str:
    return "; ".join(text.format(**values) for text, values in items)


def _log(rows) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["date", "machine", "kind"])


def test_an_event_that_moves_the_level_is_found_and_the_signals_name_it():
    values = np.random.default_rng(4).normal(10, 1, 200)
    starts = (30, 80, 130, 180)
    for start in starts:  # five points high after each, the rest as before
        values[start:start + 5] += 6
    moments = pd.date_range("2026-03-02", periods=200, freq="h")
    log = _log([(str(moments[s]), "B", "refill") for s in starts]
               + [(str(moments[s]), "A", "break") for s in (20, 60, 100, 140)])
    found = events.relate(_study(values), log, date="date", machine="machine", kind="kind")

    said = _said(found.findings)
    assert "signals are commoner after “refill”" in said and "after “refill” the level moves by +" in said
    assert "break" not in said
    named = found.signals[found.signals["Machine"] == "B"]["Events before"]
    assert named.str.startswith("refill").mean() > 0.7


def test_few_events_and_strangers_are_said():
    moments = pd.date_range("2026-03-02", periods=50, freq="h")
    log = _log([(str(moments[10]), "B", "stop"), (str(moments[20]), "Z", "stop"), ("2027-01-01", "B", "stop"),
                ("not a date", "B", "stop")])
    found = events.relate(_study(np.random.default_rng(5).normal(10, 1, 50)), log, date="date",
                          machine="machine", kind="kind")

    notes = _said(found.notes)
    assert "too few to judge" in notes and "Z" in notes and "outside" in notes and "readable date" in notes
    assert found.placed["Point"].tolist() == [11]
    assert np.isnan(found.effects["p step"].iloc[0])


def test_an_event_with_no_machine_is_for_all_and_row_order_has_no_dates():
    log = _log([("2026-03-02 05:00", "", "power cut")])
    found = events.relate(_study(np.random.default_rng(6).normal(10, 1, 40)), log, date="date",
                          machine="machine", kind="kind")
    assert found.placed["Machine"].tolist() == ["A", "B"]

    sources, _notes = spc.split_sources(pd.DataFrame({"x": np.arange(20.0)}), "x")
    with pytest.raises(ValueError, match="need dates"):
        events.relate(spc.study(sources), log, date="date")


def test_a_state_lasts_until_the_next_one_and_is_judged_by_the_size_of_its_steps():
    values = np.random.default_rng(7).normal(10, 1, 200)
    starts = [20, 60, 100, 140]
    for i, start in enumerate(starts):  # each lot its own level, up and down
        values[start:(starts + [200])[i + 1]] += (6, -6, 6, -6)[i]
    moments = pd.date_range("2026-03-02", periods=200, freq="h")
    log = _log([(str(moments[s]), "B", "lot") for s in starts])
    found = events.relate(_study(values), log, date="date", machine="machine", kind="kind",
                          lasting={"lot": events.NEXT})

    assert "the level changes with each “lot”" in _said(found.findings)
    assert np.isnan(found.effects["p signals"].iloc[0])
    assert found.effects["Points covered"].iloc[0] == 180


def test_a_time_after_the_event():
    moments = pd.date_range("2026-03-02", periods=40, freq="h")
    log = _log([(str(moments[10]), "B", "wash")])
    found = events.relate(_study(np.random.default_rng(8).normal(10, 1, 40)), log, date="date",
                          machine="machine", kind="kind", lasting={"wash": "t14400"})

    assert found.effects["Points covered"].iloc[0] == 4
    assert found.effects["Lasts"].iloc[0] == "4 hours"
