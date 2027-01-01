"""Time to event: medians, survival at chosen times, restricted mean survival time, competing risks.

The status is 0 for a censored time, 1 for the event of interest, 2, 3, ... for competing events. Survival is
Kaplan-Meier's (app.analysis.diagnostics), its intervals on the log(-log) scale; the median's limits are where
the curve's limits cross one half (Brookmeyer and Crowley). The cumulative incidence is Aalen and Johansen's,
its variance the delta method's (Marubini and Valsecchi), which with one cause is Greenwood's.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import stats

from app.analysis.diagnostics import SurvivalCurve, kaplan_meier


@dataclass(frozen=True, slots=True)
class Estimate:
    value: float
    low: float
    high: float
    se: float = float("nan")


@dataclass(frozen=True, slots=True)
class Incidence:
    """One cause's cumulative incidence: a step function from (0, 0), with its standard error."""

    time: np.ndarray
    value: np.ndarray
    se: np.ndarray

    def at(self, t: float) -> tuple[float, float]:
        index = int(np.searchsorted(self.time, t, side="right")) - 1
        return float(self.value[index]), float(self.se[index])


def median(curve: SurvivalCurve) -> Estimate:
    def first(values: np.ndarray) -> float:
        found = np.nonzero(values[1:] <= 0.5)[0]
        return float(curve.time[1:][found[0]]) if found.size else float("nan")

    return Estimate(first(curve.survival), first(curve.lower), first(curve.upper))


def survival_at(curve: SurvivalCurve, t: float) -> Estimate:
    index = int(np.searchsorted(curve.time, t, side="right")) - 1
    return Estimate(float(curve.survival[index]), float(curve.lower[index]), float(curve.upper[index]))


def rmst(time: np.ndarray, event: np.ndarray, tau: float, *, confidence: float = 0.95) -> Estimate:
    """The mean time free of the event up to *tau*: the area under the Kaplan-Meier curve."""
    curve = kaplan_meier(time, event, confidence=confidence)
    if tau <= 0 or tau > np.nanmax(time):
        raise ValueError("The horizon must be above 0 and not past the longest time observed.")
    knots = np.append(curve.time[curve.time < tau], tau)
    areas = curve.survival[: knots.size - 1] * np.diff(knots)
    value = float(areas.sum())
    variance = 0.0
    for index in range(1, knots.size - 1):
        at_risk, events = curve.at_risk[index], curve.events[index]
        if at_risk > events:
            variance += float(areas[index:].sum()) ** 2 * events / (at_risk * (at_risk - events))
    se = float(np.sqrt(variance))
    z = float(stats.norm.ppf(0.5 + confidence / 2.0))
    return Estimate(value, value - z * se, value + z * se, se)


def cumulative_incidence(time: np.ndarray, status: np.ndarray, cause: int) -> Incidence:
    time = np.asarray(time, float)
    status = np.asarray(status, float)
    keep = np.isfinite(time) & np.isfinite(status)
    time, status = time[keep], status[keep]
    if time.size == 0:
        raise ValueError("No rows with both a time and a status.")
    if np.any(time < 0):
        raise ValueError("A time cannot be negative.")
    moments = np.unique(time[status != 0])
    ordered = np.sort(time)
    at_risk = (time.size - np.searchsorted(ordered, moments, side="left")).astype(float)
    every = np.array([((time == t) & (status != 0)).sum() for t in moments], float)
    own = np.array([((time == t) & (status == cause)).sum() for t in moments], float)
    survival = np.cumprod(1.0 - every / at_risk)
    before = np.concatenate(([1.0], survival[:-1]))
    value = np.cumsum(before * own / at_risk)
    variance = np.zeros_like(value)
    for index in range(moments.size):
        n, d, k = at_risk[: index + 1], every[: index + 1], own[: index + 1]
        s = before[: index + 1]
        gap = value[index] - value[: index + 1]
        with np.errstate(divide="ignore", invalid="ignore"):
            # Where everyone left has an event the first term's weight is 0: its gap is 0 too.
            first = np.where(n > d, gap**2 * d / (n * (n - d)), 0.0)
        second = s**2 * (n - k) / n * k / n**2
        third = -2.0 * gap * s * k / n**2
        variance[index] = float(np.sum(first + second + third))
    return Incidence(np.concatenate(([0.0], moments)), np.concatenate(([0.0], value)),
                     np.concatenate(([0.0], np.sqrt(np.maximum(variance, 0.0)))))
