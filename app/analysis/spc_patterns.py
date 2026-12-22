"""Advanced SPC, troubleshooting: what is not random in each machine's record (no Qt).

N1 to N4 of dev/plans/advanced_spc_plan.txt: the run rules in words, the tests
of randomness, trend and changes of level, and what repeats with the calendar
or with a period of its own. The tests are app.analysis.randomness' and
app.analysis.change's. Many tests are run, so only p below ALPHA is said.
Sentences are templates with values, as in app.analysis.spc_study.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from scipy import stats

from app.analysis import change, randomness
from app.analysis import spc_study as spc

ALPHA = 0.01
#: No test is run on fewer points, and a segment between changes holds at least this many.
FEWEST, SEGMENT = 12, 8
MOST_CHANGES = 4
#: A period of its own must repeat at least this many times in the record.
CYCLES = 3
SHIFT_HOURS, FIRST_SHIFT_HOUR = 8, 6
ACF_LAGS = 20

#: What each Nelson rule usually means.
RULE_MEANS: dict[int, str] = {
    1: "a point beyond the limits: something happened at that moment",
    2: "a long run on one side: the level moved",
    3: "steadily rising or falling: wear, drift or warming up",
    4: "alternating up and down: two streams taken in turn, or over-adjustment",
    5: "two of three near a limit: the level is moving",
    6: "four of five beyond one sigma: a small shift",
    7: "hugging the centre: different streams mixed in a point, or old limits",
    8: "avoiding the centre: two populations on one chart",
}


@dataclass(slots=True)
class MachinePattern:
    """What one machine's record does besides varying at random."""

    machine: str
    #: In words; empty when nothing is found.
    findings: list[spc.Sentence] = field(default_factory=list)
    notes: list[spc.Sentence] = field(default_factory=list)


@dataclass(slots=True)
class Patterns:
    machines: list[MachinePattern]
    #: Machine, Test, Statistic, p.
    tests: pd.DataFrame
    #: Machine, Rule, Signals, Meaning.
    rules: pd.DataFrame
    #: Machine, When, CUSUM (of deviations from the machine's mean, in its sigmas).
    cusum: pd.DataFrame
    #: Machine, Lag, ACF, Upper, Lower.
    acf: pd.DataFrame
    #: Machine, Value and the calendar factors that vary.
    calendar: pd.DataFrame
    #: The calendar factor that separates the values most, or "".
    strongest: str = ""
    #: The calendar heatmap: Weekday, Hour and the Mean of the values then; empty without moments or with one cell.
    heat: pd.DataFrame = field(default_factory=pd.DataFrame)


def _points(found: spc.SourceResult) -> tuple[np.ndarray, np.ndarray]:
    """(value, moment) of every plotted point that was not left out."""
    source = found.source
    if source.groups is None:
        values, when = source.values, source.when
    else:
        values = np.array([source.values[source.groups == p].mean() for p in range(source.sizes.size)])
        when = np.array([source.when[source.groups == p][0] for p in range(source.sizes.size)])
    return values[~found.excluded], when[~found.excluded]


def change_points(values: np.ndarray) -> list[int]:
    """The first index of each new level: Pettitt's test, again on each side of a change it finds."""
    found: list[int] = []

    def split(start: int, stop: int) -> None:
        if len(found) >= MOST_CHANGES or stop - start < 2 * SEGMENT:
            return
        last, p = change.pettitt(values[start:stop])
        cut = start + last + 1
        if p >= ALPHA or cut - start < SEGMENT or stop - cut < SEGMENT:
            return
        found.append(cut)
        split(start, cut)
        split(cut, stop)

    split(0, values.size)
    return sorted(found)


def dominant_period(values: np.ndarray) -> tuple[float, float]:
    """(period in points, p) of the strongest cycle after the straight trend, by Fisher's test."""
    n = values.size
    order = np.arange(n)
    flat = values - np.polyval(np.polyfit(order, values, 1), order)
    power = np.abs(np.fft.rfft(flat))[1:] ** 2
    if power.size < 2 or power.sum() <= 0:
        return float("nan"), 1.0
    peak = int(np.argmax(power))
    g = float(power[peak] / power.sum())
    p = min(1.0, power.size * (1.0 - g) ** (power.size - 1))
    cycles = peak + 1
    return (n / cycles, p) if cycles >= CYCLES else (float("nan"), 1.0)


def autocorrelation(values: np.ndarray, lags: int = ACF_LAGS) -> np.ndarray:
    centred = values - values.mean()
    total = float(np.dot(centred, centred))
    top = min(lags, values.size - 2)
    if total <= 0 or top < 1:
        return np.array([])
    return np.array([float(np.dot(centred[lag:], centred[:-lag])) / total for lag in range(1, top + 1)])


def _calendar(when: np.ndarray) -> pd.DataFrame:
    """Hour, shift, weekday and month of each moment; empty for numbers or unreadable dates."""
    series = pd.Series(when)
    if pd.api.types.is_numeric_dtype(series):
        return pd.DataFrame(index=series.index)
    dates = pd.to_datetime(series, errors="coerce", format="mixed")
    if dates.isna().any():
        return pd.DataFrame(index=series.index)
    shift = (dates.dt.hour - FIRST_SHIFT_HOUR) % 24 // SHIFT_HOURS + 1
    return pd.DataFrame({"Hour": dates.dt.hour, "Shift": shift, "Weekday": dates.dt.day_of_week + 1,
                         "Month": dates.dt.month})


def calendar_heat(calendar: pd.DataFrame) -> pd.DataFrame:
    """The mean value at each weekday and hour: Weekday (1 = Monday), Hour, Mean and the Count behind it.

    Empty when the moments have no hour or weekday, or when they fall in one cell only (nothing to compare).
    """
    if not {"Weekday", "Hour", "Value"} <= set(calendar.columns):
        return pd.DataFrame(columns=["Weekday", "Hour", "Mean", "Count"])
    cells = (calendar.groupby(["Weekday", "Hour"])["Value"].agg(Mean="mean", Count="size").reset_index())
    return cells if len(cells) > 1 else cells.iloc[0:0]


def _kruskal(values: np.ndarray, levels: pd.Series) -> float | None:
    groups = [values[levels.to_numpy() == level] for level in levels.unique()]
    groups = [g for g in groups if g.size >= 3]
    if len(groups) < 2 or np.ptp(np.concatenate(groups)) == 0:
        return None
    return float(stats.kruskal(*groups).pvalue)


def _machine(result: spc.Study, found: spc.SourceResult, timed: bool) -> tuple[MachinePattern, dict[str, list]]:
    name = found.source.name
    values, when = _points(found)
    pattern = MachinePattern(name)
    out: dict[str, list] = {"tests": [], "rules": [], "cusum": [], "acf": [], "calendar": []}

    for rule in result.rules:
        count = sum(rule in v.rules for v in found.violations)
        if count:
            out["rules"].append({"Machine": name, "Rule": rule, "Signals": count, "Meaning": RULE_MEANS[rule]})
    if values.size < FEWEST or np.ptp(values) == 0:
        pattern.notes.append(("Fewer than {n} points that differ: no tests in time.", {"n": FEWEST}))
        return pattern, out

    sigma = found.limits.sigma if found.limits.sigma > 0 else float(np.std(values, ddof=1))
    out["cusum"] = [{"Machine": name, "When": t, "CUSUM": c}
                    for t, c in zip(when, np.cumsum(values - values.mean()) / sigma)]
    acf = autocorrelation(values)
    band = 1.96 / np.sqrt(values.size)
    out["acf"] = [{"Machine": name, "Lag": lag, "ACF": v, "Upper": band, "Lower": -band}
                  for lag, v in enumerate(acf, start=1)]

    def said(test: str, statistic: float, p: float) -> None:
        out["tests"].append({"Machine": name, "Test": test, "Statistic": statistic, "p": p})

    random = [randomness.runs_test(values), randomness.turning_point_test(values),
              randomness.durbin_watson(values - values.mean()),
              *randomness.ljung_box(values, lags=(1, 5, 10))]
    broken = []
    for test in random:
        if test.available:
            p = float(test.pvalue)  # NaN for Durbin-Watson, which has none
            said(test.test, test.statistic, p)
            if p < ALPHA:
                broken.append(test.test)
    if broken:
        pattern.findings.append(("not random ({tests})", {"tests": ", ".join(broken)}))
    if acf.size and acf[0] > max(0.3, band):
        pattern.findings.append((
            "each value follows the one before (lag 1: {r:.2f}): the limits will give false alarms", {"r": acf[0]}))

    order = np.arange(values.size, dtype=float)
    dates = pd.to_datetime(pd.Series(when), errors="coerce", format="mixed") if timed else None
    unit = "point"
    if dates is not None and not pd.api.types.is_numeric_dtype(pd.Series(when)) and dates.notna().all():
        order = ((dates - dates.iloc[0]).dt.total_seconds() / 86400.0).to_numpy()
        unit = "day"
    statistic, p = change.mann_kendall(values)
    said("Mann-Kendall trend", statistic, p)
    cuts = change_points(values)
    if p < ALPHA:
        slope, _intercept = change.sen_slope(order, values)
        pattern.findings.append(("a trend of {slope:+.3g} per {unit}", {"slope": slope, "unit": unit}))
    last, p = change.pettitt(values)
    said("Pettitt change point", float(last + 1), p)
    edges = [0, *cuts, values.size]
    for i, cut in enumerate(cuts, start=1):
        pattern.findings.append(("the level moved from {before:.5g} to {after:.5g} at {when}", {
            "before": values[edges[i - 1]:cut].mean(), "after": values[cut:edges[i + 1]].mean(),
            "when": when[cut]}))

    period, p = dominant_period(values)
    if np.isfinite(period):
        said("Fisher's periodicity", period, p)
        if p < ALPHA:
            pattern.findings.append(("a cycle about every {period:.0f} points", {"period": period}))

    calendar = _calendar(when) if timed else pd.DataFrame()
    for factor in calendar.columns:
        p = _kruskal(values, calendar[factor])
        if p is None:
            continue
        said(f"Kruskal-Wallis by {factor.lower()}", float(calendar[factor].nunique()), p)
        if p < ALPHA:
            pattern.findings.append(("the level depends on the {factor}", {"factor": factor.lower()}))
    out["calendar"] = [{"Machine": name, "Value": v, **{k: calendar[k].iloc[i] for k in calendar.columns}}
                       for i, v in enumerate(values)]
    return pattern, out


def patterns(result: spc.Study, *, timed: bool) -> Patterns:
    """Every machine's tests in time; *timed* when the order comes from a Time column."""
    machines = []
    rows: dict[str, list] = {"tests": [], "rules": [], "cusum": [], "acf": [], "calendar": []}
    for found in result.sources:
        pattern, out = _machine(result, found, timed)
        machines.append(pattern)
        for key, value in out.items():
            rows[key] += value
    tests = pd.DataFrame(rows["tests"], columns=["Machine", "Test", "Statistic", "p"])
    seasonal = tests[tests["Test"].str.startswith("Kruskal") & (tests["p"] < ALPHA)]
    strongest = seasonal.sort_values("p")["Test"].iloc[0].split()[-1].capitalize() if len(seasonal) else ""
    calendar = pd.DataFrame(rows["calendar"])
    return Patterns(machines, tests,
                    pd.DataFrame(rows["rules"], columns=["Machine", "Rule", "Signals", "Meaning"]),
                    pd.DataFrame(rows["cusum"], columns=["Machine", "When", "CUSUM"]),
                    pd.DataFrame(rows["acf"], columns=["Machine", "Lag", "ACF", "Upper", "Lower"]),
                    calendar, strongest, calendar_heat(calendar))
