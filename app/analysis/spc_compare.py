"""Advanced SPC, troubleshooting: the machines side by side, and which to look at first (no Qt).

B1 of dev/plans/advanced_spc_plan.txt. The ranking is an order of attention,
not a verdict: each concern is measured in units of "enough to mention", the
units are added, and every concern of one unit or more is said in words.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from app.analysis import spc_study as spc

#: One unit of each concern: a share of points signalling, a centre this many sigmas off the common one, a spread
#: this much above the common one, an overall spread this much above the within one, a Cpk this far below 1.33.
SIGNAL_SHARE = 0.02
OFFSET_SIGMAS = 0.5
SPREAD_EXCESS = 0.25
INSTABILITY_EXCESS = 0.25
CPK_WANTED, CPK_STEP = 1.33, 0.33


@dataclass(slots=True)
class Ranked:
    """One machine's place in the order of attention, and why."""

    machine: str
    score: float
    #: Every concern of one unit or more, the largest first.
    reasons: list[spc.Sentence] = field(default_factory=list)


def _facts(result: spc.Study, found: spc.SourceResult) -> dict[str, float]:
    """The numbers both the table and the ranking read, for one machine."""
    pooled = result.global_limits.get(spc.POOLED)
    spread_signal = spc.dispersion(found, result.chart).signal
    signalling = {v.index for v in found.violations} | set(np.flatnonzero(spread_signal).tolist())
    offset = spread = float("nan")
    if pooled is not None and pooled.sigma > 0:
        offset = (found.mean - pooled.center) / pooled.sigma
        spread = found.limits.sigma / pooled.sigma
    stability = found.sigma_overall / found.limits.sigma if found.limits.sigma > 0 else float("nan")
    return {"share": len(signalling) / found.source.sizes.size, "spread_signals": float(spread_signal.sum()),
            "offset": offset, "spread": spread, "stability": stability,
            "cpk": found.capability.indices.get("Cpk", float("nan")) if found.capability is not None else float("nan")}


def comparison_table(result: spc.Study) -> pd.DataFrame:
    """A row per machine: centre, spreads, stability, the signals of each rule chosen and the capability."""
    rows = []
    for found in result.sources:
        facts = _facts(result, found)
        row: dict[str, object] = {
            "Machine": found.source.name, "Points": int(found.source.sizes.size), "Mean": found.mean,
            "Offset (sigmas)": facts["offset"], "Sigma within": found.limits.sigma,
            "Sigma overall": found.sigma_overall, "Overall / within": facts["stability"]}
        for rule in result.rules:
            row[f"Rule {rule}"] = sum(rule in v.rules for v in found.violations)
        row["Spread signals"] = int(facts["spread_signals"])
        if found.capability is not None:
            row.update({name: found.capability.indices[name] for name in ("Cpk", "Ppk")
                        if name in found.capability.indices})
        rows.append(row)
    return pd.DataFrame(rows)


def rank(result: spc.Study) -> list[Ranked]:
    """The machines, the one to look at first at the head."""
    ranked = []
    for found in result.sources:
        facts = _facts(result, found)
        concerns: list[tuple[float, spc.Sentence]] = [
            (facts["share"] / SIGNAL_SHARE,
             ("{percent:.0f}% of its points signal", {"percent": 100 * facts["share"]})),
            (abs(facts["offset"]) / OFFSET_SIGMAS,
             ("its centre is {value:+.1f} sigma from the common one", {"value": facts["offset"]})),
            ((facts["spread"] - 1) / SPREAD_EXCESS,
             ("it varies {percent:.0f}% more than the machines together", {"percent": 100 * (facts["spread"] - 1)})),
            ((facts["stability"] - 1) / INSTABILITY_EXCESS,
             ("its overall spread is {value:.1f} times the short-term one: it moves over time",
              {"value": facts["stability"]})),
            ((CPK_WANTED - facts["cpk"]) / CPK_STEP,
             ("its Cpk is {value:.2f}, below 1.33", {"value": facts["cpk"]})),
        ]
        real = sorted(((units, said) for units, said in concerns if np.isfinite(units) and units > 0),
                      key=lambda pair: -pair[0])
        ranked.append(Ranked(found.source.name, float(sum(units for units, _said in real)),
                             [said for units, said in real if units >= 1]))
    return sorted(ranked, key=lambda entry: -entry.score)
