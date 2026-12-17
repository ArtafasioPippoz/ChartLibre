"""Advanced SPC, troubleshooting: the process behind the record, and the record itself (no Qt).

N5 to N9 of dev/plans/advanced_spc_plan.txt: trend, season and remainder by
STL with limits on the remainder; limits on the residuals of an AR(1) fit when
each value follows the one before; whether the spread changes in time; whether
the machines move together; and what is odd in the data. Sentences are
templates with values, as in app.analysis.spc_study.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from scipy import stats

from app.analysis import change
from app.analysis import spc_patterns as pat
from app.analysis import spc_study as spc

#: Lag-1 autocorrelation above this (and beyond chance) calls for limits on residuals.
FOLLOWS = 0.3
#: Two machines correlated above this, beyond chance, move together.
TOGETHER = 0.4
#: A season is decomposed only when the record holds it this many times.
CYCLES = 3
#: Fewer different values than this and the instrument's rounding shows.
DISTINCT = 10
#: A step between moments longer than this many usual ones is a gap.
GAP = 3.0


@dataclass(slots=True)
class MachineProcess:
    """One machine: findings about its process, and about its data."""

    machine: str
    process: list[spc.Sentence] = field(default_factory=list)
    data: list[spc.Sentence] = field(default_factory=list)


@dataclass(slots=True)
class Process:
    machines: list[MachineProcess]
    #: Between machines, in words.
    together: list[spc.Sentence]
    #: First, Second, r, p, Points shared.
    correlations: pd.DataFrame
    #: Machine, When, Trend, Season, Remainder, CL, LCL, UCL, Signal.
    remainder: pd.DataFrame
    #: Machine, When, Residual, CL, LCL, UCL, Signal.
    residual: pd.DataFrame


def _limits_around(values: np.ndarray, k: float) -> tuple[float, float, float]:
    """(centre, lower, upper) of an individuals chart of *values*, sigma from the moving range."""
    centre = float(values.mean())
    sigma = float(np.abs(np.diff(values)).mean() / 1.128)
    return centre, centre - k * sigma, centre + k * sigma


def _chart_rows(name: str, when: np.ndarray, values: np.ndarray, k: float, column: str) -> tuple[list[dict], int]:
    centre, low, high = _limits_around(values, k)
    out = (values > high) | (values < low)
    return [{"Machine": name, "When": t, column: v, "CL": centre, "LCL": low, "UCL": high,
             "Signal": v if o else np.nan} for t, v, o in zip(when, values, out)], int(out.sum())


def decompose(values: np.ndarray, period: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(trend, season, remainder) by STL, robust to the odd value."""
    from statsmodels.tsa.seasonal import STL

    fit = STL(values, period=period, robust=True).fit()
    return np.asarray(fit.trend), np.asarray(fit.seasonal), np.asarray(fit.resid)


def _season_length(values: np.ndarray, when: np.ndarray) -> int:
    """The points in a day when the record is timed within days; else its own strongest cycle; else 0."""
    dates = pd.to_datetime(pd.Series(when), errors="coerce", format="mixed")
    if not pd.api.types.is_numeric_dtype(pd.Series(when)) and dates.notna().all():
        step = dates.diff().median()
        if pd.notna(step) and step > pd.Timedelta(0):
            per_day = int(round(pd.Timedelta(days=1) / step))
            if 2 <= per_day and values.size >= CYCLES * per_day:
                return per_day
    period, p = pat.dominant_period(values)
    if np.isfinite(period) and p < pat.ALPHA and round(period) >= 2 and values.size >= CYCLES * round(period):
        return int(round(period))
    return 0


def _repeats(values: np.ndarray, period: int) -> bool:
    """Whether the places in a season differ beyond chance. STL always finds a season, even in noise."""
    order = np.arange(values.size)
    flat = values - np.polyval(np.polyfit(order, values, 1), order)
    groups = [flat[order % period == place] for place in range(period)]
    if min(g.size for g in groups) < CYCLES or np.ptp(flat) == 0:
        return False
    return float(stats.kruskal(*groups).pvalue) < pat.ALPHA


def _spread_in_time(values: np.ndarray) -> list[spc.Sentence]:
    said: list[spc.Sentence] = []
    moving = np.abs(np.diff(values))
    if moving.size < pat.FEWEST:
        return said
    statistic, p = change.mann_kendall(moving)
    if p < pat.ALPHA:
        said.append(("its short-term spread is {direction}", {"direction": "growing" if statistic > 0 else "falling"}))
    thirds = np.array_split(values - np.median(values), 3)
    cuts = pat.change_points(values)
    if cuts:  # a level that moved would pass for a wider spread
        edges = [0, *cuts, values.size]
        flat = np.concatenate([values[a:b] - np.median(values[a:b]) for a, b in zip(edges, edges[1:])])
        thirds = np.array_split(flat, 3)
    if all(np.ptp(part) > 0 for part in thirds) and float(stats.levene(*thirds).pvalue) < pat.ALPHA:
        said.append(("its spread is not the same from the first third to the last ({a:.3g}, {b:.3g}, {c:.3g})",
                     {"a": thirds[0].std(ddof=1), "b": thirds[1].std(ddof=1), "c": thirds[2].std(ddof=1)}))
    return said


def _decimals(values: np.ndarray) -> float:
    """The step the values are recorded in: the smallest difference between two of them."""
    steps = np.diff(np.unique(values))
    return float(steps.min()) if steps.size else 0.0


def two_populations(values: np.ndarray) -> bool:
    """Whether two normal groups, well apart and neither rare, explain *values* much better than one (by BIC)."""
    if values.size < 40 or np.ptp(values) == 0:
        return False
    from sklearn.mixture import GaussianMixture

    x = values.reshape(-1, 1)
    one = GaussianMixture(1, random_state=0).fit(x)
    two = GaussianMixture(2, random_state=0, n_init=3).fit(x)
    apart = abs(float(two.means_[0, 0] - two.means_[1, 0]))
    spread = float(np.sqrt(two.covariances_.ravel().mean()))
    return bool(one.bic(x) - two.bic(x) > 10 and apart > 2 * spread and two.weights_.min() > 0.15)


def _data_checks(found: spc.SourceResult, timed: bool) -> list[spc.Sentence]:
    said: list[spc.Sentence] = []
    values = found.source.values
    if values.size < pat.FEWEST:
        return said
    distinct = np.unique(values).size
    if distinct < DISTINCT:
        said.append(("only {n} different values, in steps of {step:.3g}: the measurement is too coarse for the chart",
                     {"n": distinct, "step": _decimals(values)}))
    top = int(np.unique(values, return_counts=True)[1].max())
    if top > 0.25 * values.size and distinct >= DISTINCT:
        said.append(("one value is repeated {n} times of {total}: a default, a limit of the gauge or a copy",
                     {"n": top, "total": values.size}))
    runs = np.diff(np.flatnonzero(np.r_[True, np.diff(values) != 0, True]))
    if runs.max() >= 5:
        said.append(("the same value {n} times in a row: a stuck sensor or a copied reading", {"n": int(runs.max())}))
    if timed:
        dates = pd.to_datetime(pd.Series(found.source.when), errors="coerce", format="mixed")
        if not pd.api.types.is_numeric_dtype(pd.Series(found.source.when)) and dates.notna().all():
            steps = dates.drop_duplicates().sort_values().diff().dropna()
            if len(steps) and steps.median() > pd.Timedelta(0):
                gaps = int((steps > GAP * steps.median()).sum())
                if gaps:
                    said.append(("{n} gaps in time, the longest {longest}", {"n": gaps, "longest": str(steps.max())}))
    if two_populations(values):
        said.append(("its values form two groups: two streams may be mixed", {}))
    if any(7 in violation.rules for violation in found.violations):
        said.append(("points hug the centre (rule 7): different streams may be mixed in a point", {}))
    return said


def data_checks(result: spc.Study, frame: pd.DataFrame, *, measure: str, machine: str = "",
                time: str = "") -> list[spc.Sentence]:
    """What to put right before the chart is read: holes, doubles and what is odd in each machine's values."""
    said: list[spc.Sentence] = []
    for column in (measure, machine, time):
        if not column:
            continue
        values = frame[column]
        missing = int((values.isna() | (values.astype(str).str.strip() == "")).sum())
        if missing:
            said.append(("{n} rows have no {column}", {"n": missing, "column": column}))
    if time and not any(found.source.groups is not None for found in result.sources):
        keys = [c for c in (machine, time) if c]
        doubled = int(frame.dropna(subset=keys).duplicated(subset=keys).sum())
        if doubled:
            said.append(("{n} rows repeat a moment already there: a double record, or a subgroup not declared",
                         {"n": doubled}))
    for found in result.sources:
        for template, values in _data_checks(found, bool(time)):
            said.append(("{machine}: " + template, {"machine": found.source.name, **values}))
    return said


def _together(result: spc.Study) -> tuple[list[spc.Sentence], pd.DataFrame]:
    """Correlation of the machines at the same moments."""
    series = {}
    for found in result.sources:
        values, when = pat._points(found)
        series[found.source.name] = pd.Series(values).groupby(pd.Series(when)).mean()
    said: list[spc.Sentence] = []
    rows = []
    names = list(series)
    pairs = [(a, b) for i, a in enumerate(names) for b in names[i + 1:]]
    for a, b in pairs:
        both = pd.concat([series[a], series[b]], axis=1, join="inner").dropna()
        if len(both) < pat.FEWEST or both.iloc[:, 0].nunique() < 2 or both.iloc[:, 1].nunique() < 2:
            continue
        r, p = stats.pearsonr(both.iloc[:, 0], both.iloc[:, 1])
        rows.append({"First": a, "Second": b, "r": float(r), "p": float(p), "Points shared": len(both)})
        if abs(r) > TOGETHER and p < pat.ALPHA:
            said.append(("{a} and {b} move {way} (r = {r:.2f}): look for a common cause, such as material or room",
                         {"a": a, "b": b, "way": "together" if r > 0 else "in opposite directions", "r": float(r)}))
    if pairs and not rows:
        said.append(("The machines share too few moments to be compared in time.", {}))
    elif rows and not said:
        said.append(("No two machines move together: what moves a machine is its own.", {}))
    return said, pd.DataFrame(rows, columns=["First", "Second", "r", "p", "Points shared"])


def process(result: spc.Study, *, timed: bool) -> Process:
    machines, remainder, residual = [], [], []
    for found in result.sources:
        name, k = found.source.name, found.limits.sigma_limit
        values, when = pat._points(found)
        entry = MachineProcess(name, data=_data_checks(found, timed))
        machines.append(entry)
        if values.size < pat.FEWEST or np.ptp(values) == 0:
            continue
        #: What the AR(1) is fitted to: the values, or what is left of them once a season is taken out.
        base = values
        period = _season_length(values, when) if timed else 0
        if period and _repeats(values, period):
            trend, season, rest = decompose(values, period)
            base = rest
            rows, out = _chart_rows(name, when, rest, k, "Remainder")
            for row, t, s in zip(rows, trend, season):
                row.update(Trend=t, Season=s)
            remainder += rows
            entry.process.append(("a season of {period} points moves it by {swing:.3g}; without season and trend "
                                  "{out} points are outside",
                                  {"period": period, "swing": float(np.ptp(season)), "out": out}))
        acf = pat.autocorrelation(base, 1)
        if acf.size and acf[0] > max(FOLLOWS, 1.96 / np.sqrt(values.size)):
            phi = float(acf[0])
            rest = (base[1:] - base.mean()) - phi * (base[:-1] - base.mean())
            rows, out = _chart_rows(name, when[1:], rest, k, "Residual")
            residual += rows
            entry.process.append(("each value follows the one before (AR(1), {phi:.2f}): on the residuals {out} points "
                                  "are outside, instead of {before} on the chart",
                                  {"phi": phi, "out": out, "before": sum(1 in v.rules for v in found.violations)}))
        entry.process += _spread_in_time(values)
    said, correlations = _together(result) if len(result.sources) > 1 else ([], pd.DataFrame())
    return Process(machines, said, correlations,
                   pd.DataFrame(remainder, columns=["Machine", "When", "Trend", "Season", "Remainder", "CL", "LCL",
                                                    "UCL", "Signal"]),
                   pd.DataFrame(residual, columns=["Machine", "When", "Residual", "CL", "LCL", "UCL", "Signal"]))
