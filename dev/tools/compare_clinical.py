"""The clinical trials pack's numbers, for compare_results: as the pack computes them, and the Python reference.

Every number is named as its case names it: "<group>: <what>". Where the pack itself calls statsmodels (the Cox
model, the risk difference), the reference is written out from the definition instead, so that it stays a second
opinion: the partial likelihood by Newton's method, Fisher's p from exact binomials, the Kaplan-Meier estimate in
fractions.
"""
from __future__ import annotations

import sys
from collections.abc import Iterator
from fractions import Fraction
from math import comb
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats

PACK_DIR = Path(__file__).resolve().parents[1] / "packs" / "clinical_trials"
if str(PACK_DIR / "lib") not in sys.path:
    sys.path.append(str(PACK_DIR / "lib"))

Case = dict[str, Any]
Numbers = dict[str, float]


def groups(case: Case, frame: pd.DataFrame) -> Iterator[tuple[str, pd.DataFrame]]:
    """The By groups in JMP's order, each with the name its numbers start with; the whole table without a By."""
    by = case["roles"].get("by", [])
    if not by:
        yield "All", frame
        return
    for key, part in frame.groupby(by, sort=True):
        yield ", ".join(str(value) for value in key), part


def _event(case: Case, frame: pd.DataFrame) -> np.ndarray:
    return frame[case["roles"]["status"]].isin(case["roles"]["events"]).to_numpy(float)


def _arms(case: Case, frame: pd.DataFrame) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """(time, event) of each arm."""
    event, roles = _event(case, frame), case["roles"]
    return {str(arm): (frame.loc[rows, roles["time"]].to_numpy(float), event[rows])
            for arm in sorted(frame[roles["arm"]].unique()) for rows in [(frame[roles["arm"]] == arm).to_numpy()]}


# ----------------------------------------------------------------------
# The pack
# ----------------------------------------------------------------------
def _baseline(case: Case, frame: pd.DataFrame) -> Numbers:
    from clinical_trials import baseline

    roles, found = case["roles"], {}
    for name, part in groups(case, frame):
        for column in roles["continuous"]:
            values = part[column].dropna().to_numpy(float)
            found[f"{name}: {column} n"] = float(values.size)
            found[f"{name}: {column} mean"], found[f"{name}: {column} SD"] = baseline.centre(values, baseline.MEAN)
            (found[f"{name}: {column} median"], found[f"{name}: {column} Q1"],
             found[f"{name}: {column} Q3"]) = baseline.centre(values, baseline.MEDIAN)
        table = baseline.baseline_table(part.assign(everyone="all"), "everyone", roles["nominal"], [])
        for _, row in table.iterrows():
            found[f"{name}: {row['Variable']} {row['Level']}"] = float(row["Overall"].split(" ")[0])
    return found


def _visits(case: Case, frame: pd.DataFrame) -> Numbers:
    from dev.packs.clinical_trials.charts.visit_means import visit_summary

    roles, found = case["roles"], {}
    arm, visit = roles["by"]
    for level, part in frame.groupby(arm, sort=True):
        at, value = part[visit].to_numpy(float), part[roles["continuous"][0]].to_numpy(float)
        tables = {name: visit_summary(at, value, np.unique(at), key) for name, key in (("SD", "sd"), ("SE", "se"))}
        for (_, sd), (_, se) in zip(tables["SD"].iterrows(), tables["SE"].iterrows()):
            name = f"{level}, {sd['visit']:g}: {roles['continuous'][0]}"
            found |= {f"{name} n": float(sd["n"]), f"{name} mean": float(sd["mean"]), f"{name} SD": float(sd["half"]),
                      f"{name} SE": float(se["half"])}
    return found


def _survival(case: Case, frame: pd.DataFrame) -> Numbers:
    from app.analysis.diagnostics import kaplan_meier, log_rank
    from clinical_trials import survival

    arms, found = _arms(case, frame), {}
    for arm, (time, event) in arms.items():
        curve = kaplan_meier(time, event)
        middle = survival.median(curve)
        found |= {f"{arm}: events": float(event.sum()), f"{arm}: median": middle.value,
                  f"{arm}: median lower 95%": middle.low, f"{arm}: median upper 95%": middle.high}
        for at, height, risk in zip(curve.time[1:], curve.survival[1:], curve.at_risk[1:]):
            found[f"{arm}: survival at {at:g}"], found[f"{arm}: at risk at {at:g}"] = float(height), float(risk)
    test = log_rank(list(arms.values()))
    return found | {"Log-rank ChiSquare": test.statistic, "Log-rank Prob>ChiSq": test.pvalue}


def _cox(case: Case, frame: pd.DataFrame) -> Numbers:
    from clinical_trials import subgroups

    roles, found = case["roles"], {}
    coded = frame.assign(event=_event(case, frame))

    def analysis(rows: pd.DataFrame, by: list[str]) -> pd.DataFrame:
        return subgroups.subgroup_analysis(rows, roles["arm"], roles["time"], by, subgroups.HAZARD_RATIO,
                                           status="event").table

    for name, part in groups(case, coded):
        row = analysis(part, []).iloc[0]
        found |= {f"{name}: hazard ratio": row["estimate"], f"{name}: lower 95%": row["lower"],
                  f"{name}: upper 95%": row["upper"]}
    if "interaction" in roles:
        found["Interaction Prob>ChiSq"] = analysis(coded, [roles["interaction"]])["p_interaction"].iloc[1]
    return {name: float(value) for name, value in found.items()}


def _counts(case: Case, frame: pd.DataFrame, term: str) -> tuple[int, int, int, int]:
    """Subjects with the event and all, treatment then control (the arms' alphabetical order reversed)."""
    arm = frame[case["roles"]["arm"]]
    control, treatment = sorted(arm.unique())
    return tuple(int(n) for level in (treatment, control)  # type: ignore[return-value]
                 for n in ((frame.loc[arm == level, term] == "Yes").sum(), (arm == level).sum()))


RISK = ("difference", "lower 95%", "upper 95%", "Fisher p")


def _risk_difference(case: Case, frame: pd.DataFrame) -> Numbers:
    from clinical_trials import safety

    return {f"{term}: {what}": value for term in case["roles"]["terms"]
            for what, value in zip(RISK, safety.compare(*_counts(case, frame, term), safety.AGRESTI_CAFFO))}


CHARTLIBRE = {"Clinical baseline": _baseline, "Clinical visits": _visits, "Clinical survival": _survival,
              "Clinical hazard ratio": _cox, "Clinical risk difference": _risk_difference}


# ----------------------------------------------------------------------
# The Python reference
# ----------------------------------------------------------------------
def _python_moments(case: Case, frame: pd.DataFrame) -> Numbers:
    roles, found = case["roles"], {}
    for name, part in groups(case, frame):
        for column in roles["continuous"]:
            x = part[column].dropna()
            found |= {f"{name}: {column} n": float(len(x)), f"{name}: {column} mean": float(x.mean()),
                      f"{name}: {column} SD": float(x.std()), f"{name}: {column} SE": float(x.sem())}
            for label, p in (("Q1", 0.25), ("median", 0.5), ("Q3", 0.75)):
                found[f"{name}: {column} {label}"] = float(np.quantile(x, p, method="weibull"))
        for column in roles.get("nominal", []):
            found |= {f"{name}: {column} {level}": float(n) for level, n in part[column].value_counts().items()}
    return found


def _exact_curve(time: np.ndarray, event: np.ndarray) -> list[tuple[float, Fraction, int]]:
    """(time, survival, at risk) at each event time, the survival an exact fraction."""
    height, rows = Fraction(1), []
    for at in sorted(set(time[event > 0])):
        risk, died = int((time >= at).sum()), int(((time == at) & (event > 0)).sum())
        height *= Fraction(risk - died, risk)
        rows.append((float(at), height, risk))
    return rows


def _python_survival(case: Case, frame: pd.DataFrame) -> Numbers:
    from statsmodels.duration.survfunc import SurvfuncRight, survdiff

    arms, found = _arms(case, frame), {}
    for arm, (time, event) in arms.items():
        rows, half = _exact_curve(time, event), Fraction(1, 2)
        below = [at for at, height, _risk in rows if height < half]
        level = [at for at, height, _risk in rows if height == half]
        median = (level[0] + below[0]) / 2 if level and below else (level or below or [float("nan")])[0]
        low, high = SurvfuncRight(time, event).quantile_ci(0.5, method="cloglog")
        found |= {f"{arm}: events": float(event.sum()), f"{arm}: median": median,
                  f"{arm}: median lower 95%": float(low), f"{arm}: median upper 95%": float(high)}
        for at, height, risk in rows:
            found[f"{arm}: survival at {at:g}"], found[f"{arm}: at risk at {at:g}"] = float(height), float(risk)
    roles = case["roles"]
    chi2, p = survdiff(frame[roles["time"]].to_numpy(float), _event(case, frame), frame[roles["arm"]].to_numpy())
    return found | {"Log-rank ChiSquare": float(chi2), "Log-rank Prob>ChiSq": float(p)}


def cox(time: np.ndarray, event: np.ndarray, x: np.ndarray, ties: str) -> tuple[np.ndarray, np.ndarray, float]:
    """Coefficients, standard errors and log partial likelihood of a Cox model, by Newton's method.

    With *ties* "efron" the d subjects who have the event at one time leave the risk set a d-th at a time; with
    "breslow" they all stay in it.
    """
    beta = np.zeros(x.shape[1])
    for _ in range(30):
        weight, gradient = np.exp(x @ beta), np.zeros(beta.size)
        information, log_likelihood = np.zeros((beta.size, beta.size)), 0.0
        for at in np.unique(time[event > 0]):
            risk, died = time >= at, (time == at) & (event > 0)
            d = int(died.sum())
            log_likelihood += float((x[died] @ beta).sum())
            gradient += x[died].sum(axis=0)
            for k in range(d):
                w = weight * (risk - (k / d if ties == "efron" else 0.0) * died)
                mean = w @ x / w.sum()
                log_likelihood -= float(np.log(w.sum()))
                gradient -= mean
                information += (x * w[:, None]).T @ x / w.sum() - np.outer(mean, mean)
        step = np.linalg.solve(information, gradient)
        if np.all(np.abs(step) < 1e-13):
            break
        beta = beta + step
    return beta, np.sqrt(np.diag(np.linalg.inv(information))), log_likelihood


def hazard_ratios(case: Case, frame: pd.DataFrame, ties: str) -> Numbers:
    """The case's numbers with either way of breaking ties: the pack's (Efron, as R) or JMP's (Breslow)."""
    roles, found = case["roles"], {}
    arm, time = frame[roles["arm"]], frame[roles["time"]].to_numpy(float)
    treated, event = (arm == sorted(arm.unique())[1]).to_numpy(float), _event(case, frame)
    for name, part in groups(case, frame.reset_index(drop=True)):
        rows = part.index.to_numpy()
        beta, error, _ = cox(time[rows], event[rows], treated[rows, None], ties)
        z = float(stats.norm.ppf(0.975)) * error[0]
        found |= {f"{name}: hazard ratio": float(np.exp(beta[0])), f"{name}: lower 95%": float(np.exp(beta[0] - z)),
                  f"{name}: upper 95%": float(np.exp(beta[0] + z))}
    if "interaction" in roles:
        levels = pd.get_dummies(frame[roles["interaction"]], drop_first=True).to_numpy(float)
        main = np.column_stack([treated, levels])
        *_, without = cox(time, event, main, ties)
        *_, within = cox(time, event, np.column_stack([main, treated[:, None] * levels]), ties)
        found["Interaction Prob>ChiSq"] = float(stats.chi2.sf(2 * (within - without), levels.shape[1]))
    return found


def _python_cox(case: Case, frame: pd.DataFrame) -> Numbers:
    return hazard_ratios(case, frame, "efron")


def _python_risk_difference(case: Case, frame: pd.DataFrame) -> Numbers:
    found: Numbers = {}
    for term in case["roles"]["terms"]:
        a, n, b, m = _counts(case, frame, term)
        p, q = (a + 1) / (n + 2), (b + 1) / (m + 2)  # Agresti and Caffo: one event and one non-event more per arm
        half = float(stats.norm.ppf(0.975)) * np.sqrt(p * (1 - p) / (n + 2) + q * (1 - q) / (m + 2))
        ways = [comb(n, k) * comb(m, a + b - k) for k in range(max(0, a + b - m), min(n, a + b) + 1)]
        seen = comb(n, a) * comb(m, b)
        fisher = float(Fraction(sum(way for way in ways if way <= seen), sum(ways)))
        found |= {f"{term}: {what}": float(value)
                  for what, value in zip(RISK, (a / n - b / m, p - q - half, p - q + half, fisher))}
    return found


PYTHON_REFERENCE = {"Clinical baseline": _python_moments, "Clinical visits": _python_moments,
                    "Clinical survival": _python_survival, "Clinical hazard ratio": _python_cox,
                    "Clinical risk difference": _python_risk_difference}
