"""Filling missing values: the arithmetic behind Fill missing values."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd

from app.utils.coercion import column_of, to_numbers

MEAN, MEDIAN, KNN, MICE = "mean", "median", "knn", "mice"
METHODS: tuple[tuple[str, str], ...] = (
    (MEAN, "Mean"), (MEDIAN, "Median"), (KNN, "Nearest rows (k-NN)"), (MICE, "Chained equations (MICE)"),
)


@dataclass(slots=True)
class ImputeResult:
    #: Each column filled ("<name> filled") and its mark ("<name> was missing", 1 or 0), on the frame's rows.
    values: pd.DataFrame
    #: Column, Missing, Filled with (the mean of what was put in).
    summary: pd.DataFrame
    notes: list[str]


def impute(frame: pd.DataFrame, columns: Sequence[str], method: str = MEDIAN, *, neighbors: int = 5) -> ImputeResult:
    """Fill the gaps of the numeric *columns*. k-NN and MICE read the other chosen columns of the same row, so
    they need at least two; k-NN measures the distance on standardised values."""
    columns = list(columns)
    data = pd.DataFrame({name: to_numbers(column_of(frame, name)) for name in columns}, index=frame.index)
    empty = [name for name in columns if data[name].notna().sum() == 0]
    if empty:
        raise ValueError(f"{', '.join(empty)}: no value to learn from")
    if method in (KNN, MICE) and len(columns) < 2:
        raise ValueError("this method reads the other columns of a row: choose at least two")
    missing = data.isna()
    if method == MEAN:
        filled = data.fillna(data.mean())
    elif method == MEDIAN:
        filled = data.fillna(data.median())
    elif method == KNN:
        from sklearn.impute import KNNImputer

        centre, spread = data.mean(), data.std(ddof=0).replace(0, 1.0).fillna(1.0)
        scaled = KNNImputer(n_neighbors=max(1, int(neighbors))).fit_transform((data - centre) / spread)
        filled = pd.DataFrame(scaled, index=data.index, columns=columns) * spread + centre
    elif method == MICE:
        from sklearn.experimental import enable_iterative_imputer  # noqa: F401
        from sklearn.impute import IterativeImputer

        values = IterativeImputer(max_iter=20, random_state=0).fit_transform(data)
        filled = pd.DataFrame(values, index=data.index, columns=columns)
    else:
        raise ValueError(f"Unknown method {method!r}.")
    # The values that were there are kept to the last bit.
    filled = data.where(~missing, filled)
    out = pd.DataFrame(index=frame.index)
    rows = []
    for name in columns:
        out[f"{name} filled"] = filled[name]
        out[f"{name} was missing"] = missing[name].astype(int)
        put = filled.loc[missing[name], name]
        rows.append((name, int(missing[name].sum()), float(put.mean()) if len(put) else np.nan))
    notes = ["A filled value is a guess: a test run on it counts it as measured, so its p-values are too small."]
    return ImputeResult(out, pd.DataFrame(rows, columns=["Column", "Missing", "Mean of the values put in"]), notes)
