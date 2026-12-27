"""Part Average Testing: the engine, and the sample lot imported and screened."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from app.analysis import pat
from app.data.sqlite_repo import SqliteRepo
from dev.demo.make_wafer_samples import main as make_samples


def test_robust_limits_are_the_median_and_the_interquartile_range() -> None:
    median, sigma, low, high = pat.robust_limits(np.arange(1.0, 10.0), k=6)
    assert (median, sigma) == (5.0, pytest.approx(4 / 1.35))
    assert (low, high) == (pytest.approx(5 - 24 / 1.35), pytest.approx(5 + 24 / 1.35))


def test_outliers_are_screened_per_wafer_within_the_specification() -> None:
    frame = pd.DataFrame({"w": ["a"] * 10 + ["b"] * 10, "t": [*range(1, 10), 100, *range(101, 110), 200],
                          "p": [1] * 20})
    result = pat.screen(frame, ["t"], wafer="w", passed="p")
    assert np.flatnonzero(result.verdict == pat.PAT_REJECT).tolist() == [9, 19]
    tight = pat.screen(frame, ["t"], wafer="w", specification={"t": (2.0, np.nan)})
    assert tight.limits["Low"].tolist() == [2.0, pytest.approx(tight.limits["Low"][1])] and tight.verdict[0] == 2
    static = pat.screen(frame, ["t"], saved={"t": (0.0, 50.0)})
    assert int((static.verdict == pat.PAT_REJECT).sum()) == 11
    flat = pat.screen(pd.DataFrame({"t": [1.0] * 8 + [9.0]}), ["t"])
    assert flat.notes and not (flat.verdict == pat.PAT_REJECT).any()


def test_a_good_die_among_failures_and_a_retest() -> None:
    x, y = (a.ravel() for a in np.meshgrid(np.arange(3), np.arange(3)))
    frame = pd.DataFrame({"x": x, "y": y, "t": np.arange(9.0), "p": [0, 0, 0, 0, 1, 1, 1, 1, 1]})
    again = pd.concat([frame, frame.iloc[[0]].assign(p=1)], ignore_index=True)
    result = pat.screen(again, ["t"], x="x", y="y", passed="p", neighbours=3)
    assert np.isnan(result.verdict[0]) and result.verdict[9] == pat.GOOD  # the retest counts
    assert result.verdict[4] == pat.GDBN_REJECT  # three fails left around the middle die
    table = pat.yields(result.verdict, np.full(10, "w"))
    assert table[["Dies", "Tester fail"]].iloc[0].tolist() == [9, 3]


def test_the_sample_lot_is_imported_screened_and_its_limits_reused(qapp, repo: SqliteRepo, tmp_path: Path) -> None:
    from dev.demo.demo_operations import _wait_for_background
    from dev.packs.semiconductors.data_operations.pat_dialog import LIMITS_TABLE, PatDialog
    from dev.packs.semiconductors.importers.stdf import TESTS, StdfImporter

    path = str(make_samples(tmp_path) / "lot_A17.stdf")
    repo.import_dataframe(StdfImporter().read(path).frame, table_name="lot", normalize_columns=False)
    repo.import_dataframe(StdfImporter().read(path, TESTS).frame, table_name="spec", normalize_columns=False)
    dialog = PatDialog(repo=repo, table="lot", parent=None)
    try:
        assert dialog.columns("response") == ["1001 Vth", "1002 Idss", "1003 Rdson"]
        dialog._parameter_form_spec.set_values({"specification": "spec"})
        dialog.ok()
        _wait_for_background(dialog)
        qapp.processEvents()
        assert dialog.created_figure_ids, dialog._results.text()
        figure = repo.load_figure_descriptor(dialog.created_figure_ids[0])
    finally:
        dialog.close()
    assert [axis.title for axis in figure.axes] == ["W01: screening", "W02: screening", "W03: screening"]
    out = repo.query_df('SELECT * FROM "_lot_pat"')
    planted = out[(out["Wafer"] == "W02") & (out["Die X"] == 21) & (out["Die Y"] == 10)]
    assert planted["PAT"].tolist() == ["GDBN reject"]
    assert (out["PAT"] == "PAT reject").sum() >= 12 and (out["PAT"] == "Retested").sum() > 0
    assert repo.query_df(f'SELECT * FROM "{LIMITS_TABLE}"')["Test"].tolist() == ["1001 Vth", "1002 Idss",
                                                                                "1003 Rdson"]


def test_saved_limits_are_never_wider_than_the_specification() -> None:
    frame = pd.DataFrame({"t": [1.0, 2.0, 3.0, 8.0]})
    result = pat.screen(frame, ["t"], saved={"t": (0.0, 10.0)}, specification={"t": (np.nan, 5.0)})
    assert result.verdict.tolist() == [1, 1, 1, 2] and result.limits[["Low", "High"]].values.tolist() == [[0, 5]]


def test_a_pass_column_of_letters_is_refused_and_a_blank_one_is_said() -> None:
    with pytest.raises(ValueError, match="pass column"):
        pat.screen(pd.DataFrame({"t": [1.0, 2.0], "p": ["P", "F"]}), ["t"], passed="p")
    result = pat.screen(pd.DataFrame({"t": [1.0, 2.0, 3.0], "p": [1, None, 0]}), ["t"], passed="p")
    assert result.verdict.tolist() == [1, 1, 4] and "1 dies" in result.notes[0]
