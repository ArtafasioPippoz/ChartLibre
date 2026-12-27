"""Fill missing values (app.analysis.impute) and its window."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.analysis.impute import impute


def _gaps(n: int = 300) -> tuple[pd.DataFrame, pd.Series]:
    rng = np.random.default_rng(7)
    a = rng.normal(10, 2, n)
    b = 3 * a + rng.normal(0, 0.3, n)
    frame = pd.DataFrame({"a": a, "b": b})
    frame.loc[::7, "b"] = np.nan
    return frame, pd.Series(b)


@pytest.mark.parametrize("method, within", [("knn", 1.0), ("mice", 0.5), ("median", 9.0), ("mean", 9.0)])
def test_the_gaps_are_filled_and_marked(method: str, within: float) -> None:
    frame, truth = _gaps()
    result = impute(frame, ["a", "b"], method)
    gap = frame["b"].isna()
    assert result.values["b filled"].notna().all()
    assert (result.values["b was missing"] == gap.astype(int)).all()
    assert (result.values.loc[~gap, "b filled"] == frame.loc[~gap, "b"]).all()
    assert np.sqrt(((result.values.loc[gap, "b filled"] - truth[gap]) ** 2).mean()) < within


def test_what_cannot_be_filled_is_refused() -> None:
    frame, _truth = _gaps()
    with pytest.raises(ValueError, match="two"):
        impute(frame, ["b"], "knn")
    with pytest.raises(ValueError, match="no value"):
        impute(frame.assign(c=np.nan), ["c"])


def test_ok_writes_the_table(qapp, tmp_path) -> None:
    from app.data.sqlite_repo import SqliteRepo
    from app.data_operations.impute_dialog import ImputeDialog
    from dev.tests._helpers import wait_for_job

    repo = SqliteRepo(db_path=tmp_path / "i.dhub")
    repo.import_dataframe(_gaps()[0], table_name="gaps", normalize_columns=False)
    dialog = ImputeDialog(repo=repo, table="gaps")
    try:
        dialog.roles_widget.set_casting({"columns": ["a", "b"]})
        assert not dialog.problems()
        dialog.ok()
        wait_for_job(qapp, dialog)
        filled = repo.table_frame("gaps_filled")
        assert filled["b filled"].notna().all() and filled["b was missing"].sum() == 43
    finally:
        dialog.close()
        repo.close()


def test_a_filled_table_can_be_filled_again(qapp, tmp_path) -> None:
    from app.data.sqlite_repo import SqliteRepo
    from app.data_operations.impute_dialog import ImputeDialog
    from dev.tests._helpers import wait_for_job

    repo = SqliteRepo(db_path=tmp_path / "again.dhub")
    repo.import_dataframe(_gaps()[0].assign(**{"b filled": 1.0}), table_name="gaps", normalize_columns=False)
    dialog = ImputeDialog(repo=repo, table="gaps")
    try:
        dialog.roles_widget.set_casting({"columns": ["a", "b"]})
        dialog.ok()
        wait_for_job(qapp, dialog)
        written = repo.table_frame("gaps_filled")
        assert (written["b filled"] == 1.0).all() and written["b filled 2"].notna().all()
    finally:
        dialog.close()
        repo.close()
