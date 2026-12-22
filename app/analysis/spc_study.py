"""Advanced SPC: one parameter measured by one or several machines (no Qt, nothing logged).

The arithmetic of dev/plans/advanced_spc_plan.txt. A table is split into its
sources (machines), each in time order; each source gets the limits of its own
chart, and all together two "global" sets, which answer different questions:

* pooled within - the grand mean, sigma from the variation inside each source
  (moving ranges or subgroups). The differences between machines do not widen
  the limits, so a machine off centre signals;
* overall - the grand mean and the standard deviation of all the values, which
  includes the differences between machines.

Sigma within never crosses two sources: no moving range joins one machine's
last value to the next machine's first.

Phase I: suggest_exclusions proposes the points to leave out, pass by pass, and
the person decides; study takes the rows left out. Nothing is deleted: an
excluded point is still plotted and judged, only not used for the limits. The
limits are kept as a table of the project (limits_table) and read back to
judge new data against them (read_limits). Sentences are templates (translated by
the dialog) with values, as in app.analysis.in_control.
"""
from __future__ import annotations

import json
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats

from app.analysis import control_charts as cc
from app.analysis import special_charts as special
from app.analysis.capability import Capability, capability
from app.analysis.change import ROW_ORDER, _order
from app.analysis.outliers import OUTLIER_IQR, OUTLIER_MAD, OutlierSettings, outlier_mask
from app.analysis.statistics import tukey_hsd, welch_anova
from app.utils.coercion import column_of, to_numbers

POOLED = "pooled within"
OVERALL = "overall"

#: From this subgroup size the standard deviation estimates sigma better than the range.
S_CHART_FROM = 9
#: Fewer plotted points than this give rough limits.
ROUGH_LIMITS_BELOW = 20
#: A lag-1 autocorrelation above this (and above its noise band) makes the limits too tight.
AUTOCORRELATION_WARNING = 0.3
#: Individuals farther from normal than this p-value are warned about.
NORMALITY_WARNING = 0.01
#: The most passes of the phase I screening, and the fewest points it leaves.
SCREENING_PASSES = 5
SCREENING_FEWEST = 3
#: A machine with a larger share of its points left out is warned about.
EXCLUDED_WARNING = 0.15
#: A difference between machines is said when its p-value is below this.
DIFFERENCE_P = 0.05

#: The limits table's name in a project, and what its "Kind" column says of a machine's own limits.
LIMITS_TABLE = "SPC limits"
#: The signals seen against saved limits, with what the person found and did.
LOG_TABLE = "SPC signal log"
#: The log's columns the person fills in; a later run never touches them.
LOG_ENTRIES = ("Data checked", "Cause", "Action")
MACHINE = "machine"
#: The signals by default: beyond the limits, and nine in a row on one side. All eight Nelson rules together flag
#: a stable record far too often (app.analysis.in_control).
DEFAULT_RULES: tuple[int, ...] = (1, 2)
ALL_RULES: tuple[int, ...] = (1, *cc.RUN_RULES)
#: What the limits table says of a set of limits in force, and of one replaced.
CURRENT = "current"
SUPERSEDED = "superseded"
#: What must change for saved limits to be a new version rather than the same ones saved again.
_SAME = ("Chart", "Sigma limit", "CL", "LCL", "UCL", "Sigma", "Excluded rows", "Causes", "Rules")

Sentence = tuple[str, dict[str, Any]]


@dataclass(slots=True)
class Source:
    """One machine's values in time order, and the subgroup each value belongs to."""

    name: str
    values: np.ndarray
    #: The row of the input table each value came from: what an exclusion refers to.
    rows: np.ndarray
    #: The time (or row number) of each value, as in the table.
    when: np.ndarray
    #: 0, 1, 2... per value; None when every value is its own point.
    groups: np.ndarray | None = None

    @property
    def sizes(self) -> np.ndarray:
        """The values behind each plotted point."""
        if self.groups is None:
            return np.ones(self.values.size, dtype=int)
        return np.bincount(self.groups)

    @property
    def points(self) -> np.ndarray:
        """What the chart plots: the values, or the subgroup means."""
        if self.groups is None:
            return self.values
        return np.bincount(self.groups, weights=self.values) / self.sizes


@dataclass(slots=True)
class Proposal:
    """The chart the data ask for, why, and what to watch out for."""

    chart: str
    reason: Sentence
    warnings: list[Sentence] = field(default_factory=list)


@dataclass(slots=True)
class Limits:
    """A centre and a process sigma; the band at a point follows from the values behind it."""

    center: float
    sigma: float
    sigma_limit: float = 3.0

    def band(self, sizes: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """(upper, lower) at points that average *sizes* values each."""
        spread = self.sigma_limit * self.sigma / np.sqrt(np.asarray(sizes, dtype=float))
        return self.center + spread, self.center - spread


@dataclass(slots=True)
class Trace:
    """What an EWMA or CUSUM chart plots instead of the points: its values, centre and limits, one per point."""

    values: np.ndarray
    center: np.ndarray
    upper: np.ndarray
    lower: np.ndarray


@dataclass(slots=True)
class SourceResult:
    source: Source
    limits: Limits
    mean: float
    sigma_overall: float
    violations: list[cc.Violation]
    #: Points beyond the limits of each global set.
    outside_global: dict[str, int] = field(default_factory=dict)
    capability: Capability | None = None
    #: One flag per point: left out of the limits.
    excluded: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=bool))
    #: Set on an EWMA or CUSUM study: the line plotted, whose limits the violations are beyond.
    trace: Trace | None = None

    @property
    def kept_values(self) -> np.ndarray:
        """The values the limits are computed from."""
        return self.source.values[_kept_values(self.source, self.excluded)]

    @property
    def kept_sizes(self) -> np.ndarray:
        return self.source.sizes[~self.excluded] if self.excluded.size else self.source.sizes


@dataclass(slots=True)
class Exclusion:
    """A point the screening proposes to leave out, or a person has."""

    source: str
    #: The point's position on the machine's chart, and its rows in the input table.
    point: int
    rows: tuple[int, ...]
    rules: tuple[str, ...]
    #: The pass that found it, from 1; 0 for a person's own choice.
    found_in: int = 0
    cause: str = ""


@dataclass(slots=True)
class SavedLimits:
    """Limits read back from a project: each machine's and the global ones."""

    chart: str
    sources: dict[str, Limits]
    shared: dict[str, Limits]
    #: The signal rules they were set with: what new data should be judged by.
    rules: tuple[int, ...] = DEFAULT_RULES


@dataclass(slots=True)
class Comparison:
    """Do the machines differ, in spread and in level, and what that says about the limits."""

    spread_p: float
    level_p: float
    verdict: Sentence
    #: Every pair of machines: their difference in level and its p-value (Tukey).
    pairs: pd.DataFrame


@dataclass(slots=True)
class Study:
    chart: str
    sources: list[SourceResult]
    #: POOLED and OVERALL.
    global_limits: dict[str, Limits]
    notes: list[Sentence] = field(default_factory=list)
    #: The Nelson rules that count as signals.
    rules: tuple[int, ...] = DEFAULT_RULES

    def table(self) -> pd.DataFrame:
        """One row per source, then one per global set of limits."""
        rows = []
        for result in self.sources:
            sizes = result.kept_sizes
            row = _row(result.source.name, int(result.kept_values.size), int(sizes.size),
                       result.mean, result.limits, result.sigma_overall, sizes)
            row["Excluded"] = int(result.excluded.sum())
            row["Signals"] = len(result.violations)
            row["Spread signals"] = int(np.count_nonzero(dispersion(result, self.chart).signal))
            row.update({f"Outside {name}": count for name, count in result.outside_global.items()})
            if result.capability is not None:
                row.update(result.capability.indices)
            rows.append(row)
        values = np.concatenate([r.kept_values for r in self.sources])
        sizes = np.concatenate([r.kept_sizes for r in self.sources])
        for name, limits in self.global_limits.items():
            rows.append(_row(f"All ({name})", int(values.size), int(sizes.size), float(values.mean()),
                             limits, float(np.std(values, ddof=1)), sizes))
        return pd.DataFrame(rows)


def _row(name: str, n: int, points: int, mean: float, limits: Limits, overall: float,
         sizes: np.ndarray) -> dict[str, Any]:
    # With unequal subgroups the band moves: the table shows it at the typical size.
    upper, lower = limits.band(np.array([np.median(sizes)]))
    return {"Source": name, "Values": n, "Points": points, "Mean": mean, "CL": limits.center,
            "LCL": float(lower[0]), "UCL": float(upper[0]),
            "Sigma within": limits.sigma, "Sigma overall": overall}


def split_sources(frame: pd.DataFrame, measure: str, *, source: str = "", time: str = ROW_ORDER,
                  subgroup: str = "") -> tuple[list[Source], list[Sentence]]:
    """The rows of *frame* per machine (column *source*; one machine when empty), in time order.

    *subgroup* names the column whose value the rows of one subgroup share
    (batch, shift...), within a machine. Rows without a number are dropped, and
    so are machines left with fewer than two points; both are said in the notes.
    """
    columns = list(dict.fromkeys(c for c in (measure, source, time, subgroup) if c))
    data = frame[columns].copy()
    data["_row"] = np.arange(len(data))
    data[measure] = to_numbers(column_of(data, measure))
    kept = data.dropna()
    notes: list[Sentence] = []
    if len(kept) < len(data):
        notes.append(("{count} rows without a value are left out.", {"count": len(data) - len(kept)}))
    data = kept.reset_index(drop=True)
    if time and len(data):
        order, _temporal = _order(data, time)
        data = data.iloc[np.argsort(order, kind="stable")].reset_index(drop=True)

    parts = data.groupby(source, sort=True) if source else [(measure, data)]
    sources = []
    for name, part in parts:
        name = str(name[0] if isinstance(name, tuple) else name)
        groups = pd.factorize(part[subgroup])[0] if subgroup else None
        found = Source(
            name=name,
            values=part[measure].to_numpy(float),
            rows=part["_row"].to_numpy(int),
            when=part[time].to_numpy() if time else part["_row"].to_numpy(int) + 1,
            groups=groups,
        )
        if found.sizes.size < 2:
            notes.append(("{source} has fewer than 2 points and is left out.", {"source": name}))
            continue
        sources.append(found)
    if not sources:
        raise ValueError("No machine has the 2 points a control chart needs.")
    return sources, notes


#: The weight of the newest point on an EWMA chart, and a CUSUM's reference value and decision interval (sigmas).
EWMA_LAMBDA = 0.2
CUSUM_K = 0.5
CUSUM_H = 5.0
SMALL_SHIFT_CHARTS = (special.CHART_EWMA, special.CHART_CUSUM)


def _small_shift_trace(chart: str, found: Source, limits: Limits, smoothing: float, cusum_k: float,
                       cusum_h: float) -> tuple[Trace, list[cc.Violation]]:
    """The EWMA or CUSUM of a source's points about the centre of its limits, with its signals.

    The sigma is that of one plotted point: the process sigma over the square root of the usual subgroup size.
    A CUSUM is plotted as the larger of its upper sum and its lower sum (negative), between plus and minus h sigmas.
    """
    points = found.points
    x = np.arange(points.size, dtype=float)
    sigma = limits.sigma / float(np.sqrt(np.median(found.sizes)))
    if chart == special.CHART_EWMA:
        drawn = special.ewma_chart(x, points, lam=smoothing, width=limits.sigma_limit, target=limits.center, sigma=sigma)
        return Trace(drawn.y, np.full(points.size, limits.center), drawn.upper_band, drawn.lower_band), drawn.violations
    drawn = special.cusum_chart(x, points, k=cusum_k, h=cusum_h, target=limits.center, sigma=sigma)
    low = np.asarray(drawn.details["low"], dtype=float)
    values = np.where(drawn.y >= -low, drawn.y, low)
    return Trace(values, np.zeros(points.size), drawn.upper_band, drawn.lower_band), drawn.violations


def propose_chart(sources: Sequence[Source], *, small_shifts: bool = False) -> Proposal:
    """The chart for measurements, from how they are subgrouped and what is looked for."""
    sizes = np.concatenate([s.sizes for s in sources])
    typical = float(np.median(sizes))
    values = {"size": int(round(typical))}
    if small_shifts:
        proposal = Proposal(special.CHART_EWMA, (
            "Small shifts are looked for: an EWMA chart adds up what a Shewhart chart sees one point at a time.", {}))
    elif typical < 2:
        proposal = Proposal(cc.CHART_INDIVIDUALS, ("One value per point: individuals and moving range.", {}))
    elif sizes.min() != sizes.max():
        proposal = Proposal(cc.CHART_XBAR_S, (
            "Subgroups of unequal size: the standard deviation compares them, the range does not.", {}))
    elif typical < S_CHART_FROM:
        proposal = Proposal(cc.CHART_XBAR_R, ("Subgroups of {size} values: X-bar with the range.", values))
    else:
        proposal = Proposal(cc.CHART_XBAR_S, (
            "Subgroups of {size} values: from 9 on the standard deviation is better than the range.", values))
    proposal.warnings = _warnings(sources)
    return proposal


def propose_attribute_chart(*, defective_units: bool, constant_size: bool) -> Proposal:
    """The chart for counts: defective units or defects, in samples of constant size or not."""
    if defective_units:
        if constant_size:
            return Proposal(cc.CHART_NP, ("Defective units in samples of one size: np chart.", {}))
        return Proposal(cc.CHART_P, ("Defective units in samples of different sizes: p chart.", {}))
    if constant_size:
        return Proposal(cc.CHART_C, ("Defects in an area of one size: c chart.", {}))
    return Proposal(cc.CHART_U, ("Defects in areas of different sizes: u chart.", {}))


def _warnings(sources: Sequence[Source]) -> list[Sentence]:
    """What would make the limits of the proposed chart mislead, per machine."""
    found: list[Sentence] = []
    for source in sources:
        points = source.points
        n = points.size
        if n < ROUGH_LIMITS_BELOW:
            found.append(("{source}: with {n} points the limits are rough; 20 or more make them trustworthy.",
                          {"source": source.name, "n": n}))
        if n < 8 or np.ptp(points) == 0:
            continue
        centred = points - points.mean()
        lag1 = float(np.dot(centred[:-1], centred[1:]) / np.dot(centred, centred))
        if lag1 > max(AUTOCORRELATION_WARNING, 2.0 / np.sqrt(n)):
            found.append(("{source}: consecutive points resemble each other (autocorrelation {value:.2f}), so the "
                          "limits are too tight and signal too often.", {"source": source.name, "value": lag1}))
        if source.groups is None and float(stats.shapiro(points[:5000]).pvalue) < NORMALITY_WARNING:
            found.append(("{source}: the values are far from normal, so an individuals chart's limits may give "
                          "false or missed signals.", {"source": source.name}))
    return found


@dataclass(slots=True)
class Dispersion:
    """The chart of the spread that goes with a location chart: moving ranges, ranges or standard deviations."""

    #: "MR", "R" or "S".
    kind: str
    values: np.ndarray
    center: np.ndarray
    upper: np.ndarray
    lower: np.ndarray

    @property
    def signal(self) -> np.ndarray:
        """True where a value is beyond the limits: the only rule a spread is judged by."""
        return (self.values > self.upper) | (self.values < self.lower)


def dispersion(result: SourceResult, chart: str) -> Dispersion:
    """The spread at every plotted point of one machine, with the limits its sigma gives.

    Centre d2 x sigma (c4 for S) and limits that many sigmas of the statistic
    around it (d3, or sqrt(1 - c4^2)), never below zero: the textbook D3, D4,
    B3 and B4 at 3 sigma. A point without a spread (the first moving range, a
    subgroup of one) is empty.
    """
    source, sigma, k = result.source, result.limits.sigma, result.limits.sigma_limit
    count = source.sizes.size
    values = np.full(count, np.nan)
    center, upper, lower = np.full(count, np.nan), np.full(count, np.nan), np.full(count, np.nan)
    kind = "MR" if source.groups is None else ("S" if chart != cc.CHART_XBAR_R else "R")
    for point, size in enumerate(source.sizes):
        if source.groups is None:
            if point:
                values[point] = abs(source.values[point] - source.values[point - 1])
            size = 2
        elif size >= 2:
            inside = source.values[source.groups == point]
            values[point] = np.std(inside, ddof=1) if kind == "S" else np.ptp(inside)
        else:
            continue
        constants, _exact = cc.spc_constants(int(size))
        if kind == "S":
            mean, spread = constants[2], float(np.sqrt(1.0 - constants[2] ** 2))
        else:
            mean, spread = constants[0], constants[1]
        center[point] = mean * sigma
        upper[point] = (mean + k * spread) * sigma
        lower[point] = max(0.0, mean - k * spread) * sigma
    return Dispersion(kind, values, center, upper, lower)


def _counted(violations: Sequence[cc.Violation], rules: Collection[int]) -> list[cc.Violation]:
    """The *violations* of the chosen rules, each keeping only those."""
    found = []
    for violation in violations:
        kept = [(r, text) for r, text in zip(violation.rules, violation.descriptions) if r in rules]
        if kept:
            found.append(cc.Violation(violation.index, violation.x, violation.y, tuple(r for r, _t in kept),
                                      tuple(text for _r, text in kept)))
    return found


def _excluded_points(source: Source, rows: Collection[int]) -> np.ndarray:
    """One flag per point: true when one of its rows is left out."""
    hit = np.isin(source.rows, list(rows))
    if source.groups is None:
        return hit
    return np.bincount(source.groups, weights=hit) > 0


def _kept_values(source: Source, excluded: np.ndarray) -> np.ndarray:
    """One flag per value: true when its point is not excluded."""
    if not excluded.size:
        return np.ones(source.values.size, dtype=bool)
    return ~(excluded if source.groups is None else excluded[source.groups])


def _dispersions(source: Source, chart: str, excluded: np.ndarray) -> np.ndarray:
    """One estimate of sigma per moving range or subgroup, to be averaged.

    Subgroups: range / d2 or standard deviation / c4, each with its own size's
    constant, so that equal sizes give the textbook R-bar / d2 and S-bar / c4
    and unequal ones are still compared fairly.
    """
    if source.groups is None:
        # A moving range with an excluded end is left out, not bridged over.
        both = ~(excluded[1:] | excluded[:-1])
        return np.abs(np.diff(source.values))[both] / cc.SPC_CONSTANTS[2][0]
    found = []
    for group, size in enumerate(source.sizes):
        if size < 2 or excluded[group]:
            continue
        values = source.values[source.groups == group]
        constants, _exact = cc.spc_constants(int(size))
        if chart == cc.CHART_XBAR_R:
            found.append(np.ptp(values) / constants[0])
        else:
            found.append(np.std(values, ddof=1) / constants[2])
    return np.asarray(found, dtype=float)


def study(sources: Sequence[Source], chart: str | None = None, *, sigma_limit: float = 3.0,
          rules: Collection[int] = DEFAULT_RULES,
          excluded: Collection[int] = (), fixed: SavedLimits | None = None,
          lsl: float | None = None, usl: float | None = None, target: float | None = None,
          smoothing: float = EWMA_LAMBDA, cusum_k: float = CUSUM_K, cusum_h: float = CUSUM_H) -> Study:
    """The limits of every source and the global ones, on the measurements chart *chart* (proposed when None).

    *excluded* are rows of the input table: their points are plotted and judged
    but not used. *fixed* limits, saved earlier, are used instead of computed
    ones for the machines (and global sets) they name. An EWMA or CUSUM study
    has the centre and sigma of the underlying individuals or X-bar chart; its
    points, limits and signals are the EWMA's (weight *smoothing*) or the
    CUSUM's (reference *cusum_k* and decision interval *cusum_h*, in sigmas).
    """
    chart = chart or (fixed.chart if fixed else propose_chart(sources).chart)
    saved = fixed.sources if fixed else {}
    notes: list[Sentence] = []
    masks = [_excluded_points(source, excluded) for source in sources]
    dispersions = [_dispersions(source, chart, mask) for source, mask in zip(sources, masks)]
    for source, spread, mask in zip(sources, dispersions, masks):
        if source.name in saved:
            continue
        if fixed:
            notes.append(("{source} has no saved limits: they are computed from these data.",
                          {"source": source.name}))
        if int((~mask).sum()) < 2:
            raise ValueError(f"{source.name}: fewer than 2 points are left for the limits.")
        if not spread.size:
            raise ValueError(f"{source.name}: no two values side by side or in a subgroup, "
                             "so sigma cannot be estimated.")

    global_limits = dict(fixed.shared) if fixed else {}
    values = np.concatenate([s.values[_kept_values(s, m)] for s, m in zip(sources, masks)])
    spreads = np.concatenate(dispersions)
    if values.size > 1 and spreads.size:
        grand = float(values.mean())
        global_limits.setdefault(POOLED, Limits(grand, float(spreads.mean()), sigma_limit))
        global_limits.setdefault(OVERALL, Limits(grand, float(np.std(values, ddof=1)), sigma_limit))

    results = []
    for source, spread, mask in zip(sources, dispersions, masks):
        kept = source.values[_kept_values(source, mask)]
        limits = saved.get(source.name) or Limits(float(kept.mean()), float(spread.mean()), sigma_limit)
        points, sizes = source.points, source.sizes
        upper, lower = limits.band(sizes)
        violations = cc.find_violations(points, np.arange(points.size, dtype=float), limits.center,
                                        limits.sigma / np.sqrt(sizes), upper, lower, max(rules, default=1) > 1)
        violations = _counted(violations, rules)
        trace = None
        if chart in SMALL_SHIFT_CHARTS:
            trace, violations = _small_shift_trace(chart, source, limits, smoothing, cusum_k, cusum_h)
        outside = {}
        for name, shared in global_limits.items():
            high, low = shared.band(sizes)
            outside[name] = int(np.count_nonzero((points > high) | (points < low)))
        mean = float(kept.mean()) if kept.size else float("nan")
        overall = float(np.std(kept, ddof=1)) if kept.size > 1 else float("nan")
        result = SourceResult(source, limits, mean, overall, violations, outside, excluded=mask, trace=trace)
        if lsl is not None or usl is not None:
            if limits.sigma > 0 and kept.size > 1:
                result.capability = capability(kept, sigma_within=limits.sigma, lsl=lsl, usl=usl, target=target)
            else:
                notes.append(("{source} does not vary: no capability.", {"source": source.name}))
        results.append(result)
    return Study(chart, results, global_limits, notes, tuple(sorted(rules)))


def suggest_exclusions(sources: Sequence[Source], chart: str | None = None, *, sigma_limit: float = 3.0,
                       rules: Collection[int] = (1,), passes: int = SCREENING_PASSES,
                       ) -> tuple[list[Exclusion], list[Sentence]]:
    """Phase I, machine by machine: the points beyond its own limits, recomputed without them until none is new.

    Only beyond the limits unless *rules* adds run rules. These are
    proposals: an exclusion needs a cause, which only the person knows.
    """
    chart = chart or propose_chart(sources).chart
    found: list[Exclusion] = []
    notes: list[Sentence] = []
    for source in sources:
        rows: set[int] = set()
        points_out: set[int] = set()
        total = source.sizes.size
        for number in range(1, passes + 1):
            result = study([source], chart, sigma_limit=sigma_limit, rules=rules, excluded=rows).sources[0]
            new = [v for v in result.violations if v.index not in points_out]
            if not new:
                break
            if total - len(points_out) - len(new) < SCREENING_FEWEST:
                notes.append(("{source}: too few points would remain, so the screening stops.",
                              {"source": source.name}))
                break
            made = []
            for violation in new:
                inside = source.rows[violation.index:violation.index + 1] if source.groups is None \
                    else source.rows[source.groups == violation.index]
                made.append(Exclusion(source.name, violation.index, tuple(int(r) for r in inside),
                                      violation.descriptions, number))
            trial = rows | {r for exclusion in made for r in exclusion.rows}
            mask = _excluded_points(source, trial)
            if not _dispersions(source, chart, mask).size:
                notes.append(("{source}: too few points would remain, so the screening stops.",
                              {"source": source.name}))
                break
            found.extend(made)
            rows = trial
            points_out.update(v.index for v in new)
        else:
            notes.append(("{source}: new points still signal after {passes} passes: the process may not be stable "
                          "enough to set limits.", {"source": source.name, "passes": passes}))
        share = len(points_out) / total
        if share > EXCLUDED_WARNING:
            notes.append(("{source}: {percent:.0f}% of the points would be left out: look for the reason rather "
                          "than removing them.", {"source": source.name, "percent": 100 * share}))
    return found, notes


#: The detectors of gross errors offered before the chart: they read the values alone, not their order.
GROSS_ERROR_METHODS = (OUTLIER_MAD, OUTLIER_IQR)


def suggest_gross_errors(sources: Sequence[Source], method: str) -> list[Exclusion]:
    """The values of each machine a robust detector calls outliers, as points to leave out."""
    settings = OutlierSettings(threshold=3.5)
    found = []
    for source in sources:
        mask = outlier_mask(method, np.arange(source.values.size, dtype=float), source.values, settings)
        points = np.flatnonzero(mask) if source.groups is None else np.unique(source.groups[mask])
        for point in points:
            rows = source.rows[point:point + 1] if source.groups is None else source.rows[source.groups == point]
            found.append(Exclusion(source.name, int(point), tuple(int(r) for r in rows), (method,)))
    return found


def limits_table(result: Study, measure: str, *, causes: Mapping[int, str] | None = None,
                 row_ids: Sequence[int] | None = None, when: date | None = None, reason: str = "") -> pd.DataFrame:
    """The limits of *result* as the table kept in the project.

    One row per machine and per global set. *causes* says, by input row, why a
    row was left out; *row_ids*, when given, names each input row in the table
    written (the source table's own row id, which survives sorting and hiding).
    """
    causes = causes or {}
    day = (when or date.today()).isoformat()
    rows = []

    def named(row: int) -> int:
        return int(row_ids[row]) if row_ids is not None else row

    def add(kind: str, name: str, limits: Limits, sizes: np.ndarray, values: int,
            left_out: Sequence[int]) -> None:
        upper, lower = limits.band(np.array([np.median(sizes)]))
        rows.append({
            "Measure": measure, "Kind": kind, "Source": name, "Chart": result.chart,
            "CL": limits.center, "LCL": float(lower[0]), "UCL": float(upper[0]),
            "Sigma": limits.sigma, "Sigma limit": limits.sigma_limit,
            "Subgroup size": int(np.median(sizes)), "Values": values, "Points": int(sizes.size),
            "Excluded rows": json.dumps([named(r) for r in left_out]),
            "Causes": json.dumps({str(named(r)): causes[r] for r in left_out if causes.get(r)}),
            "Rules": json.dumps(list(result.rules)),
            "Date": day, "Until": "", "Status": CURRENT, "Version": 1, "Reason": reason,
        })

    everything: list[int] = []
    for found in result.sources:
        source = found.source
        left_out = sorted(int(r) for r in source.rows[~_kept_values(source, found.excluded)])
        everything += left_out
        add(MACHINE, source.name, found.limits, found.kept_sizes, int(found.kept_values.size), left_out)
    sizes = np.concatenate([r.kept_sizes for r in result.sources])
    for name, limits in result.global_limits.items():
        add(name, "", limits, sizes, int(sizes.sum()), sorted(everything))
    return pd.DataFrame(rows)


def save_limits(repo: Any, table: pd.DataFrame, name: str = LIMITS_TABLE) -> None:
    """Write *table* into the project, keeping every earlier set of limits (re-baseline history).

    A measure's limits in force are marked superseded, with the date they
    stopped being used, and the new ones get the next version number. Saving
    the same limits again changes nothing.
    """
    existing = repo.list_user_tables()
    if name in set(existing.iloc[:, 0]):
        old = repo.table_frame(name).reindex(columns=list(table.columns))
        old = old.fillna({"Status": CURRENT, "Version": 1, "Until": "", "Reason": "", "Rules": ""})
        parts = [old]
        for measure, new in table.groupby("Measure", sort=False):
            mine = old["Measure"] == measure
            current = old[mine & (old["Status"] == CURRENT)]
            if _same_limits(current, new):
                continue
            old.loc[current.index, ["Status", "Until"]] = [SUPERSEDED, new["Date"].iloc[0]]
            latest = old.loc[mine, "Version"]
            parts.append(new.assign(Version=int(latest.max()) + 1 if len(latest) else 1))
        table = pd.concat(parts, ignore_index=True)
    repo.import_dataframe(table, table_name=name, normalize_columns=False)


def _same_limits(current: pd.DataFrame, new: pd.DataFrame) -> bool:
    """Whether *new* holds the limits *current* already does."""
    if len(current) != len(new):
        return False
    keys = ["Kind", "Source"]
    old = current.fillna({"Source": ""}).sort_values(keys).reset_index(drop=True)
    fresh = new.sort_values(keys).reset_index(drop=True)
    for column in (*keys, *_SAME):
        if old[column].dtype.kind == "f":
            if not np.allclose(old[column].to_numpy(float), fresh[column].to_numpy(float)):
                return False
        elif old[column].astype(str).tolist() != fresh[column].astype(str).tolist():
            return False
    return True


def read_limits(table: pd.DataFrame, measure: str) -> SavedLimits:
    """The limits in force for *measure* in the limits *table*."""
    rows = table[table["Measure"] == measure]
    if "Status" in rows.columns:
        rows = rows[rows["Status"] != SUPERSEDED]
    if rows.empty:
        raise ValueError(f"No limits are saved for {measure}.")
    sources: dict[str, Limits] = {}
    shared: dict[str, Limits] = {}
    for row in rows.to_dict("records"):
        limits = Limits(float(row["CL"]), float(row["Sigma"]), float(row["Sigma limit"]))
        if row["Kind"] == MACHINE:
            sources[str(row["Source"])] = limits
        else:
            shared[str(row["Kind"])] = limits
    said = rows["Rules"].iloc[0] if "Rules" in rows.columns else ""
    rules = tuple(json.loads(said)) if isinstance(said, str) and said else DEFAULT_RULES
    return SavedLimits(str(rows["Chart"].iloc[0]), sources, shared, rules)


def signals_table(result: Study, measure: str, *, timed: bool, when: date | None = None) -> pd.DataFrame:
    """A row per point that signals, by location or by spread, with empty columns for the follow-up."""
    logged = (when or date.today()).isoformat()
    rows = []
    for found in result.sources:
        source = found.source
        said = {v.index: ["rules " + ", ".join(str(r) for r in v.rules)] for v in found.violations}
        for point in np.flatnonzero(dispersion(found, result.chart).signal):
            said.setdefault(int(point), []).append("spread")
        for point in sorted(said):
            if found.excluded[point]:
                continue
            first = point if source.groups is None else int(np.flatnonzero(source.groups == point)[0])
            value = source.values[point] if source.groups is None else source.values[source.groups == point].mean()
            rows.append({"Measure": measure, "Machine": source.name,
                         "When": str(source.when[first]) if timed else f"point {point + 1}",
                         "Value": float(value), "Signal": "; ".join(said[point]),
                         **{column: "" for column in LOG_ENTRIES}, "Logged": logged})
    return pd.DataFrame(rows, columns=["Measure", "Machine", "When", "Value", "Signal", *LOG_ENTRIES, "Logged"])


def log_signals(repo: Any, signals: pd.DataFrame, name: str = LOG_TABLE) -> int:
    """Add to the log the *signals* it does not hold yet; its rows stay as they are. How many were added."""
    if name not in set(repo.list_user_tables().iloc[:, 0]):
        if signals.empty:
            return 0
        repo.import_dataframe(signals, table_name=name, normalize_columns=False)
        return len(signals)
    old = repo.table_frame(name)
    keys = ["Measure", "Machine", "When"]
    seen = set(old.reindex(columns=keys).astype(str).itertuples(index=False, name=None))
    new = signals[[key not in seen for key in signals[keys].astype(str).itertuples(index=False, name=None)]]
    if len(new):
        repo.import_dataframe(pd.concat([old, new], ignore_index=True), table_name=name, normalize_columns=False)
    return len(new)


def compare_sources(result: Study) -> Comparison | None:
    """The machines compared on the values kept: Levene's test for the spread, Welch's ANOVA for the level.

    None for one machine, or when a machine has too little to compare. The
    tests take the values as independent: autocorrelated ones differ "for sure"
    too easily.
    """
    groups = {r.source.name: r.kept_values for r in result.sources}
    if len(groups) < 2 or any(v.size < 2 or np.ptp(v) == 0 for v in groups.values()):
        return None
    arrays = list(groups.values())
    spread_p = float(stats.levene(*arrays, center="median").pvalue)
    welch = welch_anova(arrays)
    level_p = float(welch[3]) if welch is not None else float(stats.kruskal(*arrays).pvalue)
    if spread_p < DIFFERENCE_P:
        verdict = ("The machines vary differently: set the limits for each machine.", {})
    elif level_p < DIFFERENCE_P:
        sigma = result.global_limits[POOLED].sigma
        centres = [r.mean for r in result.sources]
        verdict = ("The machines vary alike but their centres differ (by up to {sigmas:.1f} sigma): keep one sigma "
                   "and a centre for each machine, or bring the machines to one setting.",
                   {"sigmas": (max(centres) - min(centres)) / sigma if sigma > 0 else 0.0})
    else:
        verdict = ("No difference found between the machines: one set of limits can serve them all.", {})
    pairs = pd.DataFrame([{"Machines": row["pair"], "Difference": row["difference"], "Prob > q": row["pvalue"]}
                          for row in tukey_hsd(groups)])
    return Comparison(spread_p, level_p, verdict, pairs)


def points_table(result: Study, *, timed: bool) -> pd.DataFrame:
    """Every plotted point with its limits, one row each: what the study's charts read.

    "When" is the time of a point (of a subgroup, its first value's) when the
    data are *timed*, else its position. Signal and Excluded hold the value
    where it applies, empty elsewhere.
    """
    frames = []
    pooled = result.global_limits.get(POOLED)
    for found in result.sources:
        source = found.source
        points, sizes = source.points, source.sizes
        number = np.arange(1, points.size + 1)
        if source.groups is None:
            when = source.when
        else:
            when = source.when[[int((source.groups == g).argmax()) for g in range(points.size)]]
        upper, lower = found.limits.band(sizes)
        sigma = found.limits.sigma / np.sqrt(sizes)
        trace = found.trace
        if trace is not None:
            points, upper, lower = trace.values, trace.upper, trace.lower
            sigma = np.full(points.size, found.limits.sigma / np.sqrt(np.median(sizes)))
        signal = np.full(points.size, np.nan)
        for violation in found.violations:
            signal[violation.index] = points[violation.index]
        excluded = found.excluded if found.excluded.size else np.zeros(points.size, dtype=bool)
        spread = dispersion(found, result.chart)
        columns: dict[str, Any] = {
            "Machine": source.name, "Point": number, "When": when if timed else number, "Value": points,
            "CL": found.limits.center if trace is None else trace.center, "LCL": lower, "UCL": upper,
            "Signal": signal, "Excluded": np.where(excluded, points, np.nan),
            "Z": np.where(sigma > 0, (points - found.limits.center) / np.where(sigma > 0, sigma, 1.0), np.nan),
            "Z zero": 0.0, "Z upper": found.limits.sigma_limit, "Z lower": -found.limits.sigma_limit,
            "Spread": spread.values, "Spread CL": spread.center, "Spread LCL": spread.lower,
            "Spread UCL": spread.upper, "Spread signal": np.where(spread.signal, spread.values, np.nan),
        }
        if pooled is not None:
            high, low = pooled.band(sizes)
            columns.update({"Pooled CL": pooled.center, "Pooled LCL": low, "Pooled UCL": high})
        frames.append(pd.DataFrame(columns))
    return pd.concat(frames, ignore_index=True)
