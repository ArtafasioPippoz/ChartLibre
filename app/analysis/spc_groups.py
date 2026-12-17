"""Advanced SPC, machines as subgroups (no Qt, nothing logged).

The second look of dev/plans/advanced_spc_plan.txt (A3). A period (the same
moment, a shift, a day...) times a machine is a cell. A subgroup made of
different machines is not a rational one, so three views are given together:

* the period as the subgroup, the machines inside it: an X-bar and S chart
  whose spread includes the difference between machines;
* the machine as the subgroup: the analysis of means (ANOM);
* the three-way chart: the cells' means, their moving ranges and the spread
  inside the cells;

and the variance split between machines, periods, their interaction and the
rest. Sentences are templates with values, as in app.analysis.spc_study.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from scipy import stats

from app.analysis import control_charts as cc
from app.analysis import spc_study as spc
from app.utils.coercion import column_of

AUTOMATIC, EACH_TIME, SHIFT, DAY, WEEK, MONTH = "", "time", "shift", "day", "week", "month"
#: A shift starts at this hour and every eight hours after.
FIRST_SHIFT_HOUR = 6
#: ANOM's risk of calling one machine different when none is.
ANOM_ALPHA = 0.05


@dataclass(slots=True)
class Groups:
    """The study by period and machine."""

    #: What a period is, for the report.
    period: spc.Sentence
    #: The periods as subgroups (X-bar and S), machines inside: one source named after the measure.
    periods: spc.Study
    #: One row per cell in period order: Period, When, Machine, Mean, limits, MR and S with theirs.
    cells: pd.DataFrame
    #: One row per machine: Machine, Mean, Low, High (the interval that misses Grand when it differs).
    anom: pd.DataFrame
    grand: float
    #: Source, Variance, Percent, Sigma.
    components: pd.DataFrame
    notes: list[spc.Sentence] = field(default_factory=list)


def period_labels(frame: pd.DataFrame, *, time: str = "", subgroup: str = "",
                  kind: str = AUTOMATIC) -> tuple[pd.Series, spc.Sentence]:
    """The period of every row of *frame*, and what a period is.

    Automatic: the Subgroup column when one is cast, else each time value when
    it is shared by several rows (the machines measured together), else the day.
    """
    if kind == AUTOMATIC:
        if subgroup:
            return column_of(frame, subgroup), ("A period is a value of {column}.", {"column": subgroup})
        if not time:
            raise ValueError("A period needs a Time or a Subgroup column.")
        values = column_of(frame, time)
        kind = EACH_TIME if values.value_counts().median() >= 2 else DAY
    if not time:
        raise ValueError("That period needs a Time column.")
    values = column_of(frame, time)
    if kind == EACH_TIME:
        return values, ("A period is one value of {column}.", {"column": time})
    dates = pd.to_datetime(values, errors="coerce", format="mixed")
    if pd.api.types.is_numeric_dtype(values) or dates.isna().any():
        raise ValueError(f"A shift, day, week or month needs dates in {time}.")
    if kind == SHIFT:
        offset = pd.Timedelta(hours=FIRST_SHIFT_HOUR)
        return (dates - offset).dt.floor("8h") + offset, (
            "A period is a shift of eight hours, the first from {hour}:00.", {"hour": FIRST_SHIFT_HOUR})
    if kind == DAY:
        return dates.dt.floor("D"), ("A period is a day.", {})
    if kind == WEEK:
        return dates.dt.to_period("W").dt.start_time, ("A period is a week.", {})
    return dates.dt.to_period("M").dt.start_time, ("A period is a month.", {})


def study_groups(result: spc.Study, labels: pd.Series, period: spc.Sentence, measure: str) -> Groups:
    """The machines of *result* as subgroups, the period of each input row in *labels*.

    Values left out of the limits are left out here too.
    """
    if len(result.sources) < 2:
        raise ValueError("Machines as subgroups need two machines or more.")
    rows, machines, values, when = [], [], [], []
    for found in result.sources:
        source = found.source
        keep = spc._kept_values(source, found.excluded)
        rows.append(source.rows[keep])
        values.append(source.values[keep])
        when.append(source.when[keep])
        machines.append(np.full(int(keep.sum()), source.name, dtype=object))
    data = pd.DataFrame({"row": np.concatenate(rows), "Machine": np.concatenate(machines),
                         "Value": np.concatenate(values), "When": np.concatenate(when)})
    data["label"] = labels.to_numpy()[data["row"].to_numpy(int)]
    data = data.dropna(subset=["label"])
    # Periods in the order of their first value (the sources are each in time order).
    first = data.groupby("label", sort=False)["row"].min()
    order = {label: number for number, label in enumerate(first.sort_values().index)}
    if len(order) and pd.api.types.is_datetime64_any_dtype(labels):
        order = {label: number for number, label in enumerate(sorted(order))}
    data["Period"] = data["label"].map(order)
    data = data.sort_values(["Period", "Machine", "row"], kind="stable").reset_index(drop=True)
    count = len(order)
    if count < 2:
        raise ValueError("All the values fall in one period: choose a shorter one.")

    notes: list[spc.Sentence] = []
    if count < spc.ROUGH_LIMITS_BELOW:
        notes.append(("With {n} periods these limits are rough; 20 or more make them trustworthy.", {"n": count}))
    periods = _periods_study(data, measure, result)
    cells = _cells(data, result.sources[0].limits.sigma_limit, notes)
    anom, grand = _anom(data)
    components = _components(data, notes)
    return Groups(period, periods, cells, anom, grand, components, notes)


def _periods_study(data: pd.DataFrame, measure: str, result: spc.Study) -> spc.Study:
    """The periods as the subgroups of one series, every machine's values inside."""
    source = spc.Source(measure, data["Value"].to_numpy(float), data["row"].to_numpy(int),
                        data["When"].to_numpy(), data["Period"].to_numpy(int))
    if int(source.sizes.max()) < 2:
        raise ValueError("Every period holds one value: choose a longer one.")
    return spc.study([source], cc.CHART_XBAR_S, sigma_limit=result.sources[0].limits.sigma_limit,
                     rules=result.rules)


def _cells(data: pd.DataFrame, k: float, notes: list[spc.Sentence]) -> pd.DataFrame:
    """The three-way chart: each cell's mean, its moving range from the machine's previous period, and its S."""
    cells = data.groupby(["Period", "Machine"], sort=True).agg(
        When=("When", "first"), Mean=("Value", "mean"), n=("Value", "size"), s=("Value", "std")).reset_index()
    cells["MR"] = cells.groupby("Machine")["Mean"].diff().abs()
    d2, d3 = cc.SPC_CONSTANTS[2][0], cc.SPC_CONSTANTS[2][1]
    moving = float(cells["MR"].mean())
    sigma = moving / d2
    centre = float(cells["Mean"].mean())
    cells["CL"], cells["LCL"], cells["UCL"] = centre, centre - k * sigma, centre + k * sigma
    cells["MR CL"], cells["MR UCL"], cells["MR LCL"] = moving, (d2 + k * d3) * sigma, max(0.0, d2 - k * d3) * sigma

    cells["Signal"] = cells["Mean"].where((cells["Mean"] > cells["UCL"]) | (cells["Mean"] < cells["LCL"]))
    cells["MR Signal"] = cells["MR"].where(cells["MR"] > cells["MR UCL"])

    replicated = cells["n"] >= 2
    cells["S"] = cells["s"]
    for column in ("S CL", "S LCL", "S UCL", "S Signal"):
        cells[column] = np.nan
    if not replicated.any():
        notes.append(("One value per machine and period: there is no spread inside a cell to chart.", {}))
        return cells.drop(columns="s")
    c4 = np.array([cc.spc_constants(int(n))[0][2] if n >= 2 else np.nan for n in cells["n"]])
    within = float(np.nanmean(cells["s"].to_numpy(float) / c4))
    spread = np.sqrt(1.0 - c4 ** 2)
    cells["S CL"] = c4 * within
    cells["S UCL"] = (c4 + k * spread) * within
    cells["S LCL"] = np.maximum(0.0, c4 - k * spread) * within
    cells["S Signal"] = cells["S"].where((cells["S"] > cells["S UCL"]) | (cells["S"] < cells["S LCL"]))
    return cells.drop(columns="s")


def _anom(data: pd.DataFrame) -> tuple[pd.DataFrame, float]:
    """Analysis of means: each machine's mean against the mean of all.

    The half-width uses Student's t with Sidak's correction for the number of
    machines: a little wider than Nelson's exact table, so on the safe side.
    """
    by = data.groupby("Machine", sort=True)["Value"]
    means, sizes = by.mean(), by.size()
    total, machines = int(sizes.sum()), len(means)
    degrees = total - machines
    pooled = float(np.sqrt(((data["Value"] - by.transform("mean")) ** 2).sum() / degrees))
    grand = float(data["Value"].mean())
    alpha = 1.0 - (1.0 - ANOM_ALPHA) ** (1.0 / machines)
    h = float(stats.t.ppf(1.0 - alpha / 2.0, degrees))
    half = h * pooled * np.sqrt((total - sizes.to_numpy(float)) / (total * sizes.to_numpy(float)))
    return pd.DataFrame({"Machine": means.index.astype(str), "Mean": means.to_numpy(float),
                         "Low": means.to_numpy(float) - half, "High": means.to_numpy(float) + half}), grand


def _components(data: pd.DataFrame, notes: list[spc.Sentence]) -> pd.DataFrame:
    """The variance of the values split into machines, periods, their interaction and what is inside a cell.

    Method of moments on the two-way table of cell means; unequal cells by
    their harmonic mean (unweighted means: exact when balanced). A period
    where a machine is missing is left out.
    """
    cells = data.groupby(["Period", "Machine"])["Value"]
    means = cells.mean().unstack()
    complete = means.dropna()
    if len(complete) < len(means):
        notes.append(("Variance components leave out {count} periods where a machine has no value.",
                      {"count": len(means) - len(complete)}))
    if len(complete) < 2:
        notes.append(("No two periods hold every machine: no variance components.", {}))
        return pd.DataFrame(columns=["Source", "Variance", "Percent", "Sigma"])
    kept = data[data["Period"].isin(complete.index)].groupby(["Period", "Machine"])["Value"]
    sizes = kept.size()
    harmonic = float(len(sizes) / (1.0 / sizes).sum())
    degrees = int((sizes - 1).sum())
    within = float(((kept.var(ddof=1).fillna(0.0)) * (sizes - 1)).sum() / degrees) if degrees else float("nan")

    table = complete.to_numpy(float)
    p, m = table.shape
    grand = table.mean()
    rows, columns = table.mean(axis=1), table.mean(axis=0)
    ms_period = harmonic * m * float(((rows - grand) ** 2).sum()) / (p - 1)
    ms_machine = harmonic * p * float(((columns - grand) ** 2).sum()) / (m - 1)
    residual = table - rows[:, None] - columns[None, :] + grand
    ms_both = harmonic * float((residual ** 2).sum()) / ((p - 1) * (m - 1))

    machine = max(0.0, (ms_machine - ms_both) / (harmonic * p))
    period = max(0.0, (ms_period - ms_both) / (harmonic * m))
    if degrees:
        parts = [("Between machines", machine), ("Between periods", period),
                 ("Machine x period", max(0.0, (ms_both - within) / harmonic)), ("Within", within)]
    else:
        parts = [("Between machines", machine), ("Between periods", period),
                 ("Machine x period and within", ms_both / harmonic)]
    total = sum(value for _name, value in parts)
    return pd.DataFrame([{"Source": name, "Variance": value, "Percent": 100 * value / total if total else 0.0,
                          "Sigma": float(np.sqrt(value))} for name, value in parts])
