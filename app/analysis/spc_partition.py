"""Advanced SPC, troubleshooting: which factors separate the values, or the signals (no Qt).

B2 of dev/plans/advanced_spc_plan.txt. The tree is app.analysis.partition's;
this module builds its table - the machine, the columns the person chooses and
the calendar read from the time - and says when a factor cannot be told apart
from drift. Sentences are templates with values, as in app.analysis.spc_study.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from app.analysis import partition as pt
from app.analysis import spc_study as spc
from app.utils.coercion import column_of

VALUE, SIGNAL = "value", "signal"
MACHINE, RUN_ORDER = "Machine", "Run order"
SIGNALS, YES, NO = "Signals", "yes", "no"
#: A factor whose levels explain this much of the order of the rows cannot be told apart from drift.
CONFOUNDED = 0.5
#: A tree that explains less than this is likely to be splitting chance.
LITTLE = 0.1


@dataclass(slots=True)
class Partition:
    """The tree and the rows it was grown on."""

    tree: pt.PartitionResult
    #: VALUE or SIGNAL.
    explain: str
    #: When (or the run order), Value, Leaf: one row per value the tree used.
    rows: pd.DataFrame
    notes: list[spc.Sentence] = field(default_factory=list)


def calendar_factors(when: pd.Series) -> tuple[pd.DataFrame, dict[str, str]]:
    """Hour, weekday, month and week of *when*, those that vary; nothing for numbers or unreadable dates."""
    empty = pd.DataFrame(index=when.index), {}
    if pd.api.types.is_numeric_dtype(when):
        return empty
    dates = pd.to_datetime(when, errors="coerce", format="mixed")
    if dates.isna().any():
        return empty
    columns = {
        "Hour": (dates.dt.hour, pt.CONTINUOUS), "Weekday": (dates.dt.day_name(), pt.NOMINAL),
        "Month": (dates.dt.month_name(), pt.NOMINAL), "Week": (dates.dt.isocalendar().week.astype(float), pt.CONTINUOUS),
    }
    kept = {name: pair for name, pair in columns.items() if pair[0].nunique() > 1}
    return (pd.DataFrame({name: values for name, (values, _kind) in kept.items()}, index=when.index),
            {name: kind for name, (_values, kind) in kept.items()})


def _rows(result: spc.Study, explain: str) -> pd.DataFrame:
    """Each kept value: its input row, machine, moment and whether its point signals."""
    parts = []
    for found in result.sources:
        source = found.source
        keep = spc._kept_values(source, found.excluded)
        flagged = spc.dispersion(found, result.chart).signal.copy()
        flagged[[v.index for v in found.violations]] = True
        point = source.groups if source.groups is not None else np.arange(source.values.size)
        part = pd.DataFrame({"row": source.rows[keep], MACHINE: source.name, "Value": source.values[keep],
                             "When": source.when[keep]})
        part[SIGNALS] = np.where(flagged[point[keep]], YES, NO)
        parts.append(part)
    data = pd.concat(parts, ignore_index=True)
    return data.sort_values("row", kind="stable").reset_index(drop=True)


def partition_study(result: spc.Study, frame: pd.DataFrame, *, measure: str, factors: list[str],
                    kinds: Mapping[str, str], time: str = "", explain: str = VALUE, splits: int = 3,
                    min_leaf: int = 5) -> Partition:
    """Grow the tree of the measure, or of signal yes/no, over the machine, *factors* and the calendar."""
    data = _rows(result, explain)
    used: dict[str, str] = {}
    if data[MACHINE].nunique() > 1:
        used[MACHINE] = pt.NOMINAL
    for name in factors:
        if name in (measure, time):
            continue
        data[name] = column_of(frame, name).to_numpy()[data["row"].to_numpy(int)]
        used[name] = kinds.get(name, pt.NOMINAL)
    if time:
        moments = pd.Series(column_of(frame, time).to_numpy()[data["row"].to_numpy(int)], index=data.index)
        calendar, said = calendar_factors(moments)
        for name in calendar.columns:
            if name not in data.columns:
                data[name] = calendar[name]
                used[name] = said[name]
    order = data["When"].rank(method="dense") if time else pd.Series(data["row"].rank(), index=data.index)
    data[RUN_ORDER] = order.astype(float)
    used[RUN_ORDER] = pt.CONTINUOUS

    response = measure if explain == VALUE else SIGNALS
    if explain == VALUE:
        data[measure] = data["Value"]
    elif data[SIGNALS].nunique() < 2:
        raise ValueError("Every point signals, or none does: there is nothing to separate.")

    spec = pt.PartitionSpec(response=response, factors=list(used),
                            kinds={**used, response: pt.CONTINUOUS if explain == VALUE else pt.NOMINAL},
                            splits=max(1, splits), min_leaf=min_leaf)
    tree = pt.partition(data, spec)

    notes: list[spc.Sentence] = []
    confounded = [name for name in used if name != RUN_ORDER and name in (MACHINE, *factors)
                  and _explains_order(data[name], data[RUN_ORDER], used[name])]
    if confounded:
        notes.append(("{factors} changed with time: the tree cannot tell them apart from drift.",
                      {"factors": ", ".join(confounded)}))
    fit = tree.summary.get("R² (training)" if explain == VALUE else "Entropy R² (training)", float("nan"))
    if np.isfinite(fit) and fit < LITTLE:
        notes.append(("The factors explain little: these splits may be chance.", {}))

    rows = data.loc[tree.leaf.index, ["When", "Value"]].copy() if time else \
        data.loc[tree.leaf.index, ["Value"]].assign(When=data.loc[tree.leaf.index, RUN_ORDER])
    rows["Leaf"] = tree.leaf.astype(int)
    return Partition(tree, explain, rows.reset_index(drop=True), notes)


def _explains_order(factor: pd.Series, order: pd.Series, kind: str) -> bool:
    """Whether the rows of each value of *factor* sit together in time."""
    if kind == pt.CONTINUOUS:
        values = pd.to_numeric(factor, errors="coerce")
        correlation = values.rank().corr(order.rank())
        return bool(np.isfinite(correlation) and correlation ** 2 > CONFOUNDED)
    if factor.nunique() < 2 or factor.nunique() > len(factor) / 2:
        return False
    total = float(((order - order.mean()) ** 2).sum())
    if total == 0:
        return False
    means = order.groupby(factor).transform("mean")
    return float(((means - order.mean()) ** 2).sum()) / total > CONFOUNDED
