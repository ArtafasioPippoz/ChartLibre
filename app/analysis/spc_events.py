"""Advanced SPC: what happens on the charts around the events of a log (no Qt).

A table of events - date, machine, kind - set against each machine's points.
Each kind lasts in its own way: a number of points or a time after it (a
maintenance), or until the next event of the same kind (a new lot). Looked at:
whether signals are commoner just after an event, whether the level moves or
the spread changes across it, and which events came before each signal. The
chance of a result is found by putting the same number of events at moments
drawn at random. An event that goes with a change is not thereby its cause.
Sentences are templates with values, as in app.analysis.spc_study.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from app.analysis import spc_study as spc
from app.utils.coercion import column_of

ALPHA = 0.01
#: Points looked at after an event, and before it.
WINDOW = 5
#: Fewer events of a kind than this are listed, not judged.
FEWEST_EVENTS = 4
DRAWS = 4000
#: How long a kind of event lasts: "p5" five points, "t3600" that many seconds, NEXT until the next of its kind.
NEXT = "next"


@dataclass(slots=True)
class Events:
    #: Machine, When, Event, Point (1-based, the first at or after the event).
    placed: pd.DataFrame
    #: Event, Events, Points after, Signals after (%), Signals elsewhere (%), p signals, Mean step (sigmas),
    #: p step, Spread ratio, p spread.
    effects: pd.DataFrame
    #: Machine, When, Signal, Events before.
    signals: pd.DataFrame
    #: Kind of event -> how long it lasts.
    lasting: dict[str, str]
    findings: list[spc.Sentence] = field(default_factory=list)
    notes: list[spc.Sentence] = field(default_factory=list)


@dataclass(slots=True)
class _Machine:
    name: str
    when: pd.Series  # datetimes, in time order
    said: np.ndarray  # the moments as written, for the charts
    values: np.ndarray  # in sigmas of this machine
    signal: np.ndarray
    spread_signal: np.ndarray


def _machines(result: spc.Study) -> list[_Machine]:
    machines = []
    for found in result.sources:
        source = found.source
        count = source.sizes.size
        if source.groups is None:
            values, when = source.values, source.when
        else:
            values = np.array([source.values[source.groups == p].mean() for p in range(count)])
            when = np.array([source.when[source.groups == p][0] for p in range(count)])
        dates = pd.to_datetime(pd.Series(when), errors="coerce", format="mixed")
        if pd.api.types.is_numeric_dtype(pd.Series(when)) or dates.isna().any():
            raise ValueError("Events need dates in the Time column of the measurements.")
        signal = np.zeros(count, dtype=bool)
        signal[[v.index for v in found.violations]] = True
        signal |= spc.dispersion(found, result.chart).signal
        # A point left out of the limits is still what happened, and a signal: it is what an event may explain.
        signal |= found.excluded
        order = np.argsort(dates.to_numpy(), kind="stable")
        sigma = found.limits.sigma if found.limits.sigma > 0 else 1.0
        machines.append(_Machine(source.name, dates.iloc[order].reset_index(drop=True), when[order],
                                 (values[order] - found.limits.center) / sigma, signal[order],
                                 spc.dispersion(found, result.chart).signal[order]))
    return machines


def describe(lasting: str) -> str:
    """*lasting* in words, for the report's table."""
    if lasting == NEXT:
        return "until the next one"
    if lasting.startswith("p"):
        return f"{lasting[1:]} points"
    seconds = int(lasting[1:])
    days, hours = divmod(seconds, 86400)
    return f"{days} days" if not hours and days else f"{seconds / 3600:g} hours"


def _read(log: pd.DataFrame, date: str, machine: str, kind: str, names: list[str],
          notes: list[spc.Sentence]) -> pd.DataFrame:
    """The log as When, Machine ("" for all of them), Event."""
    data = pd.DataFrame({
        "When": pd.to_datetime(column_of(log, date), errors="coerce", format="mixed"),
        "Machine": column_of(log, machine).fillna("").astype(str).str.strip() if machine else "",
        "Event": column_of(log, kind).fillna("").astype(str).str.strip() if kind else "event",
    })
    unreadable = int(data["When"].isna().sum())
    if unreadable:
        notes.append(("{n} events have no readable date.", {"n": unreadable}))
    data = data.dropna(subset=["When"])
    data.loc[data["Event"] == "", "Event"] = "event"
    unknown = sorted(set(data["Machine"]) - set(names) - {""})
    if unknown and len(names) > 1:
        notes.append(("Events of machines not in the measurements are left out: {names}.",
                      {"names": ", ".join(unknown[:8])}))
        data = data[data["Machine"].isin([*names, ""])]
    elif len(names) == 1:
        data = data[data["Machine"].isin([names[0], ""])] if names[0] in set(data["Machine"]) else data
    return data


def windows(machine: _Machine, places: list[int], lasting: str) -> list[tuple[int, int, int]]:
    """(first point before, first point after, end) of each event at *places* (sorted) of one machine.

    What is before is as long as what follows: the same points or time, or for
    a state the stretch since the previous event of the kind.
    """
    size = machine.values.size
    found = []
    for i, place in enumerate(places):
        if lasting == NEXT:
            later = [p for p in places[i + 1:] if p > place]
            earlier = [p for p in places[:i] if p < place]
            found.append((earlier[-1] if earlier else 0, place, later[0] if later else size))
        elif lasting.startswith("t"):
            span = pd.Timedelta(seconds=int(lasting[1:]))
            moment = machine.when.iloc[place]
            found.append((int(machine.when.searchsorted(moment - span)), place,
                          int(machine.when.searchsorted(moment + span))))
        else:
            count = int(lasting[1:])
            found.append((max(0, place - count), place, min(size, place + count)))
    return found


def _statistics(machines: list[_Machine], positions: list[list[int]],
                lasting: str) -> tuple[float, float, float, int, float]:
    """(share of signals while the events last, mean step, log spread ratio, points they cover, mean size of the
    step) for events of one kind placed at *positions* of each machine."""
    hits = total = 0
    steps, after_all, before_all = [], [], []
    for machine, places in zip(machines, positions):
        inside = np.zeros(machine.values.size, dtype=bool)
        for start, place, end in windows(machine, places, lasting):
            after = machine.values[place:end]
            before = machine.values[start:place]
            inside[place:end] = True
            if after.size >= 2 and before.size >= 2:
                steps.append(after.mean() - before.mean())
                after_all.append(after - after.mean())
                before_all.append(before - before.mean())
        hits += int((inside & machine.signal).sum())
        total += int(inside.sum())
    share = hits / total if total else float("nan")
    step = float(np.mean(steps)) if steps else float("nan")
    ratio = float("nan")
    if after_all:
        a, b = np.concatenate(after_all).std(), np.concatenate(before_all).std()
        if a > 0 and b > 0:
            ratio = float(np.log(a / b))
    size = float(np.mean(np.abs(steps))) if steps else float("nan")
    return share, step, ratio, total, size


def _chance(observed: float, drawn: np.ndarray, two_sided: bool) -> float:
    drawn = drawn[np.isfinite(drawn)]
    if not np.isfinite(observed) or not drawn.size:
        return float("nan")
    far = np.abs(drawn) >= abs(observed) - 1e-12 if two_sided else drawn >= observed - 1e-12
    return float((1 + far.sum()) / (1 + drawn.size))


def relate(result: spc.Study, log: pd.DataFrame, *, date: str, machine: str = "", kind: str = "",
           lasting: dict[str, str] | None = None, seed: int = 0) -> Events:
    """Set the events of *log* against the machines of *result*."""
    machines = _machines(result)
    notes: list[spc.Sentence] = []
    data = _read(log, date, machine, kind, [m.name for m in machines], notes)

    placed = []
    outside = 0
    for row in data.itertuples(index=False):
        for index, found in enumerate(machines):
            if row.Machine and len(machines) > 1 and row.Machine != found.name:
                continue
            place = int(found.when.searchsorted(row.When))
            if place >= found.when.size or row.When < found.when.iloc[0]:
                outside += 1
                continue
            placed.append({"index": index, "place": place, "Machine": found.name, "When": found.said[place],
                           "Time of event": row.When, "Event": row.Event})
    if outside:
        notes.append(("{n} events fall outside the measurements' time.", {"n": outside}))
    if not placed:
        raise ValueError("No event falls within the measurements' time.")
    table = pd.DataFrame(placed)

    rng = np.random.default_rng(seed)
    lasts = {name: (lasting or {}).get(name, f"p{WINDOW}") for name in sorted(set(table["Event"]))}
    effects, findings = [], []
    for name, group in table.groupby("Event", sort=True):
        how, state = lasts[name], lasts[name] == NEXT
        positions = [sorted(group.loc[group["index"] == i, "place"]) for i in range(len(machines))]
        share, step, ratio, points, size = _statistics(machines, positions, how)
        inside = [np.zeros(m.values.size, dtype=bool) for m in machines]
        for flags, machine_found, places in zip(inside, machines, positions):
            for _start, place, end in windows(machine_found, places, how):
                flags[place:end] = True
        others = sum(int((~f).sum()) for f in inside)
        elsewhere = sum(int((m.signal & ~f).sum()) for m, f in zip(machines, inside)) / others if others else 0.0
        # A state covers nearly everything: "while it lasts" against "elsewhere" says nothing about it.
        if state:
            share = elsewhere = float("nan")
        row = {"Event": name, "Lasts": describe(how), "Events": len(group), "Points covered": points,
               "Signals then (%)": 100 * share, "Signals elsewhere (%)": 100 * elsewhere,
               "p signals": float("nan"), "Mean step (sigmas)": step, "Step size (sigmas)": size,
               "p step": float("nan"), "Spread ratio": float(np.exp(ratio)), "p spread": float("nan")}
        if len(group) >= FEWEST_EVENTS:
            draws = np.array([_statistics(machines, [
                sorted(rng.choice(m.values.size, size=min(len(p), m.values.size), replace=False).tolist())
                for m, p in zip(machines, positions)], how) for _ in range(DRAWS // 4)], dtype=float)
            row["p signals"] = _chance(share, draws[:, 0], False)
            # A state can move the level either way each time: judged by the size of its steps.
            row["p step"] = _chance(size, draws[:, 4], False) if state else _chance(step, draws[:, 1], True)
            row["p spread"] = _chance(ratio, draws[:, 2], True)
            if row["p signals"] < ALPHA:
                findings.append(("signals are commoner after “{event}”: {after:.0f}% of the points against "
                                 "{elsewhere:.0f}%", {"event": name, "after": 100 * share,
                                                      "elsewhere": 100 * elsewhere}))
            if row["p step"] < ALPHA:
                findings.append(
                    ("the level changes with each “{event}”, by {size:.1f} sigma on average",
                     {"event": name, "size": size}) if state else
                    ("after “{event}” the level moves by {step:+.1f} sigma", {"event": name, "step": step}))
            if row["p spread"] < ALPHA:
                findings.append(("after “{event}” the spread is {ratio:.1f} times what it was",
                                 {"event": name, "ratio": float(np.exp(ratio))}))
        else:
            notes.append(("“{event}” happened {n} times: too few to judge, see the signals it preceded.",
                          {"event": name, "n": len(group)}))
        effects.append(row)

    signals = []
    for index, found in enumerate(machines):
        mine = table[table["index"] == index]
        running: list[list[int]] = [[] for _row in range(found.values.size)]
        states: list[int] = []
        for name, group in mine.groupby("Event", sort=False):
            group = group.sort_values("Time of event")
            spans = windows(found, list(group["place"]), lasts[name])
            for label, (_start, place, end) in zip(group.index, spans):
                if lasts[name] == NEXT:
                    states.append(label)
                for point in range(place, end):
                    running[point].append(label)
        for point in np.flatnonzero(found.signal):
            before = mine.loc[sorted(set(running[point]))]
            signals.append({"Machine": found.name, "When": str(found.said[point]),
                            "Signal": "spread" if found.spread_signal[point] else "level",
                            "Events before": ", ".join(f"{e} ({t:%Y-%m-%d %H:%M})" for e, t in
                                                       zip(before["Event"], before["Time of event"]))})
    signals = pd.DataFrame(signals, columns=["Machine", "When", "Signal", "Events before"])
    if len(signals):
        explained = int((signals["Events before"] != "").sum())
        findings.append(("{explained} of {total} signals came while an event was still acting",
                         {"explained": explained, "total": len(signals)}))
    # The event's own moment, not that of the point after it: the chart marks it where it happened.
    out = table.assign(Point=table["place"] + 1, When=table["Time of event"].dt.strftime("%Y-%m-%d %H:%M"))
    out = out[["Machine", "When", "Event", "Point"]]
    return Events(out.reset_index(drop=True), pd.DataFrame(effects), signals, lasts, findings, notes)
