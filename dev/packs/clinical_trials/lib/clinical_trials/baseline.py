"""The table of baseline characteristics by arm, with standardised differences.

Quartiles are JMP's (the (n+1)p rule, numpy's "weibull"). The standardised differences are Austin's
(Statistics in Medicine 28, 2009): a mean's difference over the root of the mean of the two variances, the
same for a proportion; for a category of more than two levels, Yang and Dalton's distance. With more than
two arms the largest of the pairs is given.
"""
from __future__ import annotations

from collections.abc import Sequence
from itertools import combinations

import numpy as np
import pandas as pd

MEAN, MEDIAN = "mean", "median"
OVERALL = "Overall"
#: A column of numbers with more values than this is summarised as a number, whatever type it was guessed as.
MOST_LEVELS = 10


def smd_continuous(a: np.ndarray, b: np.ndarray) -> float:
    if a.size < 2 or b.size < 2:
        return float("nan")
    spread = np.sqrt((a.var(ddof=1) + b.var(ddof=1)) / 2.0)
    return float(abs(a.mean() - b.mean()) / spread) if spread > 0 else float("nan")


def smd_proportions(p: np.ndarray, q: np.ndarray) -> float:
    """Between two arms' shares of each level (the levels' shares of an arm add to 1)."""
    if p.size < 2:
        return float("nan")
    p, q = p[1:], q[1:]  # the first level is implied by the others
    difference = p - q
    covariance = (np.diag(p) - np.outer(p, p) + np.diag(q) - np.outer(q, q)) / 2.0
    squared = float(difference @ np.linalg.pinv(covariance) @ difference)
    return float(np.sqrt(max(squared, 0.0))) if np.any(covariance) else float("nan")


def _number(value: float) -> str:
    return "" if not np.isfinite(value) else f"{value:.3g}" if abs(value) < 1000 else f"{value:.0f}"


def centre(values: np.ndarray, summary: str) -> tuple[float, ...]:
    """(median, Q1, Q3) or (mean, standard deviation)."""
    if summary == MEDIAN:
        q1, median, q3 = np.quantile(values, (0.25, 0.5, 0.75), method="weibull")
        return float(median), float(q1), float(q3)
    return float(values.mean()), float(values.std(ddof=1)) if values.size > 1 else float("nan")


def describe(values: np.ndarray, summary: str) -> str:
    if values.size == 0:
        return ""
    middle, *spread = map(_number, centre(values, summary))
    return f"{middle} [{', '.join(spread)}]" if summary == MEDIAN else f"{middle} ({spread[0]})"


def baseline_table(frame: pd.DataFrame, arm: str, variables: Sequence[str], continuous: Sequence[str],
                   summary: str = MEAN) -> pd.DataFrame:
    """One row a continuous variable, one a level of a categorical one, one for its missing values if any.

    Columns: Variable, Level, Overall, one per arm, Std. difference. Rows without an arm are left out.
    """
    frame = frame[frame[arm].notna()]
    arms = list(pd.unique(frame[arm]))
    if len(arms) < 1:
        raise ValueError("No row has an arm.")
    groups = [(OVERALL, frame)] + [(str(level), frame[frame[arm] == level]) for level in arms]
    rows: list[dict[str, object]] = []

    def add(variable: str, level: str, cells: Sequence[str], difference: float = float("nan")) -> None:
        row: dict[str, object] = {"Variable": variable, "Level": level}
        row.update({name: cell for (name, _rows), cell in zip(groups, cells)})
        row["Std. difference"] = difference
        rows.append(row)

    add("Subjects", "n", [str(len(part)) for _name, part in groups])
    for variable in variables:
        many = pd.api.types.is_numeric_dtype(frame[variable]) and frame[variable].nunique() > MOST_LEVELS
        if variable in continuous or many:
            values = [pd.to_numeric(part[variable], errors="coerce").dropna().to_numpy(float) for _n, part in groups]
            differences = [smd_continuous(a, b) for a, b in combinations(values[1:], 2)]
            add(variable, "median [Q1, Q3]" if summary == MEDIAN else "mean (SD)",
                [describe(found, summary) for found in values], _largest(differences))
        else:
            levels = sorted(pd.unique(frame[variable].dropna()), key=str)
            counts = [np.array([(part[variable] == level).sum() for level in levels], float) for _n, part in groups]
            shares = [found / found.sum() if found.sum() else found for found in counts]
            difference = _largest([smd_proportions(p, q) for p, q in combinations(shares[1:], 2)])
            for index, level in enumerate(levels):
                add(variable, str(level), [f"{int(c[index])} ({100 * s[index]:.1f}%)" for c, s in zip(counts, shares)],
                    difference if index == 0 else float("nan"))
        missing = [int(part[variable].isna().sum()) for _n, part in groups]
        if missing[0]:
            add(variable, "missing", [str(count) for count in missing])
    return pd.DataFrame(rows)


def _largest(differences: Sequence[float]) -> float:
    found = [value for value in differences if np.isfinite(value)]
    return max(found) if found else float("nan")
