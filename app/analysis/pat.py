"""Part Average Testing (AEC-Q001): good dies that sit far from their population, and good dies in a bad
neighbourhood (GDBN). No Qt, nothing logged.

The limits of a test are robust: the median, and sigma = interquartile range / 1.35, from the dies that passed
the tester; median +/- k sigma, never wider than the specification. Dynamic PAT takes them wafer by wafer;
static PAT takes limits computed earlier.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

#: A die's verdict.
GOOD, PAT_REJECT, GDBN_REJECT, TESTER_FAIL = 1, 2, 3, 4
VERDICTS: dict[int, str] = {GOOD: "Good", PAT_REJECT: "PAT reject", GDBN_REJECT: "GDBN reject",
                            TESTER_FAIL: "Tester fail"}
#: The columns of a limits table.
LIMIT_COLUMNS = ["Wafer", "Test", "Median", "Robust sigma", "Low", "High", "Dies", "Rejected"]


@dataclass(slots=True)
class Screening:
    #: Per die, in the rows' order: its verdict (NaN for a result a retest replaced) and the tests it fails.
    verdict: np.ndarray
    reasons: list[str]
    limits: pd.DataFrame
    notes: list[str] = field(default_factory=list)


def robust_limits(values: np.ndarray, k: float = 6.0) -> tuple[float, float, float, float]:
    """(median, robust sigma, low, high) of the values."""
    q1, median, q3 = np.percentile(values, (25, 50, 75))
    sigma = float(q3 - q1) / 1.35
    return float(median), sigma, float(median - k * sigma), float(median + k * sigma)


def bad_neighbours(x: np.ndarray, y: np.ndarray, bad: np.ndarray) -> np.ndarray:
    """For each die, how many of its 8 neighbours are bad."""
    where = {(int(a), int(b)) for a, b, is_bad in zip(x, y, bad, strict=True) if is_bad}
    around = [(dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy]
    return np.array([sum((int(a) + dx, int(b) + dy) in where for dx, dy in around)
                     for a, b in zip(x, y, strict=True)], dtype=int)


def screen(frame: pd.DataFrame, tests: list[str], *, wafer: str = "", x: str = "", y: str = "",
           passed: str = "", k: float = 6.0, neighbours: int = 0,
           specification: dict[str, tuple[float, float]] | None = None,
           saved: dict[str, tuple[float, float]] | None = None) -> Screening:
    """Screen the dies of *frame* (one row per test of a die, in time order).

    *x*, *y*: the die's indices - with them a retested die counts by its last row, and *neighbours* (GDBN:
    a passing die with at least that many tester fails around it; 0 is off) can be judged. *saved*: the
    static limits by test, in place of each wafer's own.
    """
    specification, notes = specification or {}, []
    groups = frame[wafer].astype(str).to_numpy() if wafer else np.full(len(frame), "")
    placed = np.zeros(len(frame), bool)
    current = np.ones(len(frame), bool)
    if x and y:
        placed = (frame[x].notna() & frame[y].notna()).to_numpy()
        replaced = pd.DataFrame({"w": groups, "x": frame[x], "y": frame[y]}).duplicated(keep="last").to_numpy()
        current = ~(replaced & placed)
    good = np.ones(len(frame), bool)
    if passed:
        result = pd.to_numeric(frame[passed], errors="coerce")
        blank = frame[passed].isna() | (frame[passed].astype(str).str.strip() == "")
        if (result.isna() & ~blank).any():  # "F" read as a number would pass every die
            raise ValueError(f"{passed}: the pass column must hold 1 for a passed die and 0 for a failed one.")
        good = (result != 0).to_numpy()
        if unknown := int((blank.to_numpy() & current).sum()):
            notes.append(f"{unknown} dies have no pass or fail: taken as passed.")
    reasons: list[list[str]] = [[] for _ in range(len(frame))]
    rows = []
    for name in pd.unique(groups):
        member = (groups == name) & current
        for test in tests:
            values = pd.to_numeric(frame[test], errors="coerce").to_numpy(dtype=float)
            population = values[member & good & np.isfinite(values)]
            median = sigma = np.nan
            if saved is not None:
                if test not in saved:
                    notes.append(f"{test}: no saved limits, not screened.")
                    continue
                low, high = saved[test]
                if population.size:
                    median = float(np.median(population))
            else:
                if population.size < 2:
                    notes.append(f"{test}: a wafer has fewer than two passing results, not screened there.")
                    continue
                median, sigma, low, high = robust_limits(population, k)
                if not sigma > 0:
                    notes.append(f"{test}: half the dies or more share one value, so it has no robust sigma: "
                                 "not screened.")
                    continue
            spec_low, spec_high = specification.get(test, (np.nan, np.nan))
            low, high = float(np.fmax(low, spec_low)), float(np.fmin(high, spec_high))
            outside = member & good & ((values < low) | (values > high))
            for index in np.flatnonzero(outside):
                reasons[index].append(test)
            rows.append((name, test, median, sigma, low, high, int(population.size), int(outside.sum())))
    verdict = np.where(good, GOOD, TESTER_FAIL).astype(float)
    verdict[[bool(found) for found in reasons]] = PAT_REJECT
    if neighbours > 0 and x and y:
        for name in pd.unique(groups):
            index = np.flatnonzero((groups == name) & current & placed)
            count = bad_neighbours(frame[x].to_numpy()[index], frame[y].to_numpy()[index], ~good[index])
            caught = index[(count >= neighbours) & (verdict[index] == GOOD)]
            verdict[caught] = GDBN_REJECT
    verdict[~current] = np.nan
    return Screening(verdict, [", ".join(found) for found in reasons],
                     pd.DataFrame(rows, columns=LIMIT_COLUMNS), list(dict.fromkeys(notes)))


def yields(verdict: np.ndarray, groups: np.ndarray) -> pd.DataFrame:
    """Per wafer and in all: the dies, the tester's yield and the yield after screening."""
    table = pd.DataFrame({"Wafer": groups, "Verdict": verdict}).dropna(subset=["Verdict"])
    rows = []
    wafers = list(pd.unique(table["Wafer"]))
    for name in wafers + (["All wafers"] if len(wafers) > 1 else []):
        part = table if name == "All wafers" else table[table["Wafer"] == name]
        counts = {code: int((part["Verdict"] == code).sum()) for code in VERDICTS}
        dies = len(part)
        rows.append((name, dies, counts[TESTER_FAIL], counts[PAT_REJECT], counts[GDBN_REJECT],
                     100 * (dies - counts[TESTER_FAIL]) / dies, 100 * counts[GOOD] / dies))
    return pd.DataFrame(rows, columns=["Wafer", "Dies", "Tester fail", "PAT reject", "GDBN reject",
                                       "Yield before (%)", "Yield after (%)"])
