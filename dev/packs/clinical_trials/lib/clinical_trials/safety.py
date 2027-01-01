"""Adverse events by system organ class and preferred term: subjects and percentages by arm, the risk
difference with its interval and Fisher's test.

One row an event, or a subject with an empty term who had none. A subject counts once for a term, once for a
class and once for "any event", however many events they had. The difference is treatment minus control, in
percentage points; its interval is Newcombe's (from Wilson's) or Agresti and Caffo's (JMP's adjusted Wald).
The p-values are adjusted among the classes and, apart, among the terms.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy import stats

NEWCOMBE, AGRESTI_CAFFO = "newcomb", "agresti-caffo"
HOLM, BENJAMINI_HOCHBERG, NONE = "holm", "fdr_bh", "none"
ANY, SOC, PT = "Any", "SOC", "PT"
ANY_EVENT = "Any adverse event"


@dataclass(frozen=True, slots=True)
class Safety:
    #: Level, System organ class, Preferred term, Term, n and % by arm, difference, limits, p, adjusted p.
    table: pd.DataFrame
    #: Level, Term, Arm, Percent, Highest: one row a term and arm, what the dot plot reads.
    incidence: pd.DataFrame
    treatment: str
    control: str
    subjects: tuple[int, int]  # control, treatment


def compare(events_treatment: int, n_treatment: int, events_control: int, n_control: int,
            interval: str = NEWCOMBE) -> tuple[float, float, float, float]:
    """(difference, low, high) of the two proportions, and Fisher's two-sided p."""
    from statsmodels.stats.proportion import confint_proportions_2indep

    low, high = confint_proportions_2indep(events_treatment, n_treatment, events_control, n_control,
                                           method=interval, compare="diff")
    p = stats.fisher_exact([[events_treatment, n_treatment - events_treatment],
                            [events_control, n_control - events_control]]).pvalue
    return events_treatment / n_treatment - events_control / n_control, float(low), float(high), float(p)


def adjusted(p_values: np.ndarray, method: str = HOLM) -> np.ndarray:
    """As R's p.adjust, "holm" or "BH"."""
    from statsmodels.stats.multitest import multipletests

    values = np.asarray(p_values, dtype=float)
    return values if method == NONE or values.size == 0 else multipletests(values, method=method)[1]


def _words(column: pd.Series) -> pd.Series:
    return column.map(lambda value: "" if pd.isna(value) else str(value).strip())


def _given(text: str, arms: list[str]) -> dict[str, int]:
    """"Control: 150, Treatment: 148" as numbers; both arms, each once."""
    found: dict[str, int] = {}
    for piece in (part.strip() for part in text.split(",") if part.strip()):
        name, _colon, number = piece.rpartition(":")
        if name.strip() not in arms or not number.strip().isdigit():
            raise ValueError(f"Write the subjects as {arms[0]}: 150, {arms[1]}: 150 - not {piece!r}.")
        found[name.strip()] = int(number)
    if len(found) != 2:
        raise ValueError(f"Give the subjects of both arms: {arms[0]} and {arms[1]}.")
    return found


def adverse_events(frame: pd.DataFrame, arm: str, subject: str, term: str, soc: str = "", *, control: str = "",
                   per_arm: str = "", interval: str = NEWCOMBE, adjust: str = HOLM) -> Safety:
    data = pd.DataFrame({"arm": _words(frame[arm]), "subject": _words(frame[subject]), "term": _words(frame[term]),
                         "soc": _words(frame[soc]) if soc else ""})
    data = data[(data["arm"] != "") & (data["subject"] != "")]
    # An arm without any event is not in a table of events alone: the subjects given name it.
    named = [part.rpartition(":")[0].strip() for part in per_arm.split(",") if ":" in part]
    arms = sorted({*data["arm"], *named})
    if len(arms) != 2:
        raise ValueError("The arm column must have two arms.")
    if control.strip() and control.strip() not in arms:
        raise ValueError(f"There is no arm {control.strip()!r}: the arms are {arms[0]} and {arms[1]}.")
    reference = control.strip() or arms[0]
    treatment = next(name for name in arms if name != reference)
    if data.groupby("subject")["arm"].nunique().max() > 1:
        raise ValueError("A subject is in both arms.")
    if soc:
        data.loc[(data["term"] != "") & (data["soc"] == ""), "soc"] = "Not coded"

    events = data[data["term"] != ""]
    if per_arm.strip():
        numbers = _given(per_arm, arms)
        for name in arms:
            if numbers[name] < events.loc[events["arm"] == name, "subject"].nunique():
                raise ValueError(f"{name} has more subjects with events than the {numbers[name]} given.")
    elif (complete := [name for name in arms if set(data.loc[data["arm"] == name, "subject"])
                       == set(events.loc[events["arm"] == name, "subject"])]):
        # Percentages of those who had an event would pass for percentages of the arm.
        raise ValueError(f"Every subject of {' and '.join(complete)} in the table has an event: give the subjects of "
                         "each arm, or add a row with an empty term for each subject without events.")
    else:
        numbers = {name: int(data.loc[data["arm"] == name, "subject"].nunique()) for name in arms}
    sizes = (numbers[reference], numbers[treatment])

    def row(level: str, organ: str, preferred: str, part: pd.DataFrame) -> dict[str, object]:
        had = [int(part.loc[part["arm"] == name, "subject"].nunique()) for name in (reference, treatment)]
        difference, low, high, p = compare(had[1], sizes[1], had[0], sizes[0], interval)
        label = preferred or organ or ANY_EVENT
        return {"Level": level, "System organ class": organ, "Preferred term": preferred, "Term": label,
                f"{reference} n": had[0], f"{reference} %": 100 * had[0] / sizes[0],
                f"{treatment} n": had[1], f"{treatment} %": 100 * had[1] / sizes[1],
                "Risk difference": 100 * difference, "Low": 100 * low, "High": 100 * high, "p": p, "p adjusted": p}

    def frequent(groups: list[tuple[str, pd.DataFrame]]) -> list[tuple[str, pd.DataFrame]]:
        """The more frequent under treatment first, then under control, then by name."""
        def key(item: tuple[str, pd.DataFrame]) -> tuple[float, float, str]:
            shares = [item[1].loc[item[1]["arm"] == name, "subject"].nunique() / numbers[name]
                      for name in (treatment, reference)]
            return -shares[0], -shares[1], item[0]

        return sorted(groups, key=key)

    rows = [row(ANY, "", "", events)]
    if soc:
        for organ, part in frequent(list(events.groupby("soc"))):
            rows.append(row(SOC, organ, "", part))
            rows += [row(PT, organ, name, found) for name, found in frequent(list(part.groupby("term")))]
    else:
        rows += [row(PT, "", name, found) for name, found in frequent(list(events.groupby("term")))]
    table = pd.DataFrame(rows)
    for level in (SOC, PT):
        chosen = table["Level"] == level
        if chosen.any():
            table.loc[chosen, "p adjusted"] = adjusted(table.loc[chosen, "p"].to_numpy(), adjust)
    if not soc:
        table = table.drop(columns="System organ class")

    highest = table[[f"{reference} %", f"{treatment} %"]].max(axis=1)
    incidence = pd.concat([pd.DataFrame({"Level": table["Level"], "Term": table["Term"], "Arm": name,
                                         "Percent": table[f"{name} %"], "Highest": highest,
                                         "Order": np.arange(len(table))}) for name in (reference, treatment)])
    return Safety(table, incidence.sort_values("Order", kind="stable").drop(columns="Order").reset_index(drop=True),
                  treatment, reference, sizes)
