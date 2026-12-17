"""Advanced SPC, troubleshooting: the tree over the machine, the chosen factors and the calendar."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.analysis import spc_partition as part
from app.analysis import spc_study as spc


def _frame() -> pd.DataFrame:
    rng = np.random.default_rng(3)
    moments = pd.date_range("2026-03-02", periods=120, freq="2h")
    frame = pd.DataFrame({"t": np.tile(moments.astype(str), 2), "m": np.repeat(["A", "B"], 120),
                          "lot": np.tile(np.repeat(["old", "new"], 60), 2)})
    # B runs high at night; the lot, which changed half way, does nothing.
    night = np.tile((moments.hour < 6).astype(float), 2)
    frame["x"] = 10 + rng.normal(0, 0.5, 240) + 3 * night * (frame["m"] == "B")
    return frame


def _run(**kwargs) -> part.Partition:
    frame = _frame()
    sources, _notes = spc.split_sources(frame, "x", source="m", time="t")
    return part.partition_study(spc.study(sources), frame, measure="x", factors=["lot"], kinds={}, time="t",
                                **kwargs)


def test_the_tree_finds_the_machine_and_the_hours_that_matter():
    found = _run()

    share = dict(zip(found.tree.contributions["Column"], found.tree.contributions["Portion"]))
    assert share["Machine"] + share["Hour"] > 0.9
    assert len(found.rows) == 240 and found.rows["Leaf"].nunique() == 4
    assert any("lot changed with time" in text.format(**values) for text, values in found.notes)


def test_the_signals_can_be_what_is_explained():
    found = _run(explain=part.SIGNAL, splits=2)

    assert found.tree.kind == "nominal" and found.tree.levels == ["no", "yes"]


def test_nothing_to_separate_is_said():
    frame = pd.DataFrame({"x": [10, 11] * 20})
    sources, _notes = spc.split_sources(frame, "x")

    with pytest.raises(ValueError, match="nothing to separate"):
        part.partition_study(spc.study(sources), frame, measure="x", factors=[], kinds={}, explain=part.SIGNAL)
