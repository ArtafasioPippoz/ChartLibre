"""The treatment's effect in each subgroup, and whether it differs between them.

The effect is the treated arm against the control: a hazard ratio (Cox's model, Efron's ties), an odds ratio
(logistic regression) or a difference of means. A subgroup's effect comes from its rows alone. The interaction's
p-value compares the model with and without treatment x subgroup, over all the rows that have the subgroup: a
likelihood-ratio test for the ratios, an F test for means. Intervals are Wald's (t for means).
"""
from __future__ import annotations

import warnings
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy import stats

HAZARD_RATIO, ODDS_RATIO, MEAN_DIFFERENCE = "hazard_ratio", "odds_ratio", "mean_difference"
#: A subgroup variable with more levels than this is a number to be cut into classes first.
MOST_LEVELS = 10
NOTHING = (float("nan"), float("nan"), float("nan"))


@dataclass(frozen=True, slots=True)
class Subgroups:
    #: label, estimate, lower, upper, weight, summary, n, events, p_interaction: what the Forest Plot reads.
    table: pd.DataFrame
    measure: str
    treatment: str
    control: str


def _design(treated: np.ndarray, levels: np.ndarray | None = None, interaction: bool = False) -> np.ndarray:
    """treatment; a column a level but the first; with *interaction*, their products with treatment."""
    columns = [treated]
    if levels is not None:
        dummies = [(levels == level).astype(float) for level in range(1, int(levels.max()) + 1)]
        columns += dummies
        if interaction:
            columns += [dummy * treated for dummy in dummies]
    return np.column_stack(columns)


def _fit(measure: str, design: np.ndarray, data: pd.DataFrame) -> tuple[float, float, float, float]:
    """(coefficient of the first column, its standard error, log-likelihood or residual sum of squares, df)."""
    import statsmodels.api as sm
    from statsmodels.duration.hazard_regression import PHReg

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # a separated fit says so by its non-finite error, read below
        if measure == HAZARD_RATIO:
            found = PHReg(data["time"].to_numpy(), design, status=data["event"].to_numpy(), ties="efron").fit()
            return float(found.params[0]), float(found.bse[0]), float(found.llf), 0.0
        if measure == ODDS_RATIO:
            found = sm.Logit(data["event"].to_numpy(), sm.add_constant(design)).fit(disp=False, maxiter=100)
            return float(found.params[1]), float(found.bse[1]), float(found.llf), 0.0
        found = sm.OLS(data["time"].to_numpy(), sm.add_constant(design)).fit()
        return float(found.params[1]), float(found.bse[1]), float(found.ssr), float(found.df_resid)


def effect(measure: str, data: pd.DataFrame) -> tuple[float, float, float]:
    """(estimate, lower, upper) of treated against control in *data* (columns treated, time, event); NaNs when
    an arm is absent, or for a ratio has no event (or, for odds, nothing but events)."""
    treated = data["treated"].to_numpy(float)
    arms = [data[treated == value] for value in (0.0, 1.0)]
    if any(len(arm) < 2 for arm in arms):
        return NOTHING
    if measure != MEAN_DIFFERENCE and any(arm["event"].sum() == 0 for arm in arms):
        return NOTHING
    if measure == ODDS_RATIO and any(arm["event"].sum() == len(arm) for arm in arms):
        return NOTHING
    try:
        value, se, _fit_quality, df = _fit(measure, _design(treated), data)
    except (np.linalg.LinAlgError, ValueError):
        return NOTHING
    if not np.isfinite(se):
        return NOTHING
    half = (stats.t.ppf(0.975, df) if measure == MEAN_DIFFERENCE else stats.norm.ppf(0.975)) * se
    low, high = value - half, value + half
    if measure == MEAN_DIFFERENCE:
        return value, float(low), float(high)
    return float(np.exp(value)), float(np.exp(low)), float(np.exp(high))


def interaction_p(measure: str, data: pd.DataFrame, levels: np.ndarray) -> float:
    """Of treatment x subgroup; *levels* are 0, 1, ... for each row. NaN when some level lacks an arm."""
    treated = data["treated"].to_numpy(float)
    count = int(levels.max()) + 1
    if count < 2 or any(len(np.unique(treated[levels == level])) < 2 for level in range(count)):
        return float("nan")
    try:
        *_, without, _df = _fit(measure, _design(treated, levels), data)
        *_, within, residual = _fit(measure, _design(treated, levels, interaction=True), data)
    except (np.linalg.LinAlgError, ValueError):
        return float("nan")
    added = count - 1
    if measure == MEAN_DIFFERENCE:
        if residual <= 0 or within <= 0:
            return float("nan")
        return float(stats.f.sf((without - within) / added / (within / residual), added, residual))
    return float(stats.chi2.sf(max(2.0 * (within - without), 0.0), added))


def _arms(values: pd.Series, control: str) -> tuple[object, object]:
    found = sorted(pd.unique(values.dropna()), key=str)
    if len(found) != 2:
        raise ValueError("The arm column must have two arms.")
    if not control.strip():
        return found[1], found[0]
    chosen = [arm for arm in found if str(arm) == control.strip()]
    if not chosen:
        raise ValueError(f"There is no arm {control.strip()!r}: the arms are {found[0]} and {found[1]}.")
    return next(arm for arm in found if arm != chosen[0]), chosen[0]


def subgroup_analysis(frame: pd.DataFrame, arm: str, outcome: str, subgroups: Sequence[str], measure: str, *,
                      status: str = "", control: str = "", event: str = "") -> Subgroups:
    """*outcome* is the time (hazard ratio, with *status* 1 for the event, anything else censored), the binary
    outcome (odds ratio, *event* its level counted, else the higher) or the measure (difference of means)."""
    treatment, reference = _arms(frame[arm], control)
    data = pd.DataFrame({"treated": np.where(frame[arm] == treatment, 1.0, 0.0)}, index=frame.index)
    known = frame[arm].notna()
    if measure == ODDS_RATIO:
        levels = sorted(pd.unique(frame[outcome].dropna()), key=str)
        if len(levels) != 2:
            raise ValueError("An odds ratio needs an outcome with two values.")
        counted = [level for level in levels if str(level) == event.strip()] if event.strip() else levels[1:]
        if not counted:
            raise ValueError(f"The outcome never is {event.strip()!r}.")
        data["time"] = 0.0
        data["event"] = (frame[outcome] == counted[0]).astype(float)
        known &= frame[outcome].notna()
    else:
        data["time"] = pd.to_numeric(frame[outcome], errors="coerce")
        known &= data["time"].notna()
        data["event"] = 0.0
        if measure == HAZARD_RATIO:
            if not status:
                raise ValueError("A hazard ratio needs the status column: 1 for the event, 0 censored.")
            codes = pd.to_numeric(frame[status], errors="coerce")
            data["event"] = (codes == 1).astype(float)
            known &= codes.notna()
    data = data[known]

    def row(label: str, part: pd.DataFrame, summary: int = 0, p: float = float("nan")) -> dict[str, object]:
        estimate, low, high = effect(measure, part)
        counted = float("nan") if measure == MEAN_DIFFERENCE else int(part["event"].sum())
        return {"label": label, "estimate": estimate, "lower": low, "upper": high, "weight": len(part),
                "summary": summary, "n": len(part), "events": counted, "p_interaction": p}

    rows = [row("All subjects", data, summary=1)]
    for variable in subgroups:
        values = frame.loc[data.index, variable]
        part = data[values.notna()]
        values = values[values.notna()]
        found = sorted(pd.unique(values), key=str)
        if len(found) > MOST_LEVELS:
            raise ValueError(f"{variable} has {len(found)} values: cut it into classes first.")
        codes = values.map({level: index for index, level in enumerate(found)}).to_numpy(int)
        p = interaction_p(measure, part, codes) if found else float("nan")
        for index, level in enumerate(found):
            rows.append(row(f"{variable}: {level}", part[codes == index], p=p if index == 0 else float("nan")))
    return Subgroups(pd.DataFrame(rows), measure, str(treatment), str(reference))
