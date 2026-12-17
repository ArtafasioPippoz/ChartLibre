"""Advanced SPC, troubleshooting: the comparison table and the order of attention."""
from __future__ import annotations

import numpy as np
import pandas as pd

from app.analysis import spc_compare as compare
from app.analysis import spc_study as spc


def _study(**limits) -> spc.Study:
    rng = np.random.default_rng(8)
    values = {"steady": rng.normal(10, 1, 80), "off": rng.normal(13, 1, 80),
              "drifting": rng.normal(10, 1, 80) + np.linspace(-3, 3, 80)}
    frame = pd.DataFrame([(name, t, v) for name, column in values.items() for t, v in enumerate(column)],
                         columns=["m", "t", "x"])
    sources, _notes = spc.split_sources(frame, "x", source="m", time="t")
    return spc.study(sources, **limits)


def test_the_machine_with_no_concern_comes_last_and_the_others_say_why():
    ranked = compare.rank(_study())

    assert ranked[-1].machine == "steady" and ranked[-1].score < ranked[1].score
    reasons = {entry.machine: " ".join(text for text, _values in entry.reasons) for entry in ranked}
    assert "centre" in reasons["off"]
    assert "over time" in reasons["drifting"] and "signal" in reasons["drifting"]


def test_the_table_has_a_row_per_machine_with_each_chosen_rule():
    table = compare.comparison_table(_study(lsl=6, usl=16))

    assert list(table["Machine"]) == ["drifting", "off", "steady"]
    assert {"Rule 1", "Rule 2", "Spread signals", "Cpk", "Ppk"} <= set(table.columns)
    drifting = table.set_index("Machine").loc["drifting"]
    assert drifting["Overall / within"] > 1.3 and drifting["Rule 1"] > 0
