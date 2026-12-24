"""Neural: a network recovers an answer that is known, tells the penguins apart, and is kept to score new rows."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.analysis import models
from app.analysis.neural import CONTINUOUS, KFOLD, NO_VALIDATION, NOMINAL, NeuralModel, NeuralSpec, neural, parse_layers
from app.data.sqlite_repo import SqliteRepo
from app.utils import trust
from dev.demo.build_demos import TABLE_SOURCES


def _frame(n: int = 300) -> pd.DataFrame:
    """y is a curve of a, a parabola of b and a step for group v; noise does not enter it."""
    rng = np.random.default_rng(3)
    frame = pd.DataFrame({"a": rng.uniform(-2, 2, n), "b": rng.uniform(-2, 2, n),
                          "group": rng.choice(["u", "v"], n), "noise": rng.normal(size=n)})
    frame["y"] = np.sin(1.5 * frame.a) + frame.b**2 + 2.0 * (frame.group == "v") + rng.normal(0, 0.1, n)
    return frame


def _spec(**changes) -> NeuralSpec:
    values = {"response": "y", "factors": ["a", "b", "group", "noise"],
              "kinds": {"y": CONTINUOUS, "group": NOMINAL}, "layers": (8, 4), **changes}
    return NeuralSpec(**values)


@pytest.mark.parametrize("early_stopping", [False, True])
def test_a_known_curve_is_recovered_on_rows_it_never_saw(early_stopping) -> None:
    result = neural(_frame(), _spec(early_stopping=early_stopping))
    assert result.summary["Rows (validation)"] == 75
    assert result.summary["R² (validation)"] > 0.97
    assert result.summary["RMSE (validation)"] < 0.25  # the noise is 0.1
    assert result.importance["Column"].iloc[-1] == "noise"
    if early_stopping:
        assert len(result.history) == result.summary["Iterations"]
    profile = result.profile[result.profile["Factor"] == "b"].set_index("Value")["Predicted"]
    assert profile.iloc[0] > profile.iloc[len(profile) // 2] < profile.iloc[-1]  # the parabola


def test_penguins_species_are_told_apart() -> None:
    frame = TABLE_SOURCES["penguins"]()
    factors = ["bill_length_mm", "bill_depth_mm", "flipper_length_mm"]
    result = neural(frame, NeuralSpec("species", factors, {"species": NOMINAL}))
    assert result.summary["Misclassification (validation)"] < 0.08
    assert list(result.confusion_validation.columns) == ["Adelie", "Chinstrap", "Gentoo"]
    assert result.confusion_validation.to_numpy().sum() == result.summary["Rows (validation)"]
    assert set(result.auc) == {"Adelie", "Chinstrap", "Gentoo"}


def test_k_folds_and_no_validation() -> None:
    folded = neural(_frame(120), _spec(validation=KFOLD, folds=3, layers=(4,)))
    assert folded.summary["Rows (validation)"] == 0 and 0.5 < folded.summary["R² (3-fold)"] <= 1
    alone = neural(_frame(120), _spec(validation=NO_VALIDATION, layers=(4,), early_stopping=True))
    assert "Early stopping needs validation rows" in alone.note


def test_a_validation_column_and_missing_values() -> None:
    frame = _frame(100)
    frame["keep_out"] = (np.arange(100) % 5 == 0).astype(int)
    frame.loc[1, "a"] = np.nan
    result = neural(frame, _spec(validation_column="keep_out", layers=(3,)))
    assert result.summary["Rows (validation)"] == 20
    assert "1 rows with a missing value" in result.note
    assert len(result.predicted) == 99


def test_a_saved_network_scores_new_rows_as_its_report_did(tmp_path, monkeypatch) -> None:
    trusted: list[str] = []
    monkeypatch.setattr(trust, "get_value", lambda key, default=None: list(trusted) if key == models.TRUST_KEY else default)
    monkeypatch.setattr(trust, "set_value", lambda key, value: (trusted.clear(), trusted.extend(value)))
    frame = _frame(120)
    result = neural(frame, _spec(layers=(4,)))
    repo = SqliteRepo(db_path=tmp_path / "n.dhub")
    try:
        models.save_model(repo, "curve", result.model)
        kept = models.load_model(repo, "curve")
    finally:
        repo.close()
    assert isinstance(kept, NeuralModel)
    again = kept.predict(frame)
    np.testing.assert_allclose(again.table["Prediction"].to_numpy(), result.predicted.to_numpy())
    odd = kept.predict(pd.DataFrame({"a": [0.0, 0.0], "b": [1.0, 1.0], "group": ["u", "w"], "noise": [0.0, 0.0]}))
    assert odd.table["Prediction"].notna().tolist() == [True, False]  # a level never seen


@pytest.mark.parametrize("text, layers", [("3", (3,)), ("8, 4", (8, 4)), ("5;5 2", (5, 5, 2))])
def test_layers_as_typed(text, layers) -> None:
    assert parse_layers(text) == layers


@pytest.mark.parametrize("text", ["", "0", "a", "600"])
def test_layers_that_are_not_layers(text) -> None:
    with pytest.raises(ValueError, match="Hidden layers"):
        parse_layers(text)
