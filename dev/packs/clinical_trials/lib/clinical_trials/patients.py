"""One subject at a time: what the swimmer, spider and tumour response charts read from their rows."""
from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pandas as pd

from app.utils.coercion import column_of, to_numbers


def words(values: object) -> list[str]:
    """Each value as text, "" when it is missing."""
    return ["" if pd.isna(value) else str(value).strip() for value in np.asarray(values, dtype=object)]


def subject_rows(frame: object, numbers: Sequence[str], texts: Sequence[str]) -> pd.DataFrame:
    """The roles of *frame* as columns, numbers as floats and texts as words, without the rows that name no
    subject. A role that is not given has no column."""
    names = frame.columns
    found = {name: to_numbers(column_of(frame, name)).to_numpy(dtype=float) for name in numbers if name in names}
    found |= {name: words(column_of(frame, name)) for name in texts if name in names}
    rows = pd.DataFrame(found)
    return rows[rows["subject"] != ""].reset_index(drop=True)


def scheduled_visits(rows: pd.DataFrame) -> np.ndarray:
    """The times (column time) with a row of at least half of the subjects followed from before to after them.

    Subjects measured on days of their own have none: nothing then says that a visit is missing.
    """
    spans = rows.groupby("subject")["time"].agg(["min", "max"])
    seen = rows.groupby("time")["subject"].nunique()
    return np.array([time for time, count in seen.items()
                     if count > 1 and 2 * count >= ((spans["min"] <= time) & (spans["max"] >= time)).sum()], dtype=float)


def with_gaps(part: pd.DataFrame, visits: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """One subject's (times, changes) in order, with a NaN at each of *visits* they missed in between: a line
    drawn through them is broken there."""
    known = part.dropna(subset=["time"]).groupby("time")["change"].mean()
    if known.empty:
        return np.array([]), np.array([])
    between = visits[(visits > known.index.min()) & (visits < known.index.max())]
    known = known.reindex(np.union1d(known.index.to_numpy(float), between))
    return known.index.to_numpy(float), known.to_numpy(float)


def best_change(rows: pd.DataFrame) -> pd.DataFrame:
    """subject, change (and group): each subject's lowest change, the largest growth first.

    With a column time only the rows after time 0 count: the baseline's 0 is no response.
    """
    if "time" in rows.columns:
        rows = rows[rows["time"] > 0]
    rows = rows.dropna(subset=["change"])
    if rows.empty:
        return rows
    best = rows.loc[rows.groupby("subject", sort=False)["change"].idxmin()]
    return best.sort_values("change", ascending=False, kind="stable").reset_index(drop=True)
